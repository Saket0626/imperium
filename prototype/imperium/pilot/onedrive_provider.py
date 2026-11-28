"""Independent Graph OneDrive metadata reads for one pre-existing exact owned drive."""

from dataclasses import dataclass, field
from hashlib import sha256
import json
import math
import re
import time
from urllib.parse import quote

import requests

from .contracts import Evidence, ProviderError
from .google import _schema, _string, _validate, _unique_json_object, _reject_json_constant
from . import microsoft_todo_provider as graph


NAMESPACE = "onedrive-read"
PROVIDER = "onedrive"
API = "https://graph.microsoft.com/v1.0"
ITEM_GET = "onedrive.item.get"
FOLDER_LIST = "onedrive.folder.list"
SCOPES = frozenset({"User.Read", "Files.Read"})
PERSONAL_TENANT = graph.PERSONAL_TENANT
SOURCE = "authenticated Microsoft Graph v1.0 delegated OneDrive metadata GET; independently admitted exact owned drive and item"
MAX_ITEMS = 20
MAX_RESULTS = 25
DEFAULT_RESULTS = 10
MAX_RESPONSE = 262144
MAX_SECONDS = 45.0
MAX_ID = 512
MAX_TOKEN = graph.MAX_TOKEN
MAX_NAME = 4096
PREVIEW = 512
_ACCOUNT = re.compile(r"[A-Za-z0-9_-]{1,128}\Z", re.ASCII)
_ID_PATTERN = r"[A-Za-z0-9_!-]{1,512}"
_ID = re.compile(_ID_PATTERN + r"\Z", re.ASCII)
_TOKEN = graph._TOKEN
_GUID = graph._GUID
_DRIVE_FIELDS = "id,driveType,owner"
ITEM_FIELDS = "id,name,size,lastModifiedDateTime,parentReference,folder,file,remoteItem,package,deleted,root"
DRIVE_FIELDS = _DRIVE_FIELDS
_ID_SCHEMA = _string(MAX_ID, pattern="^" + _ID_PATTERN + "$")
CAPABILITIES = {
    ITEM_GET: {
        "description": "Read metadata only of one exact admitted file or folder in an independently admitted existing owned OneDrive drive. No download, path lookup or mutation.",
        "mutation": False,
        "scopes": sorted(SCOPES),
        "parameters": _schema({"item_id": _ID_SCHEMA}, ["item_id"]),
    },
    FOLDER_LIST: {
        "description": "Read one bounded first page of immediate file/folder metadata from an exact admitted OneDrive folder. No contents, remote items, links, traversal or writes.",
        "mutation": False,
        "scopes": sorted(SCOPES),
        "parameters": _schema(
            {"item_id": _ID_SCHEMA, "max_results": {"type": "integer", "minimum": 1, "maximum": MAX_RESULTS}},
            ["item_id"],
        ),
    },
}


def principal_id(value):
    try:
        return graph.principal_id(value)
    except ProviderError:
        raise ProviderError("onedrive-identity-invalid") from None


def opaque_id(value, *, argument=False):
    if (
        type(value) is not str
        or not _ID.fullmatch(value)
        or value.casefold()
        in {"root", "me", "drive", "items", "children", "special", "content", "sharedwithme", "recent"}
    ):
        raise ProviderError("invalid-arguments" if argument else "onedrive-id-invalid")
    return value


@dataclass(frozen=True)
class ItemBinding:
    item_id: str
    kind: str


def admitted_items(rows):
    if type(rows) is not tuple or not 1 <= len(rows) <= MAX_ITEMS:
        raise ProviderError("onedrive-admission-invalid")
    selected = {}
    for row in rows:
        if type(row) is not ItemBinding or row.kind not in ("file", "folder"):
            raise ProviderError("onedrive-admission-invalid")
        identifier = opaque_id(row.item_id)
        if identifier in selected:
            raise ProviderError("onedrive-admission-invalid")
        selected[identifier] = row.kind
    return selected


