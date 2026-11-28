"""Microsoft Graph delegated basic mail reads for independently admitted folders.

No message bodies, previews, attachments, recipient lists, mailbox-wide search,
writes, refresh, contact import or continuation traversal. Returned header
metadata is untrusted literal data, never sender identity or recipient authority.
"""

from dataclasses import dataclass, field
from datetime import datetime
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


NAMESPACE = "outlook-mail-read"
PROVIDER = "outlook-mail"
API = "https://graph.microsoft.com/v1.0"
FOLDER_GET = "outlook.folder.get"
MESSAGES_LIST = "outlook.messages.list"
USER_READ = "User.Read"
MAIL_READ_BASIC = "Mail.ReadBasic"
SCOPES = frozenset({USER_READ, MAIL_READ_BASIC})
PERSONAL_TENANT = graph.PERSONAL_TENANT
SOURCE = "authenticated Microsoft Graph v1.0 delegated basic-mail GET; independently admitted exact folder"
MAX_FOLDERS = 20
MAX_RESULTS = 10
DEFAULT_RESULTS = 5
MAX_RESPONSE = 131072
MAX_SECONDS = 45.0
MAX_ID = graph.MAX_ID
MAX_TOKEN = graph.MAX_TOKEN
MAX_SUBJECT = 4096
SUBJECT_PREVIEW = 512
_ACCOUNT = re.compile(r"[A-Za-z0-9_-]{1,128}\Z")
_RECEIVED = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.([0-9]{1,9}))?(?:Z|[+-][0-9]{2}:[0-9]{2})\Z"
)
_TOKEN = graph._TOKEN
_GUID = graph._GUID
_ALIASES = frozenset(
    {
        "archive",
        "clutter",
        "conflicts",
        "conversationhistory",
        "deleteditems",
        "drafts",
        "inbox",
        "junkemail",
        "localfailures",
        "msgfolderroot",
        "outbox",
        "recoverableitemsdeletions",
        "scheduled",
        "searchfolders",
        "sentitems",
        "serverfailures",
        "syncissues",
    }
)
FOLDER_FIELDS = "id,displayName,parentFolderId,childFolderCount,unreadItemCount,totalItemCount,isHidden"
MESSAGE_FIELDS = "id,parentFolderId,subject,from,receivedDateTime,isRead,isDraft"
MESSAGE_ORDER = "receivedDateTime desc"
IMMUTABLE_PREFERENCE = 'IdType="ImmutableId"'
_FOLDER_KEYS = frozenset(FOLDER_FIELDS.split(","))
_MESSAGE_KEYS = frozenset(MESSAGE_FIELDS.split(","))
_ID_SCHEMA = _string(MAX_ID, pattern=r"^[A-Za-z0-9_+/-]{1,510}={0,2}$")

CAPABILITIES = {
    FOLDER_GET: {
        "description": "Read metadata/counts of one exact admitted visible Outlook Mail folder, not all mail or message content.",
        "mutation": False,
        "scopes": sorted(SCOPES),
        "parameters": _schema({"folder_id": _ID_SCHEMA}, ["folder_id"]),
    },
    MESSAGES_LIST: {
        "description": "Read one bounded first page of basic message metadata from one exact admitted Outlook Mail folder. No body, preview, attachments, recipient lists, search or writes.",
        "mutation": False,
        "scopes": sorted(SCOPES),
        "parameters": _schema(
            {
                "folder_id": _ID_SCHEMA,
                "max_results": {"type": "integer", "minimum": 1, "maximum": MAX_RESULTS},
            },
            ["folder_id"],
        ),
    },
}


def principal_id(value):
    # Reuse the existing Graph canonical GUID parser, not To Do grant authority.
    try:
        return graph.principal_id(value)
    except ProviderError:
        raise ProviderError("outlook-identity-invalid") from None


def opaque_id(value, *, argument=False):
    try:
        return graph.list_id(value, argument=argument)
    except ProviderError:
        raise ProviderError("invalid-arguments" if argument else "outlook-response-invalid") from None


def folder_id(value, *, argument=False):
    selected = opaque_id(value, argument=argument)
    if selected.casefold() in _ALIASES:
        raise ProviderError("invalid-arguments" if argument else "outlook-folder-mismatch")
    return selected


