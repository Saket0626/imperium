"""One explicitly reviewed public DOI metadata read, never paper content."""

from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from email.utils import parsedate_to_datetime
import json
import math
import re
import secrets
import threading
import time

import requests

from .contracts import Evidence, ProviderError
from .google import _unique_json_object, _reject_json_constant


PROVIDER = "crossref-public"
DOI_GET = "crossref.doi.get"
NAMESPACE = "crossref-public-doi"
RETENTION = "transient-only"
API = "https://api.crossref.org"
SOURCE = "Crossref public deposited bibliographic metadata (not independently verified)"
FIELDS = ("DOI", "title", "author", "issued", "container-title", "publisher")
SELECT = ",".join(FIELDS)
REVIEW_SECONDS = 120.0
DISPLAY_SECONDS = 120.0
MAX_SECONDS = 20.0
MAX_RESPONSE = 262144
MAX_AUTHORS = 8
MAX_SOURCE_AUTHORS = 5000
MAX_TITLE_BYTES = 768
MAX_NAME_BYTES = 256
MAX_PUBLISHER_BYTES = 512
MAX_TITLES = 32
_DOI = re.compile(r"10\.[0-9]{4,9}/[A-Za-z0-9._;()/\-]{1,200}\Z", re.ASCII)
_CONTEXT = re.compile(r"[a-f0-9]{32}\Z", re.ASCII)
_UA = re.compile(r"[A-Za-z][A-Za-z0-9._/-]{2,79}\Z", re.ASCII)
_MIME = {"application/json", "application/vnd.crossref-api-message+json"}


def _number(value):
    return type(value) in (int, float) and math.isfinite(value) and 0 <= value <= 253402300799


def _counter(value):
    return type(value) is int and 0 <= value <= 2**53 - 1


def canonical_doi(value):
    if type(value) is not str or not _DOI.fullmatch(value):
        raise ProviderError("invalid-arguments")
    suffix = value.split("/", 1)[1]
    if any(part in {"", ".", ".."} for part in suffix.split("/")) or not any(c.isalnum() for c in suffix):
        raise ProviderError("invalid-arguments")
    return value.lower()


def canonical_arguments(operation, args):
    if operation != DOI_GET or type(args) is not dict or set(args) != {"doi"}:
        raise ProviderError("invalid-arguments")
    return {"doi": canonical_doi(args["doi"])}


def _context(value):
    return type(value) is str and _CONTEXT.fullmatch(value) is not None


def validate_user_agent(value):
    if type(value) is not str or not _UA.fullmatch(value):
        raise ProviderError("crossref-app-user-agent-required")
    return value


@dataclass(frozen=True)
class PublicDoiAdmission:
    session_id: str = field(repr=False)
    scope: int
    generation: int
    doi: str = field(repr=False)
    deadline: float
    review_id: str = field(default_factory=lambda: secrets.token_hex(16), init=False, repr=False)
    _lock: threading.Lock = field(default_factory=threading.Lock, init=False, repr=False, compare=False)
    _used: bool = field(default=False, init=False, repr=False, compare=False)

    def __post_init__(self):
        if not (
            _context(self.session_id)
            and _counter(self.scope)
            and _counter(self.generation)
            and _number(self.deadline)
            and self.deadline >= REVIEW_SECONDS
            and self.doi == canonical_doi(self.doi)
        ):
            raise ProviderError("crossref-public-doi-review-required")

    @property
    def args(self):
        return {"doi": self.doi}

    def claim(self):
        with self._lock:
            if self._used:
                raise ProviderError("crossref-review-consumed")
            object.__setattr__(self, "_used", True)


def admit(session_id, scope, generation, args, *, public_doi_reviewed, now):
    if public_doi_reviewed is not True or not _number(now):
        raise ProviderError("crossref-public-doi-review-required")
    return PublicDoiAdmission(
        session_id, scope, generation, **canonical_arguments(DOI_GET, args), deadline=now + REVIEW_SECONDS
    )


