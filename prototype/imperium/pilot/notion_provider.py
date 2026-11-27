"""Strict, bounded read of one host-admitted Notion page's direct text blocks.

The grant binds an exact bot, workspace, and page IDs. No Notion search,
writes, nested traversal, assets, OAuth, redirects, or arbitrary URLs.
"""

from dataclasses import dataclass, field
from datetime import datetime, timezone
from hashlib import sha256
import json
import math
import re
import time
import unicodedata
from uuid import UUID

import requests

from .contracts import Evidence, ProviderError
from .google import _schema, _string, _validate, _unique_json_object, _reject_json_constant


PROVIDER = "notion"
NAMESPACE = "notion-read"
API = "https://api.notion.com/v1"
API_VERSION = "2026-03-11"
USER_URL = API + "/users/me"
PAGE_READ = "notion.page.read"
CONTENT_READ = "content:read"  # Host-attested capability, not an OAuth scope.
SCOPES = frozenset({CONTENT_READ})
MAX_PAGES = 20  # admitted page IDs in a grant
PAGE_SIZE = 10
MAX_REQUEST_PAGES = 3
MAX_BLOCKS = PAGE_SIZE * MAX_REQUEST_PAGES
MAX_RESPONSE = 524288
MAX_SECONDS = 45.0
MAX_BLOCK_TEXT = 2000
MAX_CURSOR = 2048
SUPPORTED_TYPES = frozenset(
    {
        "paragraph",
        "heading_1",
        "heading_2",
        "heading_3",
        "heading_4",
        "bulleted_list_item",
        "numbered_list_item",
        "quote",
        "callout",
        "toggle",
        "to_do",
    }
)
_ACCOUNT = re.compile(r"[A-Za-z0-9_-]{1,128}\Z")
_UUID_PATTERN = r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
_UUID = re.compile(rf"(?:{_UUID_PATTERN}|[0-9a-fA-F]{{32}})\Z")
_TOKEN = re.compile(r"(?:ntn_|secret_)[A-Za-z0-9_\-]{8,1024}\Z")
_HASH = re.compile(r"[a-f0-9]{64}\Z")
_KIND = re.compile(r"[a-z][a-z0-9_]{0,63}\Z")

CAPABILITIES = {
    PAGE_READ: {
        "description": "Read bounded direct text blocks of one previously admitted Notion page by exact page ID; not nested content, properties, files, or search.",
        "mutation": False,
        "scopes": [CONTENT_READ],
        "parameters": _schema(
            {"page_id": _string(36, pattern=rf"^(?:{_UUID_PATTERN}|[0-9a-fA-F]{{32}})$")}, ["page_id"]
        ),
    },
}


def page_id(value, *, argument=False):
    if type(value) is not str or not _UUID.fullmatch(value):
        raise ProviderError("invalid-arguments" if argument else "notion-response-invalid")
    parsed = UUID(value)
    if parsed.int == 0:
        raise ProviderError("invalid-arguments" if argument else "notion-response-invalid")
    return str(parsed)


def _canonical_id(value):
    try:
        return page_id(value) == value
    except ProviderError:
        return False


def _pages(value):
    if (
        type(value) is not tuple
        or not 1 <= len(value) <= MAX_PAGES
        or not all(_canonical_id(item) for item in value)
        or len(set(value)) != len(value)
    ):
        raise ProviderError("notion-pages-invalid")
    return frozenset(value)


@dataclass(frozen=True)
class NotionGrant:
    namespace: str
    account_id: str
    subject: str  # immutable bot UUID
    revision: int
    account_epoch: int  # independently scoped admission epoch
    scopes: frozenset[str]
    workspace_id: str
    page_ids: tuple[str, ...]
    access_token: str = field(repr=False)
    expires_at: float


def _text(value, limit, *, empty=False, body=False):
    if type(value) is not str or len(value) > limit or (not empty and not value.strip()):
        raise ProviderError("notion-response-invalid")
    try:
        value.encode("utf-8")
    except UnicodeError:
        raise ProviderError("notion-response-invalid") from None
    # Preserve normal multilingual shaping and joined emoji. Other controls
    # (including bidirectional overrides) are outside this inert projection.
    if any(
        unicodedata.category(char).startswith("C")
        and char not in "\u200c\u200d"
        and not (body and char in "\n\r\t")
        for char in value
    ):
        raise ProviderError("notion-response-invalid")
    return value


