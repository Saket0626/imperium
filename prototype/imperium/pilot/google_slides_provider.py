"""Independent Google Slides v1 exact presentation and direct slide text reads."""

from dataclasses import dataclass, field
from datetime import datetime, timezone
from hashlib import sha256
import json
import math
import re
import time
from typing import Any
import unicodedata
from urllib.parse import quote

import requests

from .contracts import Evidence, ProviderError
from .google import (
    IDENTITY_EMAIL,
    USERINFO_URL,
    _schema,
    _string,
    _validate,
    _unique_json_object,
    _reject_json_constant,
)

NAMESPACE = "google-slides-read"
PROVIDER = "google-slides"
IDENTITY_SCOPE = "openid"
SLIDES_READ_SCOPE = "https://www.googleapis.com/auth/presentations.readonly"
SCOPES = frozenset({IDENTITY_SCOPE, IDENTITY_EMAIL, SLIDES_READ_SCOPE})
API = "https://slides.googleapis.com/v1/presentations"
PRESENTATION_GET = "slides.presentation.get"
PAGE_READ = "slides.page.read"
SOURCE = "authenticated Google Slides GET; independently admitted exact presentation and page"
METADATA_FIELDS = "presentationId,title,revisionId,slides(objectId,slideProperties.isSkipped)"
PAGE_FIELDS = "objectId,pageType,revisionId,slideProperties.isSkipped,pageElements(objectId,shape.text.textElements(startIndex,endIndex,textRun.content))"
COMMENTS_MODE = "COMMENTS_VIEW_MODE_OMITTED"
MAX_PRESENTATIONS = 20
MAX_ADMITTED_PAGES = 20
MAX_TOTAL_ADMITTED_PAGES = 100
MAX_PROVIDER_SLIDES = 1000
MAX_SLIDE_IDS = 50
MAX_PROVIDER_ELEMENTS = 512
MAX_PROVIDER_DESCRIPTORS = 4096
MAX_RAW_RUN = 8192
MAX_RAW_TEXT = 128000
MAX_PROJECTED_RUNS = 100
MAX_RUN_PREVIEW = 1000
MAX_TOTAL_PREVIEW = 12000
MAX_TITLE = 4096
TITLE_PREVIEW = 512
MAX_RESPONSE = 524288
MAX_SECONDS = 45.0
_ACCOUNT = re.compile(r"[A-Za-z0-9_-]{1,128}\Z", re.ASCII)
_SUBJECT = re.compile(r"[A-Za-z0-9_-]{1,255}\Z", re.ASCII)
_PRESENTATION = re.compile(r"[A-Za-z0-9_-]{1,256}\Z", re.ASCII)
_OBJECT = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_:-]{4,127}\Z", re.ASCII)
_TOKEN = re.compile(r"[A-Za-z0-9._~+/-]+=*\Z", re.ASCII)
_HASH = re.compile(r"[a-f0-9]{64}\Z", re.ASCII)
_PRESENTATION_ARG = _string(256, pattern=r"^[A-Za-z0-9_-]{1,256}$")
_PAGE_ARG = _string(128, pattern=r"^[A-Za-z0-9_][A-Za-z0-9_:-]{4,127}$")

CAPABILITIES = {
    PRESENTATION_GET: {
        "description": "Read title, revision if supplied and bounded slide ID metadata for an exact admitted Google Slides presentation. No slide contents.",
        "mutation": False,
        "scopes": sorted(SCOPES),
        "parameters": _schema({"presentation_id": _PRESENTATION_ARG}, ["presentation_id"]),
    },
    PAGE_READ: {
        "description": "Read bounded literal direct top-level shape text runs from one exact admitted presentation/page pair. No notes, comments, groups, tables, images, styles, links, export or entire-deck text.",
        "mutation": False,
        "scopes": sorted(SCOPES),
        "parameters": _schema(
            {"presentation_id": _PRESENTATION_ARG, "page_id": _PAGE_ARG}, ["presentation_id", "page_id"]
        ),
    },
}


def _match(value, pattern):
    return type(value) is str and pattern.fullmatch(value) is not None


def presentation_id(value, *, argument=False):
    if not _match(value, _PRESENTATION):
        raise ProviderError("invalid-arguments" if argument else "slides-response-invalid")
    return value


def page_id(value, *, argument=False):
    if not _match(value, _OBJECT):
        raise ProviderError("invalid-arguments" if argument else "slides-response-invalid")
    return value


@dataclass(frozen=True)
class SlidesPresentationBinding:
    presentation_id: str
    page_ids: tuple[str, ...]