def admitted_folders(rows):
    if type(rows) is not tuple or not 1 <= len(rows) <= MAX_FOLDERS:
        raise ProviderError("outlook-admission-invalid")
    try:
        selected = {folder_id(row, argument=True) for row in rows}
    except ProviderError:
        raise ProviderError("outlook-admission-invalid") from None
    if len(selected) != len(rows):
        raise ProviderError("outlook-admission-invalid")
    return frozenset(selected)


@dataclass(frozen=True)
class OutlookMailGrant:
    namespace: str
    account_id: str
    subject: str
    tenant_id: str
    revision: int
    account_epoch: int
    scopes: frozenset[str]
    folder_ids: tuple[str, ...]
    access_token: str = field(repr=False)
    expires_at: float


def canonical_arguments(operation, args):
    if type(operation) is not str or operation not in CAPABILITIES:
        raise ProviderError("unsupported-capability")
    _validate(args, CAPABILITIES[operation]["parameters"])
    result = {"folder_id": folder_id(args["folder_id"], argument=True)}
    if operation == MESSAGES_LIST:
        count = args.get("max_results", DEFAULT_RESULTS)
        if type(count) is not int or not 1 <= count <= MAX_RESULTS:
            raise ProviderError("invalid-arguments")
        result["max_results"] = count
    return result


def _text(value, limit, *, empty=False):
    try:
        return graph._text(value, limit, empty=empty)
    except ProviderError:
        raise ProviderError("outlook-response-invalid") from None


def _timestamp(value):
    try:
        return graph._timestamp(value)
    except ProviderError:
        raise ProviderError("outlook-response-invalid") from None


def _received(value):
    # Graph DateTimeOffset is ISO 8601; keep all returned fractional digits.
    # Python datetime itself rounds/truncates beyond microseconds.
    if type(value) is not str or not _RECEIVED.fullmatch(value):
        raise ProviderError("outlook-response-invalid")
    return _timestamp(value)


def _utc(now):
    try:
        return graph._utc(now)
    except ProviderError:
        raise ProviderError("outlook-clock-unavailable") from None


def _count(value):
    if type(value) is not int or not 0 <= value <= 2**31 - 1:
        raise ProviderError("outlook-response-invalid")
    return value


def _annotation(value):
    if "@odata.context" in value:
        _text(value["@odata.context"], 4096)
    if "@odata.etag" in value:
        _text(value["@odata.etag"], 512)


def _folder(value, selected):
    if (
        type(value) is not dict
        or not _FOLDER_KEYS <= set(value)
        or set(value) - (_FOLDER_KEYS | {"@odata.context", "@odata.type", "@odata.etag"})
        or value.get("@odata.type", "#microsoft.graph.mailFolder") != "#microsoft.graph.mailFolder"
        or folder_id(value["id"]) != selected
        or value["isHidden"] is not False
    ):
        raise ProviderError("outlook-folder-mismatch")
    _annotation(value)
    parent = folder_id(value["parentFolderId"])
    total, unread = _count(value["totalItemCount"]), _count(value["unreadItemCount"])
    if parent == selected or unread > total:
        raise ProviderError("outlook-folder-mismatch")
    return {
        "folder_id": selected,
        "display_name": _text(value["displayName"], 256),
        "parent_folder_id": parent,
        "child_folder_count": _count(value["childFolderCount"]),
        "unread_item_count": unread,
        "total_item_count": total,
        "is_hidden": False,
    }


def _folder_identity(folder):
    return tuple(folder[key] for key in ("folder_id", "display_name", "parent_folder_id", "is_hidden"))


def _folder_counts(folder):
    return tuple(folder[key] for key in ("child_folder_count", "unread_item_count", "total_item_count"))


def _subject(value):
    if value is None:
        return None
    text = _text(value, MAX_SUBJECT, empty=True)
    return {"text": text[:SUBJECT_PREVIEW], "characters": len(text), "truncated": len(text) > SUBJECT_PREVIEW}


