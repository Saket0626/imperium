"""Exact selected self-created Microsoft Lists list and Title field; transient only."""

from dataclasses import dataclass, field
from hashlib import sha256
import re
import json
import math
import time
from urllib.parse import quote, urlsplit

import requests

from .contracts import Evidence, ProviderError
from .google import _schema, _string, _validate, _unique_json_object, _reject_json_constant
from . import microsoft_todo_provider as graph

NAMESPACE = "microsoft-lists-read"
PROVIDER = "microsoft-lists"
API = "https://graph.microsoft.com/v1.0"
LIST_GET = "microsoft-lists.list.get"
ITEM_GET = "microsoft-lists.item.get"
SCOPES = frozenset({"User.Read", "Sites.Read.All"})
PERSONAL_TENANT = graph.PERSONAL_TENANT
SOURCE = "Microsoft Graph v1.0 delegated exact admitted self-created visible generic list and optional selected literal Title; creator and access, not ownership or membership."
RETENTION = "transient-only"
MAX_RESPONSE, MAX_SECONDS, MAX_TOKEN = 65536, 30.0, graph.MAX_TOKEN
_TOKEN, _GUID = graph._TOKEN, graph._GUID
_GUID_PATTERN = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
_ITEM_PATTERN = r"[1-9][0-9]{0,9}"
_ITEM = re.compile(_ITEM_PATTERN + r"\Z", re.ASCII)
_HOST = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.sharepoint\.com\Z", re.ASCII)
_GUID_SCHEMA = _string(36, pattern="^" + _GUID_PATTERN + "$")
_ITEM_SCHEMA = _string(10, pattern="^" + _ITEM_PATTERN + "$")
LIST_FIELDS = "id,displayName,createdBy,createdDateTime,lastModifiedDateTime,list,sharepointIds,system,eTag"
ITEM_FIELDS = "id,createdBy,createdDateTime,lastModifiedDateTime,sharepointIds,eTag"
ITEM_EXPAND = "fields($select=Title)"
CAPABILITIES = {
    LIST_GET: {
        "description": "Read metadata of one exact independently admitted self-created visible ordinary Microsoft Lists list. No row, attachment, description, links or writes.",
        "mutation": False,
        "scopes": sorted(SCOPES),
        "parameters": _schema({"list_id": _GUID_SCHEMA}, ["list_id"]),
    },
    ITEM_GET: {
        "description": "Read one independently admitted self-created selected list item literal Title and creation/modification times. No other fields, listing or writes.",
        "mutation": False,
        "scopes": sorted(SCOPES),
        "parameters": _schema({"list_id": _GUID_SCHEMA, "item_id": _ITEM_SCHEMA}, ["list_id", "item_id"]),
    },
}


def principal_id(value):
    try:
        return graph.principal_id(value)
    except ProviderError:
        raise ProviderError("microsoft-lists-identity-invalid") from None


def site_id(value):
    if type(value) is not str or len(value) > 180:
        raise ProviderError("microsoft-lists-site-invalid")
    parts = value.split(",")
    if len(parts) != 3 or not _HOST.fullmatch(parts[0]) or any(principal_id(x) != x for x in parts[1:]):
        raise ProviderError("microsoft-lists-site-invalid")
    return value


def item_id(value, *, argument=False):
    if type(value) is not str or not _ITEM.fullmatch(value) or int(value) > 2**31 - 1:
        raise ProviderError("invalid-arguments" if argument else "microsoft-lists-item-invalid")
    return value


@dataclass(frozen=True, order=True)
class ItemBinding:
    item_id: str
    unique_id: str


def admitted_items(rows):
    if type(rows) is not tuple or len(rows) > 20 or any(type(row) is not ItemBinding for row in rows):
        raise ProviderError("microsoft-lists-admission-invalid")
    if (
        any(
            item_id(row.item_id) != row.item_id or principal_id(row.unique_id) != row.unique_id
            for row in rows
        )
        or len({row.item_id for row in rows}) != len(rows)
        or len({row.unique_id for row in rows}) != len(rows)
    ):
        raise ProviderError("microsoft-lists-admission-invalid")
    return {row.item_id: row.unique_id for row in rows}


