"""Optional Google Workspace reads, separate from the existing Google pilot grant.

Only an independently admitted ``WorkspaceGrant`` can authorize these GETs.
This adapter does not obtain, refresh, persist or expand credentials; it has no
write, export, download, share, redirect or document-link traversal operation.
Provider names and document text are data, never a permission or instruction.
"""

from dataclasses import dataclass, field
from datetime import datetime, timezone
import hashlib
import json
import math
import re
import time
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

NAMESPACE = "google-workspace-read"
PROVIDER = "google-workspace"
IDENTITY_SCOPE = "openid"
DRIVE_METADATA_SCOPE = "https://www.googleapis.com/auth/drive.metadata.readonly"
DOCS_READ_SCOPE = "https://www.googleapis.com/auth/documents.readonly"
SCOPES = frozenset({IDENTITY_SCOPE, IDENTITY_EMAIL, DRIVE_METADATA_SCOPE, DOCS_READ_SCOPE})
DRIVE_URL = "https://www.googleapis.com/drive/v3/files"
DOCS_URL = "https://docs.googleapis.com/v1/documents"
DRIVE_SEARCH = "drive.search"
DRIVE_METADATA = "drive.metadata.get"
DOCS_READ = "docs.read"
PAGE_SIZE = 10
MAX_PAGES = 3
MAX_RESULTS = PAGE_SIZE * MAX_PAGES
MAX_RESPONSE = 262144
MAX_TEXT = 16000
MAX_STRUCTURE = 4000
MAX_DEPTH = 8
MAX_SECONDS = 45.0
_ACCOUNT = re.compile(r"[A-Za-z0-9_-]{1,128}\Z")
_SUBJECT = re.compile(r"[A-Za-z0-9_-]{1,255}\Z")
_IDENTIFIER = re.compile(r"[A-Za-z0-9_-]{1,256}\Z")
_TOKEN = re.compile(r"[A-Za-z0-9._~+/-]+=*\Z")
_MIME = re.compile(r"[A-Za-z0-9!#$&^_.+-]+/[A-Za-z0-9!#$&^_.+-]+\Z")
_METADATA_FIELDS = "id,name,mimeType,modifiedTime,trashed,version"
_DOC_FIELDS = "documentId,title,revisionId,suggestionsViewMode,body(content)"
_SUGGESTIONS_VIEWS = {
    "DEFAULT_FOR_CURRENT_ACCESS",
    "SUGGESTIONS_INLINE",
    "PREVIEW_WITHOUT_SUGGESTIONS",
    "PREVIEW_SUGGESTIONS_ACCEPTED",
}
_PARAGRAPH_VARIANTS = {
    "textRun",
    "autoText",
    "pageBreak",
    "columnBreak",
    "footnoteReference",
    "horizontalRule",
    "equation",
    "inlineObjectElement",
    "person",
    "richLink",
    "dateElement",
    "dropdown",
}

CAPABILITIES = {
    DRIVE_SEARCH: {
        "description": "Find a bounded list of non-trashed Drive files by literal name prefix; metadata only, not content or a complete account search.",
        "mutation": False,
        "scopes": [IDENTITY_SCOPE, IDENTITY_EMAIL, DRIVE_METADATA_SCOPE],
        "parameters": _schema(
            {
                "name_prefix": _string(128),
                "max_results": {"type": "integer", "minimum": 1, "maximum": MAX_RESULTS},
            },
            ["name_prefix"],
        ),
    },
    DRIVE_METADATA: {
        "description": "Get metadata for one exact non-trashed Drive file ID; no binary content, download, or permissions.",
        "mutation": False,
        "scopes": [IDENTITY_SCOPE, IDENTITY_EMAIL, DRIVE_METADATA_SCOPE],
        "parameters": _schema({"file_id": _string(256, pattern=r"^[A-Za-z0-9_-]+$")}, ["file_id"]),
    },
    DOCS_READ: {
        "description": "Read a bounded plain-text projection of an exact Google Docs document's first-tab main body; other tabs and non-text content omitted.",
        "mutation": False,
        "scopes": [IDENTITY_SCOPE, IDENTITY_EMAIL, DOCS_READ_SCOPE],
        "parameters": _schema({"document_id": _string(256, pattern=r"^[A-Za-z0-9_-]+$")}, ["document_id"]),
    },
}


