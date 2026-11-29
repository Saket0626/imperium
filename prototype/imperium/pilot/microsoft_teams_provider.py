"""One exact owner-admitted Microsoft Teams channel metadata GET.

Delegated work/school identity only; no inventory, messages, members, links,
email, description, cross-tenant/shared channel, recipient or write authority.
Transient-only, no model context or durable provider metadata.
"""

from dataclasses import dataclass, field
from hashlib import sha256
import re
import json
import math
import time
from urllib.parse import quote

import requests

from .contracts import Evidence, ProviderError
from .google import _schema, _string, _validate, _unique_json_object, _reject_json_constant
from . import microsoft_todo_provider as graph

NAMESPACE = "microsoft-teams-read"
PROVIDER = "microsoft-teams"
API = "https://graph.microsoft.com/v1.0"
CHANNEL_GET = "microsoft-teams.channel.get"
USER_READ = "User.Read"
CHANNEL_READ_BASIC = "Channel.ReadBasic.All"
SCOPES = frozenset({USER_READ, CHANNEL_READ_BASIC})
PERSONAL_TENANT = graph.PERSONAL_TENANT
SOURCE = (
    "Microsoft Graph v1.0 delegated exact admitted team/channel metadata GET; access not membership proof"
)
RETENTION = "transient-only"
MAX_CHANNELS = 20
MAX_RESPONSE = 65536
MAX_SECONDS = 30.0
MAX_TOKEN = graph.MAX_TOKEN
MAX_CHANNEL_ID = 220
MAX_LABEL = 512
_TOKEN = graph._TOKEN
_GUID = graph._GUID
_CHANNEL_PATTERN = r"19:[A-Za-z0-9_-]{1,200}@thread\.tacv2"
_CHANNEL = re.compile(_CHANNEL_PATTERN + r"\Z", re.ASCII)
CHANNEL_FIELDS = "id,displayName,membershipType,isArchived,createdDateTime,tenantId"
_CAP_ARGS = _schema(
    {
        "team_id": _string(36, pattern=r"^[0-9A-Fa-f-]{36}$"),
        "channel_id": _string(MAX_CHANNEL_ID, pattern="^" + _CHANNEL_PATTERN + "$"),
    },
    ["team_id", "channel_id"],
)
CAPABILITIES = {
    CHANNEL_GET: {
        "description": "Read one exact independently admitted Microsoft Teams standard-channel metadata record under its literal team/channel ID. No members, messages, descriptions, URLs, email, discovery or writes. Access is not user membership proof.",
        "mutation": False,
        "scopes": sorted(SCOPES),
        "parameters": _CAP_ARGS,
    }
}


def principal_id(value):
    try:
        return graph.principal_id(value)
    except ProviderError:
        raise ProviderError("microsoft-teams-identity-invalid") from None


def channel_id(value, *, argument=False):
    if type(value) is not str or not _CHANNEL.fullmatch(value):
        raise ProviderError("invalid-arguments" if argument else "microsoft-teams-response-invalid")
    return value


@dataclass(frozen=True, order=True)
class ChannelBinding:
    team_id: str
    channel_id: str


def admitted_channels(rows):
    if type(rows) is not tuple or not 1 <= len(rows) <= MAX_CHANNELS:
        raise ProviderError("microsoft-teams-admission-invalid")
    try:
        selected = set()
        for row in rows:
            if type(row) is not ChannelBinding or principal_id(row.team_id) != row.team_id:
                raise ValueError()
            channel_id(row.channel_id, argument=True)
            selected.add(row)
        if len(selected) != len(rows) or len({row.channel_id for row in selected}) != len(rows):
            raise ValueError()
        return frozenset(selected)
    except (ValueError, TypeError, ProviderError):
        raise ProviderError("microsoft-teams-admission-invalid") from None


@dataclass(frozen=True)
class MicrosoftTeamsGrant:
    namespace: str
    account_id: str
    subject: str
    tenant_id: str
    revision: int
    account_epoch: int
    scopes: frozenset[str]
    channels: tuple[ChannelBinding, ...]
    access_token: str = field(repr=False)
    expires_at: float