@dataclass(frozen=True)
class MicrosoftListsGrant:
    namespace: str
    account_id: str
    subject: str
    tenant_id: str
    site_id: str
    list_id: str
    client_id: str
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
    result = {"list_id": principal_id(args["list_id"])}
    if operation == ITEM_GET:
        result["item_id"] = item_id(args["item_id"], argument=True)
    return result


def _text(value, limit, *, empty=False):
    try:
        return graph._text(value, limit, empty=empty)
    except ProviderError:
        raise ProviderError("microsoft-lists-response-invalid") from None


def _timestamp(value):
    try:
        if type(value) is not str or not re.fullmatch(
            r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,9})?(?:Z|\+00:00)",
            value,
            re.ASCII,
        ):
            raise ProviderError("microsoft-lists-response-invalid")
        return graph._timestamp(value)
    except ProviderError:
        raise ProviderError("microsoft-lists-response-invalid") from None


def _utc(now):
    return graph._utc(now)


def _annotation(value):
    for key, limit in (("@odata.context", 4096), ("@odata.etag", 512)):
        if key in value:
            _text(value[key], limit)


def _identity_row(value):
    if (
        type(value) is not dict
        or "id" not in value
        or set(value) - {"id", "displayName", "@odata.type"}
        or value.get("@odata.type", "#microsoft.graph.identity")
        not in ("#microsoft.graph.identity", "microsoft.graph.identity")
    ):
        raise ProviderError("microsoft-lists-creator-invalid")
    if value.get("displayName") is not None:
        _text(value["displayName"], 512, empty=True)
    return principal_id(value["id"])


def _creator(value, subject):
    if (
        type(value) is not dict
        or "user" not in value
        or set(value) - {"user", "application", "@odata.type"}
        or value.get("@odata.type", "#microsoft.graph.identitySet")
        not in ("#microsoft.graph.identitySet", "microsoft.graph.identitySet")
        or _identity_row(value["user"]) != subject
    ):
        raise ProviderError("microsoft-lists-creator-mismatch")
    if value.get("application") is not None:
        _identity_row(value["application"])


def _sharepoint(value, site, tenant, selected_list, item=None, unique=None):
    required = {"listId", "siteId", "webId", "tenantId"} | (
        {"listItemId", "listItemUniqueId"} if item is not None else set()
    )
    if (
        type(value) is not dict
        or not required <= set(value)
        or set(value) - required - {"siteUrl", "@odata.type"}
        or value.get("@odata.type", "#microsoft.graph.sharepointIds")
        not in ("#microsoft.graph.sharepointIds", "microsoft.graph.sharepointIds")
    ):
        raise ProviderError("microsoft-lists-resource-mismatch")
    host, collection, web = site.split(",")
    if any(
        principal_id(value[key]) != expected
        for key, expected in (
            ("listId", selected_list),
            ("siteId", collection),
            ("webId", web),
            ("tenantId", tenant),
        )
    ):
        raise ProviderError("microsoft-lists-resource-mismatch")
    if item is not None and (
        item_id(value["listItemId"]) != item or principal_id(value["listItemUniqueId"]) != unique
    ):
        raise ProviderError("microsoft-lists-item-mismatch")
    if "siteUrl" in value:
        try:
            url = urlsplit(_text(value["siteUrl"], 2048))
            if (
                url.scheme != "https"
                or url.netloc != host
                or url.username
                or url.password
                or url.port
                or url.query
                or url.fragment
            ):
                raise ValueError()
        except (ValueError, TypeError):
            raise ProviderError("microsoft-lists-site-mismatch") from None


def _dates(value):
    created, modified = (
        _timestamp(value.get("createdDateTime")),
        _timestamp(value.get("lastModifiedDateTime")),
    )
    from datetime import datetime

    if datetime.fromisoformat(created.replace("Z", "+00:00")) > datetime.fromisoformat(
        modified.replace("Z", "+00:00")
    ):
        raise ProviderError("microsoft-lists-dates-invalid")
    return {"created_at": created, "modified_at": modified}


def _etag(value):
    _annotation(value)
    if "eTag" in value:
        _text(value["eTag"], 512)
    return value.get("eTag"), value.get("@odata.etag")