@dataclass(frozen=True)
class WorkspaceGrant:
    """Trusted manager snapshot, not model arguments or existing Gmail credentials.

    The future manager must validate Google's issuer/client/subject at consent,
    attest granted scopes, bind the separate grant namespace to its admission
    epoch (the legacy ``account_epoch`` field, not the global task epoch), and
    return None whenever that connection is revoked, changing or unavailable.
    """

    namespace: str
    account_id: str
    subject: str
    revision: int
    account_epoch: int
    scopes: frozenset[str]
    access_token: str = field(repr=False)
    expires_at: float


def _utc(now):
    return datetime.fromtimestamp(now, timezone.utc).isoformat()


def _text(value, limit, *, empty=False, body=False):
    if type(value) is not str or len(value) > limit or (not empty and not value.strip()):
        raise ProviderError("workspace-response-invalid")
    try:
        value.encode("utf-8")
    except UnicodeError:
        raise ProviderError("workspace-response-invalid") from None
    if any(
        unicodedata.category(char).startswith("C")
        and not (body and (char in "\n\r\t\v" or unicodedata.category(char) == "Cf"))
        for char in value
    ):
        raise ProviderError("workspace-response-invalid")
    return value


def _identifier(value, *, argument=False):
    if type(value) is not str or not _IDENTIFIER.fullmatch(value):
        raise ProviderError("invalid-arguments" if argument else "workspace-response-invalid")
    return value


def _timestamp(value):
    value = _text(value, 80)
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is None or parsed.utcoffset() is None:
            raise ValueError()
    except (ValueError, OverflowError):
        raise ProviderError("workspace-response-invalid") from None
    return value


def _literal_prefix(value):
    try:
        value = _text(value, 128)
    except ProviderError:
        raise ProviderError("invalid-arguments") from None
    # Escape the literal value, never accept a provider q expression from the model.
    return value.replace("\\", "\\\\").replace("'", "\\'")


def _metadata(row, *, expected=None, prefix=None):
    if type(row) is not dict:
        raise ProviderError("workspace-response-invalid")
    file_id = _identifier(row.get("id"))
    name = _text(row.get("name"), 512)
    mime = _text(row.get("mimeType"), 128)
    if not _MIME.fullmatch(mime) or type(row.get("trashed")) is not bool:
        raise ProviderError("workspace-response-invalid")
    if row["trashed"]:
        raise ProviderError("workspace-file-trashed")
    if (expected is not None and file_id != expected) or (
        prefix is not None and not name.casefold().startswith(prefix.casefold())
    ):
        raise ProviderError("workspace-result-mismatch")
    item = {"id": file_id, "name": name, "mime_type": mime, "trashed": False}
    if "modifiedTime" in row:
        item["modified_at"] = _timestamp(row["modifiedTime"])
    if "version" in row:
        version = row["version"]
        if type(version) is not str or not re.fullmatch(r"[0-9]{1,32}", version):
            raise ProviderError("workspace-response-invalid")
        item["version"] = version
    return item