class CrossrefRateGate:
    """Conservative shared process quota below public list endpoint limit."""

    def __init__(self, *, monotonic=time.monotonic, wall_clock=time.time):
        self._clock, self._wall = monotonic, wall_clock
        self._lock = threading.Lock()
        self._next = 0.0
        self._inflight = self._blocked = False

    def reserve(self):
        with self._lock:
            now = self._clock()
            if self._blocked or self._inflight or not _number(now) or now < self._next:
                raise ProviderError("crossref-local-rate-limited")
            self._next = now + 5.0
            self._inflight = True

    def release(self):
        with self._lock:
            self._inflight = False

    def throttled(self, retry_after):
        seconds = 60
        try:
            if type(retry_after) is str and re.fullmatch(r"[0-9]{1,8}", retry_after):
                seconds = max(seconds, int(retry_after))
            elif type(retry_after) is str and len(retry_after) <= 128:
                parsed = parsedate_to_datetime(retry_after)
                if parsed.utcoffset() is not None and _number(self._wall()):
                    seconds = max(seconds, math.ceil(parsed.timestamp() - self._wall()))
        except (ValueError, TypeError, AttributeError, OverflowError, OSError):
            pass
        with self._lock:
            now = self._clock()
            if _number(now):
                self._next = max(self._next, now + seconds)

    def blocked(self):
        with self._lock:
            self._blocked = True

    def observe(self, headers):
        # Optional documented rate headers can make the local gate slower,
        # never faster. Unknown formats cannot disable our conservative quota.
        limit, interval = headers.get("X-Rate-Limit-Limit"), headers.get("X-Rate-Limit-Interval")
        if not (type(limit) is str and re.fullmatch(r"[1-9][0-9]{0,7}", limit) and type(interval) is str):
            return
        match = re.fullmatch(r"([1-9][0-9]{0,7})(s|m|h)", interval)
        if match is None:
            return
        seconds = int(match[1]) * {"s": 1, "m": 60, "h": 3600}[match[2]]
        with self._lock:
            now = self._clock()
            if _number(now):
                self._next = max(self._next, now + seconds / int(limit))


def _literal(value, bound):
    if value is None:
        return None
    if type(value) is not str or any(ord(c) < 32 or 127 <= ord(c) <= 159 for c in value):
        raise ProviderError("crossref-response-invalid")
    try:
        if len(value.encode("utf-8")) > bound:
            raise ValueError()
    except (UnicodeError, ValueError):
        raise ProviderError("crossref-response-invalid") from None
    # Blank deposited fields are explicitly missing, never fabricated.
    return value if value.strip() else None


def _first_title(value):
    if value is None:
        return None, None
    if type(value) is not list or len(value) > MAX_TITLES or any(type(v) is not str for v in value):
        raise ProviderError("crossref-response-invalid")
    return (_literal(value[0], MAX_TITLE_BYTES) if value else None), len(value)


def _year(value):
    if value is None:
        return None
    if type(value) is not dict or set(value) != {"date-parts"}:
        raise ProviderError("crossref-response-invalid")
    parts = value["date-parts"]
    if type(parts) is not list or len(parts) != 1 or type(parts[0]) is not list or len(parts[0]) > 3:
        raise ProviderError("crossref-response-invalid")
    fields = parts[0]
    if fields in ([], [None]):
        return None
    if not all(type(v) is int for v in fields):
        raise ProviderError("crossref-response-invalid")
    try:
        return date(*((fields + [1, 1])[:3])).year
    except (TypeError, ValueError, OverflowError):
        raise ProviderError("crossref-response-invalid") from None


def _author(value):
    if type(value) is not dict:
        raise ProviderError("crossref-response-invalid")
    # Only these literal labels are projected. Nested ORCID, affiliation,
    # role, contact or identifier content is discarded, never interpreted.
    return {key: _literal(value.get(key), MAX_NAME_BYTES) for key in ("given", "family", "name")}


