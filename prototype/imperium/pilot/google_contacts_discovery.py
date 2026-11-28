"""Owner-local setup-only Contacts picker. No runtime capability, import or grant publication."""

from dataclasses import dataclass, field
import json
import math
import time
import unicodedata

import requests

from .contracts import ProviderError
from .google import USERINFO_URL, _EMAIL, _unique_json_object, _reject_json_constant
from .google_contacts_provider import (
    API,
    FIELDS,
    SOURCE_TYPE,
    SCOPES,
    MAX_RESPONSE,
    ContactBinding,
    admitted_contacts,
    resource_name,
    _ACCOUNT,
    _SUBJECT,
    _TOKEN,
    _SOURCE_ID,
    _metadata_projection,
    _contact_projection,
)
from .google_sheets_oauth import TokenCandidate


SEARCH_URL = API + "people:searchContacts"
MAX_CANDIDATES = 10
WARMUP_LIMIT = 1
WARMUP_FIELDS = "metadata"
WARMUP_SECONDS = 5.0
MAX_SECONDS = 45.0
REVIEW_SECONDS = 120.0
MAX_HINTS = 3


@dataclass(frozen=True)
class DiscoveryReview:
    account_id: str
    expected_email: str = field(repr=False)
    subject: str = field(repr=False)
    query: str = field(repr=False)
    scopes: tuple[str, ...] = tuple(sorted(SCOPES))
    result_limit: int = MAX_CANDIDATES
    fields: str = FIELDS
    source_type: str = SOURCE_TYPE
    warmup_limit: int = WARMUP_LIMIT
    warmup_fields: str = WARMUP_FIELDS
    warmup_seconds: float = WARMUP_SECONDS


@dataclass(frozen=True)
class ContactCandidate:
    """Transient literal display data, never an address/recipient binding."""

    binding: ContactBinding = field(repr=False)
    display_name: str = field(repr=False)
    email_hints: tuple[str, ...] = field(repr=False)
    phone_hints: tuple[str, ...] = field(repr=False)
    email_fields: int
    phone_fields: int


@dataclass(frozen=True)
class SelectionReview:
    """Only in the private setup picker; not general search or exhaustive results."""

    candidates: tuple[ContactCandidate, ...] = field(repr=False)
    returned_count: int
    excluded_non_name_count: int
    result_limit: int
    possibly_capped: bool
    exhaustive: bool = False
    recipient_authorized: bool = False


def literal_name_query(value):
    """Preserve an exact typed Unicode name phrase; no emails, numbers or URLs."""
    if (
        type(value) is not str
        or not 2 <= len(value) <= 80
        or value != value.strip()
        or sum(unicodedata.category(char).startswith("L") for char in value) < 2
        or any(
            not unicodedata.category(char).startswith(("L", "M")) and char not in " '-.\u2019\u2010\u2011"
            for char in value
        )
    ):
        raise ProviderError("contacts-discovery-query-invalid")
    return value


def _name_matches(name, query):
    # The provider may match email, nickname, phone or organization instead of
    # name. Only display-name prefixes at phrase boundaries are selectable here.
    words = unicodedata.normalize("NFC", name).casefold().split()
    prefix = " ".join(unicodedata.normalize("NFC", query).casefold().split())
    return any(" ".join(words[index:]).startswith(prefix) for index in range(len(words)))


def _email_hint(value):
    if not _EMAIL.fullmatch(value) or len(value) > 254:
        return None
    local, domain = value.rsplit("@", 1)
    # Do not return a complete address, even for a one-character mailbox.
    return (local[0] + "…" if len(local) > 2 else "…") + "@" + domain


def _phone_hint(row):
    canonical = row.get("provider_canonical_form")
    # Provider normalization is itself an unverified observation. No parsing
    # or inference from arbitrary display phone text.
    return "…" + canonical[-4:] if type(canonical) is str and len(canonical) > 5 else None


def _hints(values):
    return tuple(sorted({value for value in values if value is not None})[:MAX_HINTS])