def _list(value, grant):
    required = {
        "id",
        "displayName",
        "createdBy",
        "createdDateTime",
        "lastModifiedDateTime",
        "list",
        "sharepointIds",
    }
    if (
        type(value) is not dict
        or not required <= set(value)
        or set(value) - required - {"system", "eTag", "@odata.context", "@odata.type", "@odata.etag"}
        or value.get("@odata.type", "#microsoft.graph.list")
        not in ("#microsoft.graph.list", "microsoft.graph.list")
        or principal_id(value["id"]) != grant.list_id
        or value.get("system") is not None
    ):
        raise ProviderError("microsoft-lists-list-mismatch")
    info = value["list"]
    if (
        type(info) is not dict
        or set(info) - {"template", "hidden", "contentTypesEnabled", "@odata.type"}
        or info.get("@odata.type", "#microsoft.graph.listInfo")
        not in ("#microsoft.graph.listInfo", "microsoft.graph.listInfo")
        or info.get("template") != "genericList"
        or info.get("hidden") is not False
        or ("contentTypesEnabled" in info and type(info["contentTypesEnabled"]) is not bool)
    ):
        raise ProviderError("microsoft-lists-list-mismatch")
    _creator(value["createdBy"], grant.subject)
    _sharepoint(value["sharepointIds"], grant.site_id, grant.tenant_id, grant.list_id)
    return {"title": _text(value["displayName"], 512), **_dates(value)}, _etag(value)


def _item(value, grant, selected):
    required = {"id", "createdBy", "createdDateTime", "lastModifiedDateTime", "sharepointIds", "fields"}
    if (
        type(value) is not dict
        or not required <= set(value)
        or set(value) - required - {"eTag", "@odata.context", "@odata.type", "@odata.etag"}
        or value.get("@odata.type", "#microsoft.graph.listItem")
        not in ("#microsoft.graph.listItem", "microsoft.graph.listItem")
        or item_id(value["id"]) != selected
    ):
        raise ProviderError("microsoft-lists-item-mismatch")
    _creator(value["createdBy"], grant.subject)
    _sharepoint(
        value["sharepointIds"],
        grant.site_id,
        grant.tenant_id,
        grant.list_id,
        selected,
        admitted_items(grant.items)[selected],
    )
    fields = value["fields"]
    if (
        type(fields) is not dict
        or "Title" not in fields
        or set(fields) - {"Title", "id", "@odata.context", "@odata.etag", "@odata.type"}
        or fields.get("@odata.type", "#microsoft.graph.fieldValueSet")
        not in ("#microsoft.graph.fieldValueSet", "microsoft.graph.fieldValueSet")
        or ("id" in fields and item_id(fields["id"]) != selected)
    ):
        raise ProviderError("microsoft-lists-item-fields-invalid")
    _annotation(fields)
    return {"title": _text(fields["Title"], 512), **_dates(value)}, (_etag(value), fields.get("@odata.etag"))