@dataclass(frozen=True)
class OneDriveGrant:
    namespace: str
    account_id: str
    subject: str
    tenant_id: str
    drive_id: str
    revision: int
    account_epoch: int
    scopes: frozenset[str]
    items: tuple[ItemBinding, ...]
    access_token: str = field(repr=False)
    expires_at: float = 0.0


def canonical_arguments(operation, args):
    if type(operation) is not str or operation not in CAPABILITIES:
        raise ProviderError("unsupported-capability")
    _validate(args, CAPABILITIES[operation]["parameters"])
    result = {"item_id": opaque_id(args["item_id"], argument=True)}
    if operation == FOLDER_LIST:
        count = args.get("max_results", DEFAULT_RESULTS)
        if type(count) is not int or not 1 <= count <= MAX_RESULTS:
            raise ProviderError("invalid-arguments")
        result["max_results"] = count
    return result


def _text(value, limit, *, empty=False):
    try:
        return graph._text(value, limit, empty=empty)
    except ProviderError:
        raise ProviderError("onedrive-response-invalid") from None


def _timestamp(value):
    try:
        return graph._timestamp(value)
    except ProviderError:
        raise ProviderError("onedrive-response-invalid") from None


def _utc(now):
    try:
        return graph._utc(now)
    except ProviderError:
        raise ProviderError("onedrive-clock-unavailable") from None


def _integer(value, maximum):
    if type(value) is not int or not 0 <= value <= maximum:
        raise ProviderError("onedrive-response-invalid")
    return value


def _annotation(value):
    if "@odata.context" in value:
        _text(value["@odata.context"], 4096)
    if "@odata.etag" in value:
        _text(value["@odata.etag"], 512)


def _drive_type(tenant):
    return "personal" if tenant == PERSONAL_TENANT else "business"


def _drive(value, drive_id, subject, tenant):
    if (
        type(value) is not dict
        or not {"id", "driveType", "owner"} <= set(value)
        or set(value) - {"id", "driveType", "owner", "@odata.context", "@odata.type"}
        or value.get("@odata.type", "#microsoft.graph.drive") != "#microsoft.graph.drive"
        or opaque_id(value["id"]) != drive_id
        or value["driveType"] != _drive_type(tenant)
    ):
        raise ProviderError("onedrive-owned-drive-mismatch")
    _annotation(value)
    owner = value["owner"]
    if (
        type(owner) is not dict
        or set(owner) - {"user", "@odata.type"}
        or "user" not in owner
        or owner.get("@odata.type", "#microsoft.graph.identitySet") != "#microsoft.graph.identitySet"
        or type(owner["user"]) is not dict
        or not {"id"} <= set(owner["user"])
        or set(owner["user"]) - {"id", "displayName", "@odata.type"}
        or owner["user"].get("@odata.type", "#microsoft.graph.identity") != "#microsoft.graph.identity"
        or principal_id(owner["user"]["id"]) != subject
    ):
        raise ProviderError("onedrive-owned-drive-mismatch")
    if "displayName" in owner["user"]:
        _text(owner["user"]["displayName"], 4096, empty=True)
    return {"drive_id": drive_id, "drive_type": value["driveType"], "owner_subject": subject}


def _parent(value, drive_id, tenant):
    required = {"driveId", "id"}
    allowed = required | {"driveType", "name", "path", "siteId", "sharepointIds", "@odata.type", "shareId"}
    if (
        type(value) is not dict
        or not required <= set(value)
        or set(value) - allowed
        or value.get("@odata.type", "#microsoft.graph.itemReference") != "#microsoft.graph.itemReference"
        or opaque_id(value["driveId"]) != drive_id
        or value.get("driveType", _drive_type(tenant)) != _drive_type(tenant)
        or value.get("shareId") is not None
    ):
        raise ProviderError("onedrive-item-membership-mismatch")
    for key in ("name", "path", "siteId"):
        if key in value and value[key] is not None:
            _text(value[key], 8192, empty=True)
    if "sharepointIds" in value and value["sharepointIds"] is not None:
        row = value["sharepointIds"]
        if type(row) is not dict or set(row) - {
            "listId",
            "listItemId",
            "listItemUniqueId",
            "siteId",
            "siteUrl",
            "tenantId",
            "webId",
            "@odata.type",
        }:
            raise ProviderError("onedrive-item-membership-mismatch")
        for key, text in row.items():
            if text is not None:
                _text(text, 8192, empty=True)
    return opaque_id(value["id"])


