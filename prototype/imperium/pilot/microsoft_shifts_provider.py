"""Exact self-assigned shared Microsoft Teams shift times, transient only."""

from dataclasses import dataclass, field
from datetime import datetime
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

NAMESPACE = "microsoft-shifts-read"
PROVIDER = "microsoft-shifts"
API = "https://graph.microsoft.com/v1.0"
SHIFT_GET = "shifts.shift.get"
SCOPES = frozenset({"User.Read", "Schedule.Read.All"})
ENTITLEMENT = "existing-licensed-organizational-shifts-admin-consent"
TEAM_PATTERN = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
PERSONAL_TENANT = graph.PERSONAL_TENANT
SOURCE = "Microsoft Graph v1.0 delegated exact admitted self-assigned shared shift times; not team membership, ownership or attendance."
RETENTION = "transient-only"
MAX_RESPONSE, MAX_SECONDS, MAX_TOKEN = 65536, 30.0, graph.MAX_TOKEN
_TOKEN, _GUID = graph._TOKEN, graph._GUID
_ID_PATTERN = r"SHFT_[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
_ID = re.compile(_ID_PATTERN + r"\Z", re.ASCII)
CAPABILITIES = {
    SHIFT_GET: {
        "description": "Read exact admitted self-assigned shared shift start and end in UTC; no draft, attendance, notes, coworkers or writes.",
        "mutation": False,
        "scopes": sorted(SCOPES),
        "parameters": _schema(
            {
                "team_id": _string(36, pattern="^" + TEAM_PATTERN + "$"),
                "shift_id": _string(41, pattern="^" + _ID_PATTERN + "$"),
            },
            ["team_id", "shift_id"],
        ),
    }
}


def principal_id(value):
    try:
        return graph.principal_id(value)
    except ProviderError:
        raise ProviderError("microsoft-shifts-identity-invalid") from None


def shift_id(value, *, argument=False):
    if type(value) is not str or not _ID.fullmatch(value) or value[5:].replace("-", "") == "0" * 32:
        raise ProviderError("invalid-arguments" if argument else "microsoft-shifts-response-invalid")
    return value


def admitted_ids(rows):
    if (
        type(rows) is not tuple
        or not 1 <= len(rows) <= 20
        or any(
            type(row) is not str or not _ID.fullmatch(row) or row[5:].replace("-", "") == "0" * 32
            for row in rows
        )
        or len(set(rows)) != len(rows)
    ):
        raise ProviderError("microsoft-shifts-admission-invalid")
    return frozenset(rows)


@dataclass(frozen=True)
class MicrosoftShiftsGrant:
    namespace: str
    account_id: str
    subject: str
    tenant_id: str
    team_id: str
    client_id: str
    revision: int
    account_epoch: int
    scopes: frozenset[str]
    shift_ids: tuple[str, ...]
    entitlement: str
    access_token: str = field(repr=False)
    expires_at: float = 0.0


def canonical_arguments(operation, args):
    if type(operation) is not str or operation != SHIFT_GET:
        raise ProviderError("unsupported-capability")
    _validate(args, CAPABILITIES[operation]["parameters"])
    if principal_id(args["team_id"]) != args["team_id"]:
        raise ProviderError("invalid-arguments")
    return {"team_id": args["team_id"], "shift_id": shift_id(args["shift_id"], argument=True)}


def _text(value, limit, *, empty=False):
    try:
        return graph._text(value, limit, empty=empty)
    except ProviderError:
        raise ProviderError("microsoft-shifts-response-invalid") from None


def _timestamp(value):
    try:
        if type(value) is not str or not re.fullmatch(
            r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,9})?(?:Z|\+00:00)",
            value,
            re.ASCII,
        ):
            raise ProviderError("microsoft-shifts-response-invalid")
        return graph._timestamp(value)
    except ProviderError:
        raise ProviderError("microsoft-shifts-response-invalid") from None


def _utc(now):
    return graph._utc(now)


def _annotation(value):
    for key, limit in (("@odata.context", 4096), ("@odata.etag", 512)):
        if key in value:
            _text(value[key], limit)