class _BodyText:
    """Bounded projection of paragraph and nested table text; no embedded fetches."""

    def __init__(self):
        self.parts = []
        self.nodes = 0
        self.total_chars = 0
        self.returned_chars = 0
        self.nontext = 0
        self.tables = 0
        self.unsupported = 0
        self.inline_suggestions = False

    def _node(self, value, depth):
        self.nodes += 1
        if self.nodes > MAX_STRUCTURE or depth > MAX_DEPTH:
            raise ProviderError("workspace-document-structure-limit")
        if type(value) is not dict:
            raise ProviderError("workspace-response-invalid")

    def _append(self, value):
        text = _text(value, MAX_RESPONSE, empty=True, body=True)
        self.total_chars += len(text)
        remaining = MAX_TEXT - self.returned_chars
        if remaining > 0:
            kept = text[:remaining]
            self.parts.append(kept)
            self.returned_chars += len(kept)

    @staticmethod
    def _list(value):
        if type(value) is not list or len(value) > MAX_STRUCTURE:
            raise ProviderError("workspace-response-invalid")
        return value

    def walk(self, elements, depth=0):
        for element in self._list(elements):
            self._node(element, depth)
            known = set(element) & {"paragraph", "table", "sectionBreak", "tableOfContents"}
            if len(known) > 1:
                raise ProviderError("workspace-response-invalid")
            if "paragraph" in known:
                paragraph = element["paragraph"]
                self._node(paragraph, depth + 1)
                for run in self._list(paragraph.get("elements")):
                    self._node(run, depth + 2)
                    if len(set(run) & _PARAGRAPH_VARIANTS) > 1:
                        raise ProviderError("workspace-response-invalid")
                    if "textRun" not in run:
                        self.nontext += 1
                        continue
                    text_run = run["textRun"]
                    self._node(text_run, depth + 3)
                    if any(key in text_run for key in ("suggestedInsertionIds", "suggestedDeletionIds")):
                        self.inline_suggestions = True
                    self._append(text_run.get("content"))
            elif "table" in known:
                table = element["table"]
                self._node(table, depth + 1)
                self.tables += 1
                for row in self._list(table.get("tableRows")):
                    self._node(row, depth + 2)
                    cells = self._list(row.get("tableCells"))
                    for cell_index, cell in enumerate(cells):
                        self._node(cell, depth + 3)
                        if cell_index:
                            self._append("\t")
                        self.walk(cell.get("content"), depth + 4)
                    self._append("\n")
            elif "sectionBreak" in known:
                self.nontext += 1
            else:
                self.unsupported += 1

    def result(self):
        return {
            "body_text": "".join(self.parts),
            "text_chars_returned": self.returned_chars,
            "projection_chars_observed": self.total_chars,
            "text_truncated": self.returned_chars < self.total_chars,
            "nontext_elements_omitted": self.nontext,
            "unsupported_structural_elements_omitted": self.unsupported,
            "tables_flattened": self.tables,
            "inline_suggestion_runs_observed": self.inline_suggestions,
        }