def _file(value):
    # The file facet may include provider-derived content hashes. Validate shape
    # transiently, but never release MIME/hash data or request the file bytes.
    if (
        type(value) is not dict
        or set(value) - {"mimeType", "hashes", "@odata.type"}
        or value.get("@odata.type", "#microsoft.graph.file") != "#microsoft.graph.file"
    ):
        raise ProviderError("onedrive-item-kind-mismatch")
    if value.get("mimeType") is not None:
        _text(value["mimeType"], 256)
    hashes = value.get("hashes")
    if hashes is not None:
        if type(hashes) is not dict or set(hashes) - {
            "crc32Hash",
            "quickXorHash",
            "sha1Hash",
            "sha256Hash",
            "@odata.type",
        }:
            raise ProviderError("onedrive-item-kind-mismatch")
        for item in hashes.values():
            if item is not None:
                _text(item, 512)


def _folder(value):
    if (
        type(value) is not dict
        or not {"childCount"} <= set(value)
        or set(value) - {"childCount", "@odata.type"}
        or value.get("@odata.type", "#microsoft.graph.folder") != "#microsoft.graph.folder"
    ):
        raise ProviderError("onedrive-item-kind-mismatch")
    return _integer(value["childCount"], 2**31 - 1)


def _item(value, drive_id, tenant, *, selected=None, kind=None, parent=None):
    required = {"id", "name", "size", "lastModifiedDateTime", "parentReference"}
    allowed = required | {
        "folder",
        "file",
        "remoteItem",
        "package",
        "deleted",
        "root",
        "@odata.context",
        "@odata.type",
        "@odata.etag",
    }
    if (
        type(value) is not dict
        or not required <= set(value)
        or set(value) - allowed
        or value.get("@odata.type", "#microsoft.graph.driveItem") != "#microsoft.graph.driveItem"
        or any(value.get(key) is not None for key in ("remoteItem", "package", "deleted", "root"))
    ):
        raise ProviderError("onedrive-item-mismatch")
    _annotation(value)
    identifier = opaque_id(value["id"])
    parent_id = _parent(value["parentReference"], drive_id, tenant)
    if (
        identifier == parent_id
        or (selected is not None and identifier != selected)
        or (parent is not None and parent_id != parent)
    ):
        raise ProviderError("onedrive-item-membership-mismatch")
    folder, file = value.get("folder"), value.get("file")
    if folder is not None and file is None:
        actual_kind = "folder"
        count = _folder(folder)
    elif folder is None and file is not None:
        actual_kind = "file"
        _file(file)
        count = None
    else:
        raise ProviderError("onedrive-item-kind-mismatch")
    if kind is not None and actual_kind != kind:
        raise ProviderError("onedrive-item-kind-mismatch")
    return {
        "item_id": identifier,
        "drive_id": drive_id,
        "kind": actual_kind,
        "name": _text(value["name"], MAX_NAME),
        "size_bytes": str(_integer(value["size"], 2**63 - 1)),
        "modified_at": _timestamp(value["lastModifiedDateTime"]),
        "child_count": count,
        "_parent_id": parent_id,
    }


def _project_item(item, *, include_parent=False):
    full = item["name"]
    result = {k: v for k, v in item.items() if k != "_parent_id"}
    result["name"] = {"text": full[:PREVIEW], "characters": len(full), "truncated": len(full) > PREVIEW}
    if include_parent:
        result["parent_item_id"] = item["_parent_id"]  # exact reviewed parent only
    return result