def _project_times(value):
    if type(value) is not dict or set(value) != {"start_at", "end_at", "modified_at"}:
        raise ProviderError("microsoft-shifts-response-invalid")
    result = {key: _timestamp(stamp) for key, stamp in value.items()}

    def instant(stamp):
        # Sort whole seconds and zero-padded fractional seconds separately; never round Graph precision.
        whole = stamp[:19]
        fraction = stamp[20:].split("Z", 1)[0].split("+", 1)[0] if stamp[19:20] == "." else ""
        return datetime.fromisoformat(whole), fraction.ljust(9, "0")

    if instant(result["start_at"]) >= instant(result["end_at"]):
        raise ProviderError("microsoft-shifts-time-invalid")
    return result


def _shift(value, selected, subject):
    required = {"id", "userId", "sharedShift", "draftShift", "isStagedForDeletion", "lastModifiedDateTime"}
    allowed = required | {
        "createdBy",
        "createdDateTime",
        "lastModifiedBy",
        "schedulingGroupId",
        "@odata.context",
        "@odata.type",
        "@odata.etag",
    }
    if (
        type(value) is not dict
        or not required <= set(value)
        or set(value) - allowed
        or value.get("@odata.type", "#microsoft.graph.shift")
        not in ("#microsoft.graph.shift", "microsoft.graph.shift")
        or shift_id(value["id"]) != selected
        or principal_id(value["userId"]) != subject
        or value["draftShift"] is not None
        or value["isStagedForDeletion"] is not False
    ):
        raise ProviderError("microsoft-shifts-shift-mismatch")
    _annotation(value)
    shared = value["sharedShift"]
    if (
        type(shared) is not dict
        or not {"startDateTime", "endDateTime"} <= set(shared)
        or set(shared)
        - {"startDateTime", "endDateTime", "activities", "displayName", "notes", "theme", "@odata.type"}
        or shared.get("@odata.type", "#microsoft.graph.shiftItem")
        not in ("#microsoft.graph.shiftItem", "microsoft.graph.shiftItem")
    ):
        raise ProviderError("microsoft-shifts-shared-invalid")
    # Raw notes, activity, labels and other identities are unavoidable in Graph's exact GET;
    # intentionally never extract those values or hash the broader raw payload.
    return _project_times(
        {
            "start_at": shared["startDateTime"],
            "end_at": shared["endDateTime"],
            "modified_at": value["lastModifiedDateTime"],
        }
    ), value.get("@odata.etag")


