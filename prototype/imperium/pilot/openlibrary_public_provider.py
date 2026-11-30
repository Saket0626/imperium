"""One explicitly reviewed exact public ISBN catalog lookup; no separate book content requests or display."""

from dataclasses import dataclass, field
from datetime import datetime, timezone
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


PROVIDER = "openlibrary-public"
ISBN_GET = "openlibrary.isbn.get"
NAMESPACE = "openlibrary-public-isbn"
RETENTION = "transient-only"
API = "https://openlibrary.org"
SOURCE = "Open Library public catalog record for reviewed ISBN (not independently verified)"
REVIEW_SECONDS = 120.0
DISPLAY_SECONDS = 120.0
MAX_SECONDS = 20.0
MAX_RESPONSE = 262144
MAX_AUTHORS = 8
MAX_PUBLISHERS = 4
MAX_SOURCE_NAMES = 128
MAX_TITLE_BYTES = 768
MAX_NAME_BYTES = 256
MAX_PUBLISHER_BYTES = 512
MAX_DATE_BYTES = 256
MAX_PAGES = 1000000
_ISBN = re.compile(r"(?:[0-9]{9}[0-9Xx]|97[89][0-9]{10})\Z", re.ASCII)
_FORMATTED = re.compile(r"[0-9Xx]+(?:[- ][0-9Xx]+)*\Z", re.ASCII)
_EDITION = re.compile(r"OL[0-9]{1,12}M\Z", re.ASCII)
_EDITION_URL = re.compile(
    r"https?://openlibrary\.org/books/(OL[0-9]{1,12}M)(?:/[^/?#\s]{1,768})?/?\Z", re.ASCII
)
_CONTEXT = re.compile(r"[a-f0-9]{32}\Z", re.ASCII)
_UA = re.compile(r"[A-Za-z][A-Za-z0-9._/-]{2,79}\Z", re.ASCII)
_MIME = {"application/json"}


def _number(value):
    return type(value) in (int, float) and math.isfinite(value) and 0 <= value <= 253402300799


def _counter(value):
    return type(value) is int and 0 <= value <= 2**53 - 1


def canonical_isbn(value):
    if type(value) is not str or len(value) > 25 or not _FORMATTED.fullmatch(value):
        raise ProviderError("invalid-arguments")
    isbn = value.replace("-", "").replace(" ", "").upper()
    if not _ISBN.fullmatch(isbn):
        raise ProviderError("invalid-arguments")
    if len(isbn) == 10:
        total = sum((10 - i) * (10 if char == "X" else int(char)) for i, char in enumerate(isbn))
        valid = total % 11 == 0
    else:
        total = sum((1 if i % 2 == 0 else 3) * int(char) for i, char in enumerate(isbn))
        valid = total % 10 == 0
    if not valid:
        raise ProviderError("invalid-arguments")
    return isbn


def canonical_arguments(operation, args):
    if operation != ISBN_GET or type(args) is not dict or set(args) != {"isbn"}:
        raise ProviderError("invalid-arguments")
    return {"isbn": canonical_isbn(args["isbn"])}


def _context(value):
    return type(value) is str and _CONTEXT.fullmatch(value) is not None


def validate_user_agent(value):
    if type(value) is not str or not _UA.fullmatch(value):
        raise ProviderError("openlibrary-app-user-agent-required")
    return value


@dataclass(frozen=True)
class PublicIsbnAdmission:
    session_id: str = field(repr=False)
    scope: int
    generation: int
    isbn: str = field(repr=False)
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
            and self.isbn == canonical_isbn(self.isbn)
        ):
            raise ProviderError("openlibrary-public-isbn-review-required")

    @property
    def args(self):
        return {"isbn": self.isbn}

    def claim(self):
        with self._lock:
            if self._used:
                raise ProviderError("openlibrary-review-consumed")
            object.__setattr__(self, "_used", True)


def admit(session_id, scope, generation, args, *, public_isbn_reviewed, now):
    if public_isbn_reviewed is not True or not _number(now):
        raise ProviderError("openlibrary-public-isbn-review-required")
    return PublicIsbnAdmission(
        session_id, scope, generation, **canonical_arguments(ISBN_GET, args), deadline=now + REVIEW_SECONDS
    )


class OpenLibraryRateGate:
    """One low-volume anonymous lookup at a time under the public rate limit."""

    def __init__(self, *, monotonic=time.monotonic, wall_clock=time.time):
        self._clock, self._wall = monotonic, wall_clock
        self._lock = threading.Lock()
        self._next = 0.0
        self._inflight = self._blocked = False

    def reserve(self):
        with self._lock:
            now = self._clock()
            if self._blocked or self._inflight or not _number(now) or now < self._next:
                raise ProviderError("openlibrary-local-rate-limited")
            self._next = now + 60.0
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


