"""Single reviewed English Wikipedia title: bounded public article introduction."""

from dataclasses import dataclass, field
from email.utils import parsedate_to_datetime
import json
import math
import re
import secrets
import threading
import time
import unicodedata
from urllib.parse import quote

import requests

from .contracts import Evidence, ProviderError
from .crossref_public_provider import _context, _counter, _iso, _number, _time
from .google import _unique_json_object, _reject_json_constant


PROVIDER = "wikipedia-public"
ARTICLE_GET = "wikipedia.article.get"
NAMESPACE = "wikipedia-public-article"
RETENTION = "transient-only"
SOURCE = "English Wikipedia (Wikimedia Foundation; community-edited, not independently verified)"
API = "https://en.wikipedia.org/w/api.php"
LICENSE_URL = "https://creativecommons.org/licenses/by-sa/4.0/"
LICENSE_LABEL = "CC BY-SA 4.0 (general site text license; see article for exceptions and attribution)"
MAX_TITLE_BYTES = 200
MAX_EXTRACT_CHARS = 600
MAX_SOURCE_EXTRACT_BYTES = 8192
MAX_RESPONSE = 65536
REVIEW_SECONDS = 120.0
DISPLAY_SECONDS = 120.0
MAX_SECONDS = 20.0
_UA = re.compile(
    r"VANCE(?:-[A-Za-z0-9._-]{1,73})?/[A-Za-z0-9._-]{1,24} \((?:"
    r"https://[A-Za-z0-9.-]+\.[A-Za-z]{2,63}(?:/[A-Za-z0-9._~/-]*)?|"
    r"[A-Za-z0-9._+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,63})\)\Z",
    re.ASCII,
)
_PAGE_FIELDS = {
    "pageid",
    "ns",
    "title",
    "contentmodel",
    "pagelanguage",
    "pagelanguagehtmlcode",
    "pagelanguagedir",
    "touched",
    "lastrevid",
    "length",
    "extract",
    "pageprops",
}
_ERRORS = (ProviderError, ValueError, TypeError, KeyError, AttributeError, OverflowError, OSError)


def canonical_title(value):
    # No pipe-separated titles, namespaces, URL, query, fragments, alias
    # rewriting or silent Unicode normalization. Ordinary exact titles only.
    if (
        type(value) is not str
        or not value
        or value != value.strip()
        or "  " in value
        or unicodedata.normalize("NFC", value) != value
        or any(
            c in ':|#[]{}<>/%?&=\\_"' or unicodedata.category(c).startswith("C") or c.isspace() and c != " "
            for c in value
        )
        or not any(c.isalnum() for c in value)
    ):
        raise ProviderError("invalid-arguments")
    if len(value.encode("utf-8")) > MAX_TITLE_BYTES:
        raise ProviderError("invalid-arguments")
    return value


def canonical_arguments(operation, args):
    if operation != ARTICLE_GET or type(args) is not dict or set(args) != {"title"}:
        raise ProviderError("invalid-arguments")
    return {"title": canonical_title(args["title"])}


def validate_user_agent(value):
    if type(value) is not str or len(value) > 200 or _UA.fullmatch(value) is None:
        raise ProviderError("wikipedia-operator-user-agent-required")
    return value


@dataclass(frozen=True)
class PublicArticleAdmission:
    session_id: str = field(repr=False)
    scope: int
    generation: int
    title: str = field(repr=False)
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
            and self.title == canonical_title(self.title)
        ):
            raise ProviderError("wikipedia-public-title-review-required")

    @property
    def args(self):
        return {"title": self.title}

    def claim(self):
        with self._lock:
            if self._used:
                raise ProviderError("wikipedia-review-consumed")
            object.__setattr__(self, "_used", True)


def admit(session_id, scope, generation, args, *, public_title_reviewed, now):
    if public_title_reviewed is not True or not _number(now):
        raise ProviderError("wikipedia-public-title-review-required")
    return PublicArticleAdmission(
        session_id, scope, generation, **canonical_arguments(ARTICLE_GET, args), deadline=now + REVIEW_SECONDS
    )


class WikipediaRateGate:
    """One process-wide inflight request and a conservative minimum 10s gap."""

    def __init__(self, *, monotonic=time.monotonic, wall_clock=time.time):
        self._clock, self._wall = monotonic, wall_clock
        self._lock = threading.Lock()
        self._next = 0.0
        self._inflight = self._blocked = False

    def reserve(self):
        with self._lock:
            now = self._clock()
            if self._blocked or self._inflight or not _number(now) or now < self._next:
                raise ProviderError("wikipedia-local-rate-limited")
            self._next = now + 10.0
            self._inflight = True

    def release(self):
        with self._lock:
            self._inflight = False

    def throttled(self, retry_after):
        seconds = 60
        # An unusually large provider-directed delay is not permission to
        # shorten it. Fail closed for this process rather than guess.
        if (
            type(retry_after) is str
            and retry_after.isascii()
            and retry_after.isdecimal()
            and len(retry_after) > 8
        ):
            self.blocked()
            return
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