class MicrosoftShiftsConnector:
    def __init__(
        self,
        account_id,
        subject,
        tenant_id,
        team_id,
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
            raise ProviderError("microsoft-shifts-transient-host-required")
        if (
            type(account_id) is not str
            or not graph._ACCOUNT.fullmatch(account_id)
            or principal_id(subject) != subject
            or principal_id(tenant_id) != tenant_id
            or tenant_id == PERSONAL_TENANT
            or principal_id(team_id) != team_id
            or principal_id(client_id) != client_id
            or type(revision) is not int
            or revision <= 0
            or type(account_epoch) is not int
            or account_epoch < 0
            or not all(callable(x) for x in (load_grant, clock, monotonic))
        ):
            raise ProviderError("microsoft-shifts-connection-invalid")
        self.account_id, self.subject, self.tenant_id = account_id, subject, tenant_id
        self.team_id, self.client_id = team_id, client_id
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
            raise ProviderError("microsoft-shifts-read-deadline")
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
            raise ProviderError("microsoft-shifts-connection-unavailable") from None
        if (
            type(grant) is not MicrosoftShiftsGrant
            or grant.namespace != NAMESPACE
            or grant.account_id != self.account_id
            or grant.subject != self.subject
            or grant.tenant_id != self.tenant_id
            or grant.team_id != self.team_id
            or grant.client_id != self.client_id
            or grant.entitlement != ENTITLEMENT
            or type(grant.revision) is not int
            or grant.revision != self.revision
            or type(grant.account_epoch) is not int
            or grant.account_epoch != self.account_epoch
            or expected is not None
            and grant != expected
        ):
            raise ProviderError("microsoft-shifts-connection-changed")
        if type(grant.scopes) is not frozenset or grant.scopes != SCOPES:
            raise ProviderError("microsoft-shifts-scope-missing-or-unapproved")
        if selected not in admitted_ids(grant.shift_ids):
            raise ProviderError("microsoft-shifts-not-admitted")
        if (
            type(grant.access_token) is not str
            or not 8 <= len(grant.access_token) <= MAX_TOKEN
            or not _TOKEN.fullmatch(grant.access_token)
        ):
            raise ProviderError("microsoft-shifts-credential-invalid")
        now = self._clock()
        if (
            type(now) not in (float, int)
            or not math.isfinite(now)
            or type(grant.expires_at) not in (float, int)
            or not math.isfinite(grant.expires_at)
            or not now < grant.expires_at <= now + 7200
        ):
            raise ProviderError("microsoft-shifts-reconnect-required")
        if not allowed():
            raise ProviderError("permission-revoked")
        return grant, self._remaining(deadline)

    def _get(self, kind, selected, grant, authorized, deadline):
        _, remaining = self._checkpoint(selected, authorized, deadline, grant)
        if kind == "me":
            url, params = API + "/me", {"$select": "id,userType"}
        elif kind == "organization":
            url, params = API + "/organization", {"$select": "id"}
        elif kind == "shift":
            # Graph explicitly does not support a field mask for this exact shift route.
            url, params = (
                API
                + "/teams/"
                + self.team_id
                + "/schedule/shifts/"
                + quote(shift_id(selected, argument=True), safe=""),
                {},
            )
        else:
            raise ProviderError("microsoft-shifts-unsupported-read")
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
                        401: "microsoft-shifts-reconnect-required",
                        403: "microsoft-shifts-access-denied",
                        404: "microsoft-shifts-resource-unavailable",
                        410: "microsoft-shifts-resource-unavailable",
                        429: "microsoft-shifts-rate-limited",
                    }.get(status, "microsoft-shifts-http-error")
                    if type(status) is int
                    else "microsoft-shifts-http-error"
                )
                raise ProviderError(code)
            if response.headers.get("Content-Type", "").split(";", 1)[
                0
            ].strip().lower() != "application/json" or response.headers.get("Content-Encoding") not in (
                None,
                "identity",
            ):
                raise ProviderError("microsoft-shifts-response-invalid")
            chunks, size = [], 0
            for chunk in response.iter_content(16384):
                self._checkpoint(selected, authorized, deadline, grant)
                if type(chunk) is not bytes:
                    raise ProviderError("microsoft-shifts-response-invalid")
                size += len(chunk)
                if size > MAX_RESPONSE:
                    raise ProviderError("microsoft-shifts-response-limit")
                chunks.append(chunk)
            raw = b"".join(chunks)
            value = json.loads(
                raw.decode("utf-8"),
                object_pairs_hook=_unique_json_object,
                parse_constant=_reject_json_constant,
            )
            if type(value) is not dict:
                raise ProviderError("microsoft-shifts-response-invalid")
            if kind == "shift":
                # Project immediately: no broad raw body returned to caller or retained in proof.
                value = _shift(value, selected, grant.subject)
                hashed = json.dumps(value[0], sort_keys=True, separators=(",", ":")).encode()
            else:
                hashed = raw
            proof = {"sha256": sha256(hashed).hexdigest(), "retrieved_at": _utc(self._clock())}
            request_id = response.headers.get("request-id")
            if (
                type(request_id) is str
                and _GUID.fullmatch(request_id)
                and request_id.replace("-", "") != "0" * 32
            ):
                proof["request_id"] = request_id.lower()
        except requests.RequestException:
            raise ProviderError("microsoft-shifts-network-error") from None
        except (ValueError, TypeError, AttributeError, UnicodeError, RecursionError, OverflowError):
            raise ProviderError("microsoft-shifts-response-invalid") from None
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
        if (
            set(user) - {"id", "userType", "@odata.context"}
            or principal_id(user.get("id")) != grant.subject
            or user.get("userType") != "Member"
        ):
            raise ProviderError("microsoft-shifts-identity-mismatch")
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
            raise ProviderError("microsoft-shifts-tenant-mismatch")
        _annotation(value)
        return {"me": me, "organization": organization}

    def execute(self, operation, args, operation_id, authorized):
        target = canonical_arguments(operation, args)
        if target["team_id"] != self.team_id:
            raise ProviderError("microsoft-shifts-not-admitted")
        selected = target["shift_id"]
        deadline = self._monotonic() + MAX_SECONDS
        grant, _ = self._checkpoint(selected, authorized, deadline)
        identity_before = self._identity(selected, grant, authorized, deadline)
        projected, shift_before = self._get("shift", selected, grant, authorized, deadline)
        metadata, etag = projected
        projected, shift_after = self._get("shift", selected, grant, authorized, deadline)
        if (metadata, etag) != projected:
            raise ProviderError("microsoft-shifts-shift-changed")
        identity_after = self._identity(selected, grant, authorized, deadline)
        self._checkpoint(selected, authorized, deadline, grant)
        return Evidence(
            PROVIDER,
            operation,
            selected,
            _utc(self._clock()),
            {
                "shift_id": selected,
                "shift": metadata,
                "account_id": self.account_id,
                "microsoft_subject": self.subject,
                "microsoft_tenant_id": self.tenant_id,
                "team_id": self.team_id,
                "client_id": self.client_id,
                "tenant_verification": "organization-id-bracketed",
                "grant_namespace": NAMESPACE,
                "connection_revision": self.revision,
                "admission_epoch": self.account_epoch,
                "account_epoch": self.account_epoch,
                "identity_before": identity_before,
                "identity_after": identity_after,
                "shift_before": shift_before,
                "shift_after": shift_after,
                "metadata_retention": RETENTION,
                "source": SOURCE,
                "untrusted_content": True,
                "team_membership_verified": False,
                "ownership_verified": False,
                "attendance_verified": False,
                "recipient_authorized": False,
                "auto_import": False,
            },
        )