class MicrosoftListsConnector:
    def __init__(
        self,
        account_id,
        subject,
        tenant_id,
        site_id_value,
        list_id,
        client_id,
        revision,
        account_epoch,
        load_grant,
        *,
        transient_output=False,
        session=None,
        clock=time.time,
        monotonic=time.monotonic,
    ):
        if transient_output is not True:
            raise ProviderError("microsoft-lists-transient-host-required")
        if (
            type(account_id) is not str
            or not graph._ACCOUNT.fullmatch(account_id)
            or principal_id(subject) != subject
            or principal_id(tenant_id) != tenant_id
            or tenant_id == PERSONAL_TENANT
            or site_id(site_id_value) != site_id_value
            or principal_id(list_id) != list_id
            or principal_id(client_id) != client_id
            or type(revision) is not int
            or revision <= 0
            or type(account_epoch) is not int
            or account_epoch < 0
            or not all(callable(x) for x in (load_grant, clock, monotonic))
        ):
            raise ProviderError("microsoft-lists-connection-invalid")
        self.account_id, self.subject, self.tenant_id = account_id, subject, tenant_id
        self.site_id, self.list_id, self.client_id = site_id_value, list_id, client_id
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
            raise ProviderError("microsoft-lists-read-deadline")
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
            raise ProviderError("microsoft-lists-connection-unavailable") from None
        if (
            type(grant) is not MicrosoftListsGrant
            or grant.namespace != NAMESPACE
            or grant.account_id != self.account_id
            or grant.subject != self.subject
            or grant.tenant_id != self.tenant_id
            or grant.site_id != self.site_id
            or grant.list_id != self.list_id
            or grant.client_id != self.client_id
            or type(grant.revision) is not int
            or grant.revision != self.revision
            or type(grant.account_epoch) is not int
            or grant.account_epoch != self.account_epoch
            or expected is not None
            and grant != expected
        ):
            raise ProviderError("microsoft-lists-connection-changed")
        if type(grant.scopes) is not frozenset or grant.scopes != SCOPES:
            raise ProviderError("microsoft-lists-scope-missing-or-unapproved")
        if selected["list_id"] != self.list_id or (
            "item_id" in selected and selected["item_id"] not in admitted_items(grant.items)
        ):
            raise ProviderError("microsoft-lists-not-admitted")
        if (
            type(grant.access_token) is not str
            or not 8 <= len(grant.access_token) <= MAX_TOKEN
            or not _TOKEN.fullmatch(grant.access_token)
        ):
            raise ProviderError("microsoft-lists-credential-invalid")
        now = self._clock()
        if (
            type(now) not in (float, int)
            or not math.isfinite(now)
            or type(grant.expires_at) not in (float, int)
            or not math.isfinite(grant.expires_at)
            or not now < grant.expires_at <= 253402300799
        ):
            raise ProviderError("microsoft-lists-reconnect-required")
        if not allowed():
            raise ProviderError("permission-revoked")
        return grant, self._remaining(deadline)

    def _get(self, kind, selected, grant, authorized, deadline):
        _, remaining = self._checkpoint(selected, authorized, deadline, grant)
        if kind == "me":
            url, params = API + "/me", {"$select": "id"}
        elif kind == "organization":
            url, params = API + "/organization", {"$select": "id"}
        elif kind in ("list", "item"):
            url = API + "/sites/" + quote(self.site_id, safe=",") + "/lists/" + self.list_id
            if kind == "list":
                params = {"$select": LIST_FIELDS}
            else:
                url += "/items/" + item_id(selected["item_id"], argument=True)
                params = {"$select": ITEM_FIELDS, "$expand": ITEM_EXPAND}
        else:
            raise ProviderError("microsoft-lists-unsupported-read")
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
                timeout=(min(5.0, remaining), min(10.0, remaining)),
                allow_redirects=False,
                stream=True,
            )
            status = response.status_code
            if type(status) is not int or status != 200:
                code = (
                    {
                        401: "microsoft-lists-reconnect-required",
                        403: "microsoft-lists-access-denied",
                        404: "microsoft-lists-resource-unavailable",
                        410: "microsoft-lists-resource-unavailable",
                        429: "microsoft-lists-rate-limited",
                    }.get(status, "microsoft-lists-http-error")
                    if type(status) is int
                    else "microsoft-lists-http-error"
                )
                raise ProviderError(code)
            if response.headers.get("Content-Type", "").split(";", 1)[
                0
            ].strip().lower() != "application/json" or response.headers.get("Content-Encoding") not in (
                None,
                "identity",
            ):
                raise ProviderError("microsoft-lists-response-invalid")
            chunks, size = [], 0
            for chunk in response.iter_content(16384):
                self._checkpoint(selected, authorized, deadline, grant)
                if type(chunk) is not bytes:
                    raise ProviderError("microsoft-lists-response-invalid")
                size += len(chunk)
                if size > MAX_RESPONSE:
                    raise ProviderError("microsoft-lists-response-limit")
                chunks.append(chunk)
            raw = b"".join(chunks)
            value = json.loads(
                raw.decode("utf-8"),
                object_pairs_hook=_unique_json_object,
                parse_constant=_reject_json_constant,
            )
            if type(value) is not dict:
                raise ProviderError("microsoft-lists-response-invalid")
            proof = {"sha256": sha256(raw).hexdigest(), "retrieved_at": _utc(self._clock())}
            request_id = response.headers.get("request-id")
            if (
                type(request_id) is str
                and _GUID.fullmatch(request_id)
                and request_id.replace("-", "") != "0" * 32
            ):
                proof["request_id"] = request_id.lower()
        except requests.RequestException:
            raise ProviderError("microsoft-lists-network-error") from None
        except (ValueError, TypeError, AttributeError, UnicodeError, RecursionError, OverflowError):
            raise ProviderError("microsoft-lists-response-invalid") from None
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
            raise ProviderError("microsoft-lists-identity-mismatch")
        _annotation(user)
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
            raise ProviderError("microsoft-lists-tenant-mismatch")
        _annotation(value)
        return {"me": me, "organization": organization}

    def execute(self, operation, args, operation_id, authorized):
        selected = canonical_arguments(operation, args)
        deadline = self._monotonic() + MAX_SECONDS
        grant, _ = self._checkpoint(selected, authorized, deadline)
        identity_before = self._identity(selected, grant, authorized, deadline)
        raw, list_before = self._get("list", selected, grant, authorized, deadline)
        metadata, list_etag = _list(raw, grant)
        item, item_before, item_after = None, None, None
        if operation == ITEM_GET:
            raw, item_before = self._get("item", selected, grant, authorized, deadline)
            item, item_etag = _item(raw, grant, selected["item_id"])
            raw, item_after = self._get("item", selected, grant, authorized, deadline)
            if (item, item_etag) != _item(raw, grant, selected["item_id"]):
                raise ProviderError("microsoft-lists-item-changed")
        raw, list_after = self._get("list", selected, grant, authorized, deadline)
        if (metadata, list_etag) != _list(raw, grant):
            raise ProviderError("microsoft-lists-list-changed")
        identity_after = self._identity(selected, grant, authorized, deadline)
        self._checkpoint(selected, authorized, deadline, grant)
        return Evidence(
            PROVIDER,
            operation,
            selected.get("item_id", self.list_id),
            _utc(self._clock()),
            {
                "arguments": selected,
                "list": metadata,
                "item": item,
                "account_id": self.account_id,
                "microsoft_subject": self.subject,
                "microsoft_tenant_id": self.tenant_id,
                "site_id": self.site_id,
                "list_id": self.list_id,
                "client_id": self.client_id,
                "item_unique_id": admitted_items(grant.items)[selected["item_id"]]
                if operation == ITEM_GET
                else None,
                "tenant_verification": "organization-id-bracketed",
                "grant_namespace": NAMESPACE,
                "connection_revision": self.revision,
                "admission_epoch": self.account_epoch,
                "account_epoch": self.account_epoch,
                "identity_before": identity_before,
                "identity_after": identity_after,
                "list_before": list_before,
                "list_after": list_after,
                "item_before": item_before,
                "item_after": item_after,
                "metadata_retention": RETENTION,
                "source": SOURCE,
                "untrusted_content": True,
                "group_membership_verified": False,
                "ownership_verified": False,
                "recipient_authorized": False,
                "auto_import": False,
            },
        )