def admitted_presentations(rows):
    if type(rows) is not tuple or not 1 <= len(rows) <= MAX_PRESENTATIONS:
        raise ProviderError("slides-admission-invalid")
    bindings, total = {}, 0
    for row in rows:
        if (
            type(row) is not SlidesPresentationBinding
            or type(row.page_ids) is not tuple
            or len(row.page_ids) > MAX_ADMITTED_PAGES
        ):
            raise ProviderError("slides-admission-invalid")
        selected = presentation_id(row.presentation_id)
        pages = frozenset(page_id(value) for value in row.page_ids)
        total += len(pages)
        if selected in bindings or len(pages) != len(row.page_ids) or total > MAX_TOTAL_ADMITTED_PAGES:
            raise ProviderError("slides-admission-invalid")
        bindings[selected] = pages
    return bindings


@dataclass(frozen=True)
class GoogleSlidesGrant:
    namespace: str
    account_id: str
    subject: str
    revision: int
    account_epoch: int
    scopes: frozenset[str]
    presentations: tuple[SlidesPresentationBinding, ...]
    access_token: str = field(repr=False)
    expires_at: float = 0.0


def canonical_arguments(operation, args):
    if type(operation) is not str or operation not in CAPABILITIES:
        raise ProviderError("unsupported-capability")
    _validate(args, CAPABILITIES[operation]["parameters"])
    result = {"presentation_id": presentation_id(args["presentation_id"], argument=True)}
    if operation == PAGE_READ:
        result["page_id"] = page_id(args["page_id"], argument=True)
    return result


def _literal(value, maximum, *, multiline=False, empty=False):
    allowed = "\u200c\u200d" + ("\t\r\n" if multiline else "")
    if (
        type(value) is not str
        or len(value) > maximum
        or not empty
        and not value.strip()
        or any(unicodedata.category(char).startswith("C") and char not in allowed for char in value)
    ):
        raise ProviderError("slides-response-invalid")
    return value


def _utc(now):
    try:
        if type(now) not in (int, float) or not math.isfinite(now):
            raise ValueError()
        return datetime.fromtimestamp(now, timezone.utc).isoformat()
    except (ValueError, TypeError, OSError, OverflowError):
        raise ProviderError("slides-clock-unavailable") from None


def _timestamp(value):
    try:
        text = _literal(value, 64)
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        if parsed.utcoffset() is None:
            raise ValueError()
    except (ValueError, OverflowError):
        raise ProviderError("slides-response-invalid") from None
    return value


def _revision(value):
    return None if value is None else _literal(value, 512)


def _skipped(value):
    props = value.get("slideProperties", {})
    if (
        type(props) is not dict
        or set(props) - {"isSkipped"}
        or type(props.get("isSkipped", False)) is not bool
    ):
        raise ProviderError("slides-response-invalid")
    return props.get("isSkipped", False)


def _title_preview(title):
    return {"text": title[:TITLE_PREVIEW], "characters": len(title), "truncated": len(title) > TITLE_PREVIEW}


def _metadata(value, selected):
    if (
        type(value) is not dict
        or set(value) - {"presentationId", "title", "revisionId", "slides"}
        or presentation_id(value.get("presentationId")) != selected
    ):
        raise ProviderError("slides-presentation-mismatch")
    title = _literal(value.get("title"), MAX_TITLE, empty=True)
    revision = _revision(value.get("revisionId"))
    raw = value.get("slides", [])  # Repeated field may be absent for an empty presentation.
    if type(raw) is not list or len(raw) > MAX_PROVIDER_SLIDES:
        raise ProviderError("slides-metadata-limit")
    rows: list[dict[str, Any]] = []
    seen = set()
    for index, slide in enumerate(raw, 1):
        if type(slide) is not dict or set(slide) - {"objectId", "slideProperties"}:
            raise ProviderError("slides-response-invalid")
        identifier = page_id(slide.get("objectId"))
        if identifier in seen:
            raise ProviderError("slides-duplicate-page")
        seen.add(identifier)
        rows.append({"page_id": identifier, "ordinal": index, "is_skipped": _skipped(slide)})
    return {"presentation_id": selected, "title": title, "revision_id": revision, "slides": rows}


def _summary(metadata):
    return {
        "presentation_id": metadata["presentation_id"],
        "title": _title_preview(metadata["title"]),
        "revision_id": metadata["revision_id"],
        "slide_count": len(metadata["slides"]),
    }