def _rows(value, limit):
    if type(value) is not dict or set(value) - {"results"}:
        raise ProviderError("contacts-discovery-response-invalid")
    rows = value.get("results", [])
    if type(rows) is not list or len(rows) > limit:
        raise ProviderError("contacts-discovery-response-limit")
    for row in rows:
        if type(row) is not dict or set(row) != {"person"} or type(row["person"]) is not dict:
            raise ProviderError("contacts-discovery-response-invalid")
        yield row["person"]


def _binding(person):
    selected = resource_name(person.get("resourceName"))
    metadata = person.get("metadata")
    if (
        type(metadata) is not dict
        or type(metadata.get("sources")) is not list
        or len(metadata["sources"]) != 1
    ):
        raise ProviderError("contacts-discovery-source-ambiguous")
    source = metadata["sources"][0]
    if (
        type(source) is not dict
        or source.get("type") != "CONTACT"
        or type(source.get("id")) is not str
        or not _SOURCE_ID.fullmatch(source["id"])
    ):
        raise ProviderError("contacts-discovery-source-ambiguous")
    return ContactBinding(selected, source["id"])


def _verify_warmup(value):
    # The provider may return no row or one metadata-only row for an empty
    # query. Never reuse it as a candidate or expose it to the reviewer.
    for person in _rows(value, WARMUP_LIMIT):
        binding = _binding(person)
        _metadata_projection(person, binding.resource_name, binding.source_id, admission=True)


def _selection_review(value, query):
    result, bindings, returned = [], [], 0
    for person in _rows(value, MAX_CANDIDATES):
        binding = _binding(person)
        bindings.append(binding)
        returned += 1
        projection = _contact_projection(person, binding.resource_name, binding.source_id)["contact"]
        names = projection["names"]
        if len(names) != 1 or not _name_matches(names[0], query):
            continue
        emails, phones = projection["emails"], projection["phones"]
        result.append(
            ContactCandidate(
                binding,
                names[0],
                _hints(_email_hint(row["value"]) for row in emails),
                _hints(_phone_hint(row) for row in phones),
                len(emails),
                len(phones),
            )
        )
    if bindings:
        # Validate the entire result set, not just eligible matches. Duplicate
        # IDs/source IDs, merges and non-CONTACT fields are not a partial success.
        admitted_contacts(tuple(bindings))
    return SelectionReview(
        tuple(result), returned, returned - len(result), MAX_CANDIDATES, returned == MAX_CANDIDATES
    )