def canonical_arguments(operation, args):
    if type(operation) is not str or operation != CHANNEL_GET:
        raise ProviderError("unsupported-capability")
    _validate(args, CAPABILITIES[operation]["parameters"])
    return {
        "team_id": principal_id(args["team_id"]),
        "channel_id": channel_id(args["channel_id"], argument=True),
    }


def _text(value, limit, *, empty=False):
    try:
        return graph._text(value, limit, empty=empty)
    except ProviderError:
        raise ProviderError("microsoft-teams-response-invalid") from None


def _timestamp(value):
    try:
        if type(value) is not str or not re.fullmatch(
            r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,9})?(?:Z|\+00:00)",
            value,
            re.ASCII,
        ):
            raise ProviderError("microsoft-teams-response-invalid")
        return graph._timestamp(value)
    except ProviderError:
        raise ProviderError("microsoft-teams-response-invalid") from None


def _utc(now):
    return graph._utc(now)


def _annotation(value):
    for key, limit in (("@odata.context", 4096), ("@odata.etag", 512)):
        if key in value:
            _text(value[key], limit)


def _channel(value, selected, tenant):
    if (
        type(value) is not dict
        or set(value) - set(CHANNEL_FIELDS.split(",")) - {"@odata.context", "@odata.type", "@odata.etag"}
        or value.get("@odata.type", "#microsoft.graph.channel") != "#microsoft.graph.channel"
        or channel_id(value.get("id")) != selected.channel_id
        or principal_id(value.get("tenantId")) != tenant
        or value.get("membershipType") != "standard"
        or value.get("isArchived") is not None
        and type(value["isArchived"]) is not bool
    ):
        raise ProviderError("microsoft-teams-channel-mismatch")
    _annotation(value)
    return {
        "team_id": selected.team_id,
        "channel_id": selected.channel_id,
        "display_name": _text(value.get("displayName"), MAX_LABEL),
        "membership_type": "standard",
        "is_archived": value.get("isArchived"),
        "created_at": None if value.get("createdDateTime") is None else _timestamp(value["createdDateTime"]),
    }