def _membership(metadata, selected):
    row = next((row for row in metadata["slides"] if row["page_id"] == selected), None)
    if row is None:
        raise ProviderError("slides-page-not-member")
    digest = sha256(
        json.dumps(metadata["slides"], sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    return row | {"slide_count": len(metadata["slides"]), "list_sha256": digest}


def _range(value):
    start, end = value.get("startIndex", 0), value.get("endIndex")
    if type(start) is not int or type(end) is not int or not 0 <= start < end <= 2**31 - 1:
        raise ProviderError("slides-text-range-invalid")
    return start, end


def _units(value):
    return len(value.encode("utf-16-le")) // 2


def _page(value, selected, membership, revision):
    if (
        type(value) is not dict
        or set(value) - {"objectId", "pageType", "revisionId", "slideProperties", "pageElements"}
        or page_id(value.get("objectId")) != selected
        or value.get("pageType", "SLIDE") != "SLIDE"
        or _skipped(value) is not membership["is_skipped"]
    ):
        raise ProviderError("slides-page-mismatch")
    if _revision(value.get("revisionId")) != revision:
        raise ProviderError("slides-revision-changed-or-unverified")
    elements = value.get("pageElements", [])
    if type(elements) is not list or len(elements) > MAX_PROVIDER_ELEMENTS:
        raise ProviderError("slides-page-limit")
    rows: list[dict[str, Any]] = []
    seen = set()
    descriptors = non_runs = literal_runs = raw_characters = projected_characters = truncated = (
        elements_with_runs
    ) = 0
    for ordinal, element in enumerate(elements, 1):
        if type(element) is not dict or set(element) - {"objectId", "shape"}:
            raise ProviderError("slides-response-invalid")
        shape_id = page_id(element.get("objectId"))
        if shape_id == selected or shape_id in seen:
            raise ProviderError("slides-duplicate-element")
        seen.add(shape_id)
        shape = element.get("shape", {})
        if type(shape) is not dict or set(shape) - {"text"}:
            raise ProviderError("slides-response-invalid")
        text = shape.get("text", {})
        if type(text) is not dict or set(text) - {"textElements"}:
            raise ProviderError("slides-response-invalid")
        parts = text.get("textElements", [])
        if type(parts) is not list or descriptors + len(parts) > MAX_PROVIDER_DESCRIPTORS:
            raise ProviderError("slides-page-limit")
        descriptors += len(parts)
        previous_end, has_run = 0, False
        for part in parts:
            if type(part) is not dict or set(part) - {"startIndex", "endIndex", "textRun"}:
                raise ProviderError("slides-response-invalid")
            if "textRun" not in part:
                # The narrow mask intentionally omits marker/auto-text/unknown
                # kinds' content. Overlapping paragraph ranges are legitimate.
                if part:
                    _range(part)
                non_runs += 1
                continue
            start, end = _range(part)
            run = part["textRun"]
            if type(run) is not dict or set(run) != {"content"}:
                raise ProviderError("slides-response-invalid")
            content = _literal(run["content"], MAX_RAW_RUN, multiline=True, empty=True)
            if not content or start < previous_end or _units(content) != end - start:
                raise ProviderError("slides-text-range-invalid")
            previous_end = end
            has_run = True
            literal_runs += 1
            raw_characters += len(content)
            if raw_characters > MAX_RAW_TEXT:
                raise ProviderError("slides-page-limit")
            remaining = MAX_TOTAL_PREVIEW - projected_characters
            if len(rows) >= MAX_PROJECTED_RUNS or remaining <= 0:
                continue
            preview = content[: min(MAX_RUN_PREVIEW, remaining)]
            shortened = len(preview) < len(content)
            truncated += int(shortened)
            projected_characters += len(preview)
            rows.append(
                {
                    "shape_id": shape_id,
                    "element_ordinal": ordinal,
                    "start_index": start,
                    "end_index": end,
                    "text": {"text": preview, "characters": len(content), "truncated": shortened},
                }
            )
        elements_with_runs += int(has_run)
    coverage = {
        "scope": "direct-top-level-shape-text-runs-only",
        "visual_order_claim": False,
        "full_slide_text_claim": False,
        "notes_comments_styles_links_images_requested": False,
        "nested_or_inherited_text_requested": False,
        "atomic_snapshot": False,
        "elements_returned": len(elements),
        "elements_with_literal_runs": elements_with_runs,
        "elements_without_literal_runs": len(elements) - elements_with_runs,
        "descriptors_returned": descriptors,
        "non_run_descriptors": non_runs,
        "literal_runs_returned": literal_runs,
        "projected_runs": len(rows),
        "omitted_runs": literal_runs - len(rows),
        "truncated_runs": truncated,
        "literal_characters_returned": raw_characters,
        "projected_characters": projected_characters,
        "omitted_characters": raw_characters - projected_characters,
    }
    return {
        "page_id": selected,
        "page_type_observed": value.get("pageType"),
        "membership_verified": True,
        "is_skipped": membership["is_skipped"],
        "revision_id": revision,
        "revision_state": "consistent-observation" if revision is not None else "not-provided",
        "runs": rows,
        "coverage": coverage,
    }


class GoogleSlidesConnector:
    """Fixed GETs, exact current user and per-presentation/page admission."""

    def __init__(
        self,
        account_id,
        subject,
        revision,
        account_epoch,
        load_grant,
        *,
        session=None,
        clock=time.time,
        monotonic=time.monotonic,
    ):
        if (
            not _match(account_id, _ACCOUNT)
            or not _match(subject, _SUBJECT)
            or type(revision) is not int
            or revision <= 0
            or type(account_epoch) is not int
            or account_epoch < 0
            or not all(callable(item) for item in (load_grant, clock, monotonic))
        ):
            raise ProviderError("slides-connection-invalid")
        self.account_id, self.subject, self.revision, self.account_epoch = (
            account_id,
            subject,
            revision,
            account_epoch,
        )
        self._load_grant, self._clock, self._monotonic = load_grant, clock, monotonic
        self._session = requests.Session() if session is None else session
        self._owns_session, self._closed = session is None, False
        if isinstance(self._session, requests.Session):
            self._session.trust_env = False
            self._session.auth = None
            self._session.verify = True
            self._session.cert = None
            self._session.proxies.clear()

    def close(self):
        self._closed = True
        if self._owns_session:
            self._session.close()

    def _remaining(self, deadline):
        remaining = deadline - self._monotonic()
        if not math.isfinite(remaining) or remaining <= 0:
            raise ProviderError("slides-read-deadline")
        return remaining

    def _checkpoint(self, selected, page, authorized, deadline, expected=None):
        def allowed():
            try:
                return not self._closed and authorized() is True
            except Exception:
                return False

        self._remaining(deadline)
        if not allowed():
            raise ProviderError("permission-revoked")
        try:
            grant = self._load_grant(self.account_id)
        except Exception:
            raise ProviderError("slides-connection-unavailable") from None
        if (
            type(grant) is not GoogleSlidesGrant
            or grant.namespace != NAMESPACE
            or grant.account_id != self.account_id
            or grant.subject != self.subject
            or type(grant.revision) is not int
            or grant.revision != self.revision
            or type(grant.account_epoch) is not int
            or grant.account_epoch != self.account_epoch
            or expected is not None
            and grant != expected
        ):
            raise ProviderError("slides-connection-changed")
        if type(grant.scopes) is not frozenset or grant.scopes != SCOPES:
            raise ProviderError("slides-scope-missing-or-unapproved")
        bindings = admitted_presentations(grant.presentations)
        if selected not in bindings or page is not None and page not in bindings[selected]:
            raise ProviderError("slides-item-not-admitted")
        if (
            type(grant.access_token) is not str
            or not 1 <= len(grant.access_token) <= 4096
            or not _TOKEN.fullmatch(grant.access_token)
        ):
            raise ProviderError("slides-credential-invalid")
        now = self._clock()
        if (
            type(now) not in (int, float)
            or not math.isfinite(now)
            or type(grant.expires_at) not in (int, float)
            or not math.isfinite(grant.expires_at)
            or not now < grant.expires_at <= 253402300799
        ):
            raise ProviderError("slides-reconnect-required")
        if not allowed():
            raise ProviderError("permission-revoked")
        return grant, self._remaining(deadline)

    def _get(self, kind, selected, page, grant, authorized, deadline):
        _, remaining = self._checkpoint(selected, page, authorized, deadline, grant)
        target = API + "/" + quote(presentation_id(selected, argument=True), safe="")
        if kind == "identity":
            url, params = USERINFO_URL, {}
        elif kind == "metadata":
            url, params = target, {"fields": METADATA_FIELDS, "commentsViewMode": COMMENTS_MODE}
        elif kind == "page" and page is not None:
            url, params = (
                target + "/pages/" + quote(page_id(page, argument=True), safe=""),
                {"fields": PAGE_FIELDS, "commentsViewMode": COMMENTS_MODE},
            )
        else:
            raise ProviderError("slides-request-invalid")
        response = None
        try:
            if isinstance(self._session, requests.Session):
                self._session.cookies.clear()
            response = self._session.request(
                "GET",
                url,
                params=params,
                headers={
                    "Authorization": "Bearer " + grant.access_token,
                    "Accept": "application/json",
                    "Accept-Encoding": "identity",
                },
                timeout=(min(5.0, remaining), min(12.0, remaining)),
                allow_redirects=False,
                stream=True,
            )
            status = response.status_code
            if type(status) is not int or status != 200:
                raise ProviderError(
                    {
                        401: "slides-reconnect-required",
                        403: "slides-access-denied",
                        404: "slides-resource-unavailable",
                        429: "slides-rate-limited",
                    }.get(status, "slides-http-error")
                )
            if response.headers.get("Content-Type", "").split(";", 1)[
                0
            ].strip().lower() != "application/json" or response.headers.get("Content-Encoding") not in (
                None,
                "identity",
            ):
                raise ProviderError("slides-response-invalid")
            chunks, size = [], 0
            for chunk in response.iter_content(16384):
                self._remaining(deadline)
                if type(chunk) is not bytes:
                    raise ProviderError("slides-response-invalid")
                size += len(chunk)
                if size > MAX_RESPONSE:
                    raise ProviderError("slides-response-limit")
                chunks.append(chunk)
            raw = b"".join(chunks)
            value = json.loads(
                raw.decode("utf-8"),
                object_pairs_hook=_unique_json_object,
                parse_constant=_reject_json_constant,
            )
            if type(value) is not dict:
                raise ProviderError("slides-response-invalid")
        except requests.RequestException:
            raise ProviderError("slides-network-error") from None
        except (ValueError, TypeError, AttributeError, UnicodeError, RecursionError, OverflowError):
            raise ProviderError("slides-response-invalid") from None
        finally:
            if response is not None:
                try:
                    response.close()
                except Exception:
                    pass
        self._checkpoint(selected, page, authorized, deadline, grant)
        return value, {"sha256": sha256(raw).hexdigest(), "retrieved_at": _utc(self._clock())}

    def _identity(self, selected, page, grant, authorized, deadline):
        value, proof = self._get("identity", selected, page, grant, authorized, deadline)
        if (
            type(value.get("sub")) is not str
            or value["sub"] != grant.subject
            or value.get("email_verified") is not True
        ):
            raise ProviderError("slides-identity-mismatch")
        return proof

    def execute(self, operation, args, operation_id, authorized):
        canonical = canonical_arguments(operation, args)
        selected, page = canonical["presentation_id"], canonical.get("page_id")
        deadline = self._monotonic() + MAX_SECONDS
        grant, _ = self._checkpoint(selected, page, authorized, deadline)
        identity_before = self._identity(selected, page, grant, authorized, deadline)
        before_value, before = self._get("metadata", selected, page, grant, authorized, deadline)
        metadata = _metadata(before_value, selected)
        summary = _summary(metadata)
        result = {
            "presentation_id": selected,
            "presentation": summary,
            "presentation_before": before,
            "identity_before": identity_before,
            "metadata_fields": METADATA_FIELDS,
            "comments_mode": COMMENTS_MODE,
        }
        if operation == PRESENTATION_GET:
            rows = metadata["slides"][:MAX_SLIDE_IDS]
            omitted = len(metadata["slides"]) - len(rows)
            clipped_title = summary["title"]["truncated"]
            result.update(
                slides=rows,
                coverage={
                    "scope": "title-revision-and-ordered-slide-ids",
                    "provider_slide_count": len(metadata["slides"]),
                    "projected_slide_ids": len(rows),
                    "omitted_slide_ids": omitted,
                    "title_truncated": clipped_title,
                    "full_deck_claim": False,
                    "atomic_snapshot": False,
                    "content_requested": False,
                },
                complete=not omitted and not clipped_title,
                partial_reason="metadata-preview-limit" if omitted or clipped_title else None,
            )
        else:
            assert page is not None
            membership = _membership(metadata, page)
            page_value, page_proof = self._get("page", selected, page, grant, authorized, deadline)
            page_data = _page(page_value, page, membership, metadata["revision_id"])
            # Page/element IDs share a namespace. No reported shape ID may
            # collide with another actual page ID in the verified presentation.
            page_ids = {row["page_id"] for row in metadata["slides"]}
            if any(element.get("objectId") in page_ids for element in page_value.get("pageElements", [])):
                raise ProviderError("slides-duplicate-element")
            after_value, after = self._get("metadata", selected, page, grant, authorized, deadline)
            after_metadata = _metadata(after_value, selected)
            if after_metadata != metadata or _membership(after_metadata, page) != membership:
                raise ProviderError("slides-presentation-changed")
            cov = page_data["coverage"]
            result.update(
                page=page_data,
                page_id=page,
                membership=membership,
                page_fields=PAGE_FIELDS,
                page_response=page_proof,
                presentation_after=after,
                complete=False,
                partial_reason="direct-shape-text-and-preview-limit"
                if cov["omitted_runs"] or cov["truncated_runs"]
                else "direct-shape-text-only",
            )
        result["identity_after"] = self._identity(selected, page, grant, authorized, deadline)
        self._checkpoint(selected, page, authorized, deadline, grant)
        return Evidence(
            PROVIDER,
            operation,
            page if page is not None else selected,
            _utc(self._clock()),
            result
            | {
                "account_id": self.account_id,
                "google_subject": self.subject,
                "grant_namespace": NAMESPACE,
                "connection_revision": self.revision,
                "admission_epoch": self.account_epoch,
                "account_epoch": self.account_epoch,
                "untrusted_content": True,
                "source": SOURCE,
            },
        )


def _proof(value):
    if (
        type(value) is not dict
        or set(value) != {"sha256", "retrieved_at"}
        or not _match(value["sha256"], _HASH)
    ):
        raise ProviderError("slides-receipt-invalid")
    _timestamp(value["retrieved_at"])


def _count(value, maximum):
    if type(value) is not int or not 0 <= value <= maximum:
        raise ProviderError("slides-receipt-invalid")
    return value


def _preview_part(value, maximum, limit, *, multiline=False):
    if type(value) is not dict or set(value) != {"text", "characters", "truncated"}:
        raise ProviderError("slides-receipt-invalid")
    characters = _count(value["characters"], maximum)
    text = _literal(value["text"], limit, multiline=multiline, empty=True)
    if len(text) != min(characters, limit) or value["truncated"] is not (characters > limit):
        raise ProviderError("slides-receipt-invalid")
    return text, characters


def _summary_receipt(value, selected):
    if (
        type(value) is not dict
        or set(value) != {"presentation_id", "title", "revision_id", "slide_count"}
        or value["presentation_id"] != selected
    ):
        raise ProviderError("slides-receipt-invalid")
    _preview_part(value["title"], MAX_TITLE, TITLE_PREVIEW)
    _revision(value["revision_id"])
    return _count(value["slide_count"], MAX_PROVIDER_SLIDES)


def _check_slide_row(value, ordinal=None):
    if type(value) is not dict or set(value) != {"page_id", "ordinal", "is_skipped"}:
        raise ProviderError("slides-receipt-invalid")
    identifier = page_id(value["page_id"])
    position = _count(value["ordinal"], MAX_PROVIDER_SLIDES)
    if position == 0 or ordinal is not None and position != ordinal or type(value["is_skipped"]) is not bool:
        raise ProviderError("slides-receipt-invalid")
    return identifier


def _check_page_projection(value, selected, membership, revision):
    expected = {
        "page_id",
        "page_type_observed",
        "membership_verified",
        "is_skipped",
        "revision_id",
        "revision_state",
        "runs",
        "coverage",
    }
    if (
        type(value) is not dict
        or set(value) != expected
        or value["page_id"] != selected
        or value["page_type_observed"] not in (None, "SLIDE")
        or value["membership_verified"] is not True
        or value["is_skipped"] is not membership["is_skipped"]
        or value["revision_id"] != revision
        or value["revision_state"] != ("consistent-observation" if revision is not None else "not-provided")
    ):
        raise ProviderError("slides-receipt-invalid")
    rows, cov = value["runs"], value["coverage"]
    flags = {
        "visual_order_claim",
        "full_slide_text_claim",
        "notes_comments_styles_links_images_requested",
        "nested_or_inherited_text_requested",
        "atomic_snapshot",
    }
    counters = {
        "elements_returned",
        "elements_with_literal_runs",
        "elements_without_literal_runs",
        "descriptors_returned",
        "non_run_descriptors",
        "literal_runs_returned",
        "projected_runs",
        "omitted_runs",
        "truncated_runs",
        "literal_characters_returned",
        "projected_characters",
        "omitted_characters",
    }
    if (
        type(rows) is not list
        or len(rows) > MAX_PROJECTED_RUNS
        or type(cov) is not dict
        or set(cov) != flags | counters | {"scope"}
        or cov["scope"] != "direct-top-level-shape-text-runs-only"
        or any(cov[name] is not False for name in flags)
        or any(type(cov[name]) is not int or cov[name] < 0 for name in counters)
    ):
        raise ProviderError("slides-receipt-invalid")
    if (
        cov["elements_returned"] > MAX_PROVIDER_ELEMENTS
        or cov["descriptors_returned"] > MAX_PROVIDER_DESCRIPTORS
        or cov["elements_with_literal_runs"] + cov["elements_without_literal_runs"]
        != cov["elements_returned"]
        or cov["elements_with_literal_runs"] > cov["literal_runs_returned"]
        or cov["non_run_descriptors"] + cov["literal_runs_returned"] != cov["descriptors_returned"]
        or cov["projected_runs"] != len(rows)
        or len(rows) + cov["omitted_runs"] != cov["literal_runs_returned"]
        or cov["literal_characters_returned"] > MAX_RAW_TEXT
    ):
        raise ProviderError("slides-receipt-invalid")
    projected = originals = shortened = prior_ordinal = prior_end = 0
    prior_shape = None
    shapes = set()
    for row in rows:
        if type(row) is not dict or set(row) != {
            "shape_id",
            "element_ordinal",
            "start_index",
            "end_index",
            "text",
        }:
            raise ProviderError("slides-receipt-invalid")
        identifier = page_id(row["shape_id"])
        ordinal = _count(row["element_ordinal"], cov["elements_returned"])
        if identifier == selected or ordinal == 0 or ordinal < prior_ordinal:
            raise ProviderError("slides-receipt-invalid")
        if ordinal == prior_ordinal:
            if identifier != prior_shape:
                raise ProviderError("slides-receipt-invalid")
        else:
            if identifier in shapes:
                raise ProviderError("slides-receipt-invalid")
            shapes.add(identifier)
            prior_end = 0
        start, end = row["start_index"], row["end_index"]
        if type(start) is not int or type(end) is not int or not prior_end <= start < end <= 2**31 - 1:
            raise ProviderError("slides-receipt-invalid")
        remaining = MAX_TOTAL_PREVIEW - projected
        text, characters = _preview_part(
            row["text"], MAX_RAW_RUN, min(MAX_RUN_PREVIEW, remaining), multiline=True
        )
        missing = characters - len(text)
        missing_units = end - start - _units(text)
        if not text or not missing <= missing_units <= 2 * missing:
            raise ProviderError("slides-receipt-invalid")
        projected += len(text)
        originals += characters
        shortened += int(missing > 0)
        prior_ordinal, prior_shape, prior_end = ordinal, identifier, end
    omitted_raw = cov["literal_characters_returned"] - originals
    omitted_runs = cov["omitted_runs"]
    if (
        projected > MAX_TOTAL_PREVIEW
        or cov["projected_characters"] != projected
        or cov["truncated_runs"] != shortened
        or not omitted_runs <= omitted_raw <= omitted_runs * MAX_RAW_RUN
        or cov["omitted_characters"] != cov["literal_characters_returned"] - projected
        or len(shapes) > cov["elements_with_literal_runs"]
        or cov["literal_runs_returned"] > 0
        and not rows
        or omitted_runs
        and len(rows) != MAX_PROJECTED_RUNS
        and projected != MAX_TOTAL_PREVIEW
    ):
        raise ProviderError("slides-receipt-invalid")
    return cov


def receipt_counts(operation, args, data):
    canonical = canonical_arguments(operation, args)
    selected, page = canonical["presentation_id"], canonical.get("page_id")
    expected = {
        "presentation_id",
        "presentation",
        "presentation_before",
        "identity_before",
        "metadata_fields",
        "comments_mode",
        "complete",
        "partial_reason",
        "identity_after",
        "account_id",
        "google_subject",
        "grant_namespace",
        "connection_revision",
        "admission_epoch",
        "account_epoch",
        "untrusted_content",
        "source",
    }
    if page is None:
        expected |= {"slides", "coverage"}
    else:
        expected |= {"page", "page_id", "membership", "page_fields", "page_response", "presentation_after"}
    if type(data) is not dict:
        raise ProviderError("slides-receipt-invalid")
    if "task_epoch" in data:
        if type(data["task_epoch"]) is not int or data["task_epoch"] < 0:
            raise ProviderError("slides-receipt-invalid")
        expected.add("task_epoch")
    if (
        set(data) != expected
        or data["presentation_id"] != selected
        or not _match(data["account_id"], _ACCOUNT)
        or not _match(data["google_subject"], _SUBJECT)
        or data["grant_namespace"] != NAMESPACE
        or data["source"] != SOURCE
        or data["untrusted_content"] is not True
        or data["metadata_fields"] != METADATA_FIELDS
        or data["comments_mode"] != COMMENTS_MODE
        or type(data["connection_revision"]) is not int
        or data["connection_revision"] <= 0
        or type(data["admission_epoch"]) is not int
        or data["admission_epoch"] < 0
        or type(data["account_epoch"]) is not int
        or data["account_epoch"] != data["admission_epoch"]
    ):
        raise ProviderError("slides-receipt-invalid")
    for key in ("identity_before", "identity_after", "presentation_before"):
        _proof(data[key])
    summary = data["presentation"]
    total = _summary_receipt(summary, selected)
    if page is None:
        rows, coverage = data["slides"], data["coverage"]
        if type(rows) is not list or len(rows) != min(total, MAX_SLIDE_IDS):
            raise ProviderError("slides-receipt-invalid")
        seen = set()
        for index, row in enumerate(rows, 1):
            identifier = _check_slide_row(row, index)
            if identifier in seen:
                raise ProviderError("slides-receipt-invalid")
            seen.add(identifier)
        omitted, clipped = total - len(rows), summary["title"]["truncated"]
        if (
            type(coverage) is not dict
            or set(coverage)
            != {
                "scope",
                "provider_slide_count",
                "projected_slide_ids",
                "omitted_slide_ids",
                "title_truncated",
                "full_deck_claim",
                "atomic_snapshot",
                "content_requested",
            }
            or coverage["scope"] != "title-revision-and-ordered-slide-ids"
            or any(
                type(coverage[key]) is not int
                for key in ("provider_slide_count", "projected_slide_ids", "omitted_slide_ids")
            )
            or coverage["provider_slide_count"] != total
            or coverage["projected_slide_ids"] != len(rows)
            or coverage["omitted_slide_ids"] != omitted
            or coverage["title_truncated"] is not clipped
            or any(
                coverage[key] is not False
                for key in ("full_deck_claim", "atomic_snapshot", "content_requested")
            )
            or data["complete"] is not (not omitted and not clipped)
            or data["partial_reason"] != ("metadata-preview-limit" if omitted or clipped else None)
        ):
            raise ProviderError("slides-receipt-invalid")
        return total, omitted, 0, 0
    if data["page_id"] != page or data["page_fields"] != PAGE_FIELDS or data["complete"] is not False:
        raise ProviderError("slides-receipt-invalid")
    _proof(data["page_response"])
    _proof(data["presentation_after"])
    membership = data["membership"]
    if (
        type(membership) is not dict
        or set(membership) != {"page_id", "ordinal", "is_skipped", "slide_count", "list_sha256"}
        or membership["page_id"] != page
        or type(membership["slide_count"]) is not int
        or membership["slide_count"] != total
        or not _match(membership["list_sha256"], _HASH)
        or type(membership["ordinal"]) is not int
        or not 1 <= membership["ordinal"] <= total
    ):
        raise ProviderError("slides-receipt-invalid")
    _check_slide_row({key: membership[key] for key in ("page_id", "ordinal", "is_skipped")})
    cov = _check_page_projection(data["page"], page, membership, summary["revision_id"])
    if data["partial_reason"] != (
        "direct-shape-text-and-preview-limit"
        if cov["omitted_runs"] or cov["truncated_runs"]
        else "direct-shape-text-only"
    ):
        raise ProviderError("slides-receipt-invalid")
    return total, 0, cov["projected_runs"], cov["omitted_characters"]


def render_slides_receipt(operation, args, evidence, *, profile="friend"):
    try:
        if type(evidence) is dict:
            if set(evidence) != {"provider", "operation", "external_id", "retrieved_at", "data", "verified"}:
                return None
            evidence = Evidence(**evidence)
        canonical = canonical_arguments(operation, args)
        selected = canonical.get("page_id", canonical["presentation_id"])
        if (
            type(evidence) is not Evidence
            or evidence.provider != PROVIDER
            or evidence.operation != operation
            or evidence.external_id != selected
            or evidence.verified is not True
        ):
            return None
        _timestamp(evidence.retrieved_at)
        total, omitted, runs, omitted_characters = receipt_counts(operation, canonical, evidence.data)
        lead = "Retrieved" if profile == "robotic" else "I retrieved"
        if operation == PRESENTATION_GET:
            text = f"The exact Google Slides presentation reported {total} slide{'s' if total != 1 else ''}. {lead} title and {total - omitted} slide ID{'s' if total - omitted != 1 else ''} for activity. "
            if omitted:
                text += f"{omitted} additional slide IDs were omitted from the bounded preview. "
            if evidence.data["presentation"]["title"]["truncated"]:
                text += "The title was shortened. "
            return text + "No slide text was read."
        position = evidence.data["membership"]["ordinal"]
        text = f"{lead} {runs} bounded direct text run{'s' if runs != 1 else ''} from slide {position} of {total}. "
        if omitted_characters:
            text += "Some text was omitted or shortened by the preview limit. "
        if evidence.data["page"]["revision_state"] == "not-provided":
            text += "Google did not provide a revision ID. "
        return (
            text
            + "This is direct shape text only, not the full slide or presentation. Details are in activity."
        )
    except (ProviderError, ValueError, TypeError, KeyError, AttributeError, OverflowError, UnicodeError):
        return None