def _project(raw, selected):
    if (
        type(raw) is not dict
        or set(raw) != {"status", "message-type", "message-version", "message"}
        or raw.get("status") != "ok"
        or raw.get("message-type") != "work-list"
        or raw.get("message-version") != "1.0.0"
        or type(raw.get("message")) is not dict
    ):
        raise ProviderError("crossref-response-invalid")
    message = raw["message"]
    count, records = message.get("total-results"), message.get("items")
    if (
        type(count) is not int
        or type(records) is not list
        or set(message) - {"total-results", "items", "items-per-page", "facets", "query"}
        or "items-per-page" in message
        and (type(message["items-per-page"]) is not int or message["items-per-page"] != 1)
    ):
        raise ProviderError("crossref-response-invalid")
    if count == 0 and records == []:
        raise ProviderError("crossref-record-not-found")
    if count != 1 or len(records) != 1 or type(records[0]) is not dict:
        raise ProviderError("crossref-exact-record-unverified")
    item = records[0]
    if "DOI" not in item or set(item) - set(FIELDS):
        raise ProviderError("crossref-response-invalid")
    try:
        returned = canonical_doi(item["DOI"])
    except ProviderError:
        raise ProviderError("crossref-response-invalid") from None
    if returned != selected["doi"]:
        raise ProviderError("crossref-exact-record-unverified")
    title, titles = _first_title(item.get("title"))
    container, containers = _first_title(item.get("container-title"))
    author_data = item.get("author")
    if author_data is None:
        authors, count_authors = [], None
    elif (
        type(author_data) is list
        and len(author_data) <= MAX_SOURCE_AUTHORS
        and all(type(entry) is dict for entry in author_data)
    ):
        authors, count_authors = [_author(entry) for entry in author_data[:MAX_AUTHORS]], len(author_data)
    else:
        raise ProviderError("crossref-response-invalid")
    return {
        "title": title,
        "titles_reported": titles,
        "container_title": container,
        "container_titles_reported": containers,
        "publisher": _literal(item.get("publisher"), MAX_PUBLISHER_BYTES),
        "issued_year": _year(item.get("issued")),
        "authors": authors,
        "authors_reported": count_authors,
        "authors_omitted": None if count_authors is None else count_authors - len(authors),
    }


def _iso(value):
    return datetime.fromtimestamp(value, timezone.utc).isoformat()


def _time(value):
    if type(value) is not str or len(value) > 40:
        raise ValueError()
    parsed = datetime.fromisoformat(value)
    if (
        parsed.utcoffset() != timezone.utc.utcoffset(parsed)
        or parsed.isoformat() != value
        or not _number(parsed.timestamp())
    ):
        raise ValueError()
    return parsed.timestamp()