def _coverage(continuation):
    return {
        "scope": "immediate-visible-file-folder-metadata-in-exact-folder",
        "pages": 1,
        "order": "provider-returned",
        "continuation_reported": continuation,
        "atomic_snapshot": False,
        "includes_contents": False,
        "includes_remote_items": False,
        "includes_links": False,
        "recursive": False,
        "total_verified": False,
    }


def _page(value, selected, drive_id, tenant, limit):
    if (
        type(value) is not dict
        or "value" not in value
        or set(value) - {"value", "@odata.context", "@odata.nextLink"}
    ):
        raise ProviderError("onedrive-page-mismatch")
    _annotation(value)
    rows = value["value"]
    if type(rows) is not list or len(rows) > limit:
        raise ProviderError("onedrive-response-limit")
    continuation = "@odata.nextLink" in value
    if continuation:
        _text(value["@odata.nextLink"], 8192)
    children = [
        _project_item(_item(row, drive_id, tenant, parent=selected), include_parent=True) for row in rows
    ]
    if len({row["item_id"] for row in children}) != len(children):
        raise ProviderError("onedrive-page-mismatch")
    return {
        "items": children,
        "item_count": len(children),
        "coverage": _coverage(continuation),
        "complete": False,
        "partial_reason": "additional-page-reported" if continuation else "bounded-metadata-only",
    }