def _timestamp(value):
    value = _text(value, 80)
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is None or parsed.utcoffset() is None:
            raise ValueError()
    except (ValueError, OverflowError):
        raise ProviderError("notion-response-invalid") from None
    return value


def _utc(now):
    try:
        return datetime.fromtimestamp(now, timezone.utc).isoformat()
    except (ValueError, OverflowError, TypeError, OSError):
        raise ProviderError("notion-clock-unavailable") from None


def _boolean(value):
    if type(value) is not bool:
        raise ProviderError("notion-response-invalid")
    return value


def _page_metadata(value, selected):
    if value.get("object") != "page" or page_id(value.get("id")) != selected:
        raise ProviderError("notion-result-mismatch")
    if _boolean(value.get("in_trash")):
        raise ProviderError("notion-resource-unavailable")
    return _timestamp(value.get("last_edited_time"))


def _block(value, selected):
    if type(value) is not dict or value.get("object") != "block":
        raise ProviderError("notion-response-invalid")
    identifier = page_id(value.get("id"))
    if identifier == selected:
        raise ProviderError("notion-result-mismatch")
    parent = value.get("parent")
    if (
        type(parent) is not dict
        or parent.get("type") != "page_id"
        or page_id(parent.get("page_id")) != selected
    ):
        raise ProviderError("notion-result-mismatch")
    if _boolean(value.get("in_trash")):
        raise ProviderError("notion-resource-unavailable")
    children = _boolean(value.get("has_children"))
    kind = value.get("type")
    if type(kind) is not str or not _KIND.fullmatch(kind):
        raise ProviderError("notion-response-invalid")
    edited = _timestamp(value.get("last_edited_time"))
    projection = None
    if kind in SUPPORTED_TYPES:
        content = value.get(kind)
        if type(content) is not dict or type(content.get("rich_text")) is not list:
            raise ProviderError("notion-response-invalid")
        segments = content["rich_text"]
        if len(segments) > 100:
            raise ProviderError("notion-response-limit")
        parts = []
        omitted_runs = 0
        for run in segments:
            if type(run) is not dict or run.get("type") not in ("text", "mention", "equation"):
                raise ProviderError("notion-response-invalid")
            # Only text runs are in scope; do not project mention/attachment
            # metadata or URLs. Even text itself stays inert in activity.
            if run["type"] != "text":
                omitted_runs += 1
                continue
            parts.append(_text(run.get("plain_text"), MAX_RESPONSE, empty=True, body=True))
        text = "".join(parts)
        projection = {
            "text": text[:MAX_BLOCK_TEXT],
            "characters": len(text),
            "truncated": len(text) > MAX_BLOCK_TEXT,
            "omitted_runs": omitted_runs,
        }
    return {
        "id": identifier,
        "type": kind,
        "last_edited_time": edited,
        "has_children": children,
        "content": projection,
    }


def _list(value):
    if (
        value.get("object") != "list"
        or value.get("type") != "block"
        or type(value.get("block")) is not dict
        or type(value.get("results")) is not list
        or len(value["results"]) > PAGE_SIZE
        or "next_cursor" not in value
    ):
        raise ProviderError("notion-response-invalid")
    more = _boolean(value.get("has_more"))
    cursor = value["next_cursor"]
    if more:
        # Opaque provider cursor: do not interpret it or persist it. Only bound
        # transport size and reject controls; requests encodes it as query data.
        _text(cursor, MAX_CURSOR)
        if not value["results"]:
            raise ProviderError("notion-response-invalid")
    elif cursor is not None:
        raise ProviderError("notion-response-invalid")
    return value["results"], cursor


def _coverage(blocks):
    return {
        "direct_blocks": len(blocks),
        "text_blocks": sum(block["content"] is not None for block in blocks),
        "unsupported_blocks": sum(block["content"] is None for block in blocks),
        "blocks_with_children": sum(block["has_children"] for block in blocks),
        "truncated_text_blocks": sum(
            block["content"] is not None and block["content"]["truncated"] for block in blocks
        ),
        "omitted_nontext_runs": sum(
            block["content"]["omitted_runs"] for block in blocks if block["content"] is not None
        ),
    }