class CrossrefDoiConnector:
    def __init__(self, admission, user_agent, rate_gate, *, clock=time.time, monotonic=time.monotonic):
        if type(admission) is not PublicDoiAdmission or type(rate_gate) is not CrossrefRateGate:
            raise ProviderError("crossref-public-doi-review-required")
        self._admission, self._ua, self._gate = admission, validate_user_agent(user_agent), rate_gate
        self._clock, self._mono = clock, monotonic
        self._closed = False
        self._last = None

    def close(self):
        self._closed = True

    def _checkpoint(self, authorized, deadline):
        now = self._mono()
        try:
            allowed = not self._closed and authorized() is True
        except Exception:
            allowed = False
        if not allowed:
            raise ProviderError("permission-revoked")
        if (
            not _number(now)
            or now < self._admission.deadline - REVIEW_SECONDS
            or now >= deadline
            or (self._last is not None and now < self._last)
        ):
            raise ProviderError("crossref-read-deadline")
        self._last = now
        return deadline - now

    def execute(self, operation, args, operation_id, authorized):
        selected = canonical_arguments(operation, args)
        self._admission.claim()
        if selected != self._admission.args:
            raise ProviderError("crossref-doi-not-reviewed")
        now = self._mono()
        if not _number(now):
            raise ProviderError("crossref-read-deadline")
        deadline = min(self._admission.deadline, now + MAX_SECONDS)
        self._checkpoint(authorized, deadline)
        self._gate.reserve()
        response = None
        try:
            with requests.Session() as session:
                session.trust_env = False
                session.proxies.clear()
                session.auth = None
                session.cert = None
                session.verify = True
                remaining = self._checkpoint(authorized, deadline)
                response = session.get(
                    API + "/v1/works",
                    params={"filter": "doi:" + selected["doi"], "rows": "1", "select": SELECT},
                    headers={
                        "User-Agent": self._ua,
                        "Accept": "application/json",
                        "Accept-Encoding": "identity",
                    },
                    timeout=(min(5.0, remaining), min(8.0, remaining)),
                    allow_redirects=False,
                    stream=True,
                )
                self._gate.observe(response.headers)
                if response.status_code == 429:
                    self._gate.throttled(response.headers.get("Retry-After"))
                    raise ProviderError("crossref-rate-limited")
                if response.status_code == 403:
                    self._gate.blocked()
                    raise ProviderError("crossref-access-unavailable")
                if response.status_code != 200:
                    raise ProviderError(
                        "crossref-record-not-found" if response.status_code == 404 else "crossref-http-error"
                    )
                if response.headers.get("Content-Type", "").split(";", 1)[
                    0
                ].strip().lower() not in _MIME or response.headers.get("Content-Encoding") not in (
                    None,
                    "identity",
                ):
                    raise ProviderError("crossref-response-invalid")
                length = response.headers.get("Content-Length")
                if length is not None and (
                    not re.fullmatch(r"[0-9]{1,9}", length) or int(length) > MAX_RESPONSE
                ):
                    raise ProviderError("crossref-response-too-large")
                body = bytearray()
                for chunk in response.iter_content(16384):
                    self._checkpoint(authorized, deadline)
                    if len(body) + len(chunk) > MAX_RESPONSE:
                        raise ProviderError("crossref-response-too-large")
                    body.extend(chunk)
                if length is not None and len(body) != int(length):
                    raise ProviderError("crossref-response-invalid")
                raw = json.loads(
                    body.decode("utf-8"),
                    object_pairs_hook=_unique_json_object,
                    parse_constant=_reject_json_constant,
                )
                projected = _project(raw, selected)
                # Only the bounded projection survives this frame.
                del raw, body
                self._checkpoint(authorized, deadline)
                observed = self._clock()
                if not _number(observed) or not _number(observed + DISPLAY_SECONDS):
                    raise ProviderError("crossref-retrieval-time-unavailable")
                return Evidence(
                    PROVIDER,
                    DOI_GET,
                    None,
                    _iso(observed),
                    {
                        "source": SOURCE,
                        "metadata_retention": RETENTION,
                        "untrusted_content": True,
                        "public_doi_reviewed": True,
                        "review_id": self._admission.review_id,
                        "scope": self._admission.scope,
                        "generation": self._admission.generation,
                        "doi": selected["doi"],
                        "record": projected,
                        "display_until": _iso(observed + DISPLAY_SECONDS),
                        "paper_content_retrieved": False,
                    },
                )
        except ProviderError:
            raise
        except (
            requests.RequestException,
            ValueError,
            TypeError,
            UnicodeError,
            RecursionError,
            OverflowError,
            OSError,
        ):
            raise ProviderError("crossref-response-unavailable") from None
        finally:
            if response is not None:
                response.close()
            self._gate.release()