class _DiscoveryClient:
    """One exact reviewed search operation with fixed kinds and bounded I/O."""

    def __init__(self, candidate, query, expected_email, subject, current, session, clock, monotonic, sleep):
        self.candidate, self.query, self.expected_email, self.subject = (
            candidate,
            query,
            expected_email,
            subject,
        )
        self.current, self.clock, self.monotonic, self.sleep = current, clock, monotonic, sleep
        self.http = requests.Session() if session is None else session
        self.owns_http = session is None
        if isinstance(self.http, requests.Session):
            self.http.trust_env = False
            self.http.auth = None
            self.http.verify = True
            self.http.cert = None
            self.http.proxies.clear()

    def close(self):
        if self.owns_http:
            self.http.close()

    def checkpoint(self, deadline=None):
        try:
            valid = self.current() is True
            now = self.clock()
            remaining = MAX_SECONDS if deadline is None else deadline - self.monotonic()
        except Exception:
            raise ProviderError("contacts-discovery-context-changed") from None
        if not valid:
            raise ProviderError("contacts-discovery-context-changed")
        if (
            type(now) not in (int, float)
            or not math.isfinite(now)
            or not now < self.candidate.expires_at <= now + 86400
        ):
            raise ProviderError("contacts-discovery-token-unavailable")
        if not math.isfinite(remaining) or remaining <= 0:
            raise ProviderError("contacts-discovery-deadline")
        return remaining

    def request(self, kind, deadline):
        remaining = self.checkpoint(deadline)
        if kind == "identity":
            url, params = USERINFO_URL, {}
        elif kind == "warmup" and self.query is not None:
            url, params = (
                SEARCH_URL,
                {"query": "", "pageSize": WARMUP_LIMIT, "readMask": WARMUP_FIELDS, "sources": SOURCE_TYPE},
            )
        elif kind == "search" and self.query is not None:
            url, params = (
                SEARCH_URL,
                {"query": self.query, "pageSize": MAX_CANDIDATES, "readMask": FIELDS, "sources": SOURCE_TYPE},
            )
        else:
            raise ProviderError("contacts-discovery-request-invalid")
        response = None
        try:
            if isinstance(self.http, requests.Session):
                self.http.cookies.clear()
            response = self.http.request(
                "GET",
                url,
                params=params,
                headers={
                    "Authorization": "Bearer " + self.candidate.access_token,
                    "Accept": "application/json",
                    "Accept-Encoding": "identity",
                },
                timeout=(min(5.0, remaining), min(15.0, remaining)),
                allow_redirects=False,
                stream=True,
            )
            if type(response.status_code) is not int or response.status_code != 200:
                code = (
                    {
                        401: "contacts-discovery-token-unavailable",
                        403: "contacts-discovery-access-denied",
                        429: "contacts-discovery-rate-limited",
                    }.get(response.status_code, "contacts-discovery-http-error")
                    if type(response.status_code) is int
                    else "contacts-discovery-http-error"
                )
                raise ProviderError(code)
            if response.headers.get("Content-Type", "").split(";", 1)[
                0
            ].strip().lower() != "application/json" or response.headers.get("Content-Encoding") not in (
                None,
                "identity",
            ):
                raise ProviderError("contacts-discovery-response-invalid")
            chunks, size = [], 0
            for chunk in response.iter_content(16384):
                self.checkpoint(deadline)
                if type(chunk) is not bytes:
                    raise ProviderError("contacts-discovery-response-invalid")
                size += len(chunk)
                if size > MAX_RESPONSE:
                    raise ProviderError("contacts-discovery-response-limit")
                chunks.append(chunk)
            value = json.loads(
                b"".join(chunks).decode("utf-8"),
                object_pairs_hook=_unique_json_object,
                parse_constant=_reject_json_constant,
            )
            if type(value) is not dict:
                raise ProviderError("contacts-discovery-response-invalid")
        except requests.RequestException:
            raise ProviderError("contacts-discovery-network-error") from None
        except (ValueError, UnicodeError, RecursionError, TypeError, AttributeError, OverflowError):
            raise ProviderError("contacts-discovery-response-invalid") from None
        finally:
            if response is not None:
                try:
                    response.close()
                except Exception:
                    pass
        self.checkpoint(deadline)
        return value

    def identity(self, deadline):
        value = self.request("identity", deadline)
        email, subject = value.get("email"), value.get("sub")
        if (
            type(subject) is not str
            or not _SUBJECT.fullmatch(subject)
            or (self.subject is not None and subject != self.subject)
            or value.get("email_verified") is not True
            or type(email) is not str
            or len(email) > 254
            or not _EMAIL.fullmatch(email)
            or email.casefold() != self.expected_email.casefold()
        ):
            raise ProviderError("contacts-discovery-identity-mismatch")
        return subject, email

    def warmup_delay(self, deadline):
        # Official sample waits five seconds. Poll a bounded number of short
        # intervals so expiry, revocation or cancellation prevents the search.
        until = self.monotonic() + WARMUP_SECONDS
        for _ in range(100):
            remaining = self.checkpoint(deadline)
            wait = until - self.monotonic()
            if wait <= 0:
                return
            if remaining <= wait:
                raise ProviderError("contacts-discovery-deadline")
            self.sleep(min(0.25, wait))
        raise ProviderError("contacts-discovery-warmup-incomplete")