def _literal(value, bound):
    if value is None:
        return None
    if type(value) is not str or any(ord(c) < 32 or 127 <= ord(c) <= 159 for c in value):
        raise ProviderError("openlibrary-response-invalid")
    try:
        if len(value.encode("utf-8")) > bound:
            raise ValueError()
    except (UnicodeError, ValueError):
        raise ProviderError("openlibrary-response-invalid") from None
    # Blank deposited fields are explicitly missing, never fabricated.
    return value if value.strip() else None


def _names(value, limit, byte_limit):
    if value is None:
        return [], None, None
    if type(value) is not list or len(value) > MAX_SOURCE_NAMES:
        raise ProviderError("openlibrary-response-invalid")
    names = []
    for entry in value[:limit]:
        if type(entry) is not dict:
            raise ProviderError("openlibrary-response-invalid")
        names.append(_literal(entry.get("name"), byte_limit))
    return names, len(value), len(value) - len(names)


def _project(raw, selected):
    if type(raw) is not dict:
        raise ProviderError("openlibrary-response-invalid")
    if not raw:
        raise ProviderError("openlibrary-record-not-found")
    isbn = selected["isbn"]
    key = "ISBN:" + isbn
    if set(raw) != {key} or type(raw[key]) is not dict:
        raise ProviderError("openlibrary-response-invalid")
    item = raw[key]
    identifiers = item.get("identifiers")
    id_field = "isbn_10" if len(isbn) == 10 else "isbn_13"
    values = identifiers.get(id_field) if type(identifiers) is dict else None
    if (
        type(values) is not list
        or not 1 <= len(values) <= 100
        or any(type(v) is not str or not _ISBN.fullmatch(v) or len(v) != len(isbn) for v in values)
        or isbn not in values
    ):
        raise ProviderError("openlibrary-isbn-mismatch")
    book_url = item.get("url")
    edition_match = (
        _EDITION_URL.fullmatch(book_url) if type(book_url) is str and len(book_url) <= 1024 else None
    )
    if edition_match is None:
        raise ProviderError("openlibrary-response-invalid")
    edition = edition_match[1]
    if type(identifiers) is dict and "openlibrary" in identifiers:
        olids = identifiers["openlibrary"]
        if (
            type(olids) is not list
            or edition not in olids
            or len(olids) > 100
            or any(type(v) is not str or not _EDITION.fullmatch(v) for v in olids)
        ):
            raise ProviderError("openlibrary-edition-mismatch")
    title = _literal(item.get("title"), MAX_TITLE_BYTES)
    pages = item.get("number_of_pages")
    if title is None or pages is not None and (type(pages) is not int or not 1 <= pages <= MAX_PAGES):
        raise ProviderError("openlibrary-response-invalid")
    authors, authors_count, authors_omitted = _names(item.get("authors"), MAX_AUTHORS, MAX_NAME_BYTES)
    publishers, publishers_count, publishers_omitted = _names(
        item.get("publishers"), MAX_PUBLISHERS, MAX_PUBLISHER_BYTES
    )
    return {
        "edition_id": edition,
        "title": title,
        "subtitle": _literal(item.get("subtitle"), MAX_TITLE_BYTES),
        "publication_date": _literal(item.get("publish_date"), MAX_DATE_BYTES),
        "number_of_pages": pages,
        "authors": authors,
        "authors_reported": authors_count,
        "authors_omitted": authors_omitted,
        "publishers": publishers,
        "publishers_reported": publishers_count,
        "publishers_omitted": publishers_omitted,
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


class OpenLibraryIsbnConnector:
    def __init__(self, admission, user_agent, rate_gate, *, clock=time.time, monotonic=time.monotonic):
        if type(admission) is not PublicIsbnAdmission or type(rate_gate) is not OpenLibraryRateGate:
            raise ProviderError("openlibrary-public-isbn-review-required")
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
            raise ProviderError("openlibrary-read-deadline")
        self._last = now
        return deadline - now

    def execute(self, operation, args, operation_id, authorized):
        selected = canonical_arguments(operation, args)
        self._admission.claim()
        if selected != self._admission.args:
            raise ProviderError("openlibrary-isbn-not-reviewed")
        now = self._mono()
        if not _number(now):
            raise ProviderError("openlibrary-read-deadline")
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
                    API + "/api/books",
                    params={"bibkeys": "ISBN:" + selected["isbn"], "jscmd": "data", "format": "json"},
                    headers={
                        "User-Agent": self._ua,
                        "Accept": "application/json",
                        "Accept-Encoding": "identity",
                    },
                    timeout=(min(5.0, remaining), min(8.0, remaining)),
                    allow_redirects=False,
                    stream=True,
                )
                if response.status_code == 429:
                    self._gate.throttled(response.headers.get("Retry-After"))
                    raise ProviderError("openlibrary-rate-limited")
                if response.status_code == 403:
                    self._gate.blocked()
                    raise ProviderError("openlibrary-access-unavailable")
                if response.status_code != 200:
                    raise ProviderError(
                        "openlibrary-record-not-found"
                        if response.status_code == 404
                        else "openlibrary-http-error"
                    )
                if response.headers.get("Content-Type", "").split(";", 1)[
                    0
                ].strip().lower() not in _MIME or response.headers.get("Content-Encoding") not in (
                    None,
                    "identity",
                ):
                    raise ProviderError("openlibrary-response-invalid")
                length = response.headers.get("Content-Length")
                if length is not None and (
                    not re.fullmatch(r"[0-9]{1,9}", length) or int(length) > MAX_RESPONSE
                ):
                    raise ProviderError("openlibrary-response-too-large")
                body = bytearray()
                for chunk in response.iter_content(16384):
                    self._checkpoint(authorized, deadline)
                    if len(body) + len(chunk) > MAX_RESPONSE:
                        raise ProviderError("openlibrary-response-too-large")
                    body.extend(chunk)
                if length is not None and len(body) != int(length):
                    raise ProviderError("openlibrary-response-invalid")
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
                    raise ProviderError("openlibrary-retrieval-time-unavailable")
                return Evidence(
                    PROVIDER,
                    ISBN_GET,
                    None,
                    _iso(observed),
                    {
                        "source": SOURCE,
                        "metadata_retention": RETENTION,
                        "untrusted_content": True,
                        "public_isbn_reviewed": True,
                        "review_id": self._admission.review_id,
                        "scope": self._admission.scope,
                        "generation": self._admission.generation,
                        "isbn": selected["isbn"],
                        "record": projected,
                        "display_until": _iso(observed + DISPLAY_SECONDS),
                        "book_content_requested": False,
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
            raise ProviderError("openlibrary-response-unavailable") from None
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
        or evidence.operation != ISBN_GET
        or evidence.external_id is not None
        or evidence.verified is not True
    ):
        raise ValueError()
    data = evidence.data
    keys = {
        "source",
        "metadata_retention",
        "untrusted_content",
        "public_isbn_reviewed",
        "review_id",
        "scope",
        "generation",
        "isbn",
        "record",
        "display_until",
        "book_content_requested",
    }
    if (
        type(data) is not dict
        or set(data) != keys
        or data["source"] != SOURCE
        or data["metadata_retention"] != RETENTION
        or data["untrusted_content"] is not True
        or data["public_isbn_reviewed"] is not True
        or data["book_content_requested"] is not False
        or not _context(data["review_id"])
        or not _counter(data["scope"])
        or not _counter(data["generation"])
        or data["isbn"] != selected["isbn"]
    ):
        raise ValueError()
    observed, until = _time(evidence.retrieved_at), _time(data["display_until"])
    if not 0 < until - observed <= DISPLAY_SECONDS + 0.000001:
        raise ValueError()
    record = data["record"]
    if type(record) is not dict or set(record) != {
        "edition_id",
        "title",
        "subtitle",
        "publication_date",
        "number_of_pages",
        "authors",
        "authors_reported",
        "authors_omitted",
        "publishers",
        "publishers_reported",
        "publishers_omitted",
    }:
        raise ValueError()
    edition, pages = record["edition_id"], record["number_of_pages"]
    if (
        type(edition) is not str
        or not _EDITION.fullmatch(edition)
        or record["title"] is None
        or record["title"] != _literal(record["title"], MAX_TITLE_BYTES)
        or record["subtitle"] != _literal(record["subtitle"], MAX_TITLE_BYTES)
        or record["publication_date"] != _literal(record["publication_date"], MAX_DATE_BYTES)
        or pages is not None
        and (type(pages) is not int or not 1 <= pages <= MAX_PAGES)
    ):
        raise ValueError()
    for field_name, maximum, byte_limit in (
        ("authors", MAX_AUTHORS, MAX_NAME_BYTES),
        ("publishers", MAX_PUBLISHERS, MAX_PUBLISHER_BYTES),
    ):
        values, count, omitted = (
            record[field_name],
            record[field_name + "_reported"],
            record[field_name + "_omitted"],
        )
        if type(values) is not list or len(values) > maximum:
            raise ValueError()
        if count is None:
            if values or omitted is not None:
                raise ValueError()
        elif (
            not _counter(count)
            or count > MAX_SOURCE_NAMES
            or len(values) != min(count, maximum)
            or type(omitted) is not int
            or omitted != count - len(values)
        ):
            raise ValueError()
        if any(value != _literal(value, byte_limit) for value in values):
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
                    "isbn": checked.data["isbn"],
                    "retrieved_at": checked.retrieved_at,
                    "display_until": checked.data["display_until"],
                    "record": checked.data["record"],
                    "book_content_requested": False,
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
            "operation": ISBN_GET,
            "verified": True,
            "retrieved_at": checked.retrieved_at,
            "provider_metadata_persisted": False,
        }
    except _ERRORS:
        return None


def render_openlibrary_receipt(operation, args, evidence, *, profile="friend"):
    if durable_audit_receipt(operation, args, evidence) is not None:
        return "I retrieved Open Library catalog metadata for the reviewed ISBN. No book content requested or shown; not independent edition verification."
    return None