class OneDriveConnector:
    """Fixed Graph delegated metadata reads in one exact pre-existing owned drive."""

    def __init__(
        self,
        account_id,
        subject,
        tenant_id,
        drive_id,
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
            or principal_id(subject) != subject
            or principal_id(tenant_id) != tenant_id
            or opaque_id(drive_id) != drive_id
            or type(revision) is not int
            or revision <= 0
            or type(account_epoch) is not int
            or account_epoch < 0
            or not all(callable(value) for value in (load_grant, clock, monotonic))
        ):
            raise ProviderError("onedrive-connection-invalid")
        self.account_id, self.subject, self.tenant_id = account_id, subject, tenant_id
        self.drive_id = drive_id
        self.revision, self.account_epoch = revision, account_epoch
        self._load, self._clock, self._monotonic = load_grant, clock, monotonic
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
            raise ProviderError("onedrive-read-deadline")
        return remaining

    def _checkpoint(self, selected, authorized, deadline, expected=None):
        def allowed():
            try:
                return not self._closed and authorized() is True
            except Exception:
                return False

        self._remaining(deadline)
        if not allowed():
            raise ProviderError("permission-revoked")
        try:
            grant = self._load(self.account_id)
        except Exception:
            raise ProviderError("onedrive-connection-unavailable") from None
        if (
            type(grant) is not OneDriveGrant
            or grant.namespace != NAMESPACE
            or grant.account_id != self.account_id
            or grant.subject != self.subject
            or grant.tenant_id != self.tenant_id
            or grant.drive_id != self.drive_id
            or type(grant.revision) is not int
            or grant.revision != self.revision
            or type(grant.account_epoch) is not int
            or grant.account_epoch != self.account_epoch
            or (expected is not None and grant != expected)
        ):
            raise ProviderError("onedrive-connection-changed")
        if type(grant.scopes) is not frozenset or grant.scopes != SCOPES:
            raise ProviderError("onedrive-scope-missing-or-unapproved")
        if selected not in admitted_items(grant.items):
            raise ProviderError("onedrive-item-not-admitted")
        if (
            type(grant.access_token) is not str
            or not 8 <= len(grant.access_token) <= MAX_TOKEN
            or not _TOKEN.fullmatch(grant.access_token)
        ):
            raise ProviderError("onedrive-credential-invalid")
        now = self._clock()
        if (
            type(now) not in (int, float)
            or not math.isfinite(now)
            or type(grant.expires_at) not in (int, float)
            or not now < grant.expires_at <= 253402300799
            or not math.isfinite(grant.expires_at)
        ):
            raise ProviderError("onedrive-reconnect-required")
        if not allowed():
            raise ProviderError("permission-revoked")
        return grant, self._remaining(deadline)

    def _get(self, kind, selected, grant, authorized, deadline, *, limit=None):
        _, remaining = self._checkpoint(selected, authorized, deadline, grant)
        segment = quote(opaque_id(selected, argument=True), safe="")
        if kind == "me" and limit is None:
            url, params = API + "/me", {"$select": "id"}
        elif kind == "organization" and limit is None and grant.tenant_id != PERSONAL_TENANT:
            url, params = API + "/organization", {"$select": "id"}
        elif kind == "drive" and limit is None:
            url, params = API + "/drives/" + quote(grant.drive_id, safe=""), {"$select": DRIVE_FIELDS}
        elif kind == "item" and limit is None:
            url, params = (
                API + "/drives/" + quote(grant.drive_id, safe="") + "/items/" + segment,
                {"$select": ITEM_FIELDS},
            )
        elif kind == "children" and type(limit) is int and 1 <= limit <= MAX_RESULTS:
            url, params = (
                API + "/drives/" + quote(grant.drive_id, safe="") + "/items/" + segment + "/children",
                {"$select": ITEM_FIELDS, "$top": str(limit)},
            )
        else:
            raise ProviderError("onedrive-unsupported-read")
        headers = {
            "Authorization": "Bearer " + grant.access_token,
            "Accept": "application/json",
            "Accept-Encoding": "identity",
        }
        response = None
        try:
            if isinstance(self._session, requests.Session):
                self._session.cookies.clear()
            response = self._session.request(
                "GET",
                url,
                params=params,
                headers=headers,
                timeout=(min(5.0, remaining), min(12.0, remaining)),
                allow_redirects=False,
                stream=True,
            )
            status = response.status_code
            if type(status) is not int or status != 200:
                code = (
                    {
                        401: "onedrive-reconnect-required",
                        403: "onedrive-access-denied",
                        404: "onedrive-resource-unavailable",
                        410: "onedrive-resource-unavailable",
                        429: "onedrive-rate-limited",
                    }.get(status, "onedrive-http-error")
                    if type(status) is int
                    else "onedrive-http-error"
                )
                raise ProviderError(code)
            if response.headers.get("Content-Type", "").split(";", 1)[
                0
            ].strip().lower() != "application/json" or response.headers.get("Content-Encoding") not in (
                None,
                "identity",
            ):
                raise ProviderError("onedrive-response-invalid")
            chunks, size = [], 0
            for chunk in response.iter_content(16384):
                self._checkpoint(selected, authorized, deadline, grant)
                if type(chunk) is not bytes:
                    raise ProviderError("onedrive-response-invalid")
                size += len(chunk)
                if size > MAX_RESPONSE:
                    raise ProviderError("onedrive-response-limit")
                chunks.append(chunk)
            raw = b"".join(chunks)
            value = json.loads(
                raw.decode("utf-8"),
                object_pairs_hook=_unique_json_object,
                parse_constant=_reject_json_constant,
            )
            if type(value) is not dict or "error" in value:
                raise ProviderError("onedrive-response-invalid")
            proof = {"sha256": sha256(raw).hexdigest(), "retrieved_at": _utc(self._clock())}
            request_id = response.headers.get("request-id")
            if (
                type(request_id) is str
                and _GUID.fullmatch(request_id)
                and request_id.replace("-", "") != "0" * 32
            ):
                proof["request_id"] = request_id.lower()
        except requests.RequestException:
            raise ProviderError("onedrive-network-error") from None
        except (ValueError, TypeError, AttributeError, UnicodeError, RecursionError, OverflowError):
            raise ProviderError("onedrive-response-invalid") from None
        finally:
            if response is not None:
                try:
                    response.close()
                except Exception:
                    pass
        self._checkpoint(selected, authorized, deadline, grant)
        return value, proof

    def _identity(self, selected, grant, authorized, deadline):
        user, me = self._get("me", selected, grant, authorized, deadline)
        if set(user) - {"id", "@odata.context"} or principal_id(user.get("id")) != grant.subject:
            raise ProviderError("onedrive-identity-mismatch")
        _annotation(user)
        organization = None
        if grant.tenant_id != PERSONAL_TENANT:
            value, organization = self._get("organization", selected, grant, authorized, deadline)
            rows = value.get("value")
            if (
                set(value) - {"value", "@odata.context"}
                or type(rows) is not list
                or len(rows) != 1
                or type(rows[0]) is not dict
                or set(rows[0]) != {"id"}
                or principal_id(rows[0]["id"]) != grant.tenant_id
            ):
                raise ProviderError("onedrive-tenant-mismatch")
            _annotation(value)
        return {"me": me, "organization": organization}

    def execute(self, operation, args, operation_id, authorized):
        parsed = canonical_arguments(operation, args)
        selected = parsed["item_id"]
        deadline = self._monotonic() + MAX_SECONDS
        grant, _ = self._checkpoint(selected, authorized, deadline)
        kind = admitted_items(grant.items)[selected]
        if operation == FOLDER_LIST and kind != "folder":
            raise ProviderError("onedrive-folder-not-admitted")
        identity_before = self._identity(selected, grant, authorized, deadline)
        drive_before_value, drive_before = self._get("drive", selected, grant, authorized, deadline)
        drive = _drive(drive_before_value, grant.drive_id, grant.subject, grant.tenant_id)
        before_value, before_proof = self._get("item", selected, grant, authorized, deadline)
        before = _item(before_value, grant.drive_id, grant.tenant_id, selected=selected, kind=kind)
        result = {
            "drive": drive,
            "drive_before_response": drive_before,
            "item": _project_item(before),
            "item_before_response": before_proof,
            "children_retrieved": False,
        }
        if operation == FOLDER_LIST:
            limit = parsed["max_results"]
            value, page_proof = self._get("children", selected, grant, authorized, deadline, limit=limit)
            page = _page(value, selected, grant.drive_id, grant.tenant_id, limit)
            after_value, after_proof = self._get("item", selected, grant, authorized, deadline)
            after = _item(after_value, grant.drive_id, grant.tenant_id, selected=selected, kind=kind)
            if after != before:
                raise ProviderError("onedrive-item-changed")
            result |= page | {
                "max_results": limit,
                "page_response": page_proof,
                "item_after": _project_item(after),
                "item_after_response": after_proof,
                "children_retrieved": True,
            }
        drive_after_value, drive_after = self._get("drive", selected, grant, authorized, deadline)
        if _drive(drive_after_value, grant.drive_id, grant.subject, grant.tenant_id) != drive:
            raise ProviderError("onedrive-owned-drive-mismatch")
        identity_after = self._identity(selected, grant, authorized, deadline)
        self._checkpoint(selected, authorized, deadline, grant)
        return Evidence(
            PROVIDER,
            operation,
            selected,
            _utc(self._clock()),
            result
            | {
                "item_id": selected,
                "drive_id": grant.drive_id,
                "account_id": self.account_id,
                "microsoft_subject": self.subject,
                "microsoft_tenant_id": self.tenant_id,
                "tenant_verification": "personal-tenant-attestation-and-me"
                if self.tenant_id == PERSONAL_TENANT
                else "organization-id-bracketed",
                "grant_namespace": NAMESPACE,
                "connection_revision": self.revision,
                "admission_epoch": self.account_epoch,
                "account_epoch": self.account_epoch,
                "source": SOURCE,
                "untrusted_content": True,
                "identity_before": identity_before,
                "identity_after": identity_after,
                "drive_after_response": drive_after,
                "contents_retrieved": False,
                "remote_items_retrieved": False,
                "download_links_retrieved": False,
                "recipient_authorized": False,
                "auto_import": False,
            },
        )