class MicrosoftTeamsConnector:
    def __init__(
        self,
        account_id,
        subject,
        tenant_id,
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
            raise ProviderError("microsoft-teams-transient-host-required")
        if (
            type(account_id) is not str
            or not graph._ACCOUNT.fullmatch(account_id)
            or principal_id(subject) != subject
            or principal_id(tenant_id) != tenant_id
            or tenant_id == PERSONAL_TENANT
            or type(revision) is not int
            or revision <= 0
            or type(account_epoch) is not int
            or account_epoch < 0
            or not all(callable(x) for x in (load_grant, clock, monotonic))
        ):
            raise ProviderError("microsoft-teams-connection-invalid")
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
            raise ProviderError("microsoft-teams-read-deadline")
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
            raise ProviderError("microsoft-teams-connection-unavailable") from None
        if (
            type(grant) is not MicrosoftTeamsGrant
            or grant.namespace != NAMESPACE
            or grant.account_id != self.account_id
            or grant.subject != self.subject
            or grant.tenant_id != self.tenant_id
            or type(grant.revision) is not int
            or grant.revision != self.revision
            or type(grant.account_epoch) is not int
            or grant.account_epoch != self.account_epoch
            or expected is not None
            and grant != expected
        ):
            raise ProviderError("microsoft-teams-connection-changed")
        if type(grant.scopes) is not frozenset or grant.scopes != SCOPES:
            raise ProviderError("microsoft-teams-scope-missing-or-unapproved")
        if selected not in admitted_channels(grant.channels):
            raise ProviderError("microsoft-teams-not-admitted")
        if (
            type(grant.access_token) is not str
            or not 8 <= len(grant.access_token) <= MAX_TOKEN
            or not _TOKEN.fullmatch(grant.access_token)
        ):
            raise ProviderError("microsoft-teams-credential-invalid")
        now = self._clock()
        if (
            type(now) not in (float, int)
            or not math.isfinite(now)
            or type(grant.expires_at) not in (float, int)
            or not math.isfinite(grant.expires_at)
            or not now < grant.expires_at <= 253402300799
        ):
            raise ProviderError("microsoft-teams-reconnect-required")
        if not allowed():
            raise ProviderError("permission-revoked")
        return grant, self._remaining(deadline)

    def _get(self, kind, selected, grant, authorized, deadline):
        _, remaining = self._checkpoint(selected, authorized, deadline, grant)
        if kind == "me":
            url, params = API + "/me", {"$select": "id"}
        elif kind == "organization":
            url, params = API + "/organization", {"$select": "id"}
        elif kind == "channel":
            url, params = (
                API
                + "/teams/"
                + selected.team_id
                + "/channels/"
                + quote(channel_id(selected.channel_id, argument=True), safe=""),
                {"$select": CHANNEL_FIELDS},
            )
        else:
            raise ProviderError("microsoft-teams-unsupported-read")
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
                        401: "microsoft-teams-reconnect-required",
                        403: "microsoft-teams-access-denied",
                        404: "microsoft-teams-resource-unavailable",
                        410: "microsoft-teams-resource-unavailable",
                        429: "microsoft-teams-rate-limited",
                    }.get(status, "microsoft-teams-http-error")
                    if type(status) is int
                    else "microsoft-teams-http-error"
                )
                raise ProviderError(code)
            if response.headers.get("Content-Type", "").split(";", 1)[
                0
            ].strip().lower() != "application/json" or response.headers.get("Content-Encoding") not in (
                None,
                "identity",
            ):
                raise ProviderError("microsoft-teams-response-invalid")
            chunks, size = [], 0
            for chunk in response.iter_content(16384):
                self._remaining(deadline)
                if type(chunk) is not bytes:
                    raise ProviderError("microsoft-teams-response-invalid")
                size += len(chunk)
                if size > MAX_RESPONSE:
                    raise ProviderError("microsoft-teams-response-limit")
                chunks.append(chunk)
            raw = b"".join(chunks)
            value = json.loads(
                raw.decode("utf-8"),
                object_pairs_hook=_unique_json_object,
                parse_constant=_reject_json_constant,
            )
            if type(value) is not dict:
                raise ProviderError("microsoft-teams-response-invalid")
            proof = {"sha256": sha256(raw).hexdigest(), "retrieved_at": _utc(self._clock())}
            request_id = response.headers.get("request-id")
            if (
                type(request_id) is str
                and _GUID.fullmatch(request_id)
                and request_id.replace("-", "") != "0" * 32
            ):
                proof["request_id"] = request_id.lower()
        except requests.RequestException:
            raise ProviderError("microsoft-teams-network-error") from None
        except (ValueError, TypeError, AttributeError, UnicodeError, RecursionError, OverflowError):
            raise ProviderError("microsoft-teams-response-invalid") from None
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
            raise ProviderError("microsoft-teams-identity-mismatch")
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
            raise ProviderError("microsoft-teams-tenant-mismatch")
        _annotation(value)
        return {"me": me, "organization": organization}

    def execute(self, operation, args, operation_id, authorized):
        selected = ChannelBinding(**canonical_arguments(operation, args))
        deadline = self._monotonic() + MAX_SECONDS
        grant, _ = self._checkpoint(selected, authorized, deadline)
        identity_before = self._identity(selected, grant, authorized, deadline)
        raw, channel_response = self._get("channel", selected, grant, authorized, deadline)
        channel = _channel(raw, selected, grant.tenant_id)
        identity_after = self._identity(selected, grant, authorized, deadline)
        self._checkpoint(selected, authorized, deadline, grant)
        return Evidence(
            PROVIDER,
            operation,
            selected.channel_id,
            _utc(self._clock()),
            {
                "team_id": selected.team_id,
                "channel_id": selected.channel_id,
                "channel": channel,
                "channel_response": channel_response,
                "channel_fields": CHANNEL_FIELDS,
                "account_id": self.account_id,
                "microsoft_subject": self.subject,
                "microsoft_tenant_id": self.tenant_id,
                "tenant_verification": "organization-id-bracketed",
                "grant_namespace": NAMESPACE,
                "connection_revision": self.revision,
                "admission_epoch": self.account_epoch,
                "account_epoch": self.account_epoch,
                "source": SOURCE,
                "untrusted_content": True,
                "identity_before": identity_before,
                "identity_after": identity_after,
                "metadata_retention": RETENTION,
                "user_membership_verified": False,
                "messages_retrieved": False,
                "members_retrieved": False,
                "links_retrieved": False,
                "email_retrieved": False,
                "description_retrieved": False,
                "recipient_authorized": False,
                "auto_import": False,
            },
        )