def _source_link(title):
    return "https://en.wikipedia.org/wiki/" + quote(title.replace(" ", "_"), safe="")


def _revision_link(revision):
    return "https://en.wikipedia.org/w/index.php?oldid=" + revision


def _identifier(value):
    if type(value) is not int or not 1 <= value <= 2**63 - 1:
        raise ProviderError("wikipedia-response-invalid")
    return str(value)


def _extract(value):
    if (
        type(value) is not str
        or not value.strip()
        or any(unicodedata.category(c).startswith("C") and c not in "\n\t" for c in value)
        or len(value.encode("utf-8")) > MAX_SOURCE_EXTRACT_BYTES
    ):
        raise ProviderError("wikipedia-intro-unavailable")
    return value


def _project(raw, selected):
    if type(raw) is not dict:
        raise ProviderError("wikipedia-response-invalid")
    if type(raw.get("error")) is dict and raw["error"].get("code") in ("maxlag", "ratelimited"):
        raise ProviderError("wikipedia-rate-limited")
    if set(raw) != {"batchcomplete", "query"} or raw["batchcomplete"] is not True:
        raise ProviderError("wikipedia-response-incomplete")
    query = raw["query"]
    if type(query) is not dict or set(query) != {"pages", "rightsinfo"}:
        # normalized/redirects/interwiki/continuation results are never followed.
        raise ProviderError("wikipedia-exact-title-unverified")
    rights = query["rightsinfo"]
    if (
        type(rights) is not dict
        or set(rights) != {"url", "text"}
        or rights["url"] != LICENSE_URL
        or type(rights["text"]) is not str
        or not rights["text"].strip()
        or len(rights["text"]) > 200
    ):
        raise ProviderError("wikipedia-license-unverified")
    pages = query["pages"]
    if type(pages) is not list or len(pages) != 1 or type(pages[0]) is not dict:
        raise ProviderError("wikipedia-exact-title-unverified")
    page = pages[0]
    if "missing" in page:
        raise ProviderError("wikipedia-article-not-found")
    if "redirect" in page:
        raise ProviderError("wikipedia-redirect-not-followed")
    props = page.get("pageprops", {})
    if type(props) is dict and "disambiguation" in props:
        raise ProviderError("wikipedia-disambiguation-not-expanded")
    if (
        set(page) - _PAGE_FIELDS
        or page.get("title") != selected["title"]
        or type(page.get("ns")) is not int
        or page["ns"] != 0
        or props != {}
        or page.get("contentmodel") != "wikitext"
        or page.get("pagelanguage") != "en"
    ):
        raise ProviderError("wikipedia-exact-title-unverified")
    _identifier(page.get("pageid"))
    revision = _identifier(page.get("lastrevid"))
    extract = _extract(page.get("extract"))
    return {
        "title": selected["title"],
        "intro": _extract(extract[:MAX_EXTRACT_CHARS]),
        "display_truncated": len(extract) > MAX_EXTRACT_CHARS,
        "source_url": _source_link(selected["title"]),
        "observed_revision_id": revision,
        "observed_revision_url": _revision_link(revision),
        "license_url": LICENSE_URL,
        "license_label": LICENSE_LABEL,
        "coverage": "limited-provider-plain-text-intro-not-full-article",
    }