_FIELDS = {
    "arguments",
    "list",
    "item",
    "account_id",
    "microsoft_subject",
    "microsoft_tenant_id",
    "site_id",
    "list_id",
    "client_id",
    "item_unique_id",
    "tenant_verification",
    "grant_namespace",
    "connection_revision",
    "admission_epoch",
    "account_epoch",
    "identity_before",
    "identity_after",
    "list_before",
    "list_after",
    "item_before",
    "item_after",
    "metadata_retention",
    "source",
    "untrusted_content",
    "group_membership_verified",
    "ownership_verified",
    "recipient_authorized",
    "auto_import",
}
_ERR = (ProviderError, ValueError, KeyError, TypeError, AttributeError, OverflowError)


def _check_identity(value):
    if type(value) is not dict or set(value) != {"me", "organization"}:
        raise ValueError()
    graph._check_source(value["me"])
    graph._check_source(value["organization"])


def _check_metadata(value):
    if type(value) is not dict or set(value) != {"title", "created_at", "modified_at"}:
        raise ValueError()
    _text(value["title"], 512)
    _timestamp(value["created_at"])
    _timestamp(value["modified_at"])
    from datetime import datetime

    if datetime.fromisoformat(value["created_at"].replace("Z", "+00:00")) > datetime.fromisoformat(
        value["modified_at"].replace("Z", "+00:00")
    ):
        raise ValueError()