def _proof(value):
    try:
        graph._check_source(value)
    except (ProviderError, ValueError, KeyError, TypeError, AttributeError, OverflowError):
        raise ValueError() from None


def _check_identity(value, tenant):
    if type(value) is not dict or set(value) != {"me", "organization"}:
        raise ValueError()
    _proof(value["me"])
    if tenant == PERSONAL_TENANT:
        if value["organization"] is not None:
            raise ValueError()
    else:
        _proof(value["organization"])


def _check_projection(value, drive_id, *, selected=None, parent=None):
    expected = {"item_id", "drive_id", "kind", "name", "size_bytes", "modified_at", "child_count"}
    if parent is not None:
        expected.add("parent_item_id")
    if type(value) is not dict or set(value) != expected or value["drive_id"] != drive_id:
        raise ValueError()
    identifier = opaque_id(value["item_id"])
    if selected is not None and identifier != selected:
        raise ValueError()
    if parent is not None and (value["parent_item_id"] != parent or identifier == parent):
        raise ValueError()
    if value["kind"] == "file":
        if value["child_count"] is not None:
            raise ValueError()
    elif value["kind"] == "folder":
        _integer(value["child_count"], 2**31 - 1)
    else:
        raise ValueError()
    size = value["size_bytes"]
    if type(size) is not str or not re.fullmatch(r"(?:0|[1-9][0-9]{0,18})", size, re.ASCII):
        raise ValueError()
    _integer(int(size), 2**63 - 1)
    _timestamp(value["modified_at"])
    label = value["name"]
    if (
        type(label) is not dict
        or set(label) != {"text", "characters", "truncated"}
        or type(label["characters"]) is not int
        or not 1 <= label["characters"] <= MAX_NAME
        or type(label["truncated"]) is not bool
        or label["truncated"] != (label["characters"] > PREVIEW)
        or type(label["text"]) is not str
        or len(label["text"]) != min(PREVIEW, label["characters"])
    ):
        raise ValueError()
    _text(label["text"], PREVIEW, empty=label["truncated"])