def _check_identity(value):
    if type(value) is not dict or set(value) != {"me", "organization"}:
        raise ValueError()
    graph._check_source(value["me"])
    graph._check_source(value["organization"])


_DISPLAY_FIELDS = ("display_name", "membership_type", "is_archived", "created_at")
_NEGATIVES = {
    "user_membership_verified",
    "messages_retrieved",
    "members_retrieved",
    "links_retrieved",
    "email_retrieved",
    "description_retrieved",
    "recipient_authorized",
    "auto_import",
}


def _receipt_counts(operation, args, data):
    selected = canonical_arguments(operation, args)
    required = {
        "team_id",
        "channel_id",
        "channel",
        "channel_response",
        "channel_fields",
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
        "metadata_retention",
    } | _NEGATIVES
    if (
        type(data) is not dict
        or not required <= set(data)
        or set(data) - required - {"task_epoch"}
        or ("task_epoch" in data and (type(data["task_epoch"]) is not int or data["task_epoch"] < 0))
        or any(data[key] != value for key, value in selected.items())
        or data["channel_fields"] != CHANNEL_FIELDS
        or data["source"] != SOURCE
        or data["metadata_retention"] != RETENTION
        or data["grant_namespace"] != NAMESPACE
        or data["untrusted_content"] is not True
        or type(data["account_id"]) is not str
        or not graph._ACCOUNT.fullmatch(data["account_id"])
        or principal_id(data["microsoft_subject"]) != data["microsoft_subject"]
        or principal_id(data["microsoft_tenant_id"]) != data["microsoft_tenant_id"]
        or data["microsoft_tenant_id"] == PERSONAL_TENANT
        or type(data["connection_revision"]) is not int
        or data["connection_revision"] <= 0
        or type(data["admission_epoch"]) is not int
        or data["admission_epoch"] < 0
        or type(data["account_epoch"]) is not int
        or data["account_epoch"] != data["admission_epoch"]
        or data["tenant_verification"] != "organization-id-bracketed"
        or any(data[key] is not False for key in _NEGATIVES)
    ):
        raise ValueError()
    for key in ("identity_before", "identity_after"):
        _check_identity(data[key])
    graph._check_source(data["channel_response"])
    channel = data["channel"]
    if (
        type(channel) is not dict
        or set(channel) != {"team_id", "channel_id", *_DISPLAY_FIELDS}
        or any(channel[key] != value for key, value in selected.items())
        or channel["membership_type"] != "standard"
        or channel["is_archived"] is not None
        and type(channel["is_archived"]) is not bool
    ):
        raise ValueError()
    _text(channel["display_name"], MAX_LABEL)
    if channel["created_at"] is not None:
        _timestamp(channel["created_at"])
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
        or evidence.external_id != canonical_arguments(operation, args)["channel_id"]
        or evidence.verified is not True
    ):
        raise ValueError()
    _timestamp(evidence.retrieved_at)
    _receipt_counts(operation, args, evidence.data)
    return evidence


_RECEIPT_ERRORS = (ProviderError, ValueError, TypeError, KeyError, AttributeError, OverflowError)


def transient_display(operation, args, evidence):
    try:
        checked = _validated_evidence(operation, args, evidence)
        return {
            "metadata_retention": RETENTION,
            "channel": {key: checked.data["channel"][key] for key in _DISPLAY_FIELDS},
            "user_membership_verified": False,
            "recipient_authorized": False,
            "auto_import": False,
        }
    except _RECEIPT_ERRORS:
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
    except _RECEIPT_ERRORS:
        return None


def render_microsoft_teams_receipt(operation, args, evidence, *, profile="friend"):
    try:
        _validated_evidence(operation, args, evidence)
        return "I checked that channel's basic metadata. This confirms exact resource access, not your membership; no messages or members were retrieved."
    except _RECEIPT_ERRORS:
        return None