_FIELDS = {
    "shift_id",
    "shift",
    "account_id",
    "microsoft_subject",
    "microsoft_tenant_id",
    "team_id",
    "client_id",
    "tenant_verification",
    "grant_namespace",
    "connection_revision",
    "admission_epoch",
    "account_epoch",
    "identity_before",
    "identity_after",
    "shift_before",
    "shift_after",
    "metadata_retention",
    "source",
    "untrusted_content",
    "team_membership_verified",
    "ownership_verified",
    "attendance_verified",
    "recipient_authorized",
    "auto_import",
}
_ERR = (ProviderError, ValueError, KeyError, TypeError, AttributeError, OverflowError)


def _check_identity(value):
    if type(value) is not dict or set(value) != {"me", "organization"}:
        raise ValueError()
    graph._check_source(value["me"])
    graph._check_source(value["organization"])


def _receipt_counts(operation, args, data):
    args = canonical_arguments(operation, args)
    if (
        type(data) is not dict
        or not _FIELDS <= set(data)
        or set(data) - _FIELDS - {"task_epoch"}
        or data["shift_id"] != args["shift_id"]
        or data["team_id"] != args["team_id"]
        or type(data["account_id"]) is not str
        or not graph._ACCOUNT.fullmatch(data["account_id"])
        or any(
            principal_id(data[k]) != data[k]
            for k in ("microsoft_subject", "microsoft_tenant_id", "team_id", "client_id")
        )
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
                "attendance_verified",
                "team_membership_verified",
                "recipient_authorized",
                "auto_import",
            )
        )
    ):
        raise ValueError()
    for key in ("identity_before", "identity_after"):
        _check_identity(data[key])
    for key in ("shift_before", "shift_after"):
        graph._check_source(data[key])
    shift = data["shift"]
    if _project_times(shift) != shift:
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
        or evidence.external_id != canonical_arguments(operation, args)["shift_id"]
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
                    "shift": checked.data["shift"],
                    "team_membership_verified": False,
                    "ownership_verified": False,
                    "attendance_verified": False,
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


def render_shifts_receipt(operation, args, evidence, *, profile="friend"):
    try:
        _validated_evidence(operation, args, evidence)
        return "I checked your selected shared shift times. This does not verify attendance."
    except _ERR:
        return None