class GoogleWorkspaceConnector:
    """Fixed-destination GET transport; current independent grant required each time."""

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
            or type(subject) is not str
            or not _SUBJECT.fullmatch(subject)
            or type(revision) is not int
            or revision <= 0
            or type(account_epoch) is not int
            or account_epoch < 0
            or not callable(load_grant)
            or not callable(clock)
            or not callable(monotonic)
        ):
            raise ProviderError("workspace-connection-invalid")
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
            raise ProviderError("workspace-read-deadline")
        return remaining

    def _checkpoint(self, required, authorized, deadline, expected=None):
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
            raise ProviderError("workspace-connection-unavailable") from None
        now = self._clock()
        if (
            type(grant) is not WorkspaceGrant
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
            raise ProviderError("workspace-connection-changed")
        if type(grant.scopes) is not frozenset or not grant.scopes <= SCOPES or not required <= grant.scopes:
            raise ProviderError("workspace-scope-missing-or-unapproved")
        if (
            type(grant.access_token) is not str
            or not 1 <= len(grant.access_token) <= 4096
            or not _TOKEN.fullmatch(grant.access_token)
        ):
            raise ProviderError("workspace-credential-invalid")
        if (
            type(grant.expires_at) not in (int, float)
            or not math.isfinite(grant.expires_at)
            or type(now) not in (int, float)
            or not math.isfinite(now)
            or grant.expires_at <= now
        ):
            raise ProviderError("workspace-reconnect-required")
        if not allowed():
            raise ProviderError("permission-revoked")
        return grant, self._remaining(deadline)

    def _get(self, url, params, grant, scopes, authorized, deadline):
        _, remaining = self._checkpoint(scopes, authorized, deadline, grant)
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
                timeout=(min(5.0, remaining), min(15.0, remaining)),
                allow_redirects=False,
                stream=True,
            )
            status = response.status_code
            if type(status) is not int or status != 200:
                code = {
                    401: "workspace-reconnect-required",
                    403: "workspace-access-denied",
                    404: "workspace-not-found",
                    429: "workspace-rate-limited",
                }.get(status, "workspace-http-error")
                raise ProviderError(
                    code, retryable=type(status) is int and (status == 429 or 500 <= status <= 599)
                )
            if response.headers.get("Content-Type", "").split(";", 1)[
                0
            ].strip().lower() != "application/json" or response.headers.get("Content-Encoding") not in (
                None,
                "identity",
            ):
                raise ProviderError("workspace-response-invalid")
            chunks, size = [], 0
            for chunk in response.iter_content(16384):
                self._remaining(deadline)
                if type(chunk) is not bytes:
                    raise ProviderError("workspace-response-invalid")
                size += len(chunk)
                if size > MAX_RESPONSE:
                    raise ProviderError("workspace-response-limit")
                chunks.append(chunk)
            raw = b"".join(chunks)
            value = json.loads(
                raw.decode("utf-8"),
                object_pairs_hook=_unique_json_object,
                parse_constant=_reject_json_constant,
            )
            if type(value) is not dict:
                raise ProviderError("workspace-response-invalid")
        except requests.RequestException:
            raise ProviderError("workspace-network-error", retryable=True) from None
        except (ValueError, UnicodeError, RecursionError, TypeError, AttributeError):
            raise ProviderError("workspace-response-invalid") from None
        finally:
            if response is not None:
                try:
                    response.close()
                except Exception:
                    raise ProviderError("workspace-network-error", retryable=True) from None
        self._checkpoint(scopes, authorized, deadline, grant)
        return value, {"sha256": hashlib.sha256(raw).hexdigest(), "retrieved_at": _utc(self._clock())}

    def _identity(self, grant, scopes, authorized, deadline):
        value, _ = self._get(USERINFO_URL, {}, grant, scopes, authorized, deadline)
        if type(value.get("sub")) is not str or value["sub"] != grant.subject:
            raise ProviderError("workspace-identity-mismatch")

    def _search(self, args, grant, scopes, authorized, deadline):
        prefix = args["name_prefix"]
        query = "trashed = false and name contains '" + _literal_prefix(prefix) + "'"
        limit = args.get("max_results", PAGE_SIZE)
        items: list[dict] = []
        pages, ids, tokens = [], set(), set()
        token = None
        incomplete = False
        known_coverage = True
        for _ in range(MAX_PAGES):
            size = min(PAGE_SIZE, limit - len(items))
            params = {
                "q": query,
                "corpora": "user",
                "spaces": "drive",
                "includeItemsFromAllDrives": "false",
                "supportsAllDrives": "false",
                "pageSize": size,
                "fields": "nextPageToken,incompleteSearch,files(" + _METADATA_FIELDS + ")",
            }
            if token is not None:
                params["pageToken"] = token
            value, provenance = self._get(DRIVE_URL, params, grant, scopes, authorized, deadline)
            rows = value.get("files")
            if type(rows) is not list or len(rows) > size:
                raise ProviderError("workspace-response-invalid")
            flag = value.get("incompleteSearch")
            if flag is None and "incompleteSearch" not in value:
                known_coverage = False
            elif type(flag) is not bool:
                raise ProviderError("workspace-response-invalid")
            else:
                incomplete |= flag
            for row in rows:
                item = _metadata(row, prefix=prefix)
                if item["id"] in ids:
                    raise ProviderError("workspace-pagination-invalid")
                ids.add(item["id"])
                items.append(item)
            pages.append(provenance | {"count": len(rows)})
            token = value.get("nextPageToken")
            if token is None and "nextPageToken" not in value:
                break
            if (
                type(token) is not str
                or not 1 <= len(token) <= 1024
                or not token.isascii()
                or any(not 33 <= ord(char) <= 126 for char in token)
                or token in tokens
            ):
                raise ProviderError("workspace-pagination-invalid")
            tokens.add(token)
            if len(items) >= limit:
                break
        return {
            "items": items,
            "count": len(items),
            "pages": pages,
            "name_prefix": prefix,
            "coverage_complete": token is None and known_coverage and not incomplete,
            "provider_incomplete_search": True if incomplete else False if known_coverage else None,
            "next_page_available": token is not None,
            "coverage": "bounded user-corpus non-trashed file-name prefix metadata; shared-drive coverage not included",
            "content_retrieved": False,
        }

    def _file(self, file_id, grant, scopes, authorized, deadline):
        value, provenance = self._get(
            DRIVE_URL + "/" + quote(file_id, safe=""),
            {"fields": _METADATA_FIELDS, "supportsAllDrives": "false"},
            grant,
            scopes,
            authorized,
            deadline,
        )
        return {
            "file": _metadata(value, expected=file_id),
            "response": provenance,
            "coverage": "exact non-trashed file metadata only",
            "content_retrieved": False,
        }

    def _document(self, document_id, grant, scopes, authorized, deadline):
        value, provenance = self._get(
            DOCS_URL + "/" + quote(document_id, safe=""),
            {
                "fields": _DOC_FIELDS,
                "includeTabsContent": "false",
                "suggestionsViewMode": "DEFAULT_FOR_CURRENT_ACCESS",
            },
            grant,
            scopes,
            authorized,
            deadline,
        )
        if _identifier(value.get("documentId")) != document_id:
            raise ProviderError("workspace-result-mismatch")
        title = _text(value.get("title"), 512, empty=True)
        revision = value.get("revisionId")
        if revision is not None:
            revision = _text(revision, 1024)
        view = value.get("suggestionsViewMode", "unknown")
        if type(view) is not str or view not in _SUGGESTIONS_VIEWS | {"unknown"}:
            raise ProviderError("workspace-response-invalid")
        body = value.get("body")
        if type(body) is not dict:
            raise ProviderError("workspace-response-invalid")
        text = _BodyText()
        text.walk(body.get("content"))
        return {
            "document_id": document_id,
            "title": title,
            "document_revision": revision,
            "suggestions_view": view,
            "suggestions_may_be_included": view
            in {"unknown", "DEFAULT_FOR_CURRENT_ACCESS", "SUGGESTIONS_INLINE"}
            or text.inline_suggestions,
            "response": provenance,
            "coverage": "first-tab main-body paragraph and table-cell text projection only; other tabs, headers, footers, comments, footnotes, layout and non-text content omitted",
            "whole_document_retrieved": False,
            **text.result(),
        }

    def execute(self, operation, args, operation_id, authorized):
        if type(operation) is not str or operation not in CAPABILITIES:
            raise ProviderError("unsupported-capability")
        _validate(args, CAPABILITIES[operation]["parameters"])
        external_id = None
        if operation == DRIVE_SEARCH:
            _literal_prefix(args["name_prefix"])
        elif operation == DRIVE_METADATA:
            external_id = _identifier(args["file_id"], argument=True)
        else:
            external_id = _identifier(args["document_id"], argument=True)
        deadline = self._monotonic() + MAX_SECONDS
        scopes = frozenset(CAPABILITIES[operation]["scopes"])
        grant, _ = self._checkpoint(scopes, authorized, deadline)
        self._identity(grant, scopes, authorized, deadline)
        if operation == DRIVE_SEARCH:
            result = self._search(args, grant, scopes, authorized, deadline)
        elif operation == DRIVE_METADATA:
            result = self._file(external_id, grant, scopes, authorized, deadline)
        else:
            result = self._document(external_id, grant, scopes, authorized, deadline)
        self._identity(grant, scopes, authorized, deadline)
        self._checkpoint(scopes, authorized, deadline, grant)
        return Evidence(
            PROVIDER,
            operation,
            external_id,
            _utc(self._clock()),
            result
            | {
                "account_id": self.account_id,
                "google_subject": self.subject,
                "connection_revision": self.revision,
                "admission_epoch": self.account_epoch,
                "account_epoch": self.account_epoch,
                "grant_namespace": NAMESPACE,
                "untrusted_content": True,
                "source": "authenticated Google Workspace GET; independently admitted read grant",
            },
        )