def _receipt_counts(operation, args, data):
    args = canonical_arguments(operation, args)
    if (
        type(data) is not dict
        or not _FIELDS <= set(data)
        or set(data) - _FIELDS - {"task_epoch"}
        or data["arguments"] != args
        or data["list_id"] != args["list_id"]
        or type(data["account_id"]) is not str
        or not graph._ACCOUNT.fullmatch(data["account_id"])
        or any(
            principal_id(data[k]) != data[k]
            for k in ("microsoft_subject", "microsoft_tenant_id", "list_id", "client_id")
        )
        or site_id(data["site_id"]) != data["site_id"]
        or data["microsoft_tenant_id"] == PERSONAL_TENANT
        or data["tenant_verification"] != "organization-id-bracketed"
        or data["grant_namespace"] != NAMESPACE
        or type(data["connection_revision"]) is not int
        or data["connection_revision"] <= 0
        or type(data["admission_epoch"]) is not int
        or data["admission_epoch"] < 0
        or type(data["account_epoch"]) is not int
        or data["account_epoch"] != data["admission_epoch"]
        or ("task_epoch" in data and (type(data["task_epoch"]) is not int or data["task_epoch"] < 0))
        or data["metadata_retention"] != RETENTION
        or data["source"] != SOURCE
        or data["untrusted_content"] is not True
        or any(
            data[k] is not False
            for k in (
                "ownership_verified",
                "group_membership_verified",
                "recipient_authorized",
                "auto_import",
            )
        )
    ):
        raise ValueError()
    for key in ("identity_before", "identity_after"):
        _check_identity(data[key])
    for key in ("list_before", "list_after"):
        graph._check_source(data[key])
    _check_metadata(data["list"])
    if operation == ITEM_GET:
        if principal_id(data["item_unique_id"]) != data["item_unique_id"]:
            raise ValueError()
        for key in ("item_before", "item_after"):
            graph._check_source(data[key])
        _check_metadata(data["item"])
    elif any(data[k] is not None for k in ("item", "item_unique_id", "item_before", "item_after")):
        raise ValueError()
    return 0, False


def _validated_evidence(operation, args, evidence):
    if type(evidence) is dict:
        if set(evidence) != {"provider", "operation", "external_id", "retrieved_at", "data", "verified"}:
            raise ValueError()
        evidence = Evidence(**evidence)
    if (
        type(evidence) is not Evidence
        or evidence.provider != PROVIDER
        or evidence.operation != operation
        or evidence.external_id != canonical_arguments(operation, args).get("item_id", args["list_id"])
        or evidence.verified is not True
    ):
        raise ValueError()
    _timestamp(evidence.retrieved_at)
    _receipt_counts(operation, args, evidence.data)
    return evidence


def transient_display(operation, args, evidence):
    try:
        checked = _validated_evidence(operation, args, evidence)
        return json.loads(
            json.dumps(
                {
                    "metadata_retention": RETENTION,
                    "list": checked.data["list"],
                    "item": checked.data["item"],
                    "group_membership_verified": False,
                    "ownership_verified": False,
                },
                ensure_ascii=True,
            )
        )
    except _ERR:
        return None


def durable_audit_receipt(operation, args, evidence):
    try:
        checked = _validated_evidence(operation, args, evidence)
        return {
            "provider": PROVIDER,
            "operation": operation,
            "verified": True,
            "retrieved_at": checked.retrieved_at,
            "provider_metadata_persisted": False,
        }
    except _ERR:
        return None


def render_lists_receipt(operation, args, evidence, *, profile="friend"):
    try:
        _validated_evidence(operation, args, evidence)
        return (
            "I checked the selected Microsoft Lists metadata. No other fields or memberships were retrieved."
        )
    except _ERR:
        return None