def _validated_evidence(operation, args, evidence):
    selected = canonical_arguments(operation, args)
    if type(evidence) is dict:
        if set(evidence) != {"provider", "operation", "external_id", "retrieved_at", "data", "verified"}:
            raise ValueError()
        evidence = Evidence(**evidence)
    if (
        type(evidence) is not Evidence
        or evidence.provider != PROVIDER
        or evidence.operation != DOI_GET
        or evidence.external_id is not None
        or evidence.verified is not True
    ):
        raise ValueError()
    data = evidence.data
    keys = {
        "source",
        "metadata_retention",
        "untrusted_content",
        "public_doi_reviewed",
        "review_id",
        "scope",
        "generation",
        "doi",
        "record",
        "display_until",
        "paper_content_retrieved",
    }
    if (
        type(data) is not dict
        or set(data) != keys
        or data["source"] != SOURCE
        or data["metadata_retention"] != RETENTION
        or data["untrusted_content"] is not True
        or data["public_doi_reviewed"] is not True
        or data["paper_content_retrieved"] is not False
        or not _context(data["review_id"])
        or not _counter(data["scope"])
        or not _counter(data["generation"])
        or data["doi"] != selected["doi"]
    ):
        raise ValueError()
    observed, until = _time(evidence.retrieved_at), _time(data["display_until"])
    if not 0 < until - observed <= DISPLAY_SECONDS + 0.000001:
        raise ValueError()
    record = data["record"]
    if type(record) is not dict or set(record) != {
        "title",
        "titles_reported",
        "container_title",
        "container_titles_reported",
        "publisher",
        "issued_year",
        "authors",
        "authors_reported",
        "authors_omitted",
    }:
        raise ValueError()
    for field_name, count_name in (
        ("title", "titles_reported"),
        ("container_title", "container_titles_reported"),
    ):
        title, count = record[field_name], record[count_name]
        if (
            title != _literal(title, MAX_TITLE_BYTES)
            or count is not None
            and (not _counter(count) or count > MAX_TITLES)
            or title is not None
            and (count is None or count == 0)
        ):
            raise ValueError()
    year = record["issued_year"]
    if (
        year is not None
        and (type(year) is not int or not 1 <= year <= 9999)
        or record["publisher"] != _literal(record["publisher"], MAX_PUBLISHER_BYTES)
    ):
        raise ValueError()
    authors, count, omitted = record["authors"], record["authors_reported"], record["authors_omitted"]
    if type(authors) is not list or len(authors) > MAX_AUTHORS:
        raise ValueError()
    if count is None:
        if authors or omitted is not None:
            raise ValueError()
    elif (
        not _counter(count)
        or count > MAX_SOURCE_AUTHORS
        or len(authors) != min(count, MAX_AUTHORS)
        or type(omitted) is not int
        or omitted != count - len(authors)
    ):
        raise ValueError()
    for entry in authors:
        if type(entry) is not dict or set(entry) != {"given", "family", "name"} or entry != _author(entry):
            raise ValueError()
    return evidence


_ERRORS = (ProviderError, ValueError, KeyError, TypeError, AttributeError, OverflowError, OSError)


def transient_display(operation, args, evidence, *, now=None):
    try:
        checked = _validated_evidence(operation, args, evidence)
        now = time.time() if now is None else now
        if not _number(now) or not _time(checked.retrieved_at) <= now < _time(checked.data["display_until"]):
            return None
        return json.loads(
            json.dumps(
                {
                    "source": SOURCE,
                    "metadata_retention": RETENTION,
                    "doi": checked.data["doi"],
                    "retrieved_at": checked.retrieved_at,
                    "display_until": checked.data["display_until"],
                    "record": checked.data["record"],
                    "paper_content_retrieved": False,
                }
            )
        )
    except _ERRORS:
        return None


def durable_audit_receipt(operation, args, evidence):
    try:
        checked = _validated_evidence(operation, args, evidence)
        return {
            "provider": PROVIDER,
            "operation": DOI_GET,
            "verified": True,
            "retrieved_at": checked.retrieved_at,
            "provider_metadata_persisted": False,
        }
    except _ERRORS:
        return None


def render_crossref_receipt(operation, args, evidence, *, profile="friend"):
    if durable_audit_receipt(operation, args, evidence) is not None:
        return "I retrieved the reviewed DOI's bibliographic metadata from Crossref. The temporary result does not include the paper or verify its claims."
    return None