def _receipt_counts(operation, args, data):
    parsed = canonical_arguments(operation, args)
    selected = parsed["item_id"]
    required = {
        "item_id",
        "drive_id",
        "account_id",
        "microsoft_subject",
        "microsoft_tenant_id",
        "tenant_verification",
        "grant_namespace",
        "connection_revision",
        "admission_epoch",
        "account_epoch",
        "source",
        "untrusted_content",
        "identity_before",
        "identity_after",
        "drive",
        "drive_before_response",
        "drive_after_response",
        "item",
        "item_before_response",
        "children_retrieved",
        "contents_retrieved",
        "remote_items_retrieved",
        "download_links_retrieved",
        "recipient_authorized",
        "auto_import",
    }
    if operation == FOLDER_LIST:
        required |= {
            "items",
            "item_count",
            "coverage",
            "complete",
            "partial_reason",
            "max_results",
            "item_after",
            "page_response",
            "item_after_response",
        }
    if (
        type(data) is not dict
        or not required <= set(data)
        or set(data) - (required | {"task_epoch"})
        or ("task_epoch" in data and (type(data["task_epoch"]) is not int or data["task_epoch"] < 0))
        or data["item_id"] != selected
        or opaque_id(data["drive_id"]) != data["drive_id"]
        or type(data["account_id"]) is not str
        or not _ACCOUNT.fullmatch(data["account_id"])
        or principal_id(data["microsoft_subject"]) != data["microsoft_subject"]
        or principal_id(data["microsoft_tenant_id"]) != data["microsoft_tenant_id"]
        or data["tenant_verification"]
        != (
            "personal-tenant-attestation-and-me"
            if data["microsoft_tenant_id"] == PERSONAL_TENANT
            else "organization-id-bracketed"
        )
        or data["grant_namespace"] != NAMESPACE
        or type(data["connection_revision"]) is not int
        or data["connection_revision"] <= 0
        or type(data["admission_epoch"]) is not int
        or data["admission_epoch"] < 0
        or type(data["account_epoch"]) is not int
        or data["account_epoch"] != data["admission_epoch"]
        or data["source"] != SOURCE
        or data["untrusted_content"] is not True
        or data["children_retrieved"] is not (operation == FOLDER_LIST)
        or any(
            data[key] is not False
            for key in (
                "contents_retrieved",
                "remote_items_retrieved",
                "download_links_retrieved",
                "recipient_authorized",
                "auto_import",
            )
        )
        or data["drive"]
        != {
            "drive_id": data["drive_id"],
            "drive_type": _drive_type(data["microsoft_tenant_id"]),
            "owner_subject": data["microsoft_subject"],
        }
    ):
        raise ValueError()
    _check_identity(data["identity_before"], data["microsoft_tenant_id"])
    _check_identity(data["identity_after"], data["microsoft_tenant_id"])
    for key in ("drive_before_response", "drive_after_response", "item_before_response"):
        _proof(data[key])
    _check_projection(data["item"], data["drive_id"], selected=selected)
    if operation == ITEM_GET:
        return 0, False
    _proof(data["page_response"])
    _proof(data["item_after_response"])
    _check_projection(data["item_after"], data["drive_id"], selected=selected)
    if data["item"]["kind"] != "folder" or data["item_after"] != data["item"]:
        raise ValueError()
    rows, coverage = data["items"], data["coverage"]
    if (
        type(data["max_results"]) is not int
        or data["max_results"] != parsed["max_results"]
        or type(rows) is not list
        or len(rows) > parsed["max_results"]
        or type(data["item_count"]) is not int
        or data["item_count"] != len(rows)
        or type(coverage) is not dict
        or type(coverage.get("continuation_reported")) is not bool
        or coverage != _coverage(coverage["continuation_reported"])
        or type(coverage.get("pages")) is not int
        or any(type(coverage.get(k)) is not bool for k, v in _coverage(False).items() if type(v) is bool)
        or data["complete"] is not False
        or data["partial_reason"]
        != ("additional-page-reported" if coverage["continuation_reported"] else "bounded-metadata-only")
    ):
        raise ValueError()
    for row in rows:
        _check_projection(row, data["drive_id"], parent=selected)
    if len({row["item_id"] for row in rows}) != len(rows):
        raise ValueError()
    return len(rows), coverage["continuation_reported"]


def render_onedrive_receipt(operation, args, evidence, *, profile="friend"):
    try:
        if type(evidence) is dict:
            if set(evidence) != {"provider", "operation", "external_id", "retrieved_at", "data", "verified"}:
                return None
            evidence = Evidence(**evidence)
        if (
            type(evidence) is not Evidence
            or evidence.provider != PROVIDER
            or evidence.operation != operation
            or evidence.external_id != canonical_arguments(operation, args)["item_id"]
            or evidence.verified is not True
        ):
            return None
        _timestamp(evidence.retrieved_at)
        count, continuation = _receipt_counts(operation, args, evidence.data)
        if operation == ITEM_GET:
            return "I checked that OneDrive item's metadata. Details are in activity."
        lead = "Retrieved" if profile == "robotic" else "I retrieved"
        return (
            f"{lead} metadata for {count} OneDrive item"
            + ("" if count == 1 else "s")
            + " from the bounded first page. "
            + (
                "OneDrive reported another page; this is a partial result."
                if continuation
                else "OneDrive reported no additional page for this read."
            )
            + " This isn't a complete folder inventory. Details are in activity."
        )
    except (ProviderError, ValueError, KeyError, TypeError, AttributeError, OverflowError):
        return None