class WikipediaArticleConnector:
    def __init__(self, admission, user_agent, rate_gate, *, clock=time.time, monotonic=time.monotonic):
        if type(admission) is not PublicArticleAdmission or type(rate_gate) is not WikipediaRateGate:
            raise ProviderError("wikipedia-public-title-review-required")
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
            or self._last is not None
            and now < self._last
        ):
            raise ProviderError("wikipedia-read-deadline")
        self._last = now
        return deadline - now

    def execute(self, operation, args, operation_id, authorized):
        selected = canonical_arguments(operation, args)
        self._admission.claim()
        if selected != self._admission.args:
            raise ProviderError("wikipedia-title-not-reviewed")
        now = self._mono()
        if not _number(now):
            raise ProviderError("wikipedia-read-deadline")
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
                    API,
                    params={
                        "action": "query",
                        "format": "json",
                        "formatversion": "2",
                        "titles": selected["title"],
                        "prop": "info|extracts|pageprops",
                        "exintro": "1",
                        "explaintext": "1",
                        "exchars": str(MAX_EXTRACT_CHARS),
                        "exlimit": "1",
                        "ppprop": "disambiguation",
                        "meta": "siteinfo",
                        "siprop": "rightsinfo",
                    },
                    headers={
                        "User-Agent": self._ua,
                        "Accept": "application/json",
                        "Accept-Encoding": "identity",
                    },
                    timeout=(min(5.0, remaining), min(8.0, remaining)),
                    allow_redirects=False,
                    stream=True,
                )
                if response.status_code in (429, 503):
                    self._gate.throttled(response.headers.get("Retry-After"))
                    raise ProviderError("wikipedia-rate-limited")
                if response.status_code == 403:
                    self._gate.blocked()
                    raise ProviderError("wikipedia-access-unavailable")
                if response.status_code != 200:
                    raise ProviderError("wikipedia-http-error")
                if response.headers.get("Content-Type", "").split(";", 1)[
                    0
                ].strip().lower() != "application/json" or (
                    response.headers.get("Content-Encoding") not in (None, "identity")
                ):
                    raise ProviderError("wikipedia-response-invalid")
                length = response.headers.get("Content-Length")
                if length is not None and (
                    not re.fullmatch(r"[0-9]{1,9}", length) or int(length) > MAX_RESPONSE
                ):
                    raise ProviderError("wikipedia-response-too-large")
                body = bytearray()
                for chunk in response.iter_content(16384):
                    self._checkpoint(authorized, deadline)
                    if len(body) + len(chunk) > MAX_RESPONSE:
                        raise ProviderError("wikipedia-response-too-large")
                    body.extend(chunk)
                if length is not None and len(body) != int(length):
                    raise ProviderError("wikipedia-response-invalid")
                raw = json.loads(
                    body.decode("utf-8"),
                    object_pairs_hook=_unique_json_object,
                    parse_constant=_reject_json_constant,
                )
                projected = _project(raw, selected)
                del raw, body
                self._checkpoint(authorized, deadline)
                observed = self._clock()
                if not _number(observed) or not _number(observed + DISPLAY_SECONDS):
                    raise ProviderError("wikipedia-retrieval-time-unavailable")
                return Evidence(
                    PROVIDER,
                    ARTICLE_GET,
                    None,
                    _iso(observed),
                    {
                        "source": SOURCE,
                        "metadata_retention": RETENTION,
                        "untrusted_content": True,
                        "public_title_reviewed": True,
                        "review_id": self._admission.review_id,
                        "scope": self._admission.scope,
                        "generation": self._admission.generation,
                        "title": selected["title"],
                        "record": projected,
                        "display_until": _iso(observed + DISPLAY_SECONDS),
                    },
                )
        except ProviderError as error:
            if error.code == "wikipedia-rate-limited" and response is not None:
                self._gate.throttled(response.headers.get("Retry-After"))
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
            raise ProviderError("wikipedia-response-unavailable") from None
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
        or evidence.operation != ARTICLE_GET
        or evidence.external_id is not None
        or evidence.verified is not True
    ):
        raise ValueError()
    data = evidence.data
    if (
        type(data) is not dict
        or set(data)
        != {
            "source",
            "metadata_retention",
            "untrusted_content",
            "public_title_reviewed",
            "review_id",
            "scope",
            "generation",
            "title",
            "record",
            "display_until",
        }
        or data["source"] != SOURCE
        or data["metadata_retention"] != RETENTION
        or data["untrusted_content"] is not True
        or data["public_title_reviewed"] is not True
        or not _context(data["review_id"])
        or not _counter(data["scope"])
        or not _counter(data["generation"])
        or data["title"] != selected["title"]
    ):
        raise ValueError()
    observed, until = _time(evidence.retrieved_at), _time(data["display_until"])
    if not 0 < until - observed <= DISPLAY_SECONDS + 0.000001:
        raise ValueError()
    record = data["record"]
    if type(record) is not dict or set(record) != {
        "title",
        "intro",
        "display_truncated",
        "source_url",
        "observed_revision_id",
        "observed_revision_url",
        "license_url",
        "license_label",
        "coverage",
    }:
        raise ValueError()
    revision = record["observed_revision_id"]
    intro = _extract(record["intro"])
    if (
        record["title"] != selected["title"]
        or len(intro) > MAX_EXTRACT_CHARS
        or type(record["display_truncated"]) is not bool
        or record["display_truncated"]
        and len(intro) != MAX_EXTRACT_CHARS
        or type(revision) is not str
        or not re.fullmatch(r"[1-9][0-9]{0,18}", revision)
        or int(revision) > 2**63 - 1
        or record["source_url"] != _source_link(selected["title"])
        or record["observed_revision_url"] != _revision_link(revision)
        or record["license_url"] != LICENSE_URL
        or record["license_label"] != LICENSE_LABEL
        or record["coverage"] != "limited-provider-plain-text-intro-not-full-article"
    ):
        raise ValueError()
    return evidence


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
                    "title": checked.data["title"],
                    "retrieved_at": checked.retrieved_at,
                    "display_until": checked.data["display_until"],
                    "record": checked.data["record"],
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
            "operation": ARTICLE_GET,
            "verified": True,
            "retrieved_at": checked.retrieved_at,
            "provider_metadata_persisted": False,
        }
    except _ERRORS:
        return None