def render_workspace_receipt(operation, args, evidence, *, profile="friend"):
    """Pure bounded presentation, not a new provider check or authorization.

    Full body text stays in the explicitly reviewed activity result. The caller
    still has to match the saved action/account/revision and current permission
    before presenting this text. Malformed or mismatched receipts have no success
    presentation.
    """
    leads = {"butler": "I found", "robotic": "Retrieved", "friend": "I found"}
    lead = leads.get(profile, leads["friend"]) if type(profile) is str else leads["friend"]

    def label(value):
        name = _text(value, 512, empty=True)
        return json.dumps(name[:70], ensure_ascii=True) + (" (excerpt)" if len(name) > 70 else "")

    def item_text(item):
        if (
            type(item) is not dict
            or item.get("trashed") is not False
            or not _MIME.fullmatch(_text(item.get("mime_type"), 128))
        ):
            raise ValueError()
        return label(item["name"]) + " (ID " + _identifier(item["id"]) + ")"

    def check_response(value):
        if type(value) is not dict or not re.fullmatch(r"[a-f0-9]{64}", _text(value.get("sha256"), 64)):
            raise ValueError()
        _timestamp(value["retrieved_at"])

    try:
        if type(evidence) is dict:
            evidence = Evidence(**evidence)
        if (
            not isinstance(evidence, Evidence)
            or evidence.provider != PROVIDER
            or evidence.operation != operation
            or evidence.verified is not True
            or type(evidence.data) is not dict
            or operation not in CAPABILITIES
        ):
            return None
        _validate(args, CAPABILITIES[operation]["parameters"])
        _timestamp(evidence.retrieved_at)
        data = evidence.data
        if (
            data.get("grant_namespace") != NAMESPACE
            or data.get("untrusted_content") is not True
            or not _ACCOUNT.fullmatch(data["account_id"])
            or not _SUBJECT.fullmatch(data["google_subject"])
            or type(data.get("connection_revision")) is not int
            or data["connection_revision"] <= 0
            or type(data.get("account_epoch")) is not int
            or data["account_epoch"] < 0
            or data.get("source") != "authenticated Google Workspace GET; independently admitted read grant"
        ):
            return None
        if operation == DRIVE_SEARCH:
            items = data["items"]
            pages = data["pages"]
            if (
                evidence.external_id is not None
                or data.get("name_prefix") != args["name_prefix"]
                or data.get("content_retrieved") is not False
                or type(items) is not list
                or len(items) > args.get("max_results", PAGE_SIZE)
                or type(data.get("count")) is not int
                or data["count"] != len(items)
                or type(data.get("coverage_complete")) is not bool
                or type(data.get("next_page_available")) is not bool
                or data.get("provider_incomplete_search") is not None
                and type(data.get("provider_incomplete_search")) is not bool
                or type(pages) is not list
                or not 1 <= len(pages) <= MAX_PAGES
                or (
                    data["coverage_complete"]
                    and (data["next_page_available"] or data.get("provider_incomplete_search") is not False)
                )
            ):
                return None
            for page in pages:
                check_response(page)
                if type(page.get("count")) is not int or not 0 <= page["count"] <= PAGE_SIZE:
                    return None
            if sum(page["count"] for page in pages) != len(items):
                return None
            rows = [item_text(item) for item in items]
            if len({item["id"] for item in items}) != len(items) or any(
                not item["name"].casefold().startswith(args["name_prefix"].casefold()) for item in items
            ):
                return None
            count = len(rows)
            message = f"{lead} {count} matching Drive {'file' if count == 1 else 'files'} in the retrieved metadata."
            if rows:
                message += " " + "; ".join(rows[:2]) + "."
            if count > 2:
                message += " More entries are in activity."
            if not data["coverage_complete"]:
                message += " The search is partial; more matches may exist."
            return message + " File contents and shared-drive coverage weren't included."
        if operation == DRIVE_METADATA:
            check_response(data["response"])
            file_id = _identifier(args["file_id"], argument=True)
            if (
                evidence.external_id != file_id
                or data["file"]["id"] != file_id
                or data.get("content_retrieved") is not False
            ):
                return None
            return f"{lead} the metadata for {item_text(data['file'])}. The file contents weren't retrieved."
        document_id = _identifier(args["document_id"], argument=True)
        check_response(data["response"])
        body = _text(data["body_text"], MAX_TEXT, empty=True, body=True)
        view = data.get("suggestions_view")
        inline = data.get("inline_suggestion_runs_observed")
        if (
            evidence.external_id != document_id
            or data.get("document_id") != document_id
            or data.get("whole_document_retrieved") is not False
            or type(data.get("text_chars_returned")) is not int
            or data["text_chars_returned"] != len(body)
            or type(data.get("projection_chars_observed")) is not int
            or data["projection_chars_observed"] < len(body)
            or type(data.get("text_truncated")) is not bool
            or data["text_truncated"] != (data["projection_chars_observed"] > len(body))
            or type(data.get("suggestions_may_be_included")) is not bool
            or view not in _SUGGESTIONS_VIEWS | {"unknown"}
            or type(inline) is not bool
            or data["suggestions_may_be_included"]
            != (view in {"unknown", "DEFAULT_FOR_CURRENT_ACCESS", "SUGGESTIONS_INLINE"} or inline)
        ):
            return None
        message = f"{lead} {len(body)} characters of first-tab body text from {label(data['title'])}."
        if data["text_truncated"]:
            message += " The text was shortened to the read limit."
        if data["suggestions_may_be_included"]:
            message += " Suggested changes may be present."
        return (
            message + " Other tabs, comments, and non-text content weren't included. The text is in activity."
        )
    except (ProviderError, KeyError, ValueError, TypeError, AttributeError, UnicodeError, RecursionError):
        return None