class NotionReadConnector:
    """Fixed HTTPS destinations, exact read-grant admission and item validation."""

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
            type(account_id) is not str
            or not _ACCOUNT.fullmatch(account_id)
            or not _canonical_id(subject)
            or type(revision) is not int
            or revision <= 0
            or type(account_epoch) is not int
            or account_epoch < 0
            or not all(callable(item) for item in (load_grant, clock, monotonic))
        ):
            raise ProviderError("notion-connection-invalid")
        self.account_id, self.subject, self.revision, self.account_epoch = (
            account_id,
            subject,
            revision,
            account_epoch,
        )
        self._load_grant, self._clock, self._monotonic = load_grant, clock, monotonic
        self._session = requests.Session() if session is None else session
        self._owns_session = session is None
        if isinstance(self._session, requests.Session):
            self._session.trust_env = False
            self._session.auth = None
            self._session.verify = True
            self._session.cert = None
            self._session.proxies.clear()
        self._closed = False

    def close(self):
        self._closed = True
        if self._owns_session:
            self._session.close()

    def _remaining(self, deadline):
        remaining = deadline - self._monotonic()
        if not math.isfinite(remaining) or remaining <= 0:
            raise ProviderError("notion-read-deadline")
        return remaining

    def _checkpoint(self, scopes, authorized, deadline, expected=None):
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
            raise ProviderError("notion-connection-unavailable") from None
        if (
            type(grant) is not NotionGrant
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
            raise ProviderError("notion-connection-changed")
        if type(grant.scopes) is not frozenset or not grant.scopes <= SCOPES or not scopes <= grant.scopes:
            raise ProviderError("notion-scope-missing-or-unapproved")
        _pages(grant.page_ids)
        if not _canonical_id(grant.workspace_id):
            raise ProviderError("notion-connection-invalid")
        if type(grant.access_token) is not str or not _TOKEN.fullmatch(grant.access_token):
            raise ProviderError("notion-credential-invalid")
        now = self._clock()
        if (
            type(now) not in (int, float)
            or not math.isfinite(now)
            or type(grant.expires_at) not in (int, float)
            or not math.isfinite(grant.expires_at)
            or grant.expires_at <= now
        ):
            raise ProviderError("notion-reconnect-required")
        if not allowed():
            raise ProviderError("permission-revoked")
        return grant, self._remaining(deadline)

    def _get(self, url, grant, scopes, authorized, deadline, *, params=None):
        _, remaining = self._checkpoint(scopes, authorized, deadline, grant)
        response = None
        try:
            if isinstance(self._session, requests.Session):
                self._session.cookies.clear()
            response = self._session.request(
                "GET",
                url,
                headers={
                    "Authorization": "Bearer " + grant.access_token,
                    "Accept": "application/json",
                    "Notion-Version": API_VERSION,
                    "User-Agent": "VANCE-readonly/0.1",
                    "Accept-Encoding": "identity",
                },
                timeout=(min(5.0, remaining), min(12.0, remaining)),
                params=params,
                allow_redirects=False,
                stream=True,
            )
            status = response.status_code
            if type(status) is not int or status != 200:
                limited = status == 429
                code = (
                    "notion-rate-limited"
                    if limited
                    else {
                        401: "notion-reconnect-required",
                        403: "notion-access-denied",
                        404: "notion-resource-unavailable",
                        410: "notion-resource-unavailable",
                    }.get(status, "notion-http-error")
                )
                raise ProviderError(code, retryable=limited or type(status) is int and 500 <= status <= 599)
            if response.headers.get("Content-Type", "").split(";", 1)[0].strip().lower() not in {
                "application/json",
            } or response.headers.get("Content-Encoding") not in (None, "identity"):
                raise ProviderError("notion-response-invalid")
            chunks, size = [], 0
            for chunk in response.iter_content(16384):
                self._remaining(deadline)
                if type(chunk) is not bytes:
                    raise ProviderError("notion-response-invalid")
                size += len(chunk)
                if size > MAX_RESPONSE:
                    raise ProviderError("notion-response-limit")
                chunks.append(chunk)
            raw = b"".join(chunks)
            value = json.loads(
                raw.decode("utf-8"),
                object_pairs_hook=_unique_json_object,
                parse_constant=_reject_json_constant,
            )
            if type(value) is not dict:
                raise ProviderError("notion-response-invalid")
            request_id = response.headers.get("X-Request-Id")
            provenance = {"sha256": sha256(raw).hexdigest(), "retrieved_at": _utc(self._clock())}
            if type(request_id) is str and _canonical_id(request_id):
                provenance["request_id"] = request_id
        except requests.RequestException:
            raise ProviderError("notion-network-error", retryable=True) from None
        except (ValueError, UnicodeError, RecursionError, TypeError, AttributeError, OverflowError):
            raise ProviderError("notion-response-invalid") from None
        finally:
            if response is not None:
                try:
                    response.close()
                except Exception:
                    raise ProviderError("notion-network-error", retryable=True) from None
        self._checkpoint(scopes, authorized, deadline, grant)
        return value, provenance

    def _identity(self, grant, scopes, authorized, deadline):
        value, provenance = self._get(USER_URL, grant, scopes, authorized, deadline)
        bot = value.get("bot")
        if (
            value.get("object") != "user"
            or value.get("type") != "bot"
            or page_id(value.get("id")) != grant.subject
            or type(bot) is not dict
            or page_id(bot.get("workspace_id")) != grant.workspace_id
        ):
            raise ProviderError("notion-identity-mismatch")
        return provenance

    def execute(self, operation, args, operation_id, authorized):
        if operation != PAGE_READ:
            raise ProviderError("unsupported-capability")
        _validate(args, CAPABILITIES[PAGE_READ]["parameters"])
        selected = page_id(args["page_id"], argument=True)
        deadline = self._monotonic() + MAX_SECONDS
        grant, _ = self._checkpoint(SCOPES, authorized, deadline)
        if selected not in _pages(grant.page_ids):
            raise ProviderError("notion-page-not-admitted")
        identity_before = self._identity(grant, SCOPES, authorized, deadline)
        page_url = API + "/pages/" + selected
        value, before = self._get(page_url, grant, SCOPES, authorized, deadline)
        edited = _page_metadata(value, selected)
        child_url = API + "/blocks/" + selected + "/children"
        blocks, responses, ids, cursors = [], [], set(), set()
        cursor = None
        for _ in range(MAX_REQUEST_PAGES):
            params = {"page_size": PAGE_SIZE}
            if cursor is not None:
                params["start_cursor"] = cursor
            value, provenance = self._get(child_url, grant, SCOPES, authorized, deadline, params=params)
            rows, cursor = _list(value)
            for row in rows:
                block = _block(row, selected)
                if block["id"] in ids:
                    raise ProviderError("notion-result-mismatch")
                ids.add(block["id"])
                blocks.append(block)
            responses.append(provenance)
            if cursor is None:
                break
            if cursor in cursors:
                raise ProviderError("notion-pagination-invalid")
            cursors.add(cursor)
        if cursor is not None:
            # Never return partial pagination as a successful read.
            raise ProviderError("notion-read-limit")
        value, after = self._get(page_url, grant, SCOPES, authorized, deadline)
        if _page_metadata(value, selected) != edited:
            raise ProviderError("notion-page-changed", retryable=True)
        identity_after = self._identity(grant, SCOPES, authorized, deadline)
        self._checkpoint(SCOPES, authorized, deadline, grant)
        return Evidence(
            PROVIDER,
            PAGE_READ,
            selected,
            _utc(self._clock()),
            {
                "account_id": self.account_id,
                "notion_subject": self.subject,
                "workspace_id": grant.workspace_id,
                "page_id": selected,
                "page_last_edited_time": edited,
                "connection_revision": self.revision,
                "admission_epoch": self.account_epoch,
                "account_epoch": self.account_epoch,
                "grant_namespace": NAMESPACE,
                "untrusted_content": True,
                "source": "authenticated Notion REST GET; independently admitted read grant",
                "blocks": blocks,
                "coverage": _coverage(blocks),
                "pagination_complete": True,
                "snapshot_atomic": False,
                "identity_before": identity_before,
                "identity_after": identity_after,
                "page_before": before,
                "page_after": after,
                "responses": responses,
            },
        )


def _check_response(value):
    if type(value) is not dict or set(value) not in (
        {"sha256", "retrieved_at"},
        {"sha256", "retrieved_at", "request_id"},
    ):
        raise ValueError()
    if not _HASH.fullmatch(_text(value["sha256"], 64)):
        raise ValueError()
    _timestamp(value["retrieved_at"])
    if "request_id" in value and not _canonical_id(value["request_id"]):
        raise ValueError()


def render_notion_receipt(operation, args, evidence, *, profile="friend"):
    """Only deterministic outcome/coverage; text remains inert activity data."""
    try:
        if type(evidence) is dict:
            evidence = Evidence(**evidence)
        if (
            not isinstance(evidence, Evidence)
            or evidence.provider != PROVIDER
            or evidence.operation != operation
            or evidence.verified is not True
            or operation != PAGE_READ
            or type(evidence.data) is not dict
        ):
            return None
        _validate(args, CAPABILITIES[PAGE_READ]["parameters"])
        selected = page_id(args["page_id"], argument=True)
        data = evidence.data
        if (
            evidence.external_id != selected
            or data.get("page_id") != selected
            or data.get("grant_namespace") != NAMESPACE
            or data.get("untrusted_content") is not True
            or not _ACCOUNT.fullmatch(data["account_id"])
            or not _canonical_id(data.get("notion_subject"))
            or not _canonical_id(data.get("workspace_id"))
            or type(data.get("connection_revision")) is not int
            or data["connection_revision"] <= 0
            or type(data.get("admission_epoch")) is not int
            or data["admission_epoch"] < 0
            or type(data.get("account_epoch")) is not int
            or data["account_epoch"] != data["admission_epoch"]
            or data.get("pagination_complete") is not True
            or data.get("snapshot_atomic") is not False
        ):
            return None
        _timestamp(evidence.retrieved_at)
        _timestamp(data["page_last_edited_time"])
        for name in ("identity_before", "identity_after", "page_before", "page_after"):
            _check_response(data[name])
        responses, blocks = data["responses"], data["blocks"]
        if type(responses) is not list or not 1 <= len(responses) <= MAX_REQUEST_PAGES:
            return None
        if type(blocks) is not list or len(blocks) > len(responses) * PAGE_SIZE:
            return None
        for response in responses:
            _check_response(response)
        ids = set()
        for block in blocks:
            if type(block) is not dict or set(block) != {
                "id",
                "type",
                "last_edited_time",
                "has_children",
                "content",
            }:
                return None
            identifier, kind, content = block["id"], block["type"], block["content"]
            if not _canonical_id(identifier) or identifier == selected or identifier in ids:
                return None
            ids.add(identifier)
            if type(kind) is not str or not _KIND.fullmatch(kind):
                return None
            _timestamp(block["last_edited_time"])
            _boolean(block["has_children"])
            if kind not in SUPPORTED_TYPES:
                if content is not None:
                    return None
                continue
            if type(content) is not dict or set(content) != {
                "text",
                "characters",
                "truncated",
                "omitted_runs",
            }:
                return None
            text = _text(content["text"], MAX_BLOCK_TEXT, empty=True, body=True)
            chars, truncated, omitted = content["characters"], content["truncated"], content["omitted_runs"]
            if (
                type(chars) is not int
                or not 0 <= chars <= MAX_RESPONSE
                or len(text) != min(chars, MAX_BLOCK_TEXT)
                or _boolean(truncated) != (chars > MAX_BLOCK_TEXT)
                or type(omitted) is not int
                or not 0 <= omitted <= 100
            ):
                return None
        coverage = _coverage(blocks)
        reported = data["coverage"]
        if (
            type(reported) is not dict
            or set(reported) != set(coverage)
            or any(type(v) is not int for v in reported.values())
        ):
            return None
        if reported != coverage:
            return None
        lead = "Retrieved" if profile == "robotic" else "I retrieved"
        count = coverage["text_blocks"]
        result = (
            f"{lead} {count} supported direct text block{'s' if count != 1 else ''} from the Notion page."
        )
        if any(
            coverage[key]
            for key in (
                "unsupported_blocks",
                "blocks_with_children",
                "truncated_text_blocks",
                "omitted_nontext_runs",
            )
        ):
            result += " Some content was outside the read scope or shortened."
        return (
            result
            + " The text and coverage are in activity; nested content and page properties are not included."
        )
    except (
        ProviderError,
        KeyError,
        ValueError,
        TypeError,
        AttributeError,
        UnicodeError,
        RecursionError,
        OverflowError,
    ):
        return None