def _from(value):
    if value is None:
        return None
    if type(value) is not dict or set(value) != {"emailAddress"} or type(value["emailAddress"]) is not dict:
        raise ProviderError("outlook-message-mismatch")
    row = value["emailAddress"]
    if not {"name", "address"} <= set(row) or set(row) - {"name", "address"}:
        raise ProviderError("outlook-message-mismatch")
    # A provider's header is not proof that this address belongs to a person.
    return {
        "display_name": _text(row["name"], 256, empty=True) if row["name"] is not None else None,
        "address": _text(row["address"], 512, empty=True) if row["address"] is not None else None,
    }


def _message(value, selected):
    if (
        type(value) is not dict
        or not _MESSAGE_KEYS <= set(value)
        or set(value) - (_MESSAGE_KEYS | {"@odata.type", "@odata.etag"})
        or value.get("@odata.type", "#microsoft.graph.message") != "#microsoft.graph.message"
        or folder_id(value["parentFolderId"]) != selected
        or type(value["isRead"]) is not bool
        or type(value["isDraft"]) is not bool
    ):
        raise ProviderError("outlook-message-mismatch")
    _annotation(value)
    return {
        "message_id": opaque_id(value["id"]),
        "parent_folder_id": selected,
        "subject": _subject(value["subject"]),
        "from": _from(value["from"]),
        "received_at": _received(value["receivedDateTime"]),
        "is_read": value["isRead"],
        "is_draft": value["isDraft"],
    }


def _ordered(rows):
    times = []
    for row in rows:
        value = _received(row["received_at"])
        match = _RECEIVED.fullmatch(value)
        if match is None:
            return False
        fraction = int((match[1] or "").ljust(9, "0"))
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00")).replace(microsecond=0)
        times.append((parsed, fraction))
    return all(left >= right for left, right in zip(times, times[1:]))


def _coverage(continuation):
    return {
        "scope": "basic-message-metadata-in-exact-selected-folder",
        "pages": 1,
        "order": MESSAGE_ORDER,
        "continuation_reported": continuation,
        "atomic_snapshot": False,
        "message_id_type": "immutable-preference-requested",
        "includes_bodies": False,
        "includes_attachments": False,
        "includes_recipient_lists": False,
    }


def _page(value, selected, limit):
    if (
        type(value) is not dict
        or "value" not in value
        or set(value) - {"value", "@odata.context", "@odata.nextLink"}
    ):
        raise ProviderError("outlook-page-mismatch")
    _annotation(value)
    rows = value["value"]
    if type(rows) is not list or len(rows) > limit:
        raise ProviderError("outlook-response-limit")
    messages = [_message(row, selected) for row in rows]
    if len({row["message_id"] for row in messages}) != len(messages) or not _ordered(messages):
        raise ProviderError("outlook-page-mismatch")
    continuation = "@odata.nextLink" in value
    if continuation:
        # Never follow, parse a skip token from, or persist this untrusted link.
        _text(value["@odata.nextLink"], 8192)
    return {
        "messages": messages,
        "message_count": len(messages),
        "unread_count": sum(not row["is_read"] for row in messages),
        "coverage": _coverage(continuation),
        "complete": not continuation,
        "partial_reason": "additional-page-reported" if continuation else None,
    }