def _validate_candidate(candidate):
    if (
        type(candidate) is not TokenCandidate
        or type(candidate.scopes) is not frozenset
        or candidate.scopes != SCOPES
        or type(candidate.access_token) is not str
        or not 1 <= len(candidate.access_token) <= 4096
        or not _TOKEN.fullmatch(candidate.access_token)
        or type(candidate.expires_at) not in (int, float)
    ):
        raise ProviderError("contacts-discovery-token-unavailable")


def _verified_setup_principal(
    candidate,
    expected_email,
    *,
    prior_subject,
    current,
    session=None,
    clock=time.time,
    monotonic=time.monotonic,
):
    """Only after explicit owner consent; establish the exact picker subject.

    A connected replacement must match its prior subject. This helper has no
    query and cannot issue even a warmup request. The later picker brackets
    its reviewed search with independent checks against the returned subject.
    """
    _validate_candidate(candidate)
    if (
        type(expected_email) is not str
        or len(expected_email) > 254
        or not _EMAIL.fullmatch(expected_email)
        or prior_subject is not None
        and (type(prior_subject) is not str or not _SUBJECT.fullmatch(prior_subject))
    ):
        raise ProviderError("contacts-discovery-arguments-invalid")
    client = _DiscoveryClient(
        candidate, None, expected_email, prior_subject, current, session, clock, monotonic, time.sleep
    )
    try:
        return client.identity(monotonic() + MAX_SECONDS)
    finally:
        client.close()


def pick_owner_contacts(
    candidate,
    account_id,
    expected_email,
    subject,
    query,
    *,
    confirm_search,
    select_candidates,
    current,
    session=None,
    clock=time.time,
    monotonic=time.monotonic,
    sleep=time.sleep,
):
    """One reviewed transient lookup from a trusted owner-local OAuth setup.

    Caller holds the existing owner worker lock and provides a live owner /
    admission / revision fence as ``current``. The exact principal comes
    from the setup's verified identity, not a model or search result. There
    is no persistent manager/store, action executor or token import here.

    ``select_candidates`` receives only literal names, masked hints and
    exact bindings, and returns a tuple of one-based row numbers (or an
    empty tuple/None for no selection). Even one hit is never auto-selected.
    The existing metadata-only admission review must verify selected pins
    again before publishing any independent read grant.
    """
    query = literal_name_query(query)
    if (
        type(account_id) is not str
        or not _ACCOUNT.fullmatch(account_id)
        or type(expected_email) is not str
        or len(expected_email) > 254
        or not _EMAIL.fullmatch(expected_email)
        or type(subject) is not str
        or not _SUBJECT.fullmatch(subject)
        or not all(
            callable(callback)
            for callback in (confirm_search, select_candidates, current, clock, monotonic, sleep)
        )
    ):
        raise ProviderError("contacts-discovery-arguments-invalid")
    _validate_candidate(candidate)
    client = _DiscoveryClient(
        candidate, query, expected_email, subject, current, session, clock, monotonic, sleep
    )
    try:
        client.checkpoint()
        if confirm_search(DiscoveryReview(account_id, expected_email, subject, query)) is not True:
            raise ProviderError("contacts-discovery-cancelled")
        deadline = monotonic() + MAX_SECONDS
        first = client.identity(deadline)
        _verify_warmup(client.request("warmup", deadline))
        client.warmup_delay(deadline)
        review = _selection_review(client.request("search", deadline), query)
        if client.identity(deadline) != first:
            raise ProviderError("contacts-discovery-identity-mismatch")
        client.checkpoint(deadline)
        review_deadline = monotonic() + REVIEW_SECONDS
        selected = select_candidates(review)
        client.checkpoint(review_deadline)
        if selected is None or type(selected) is tuple and not selected:
            return ()
        if (
            type(selected) is not tuple
            or any(type(index) is not int or not 1 <= index <= len(review.candidates) for index in selected)
            or len(selected) != len(set(selected))
        ):
            raise ProviderError("contacts-discovery-selection-invalid")
        bindings = tuple(review.candidates[index - 1].binding for index in selected)
        admitted_contacts(bindings)
        return bindings
    finally:
        client.close()