class OutlookMailConnector:
    """Fixed Graph delegated reads with one exact folder and a separate admission."""

    def __init__(
        self,
        account_id,
        subject,
        tenant_id,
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
            or type(revision) is not int
            or revision <= 0
            or type(account_epoch) is not int
            or account_epoch < 0
            or not all(callable(value) for value in (load_grant, clock, monotonic))
        ):
            raise ProviderError("outlook-connection-invalid")
        self.account_id, self.subject, self.tenant_id = account_id, subject, tenant_id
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
            raise ProviderError("outlook-read-deadline")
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
            raise ProviderError("outlook-connection-unavailable") from None
        if (
            type(grant) is not OutlookMailGrant
            or grant.namespace != NAMESPACE
            or grant.account_id != self.account_id
            or grant.subject != self.subject
            or grant.tenant_id != self.tenant_id
            or type(grant.revision) is not int
            or grant.revision != self.revision
            or type(grant.account_epoch) is not int
            or grant.account_epoch != self.account_epoch
            or (expected is not None and grant != expected)
        ):
            raise ProviderError("outlook-connection-changed")
        if type(grant.scopes) is not frozenset or grant.scopes != SCOPES:
            raise ProviderError("outlook-scope-missing-or-unapproved")
        if selected not in admitted_folders(grant.folder_ids):
            raise ProviderError("outlook-folder-not-admitted")
        if (
            type(grant.access_token) is not str
            or not 8 <= len(grant.access_token) <= MAX_TOKEN
            or not _TOKEN.fullmatch(grant.access_token)
        ):
            raise ProviderError("outlook-credential-invalid")
        now = self._clock()
        if (
            type(now) not in (int, float)
            or not math.isfinite(now)
            or type(grant.expires_at) not in (int, float)
            or not now < grant.expires_at <= 253402300799
            or not math.isfinite(grant.expires_at)
        ):
            raise ProviderError("outlook-reconnect-required")
        if not allowed():
            raise ProviderError("permission-revoked")
        return grant, self._remaining(deadline)

    def _get(self, kind, selected, grant, authorized, deadline, *, limit=None):
        _, remaining = self._checkpoint(selected, authorized, deadline, grant)
        segment = quote(folder_id(selected, argument=True), safe="")
        if kind == "me" and limit is None:
            url, params = API + "/me", {"$select": "id"}
        elif kind == "organization" and limit is None and grant.tenant_id != PERSONAL_TENANT:
            url, params = API + "/organization", {"$select": "id"}
        elif kind == "folder" and limit is None:
            url, params = API + "/me/mailFolders/" + segment, {"$select": FOLDER_FIELDS}
        elif kind == "messages" and type(limit) is int and 1 <= limit <= MAX_RESULTS:
            url, params = (
                API + "/me/mailFolders/" + segment + "/messages",
                {"$select": MESSAGE_FIELDS, "$top": str(limit), "$orderby": MESSAGE_ORDER},
            )
        else:
            raise ProviderError("outlook-unsupported-read")
        headers = {
            "Authorization": "Bearer " + grant.access_token,
            "Accept": "application/json",
            "Accept-Encoding": "identity",
        }
        if kind == "messages":
            headers["Prefer"] = IMMUTABLE_PREFERENCE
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
                        401: "outlook-reconnect-required",
                        403: "outlook-access-denied",
                        404: "outlook-resource-unavailable",
                        410: "outlook-resource-unavailable",
                        429: "outlook-rate-limited",
                    }.get(status, "outlook-http-error")
                    if type(status) is int
                    else "outlook-http-error"
                )
                raise ProviderError(code)
            if response.headers.get("Content-Type", "").split(";", 1)[
                0
            ].strip().lower() != "application/json" or response.headers.get("Content-Encoding") not in (
                None,
                "identity",
            ):
                raise ProviderError("outlook-response-invalid")
            chunks, size = [], 0
            for chunk in response.iter_content(16384):
                self._remaining(deadline)
                if type(chunk) is not bytes:
                    raise ProviderError("outlook-response-invalid")
                size += len(chunk)
                if size > MAX_RESPONSE:
                    raise ProviderError("outlook-response-limit")
                chunks.append(chunk)
            raw = b"".join(chunks)
            value = json.loads(
                raw.decode("utf-8"),
                object_pairs_hook=_unique_json_object,
                parse_constant=_reject_json_constant,
            )
            if type(value) is not dict:
                raise ProviderError("outlook-response-invalid")
            proof = {"sha256": sha256(raw).hexdigest(), "retrieved_at": _utc(self._clock())}
            request_id = response.headers.get("request-id")
            if (
                type(request_id) is str
                and _GUID.fullmatch(request_id)
                and request_id.replace("-", "") != "0" * 32
            ):
                proof["request_id"] = request_id.lower()
        except requests.RequestException:
            raise ProviderError("outlook-network-error") from None
        except (ValueError, TypeError, AttributeError, UnicodeError, RecursionError, OverflowError):
            raise ProviderError("outlook-response-invalid") from None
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
            raise ProviderError("outlook-identity-mismatch")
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
                raise ProviderError("outlook-tenant-mismatch")
            _annotation(value)
        return {"me": me, "organization": organization}

    def execute(self, operation, args, operation_id, authorized):
        selected_args = canonical_arguments(operation, args)
        selected = selected_args["folder_id"]
        deadline = self._monotonic() + MAX_SECONDS
        grant, _ = self._checkpoint(selected, authorized, deadline)
        identity_before = self._identity(selected, grant, authorized, deadline)
        before_value, before_proof = self._get("folder", selected, grant, authorized, deadline)
        folder = _folder(before_value, selected)
        result = {
            "folder": folder,
            "folder_before_response": before_proof,
            "folder_fields": FOLDER_FIELDS,
            "message_metadata_retrieved": False,
        }
        if operation == MESSAGES_LIST:
            limit = selected_args["max_results"]
            value, page_proof = self._get("messages", selected, grant, authorized, deadline, limit=limit)
            page = _page(value, selected, limit)
            after_value, after_proof = self._get("folder", selected, grant, authorized, deadline)
            after = _folder(after_value, selected)
            if _folder_identity(after) != _folder_identity(folder):
                raise ProviderError("outlook-folder-changed")
            result |= page | {
                "max_results": limit,
                "page_response": page_proof,
                "folder_after": after,
                "folder_after_response": after_proof,
                "folder_counts_changed": _folder_counts(folder) != _folder_counts(after),
                "message_fields": MESSAGE_FIELDS,
                "message_metadata_retrieved": True,
            }
        identity_after = self._identity(selected, grant, authorized, deadline)
        self._checkpoint(selected, authorized, deadline, grant)
        return Evidence(
            PROVIDER,
            operation,
            selected,
            _utc(self._clock()),
            result
            | {
                "folder_id": selected,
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
                "bodies_retrieved": False,
                "attachments_retrieved": False,
                "recipient_lists_retrieved": False,
                "sender_identity_verified": False,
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


def _check_folder(value, selected):
    if (
        type(value) is not dict
        or set(value)
        != {
            "folder_id",
            "display_name",
            "parent_folder_id",
            "child_folder_count",
            "unread_item_count",
            "total_item_count",
            "is_hidden",
        }
        or value["folder_id"] != selected
        or value["is_hidden"] is not False
        or folder_id(value["parent_folder_id"]) == selected
    ):
        raise ValueError()
    _text(value["display_name"], 256)
    for key in ("child_folder_count", "unread_item_count", "total_item_count"):
        _count(value[key])
    if value["unread_item_count"] > value["total_item_count"]:
        raise ValueError()


def _check_subject(value):
    if value is None:
        return
    if (
        type(value) is not dict
        or set(value) != {"text", "characters", "truncated"}
        or type(value["characters"]) is not int
        or not 0 <= value["characters"] <= MAX_SUBJECT
        or type(value["truncated"]) is not bool
        or value["truncated"] != (value["characters"] > SUBJECT_PREVIEW)
        or type(value["text"]) is not str
        or len(value["text"]) != min(value["characters"], SUBJECT_PREVIEW)
    ):
        raise ValueError()
    _text(value["text"], SUBJECT_PREVIEW, empty=True)


def _check_from(value):
    if value is None:
        return
    if type(value) is not dict or set(value) != {"display_name", "address"}:
        raise ValueError()
    for key, limit in (("display_name", 256), ("address", 512)):
        if value[key] is not None:
            _text(value[key], limit, empty=True)


def _receipt_counts(operation, args, data):
    selected = canonical_arguments(operation, args)
    required = {
        "folder_id",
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
        "folder",
        "folder_before_response",
        "folder_fields",
        "message_metadata_retrieved",
        "bodies_retrieved",
        "attachments_retrieved",
        "recipient_lists_retrieved",
        "sender_identity_verified",
        "recipient_authorized",
        "auto_import",
    }
    if operation == MESSAGES_LIST:
        required |= {
            "messages",
            "message_count",
            "unread_count",
            "coverage",
            "complete",
            "partial_reason",
            "max_results",
            "page_response",
            "folder_after",
            "folder_after_response",
            "folder_counts_changed",
            "message_fields",
        }
    if (
        type(data) is not dict
        or not required <= set(data)
        or set(data) - (required | {"task_epoch"})
        or ("task_epoch" in data and (type(data["task_epoch"]) is not int or data["task_epoch"] < 0))
        or data["folder_id"] != selected["folder_id"]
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
        or data["folder_fields"] != FOLDER_FIELDS
        or data["message_metadata_retrieved"] is not (operation == MESSAGES_LIST)
        or any(
            data[key] is not False
            for key in (
                "bodies_retrieved",
                "attachments_retrieved",
                "recipient_lists_retrieved",
                "sender_identity_verified",
                "recipient_authorized",
                "auto_import",
            )
        )
    ):
        raise ValueError()
    _check_identity(data["identity_before"], data["microsoft_tenant_id"])
    _check_identity(data["identity_after"], data["microsoft_tenant_id"])
    _proof(data["folder_before_response"])
    folder = data["folder"]
    _check_folder(folder, selected["folder_id"])
    if operation == FOLDER_GET:
        return folder["total_item_count"], folder["unread_item_count"], False
    _proof(data["page_response"])
    _proof(data["folder_after_response"])
    _check_folder(data["folder_after"], selected["folder_id"])
    if _folder_identity(folder) != _folder_identity(data["folder_after"]) or data[
        "folder_counts_changed"
    ] is not (_folder_counts(folder) != _folder_counts(data["folder_after"])):
        raise ValueError()
    messages, coverage = data["messages"], data["coverage"]
    if (
        type(data["max_results"]) is not int
        or data["max_results"] != selected["max_results"]
        or data["message_fields"] != MESSAGE_FIELDS
        or type(messages) is not list
        or len(messages) > selected["max_results"]
        or type(data["message_count"]) is not int
        or data["message_count"] != len(messages)
        or type(coverage) is not dict
        or type(coverage.get("continuation_reported")) is not bool
        or coverage != _coverage(coverage["continuation_reported"])
        or type(coverage.get("pages")) is not int
        or any(
            type(coverage.get(key)) is not bool
            for key in (
                "atomic_snapshot",
                "includes_bodies",
                "includes_attachments",
                "includes_recipient_lists",
            )
        )
        or data["complete"] is not (not coverage["continuation_reported"])
        or data["partial_reason"]
        != ("additional-page-reported" if coverage["continuation_reported"] else None)
    ):
        raise ValueError()
    ids = set()
    unread = 0
    for row in messages:
        if (
            type(row) is not dict
            or set(row)
            != {"message_id", "parent_folder_id", "subject", "from", "received_at", "is_read", "is_draft"}
            or row["parent_folder_id"] != selected["folder_id"]
            or type(row["is_read"]) is not bool
            or type(row["is_draft"]) is not bool
        ):
            raise ValueError()
        message = opaque_id(row["message_id"])
        if message in ids:
            raise ValueError()
        ids.add(message)
        _check_subject(row["subject"])
        _check_from(row["from"])
        _received(row["received_at"])
        unread += not row["is_read"]
    if not _ordered(messages) or type(data["unread_count"]) is not int or data["unread_count"] != unread:
        raise ValueError()
    return len(messages), unread, coverage["continuation_reported"]


def render_outlook_receipt(operation, args, evidence, *, profile="friend"):
    """Routine replies reveal only verified counts and coverage, never headers."""
    try:
        if type(evidence) is dict:
            evidence = Evidence(**evidence)
        selected = canonical_arguments(operation, args)["folder_id"]
        if (
            not isinstance(evidence, Evidence)
            or evidence.provider != PROVIDER
            or evidence.operation != operation
            or evidence.external_id != selected
            or evidence.verified is not True
        ):
            return None
        _timestamp(evidence.retrieved_at)
        count, unread, continuation = _receipt_counts(operation, args, evidence.data)
        if operation == FOLDER_GET:
            return f"That Outlook folder reported {count} total item{'s' if count != 1 else ''}, {unread} unread. Folder counts can include non-message items. Details are in activity."
        lead = "Retrieved" if profile == "robotic" else "I retrieved"
        text = f"{lead} basic metadata for {count} Outlook message{'s' if count != 1 else ''} from the first page ({unread} unread). No bodies or attachments were retrieved."
        text += (
            " Microsoft reported another page; this is a partial result."
            if continuation
            else " Microsoft reported no additional page for this read."
        )
        return text + " Details are in activity."
    except (ProviderError, ValueError, KeyError, TypeError, AttributeError, OverflowError):
        return None
