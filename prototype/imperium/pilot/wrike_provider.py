"""Exact Wrike own assigned base weekly work schedule; transient only."""

from dataclasses import dataclass, field
from hashlib import sha256
import json
import math
import re
import time

import requests

from .contracts import Evidence, ProviderError
from .google import (
    _schema,
    _string,
    _validate,
    _unique_json_object,
    _reject_json_constant,
)


from . import google_tasks_provider as common

NAMESPACE = "wrike-read"
PROVIDER = "wrike"
SCOPES = frozenset({"wsReadOnly", "amReadOnlyWorkSchedule"})
HOSTS = frozenset({"www.wrike.com", "app-eu.wrike.com", "app-us2.wrike.com"})
SCHEDULE_GET = "wrike.schedule.get"
SOURCE = "Wrike v4 exact current active account owner self-assigned base work schedule; no exceptions, time blocks or actual availability proof."
RETENTION = "transient-only"
MAX_RESPONSE, MAX_SECONDS = 65536, 30.0
_ACCOUNT, _TOKEN = common._ACCOUNT, common._TOKEN
_SUBJECT = re.compile(r"[A-Z0-9]{8}\Z", re.ASCII)
_ID_PATTERN = r"[A-Z0-9]{16}"
_ID = re.compile(_ID_PATTERN + r"\Z", re.ASCII)
_CLIENT = re.compile(r"[A-Za-z0-9_-]{1,256}\Z", re.ASCII)
_ID_SCHEMA = _string(16, pattern="^" + _ID_PATTERN + "$")
CAPABILITIES = {
    SCHEDULE_GET: {
        "description": "Read one independently admitted currently assigned owner base work schedule, workdays and explicitly reported base daily capacity only. No holidays, PTO, other users or actual availability.",
        "mutation": False,
        "scopes": sorted(SCOPES),
        "parameters": _schema({"schedule_id": _ID_SCHEMA}, ["schedule_id"]),
    }
}


@dataclass(frozen=True)
class WrikeGrant:
    namespace: str
    account_id: str
    subject: str
    wrike_account_id: str
    client_id: str
    api_host: str
    schedule_id: str
    revision: int
    account_epoch: int
    scopes: frozenset[str]
    access_token: str = field(repr=False)
    expires_at: float = 0.0


def _matches(value, pattern):
    return type(value) is str and pattern.fullmatch(value) is not None


def schedule_id(value, *, argument=False):
    if not _matches(value, _ID):
        raise ProviderError("invalid-arguments" if argument else "wrike-identifier-invalid")
    return value


def canonical_arguments(operation, args):
    if type(operation) is not str or operation != SCHEDULE_GET:
        raise ProviderError("unsupported-capability")
    _validate(args, CAPABILITIES[operation]["parameters"])
    return {"schedule_id": schedule_id(args["schedule_id"], argument=True)}


_utc, _timestamp, _literal, _proof = common._utc, common._timestamp, common._literal, common._check_proof


def _single(value, kind):
    if (
        type(value) is not dict
        or set(value) != {"kind", "data"}
        or value["kind"] != kind
        or type(value["data"]) is not list
        or len(value["data"]) != 1
        or type(value["data"][0]) is not dict
    ):
        raise ProviderError("wrike-singleton-unverified")
    return value["data"][0]


# Current-self endpoint has a documented broad baseline identity representation. Only exact actor/account/schedule facts inspected; all other literal discarded.
_SELF_KEYS = {
    "id",
    "type",
    "me",
    "deleted",
    "workScheduleId",
    "profiles",
    "firstName",
    "lastName",
    "avatarUrl",
    "timezone",
    "locale",
    "companyName",
    "title",
    "phone",
    "location",
    "primaryEmail",
}


def _identity(value, grant):
    row = _single(value, "contacts")
    if (
        set(row) - _SELF_KEYS
        or row.get("id") != grant.subject
        or row.get("type") != "Person"
        or row.get("me") is not True
        or row.get("deleted") is not False
        or row.get("workScheduleId") != grant.schedule_id
        or type(row.get("profiles")) is not list
        or len(row["profiles"]) != 1
    ):
        raise ProviderError("wrike-identity-assignment-mismatch")
    profile = row["profiles"][0]
    if (
        type(profile) is not dict
        or set(profile) != {"accountId", "active", "admin", "email", "external", "owner", "role"}
        or profile["accountId"] != grant.wrike_account_id
        or profile["active"] is not True
        or profile["external"] is not False
        or profile["owner"] is not True
        or profile["role"] != "User"
        or type(profile["admin"]) is not bool
    ):
        raise ProviderError("wrike-account-owner-mismatch")


_DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


def _schedule(value, selected):
    row = _single(value, "workschedules")
    if (
        set(row) != {"id", "title", "scheduleType", "workweek"}
        or row["id"] != selected
        or row["scheduleType"] not in ("Default", "Custom")
        or type(row["workweek"]) is not list
        or not 1 <= len(row["workweek"]) <= 7
    ):
        raise ProviderError("wrike-schedule-mismatch")
    days = {}
    for group in row["workweek"]:
        if (
            type(group) is not dict
            or "workDays" not in group
            or set(group) - {"workDays", "capacityMinutes"}
            or type(group["workDays"]) is not list
            or not 1 <= len(group["workDays"]) <= 7
        ):
            raise ProviderError("wrike-workweek-invalid")
        capacity = None
        if "capacityMinutes" in group:
            capacity = group["capacityMinutes"]
            if (
                type(capacity) not in (int, float)
                or not 0 < capacity <= 1440
                or not math.isfinite(capacity)
                or capacity != int(capacity)
            ):
                raise ProviderError("wrike-capacity-invalid")
            capacity = int(capacity)
        for day in group["workDays"]:
            if type(day) is not str or day not in _DAYS or day in days:
                raise ProviderError("wrike-workweek-invalid")
            days[day] = capacity
    return {
        "title": _literal(row["title"], 512),
        "schedule_type": row["scheduleType"],
        "workdays": [{"day": day, "capacity_minutes": days[day]} for day in _DAYS if day in days],
    }


class WrikeConnector:
    """Exact assigned base schedule; no user or task inventory."""

    def __init__(
        self,
        account_id,
        subject,
        wrike_account_id,
        client_id,
        api_host,
        schedule_id_value,
        revision,
        account_epoch,
        load_grant,
        *,
        transient_output=False,
        session=None,
        clock=time.time,
        monotonic=time.monotonic,
    ):
        # Existing generic durable Evidence paths must not accidentally use this
        # connector. Caller needs a verified transient-only host boundary.
        if transient_output is not True:
            raise ProviderError("wrike-transient-host-required")
        if (
            not _matches(account_id, _ACCOUNT)
            or not _matches(subject, _SUBJECT)
            or not _matches(wrike_account_id, _SUBJECT)
            or not _matches(client_id, _CLIENT)
            or type(api_host) is not str
            or api_host not in HOSTS
            or not _matches(schedule_id_value, _ID)
            or type(revision) is not int
            or revision <= 0
            or type(account_epoch) is not int
            or account_epoch < 0
            or not all(callable(value) for value in (load_grant, clock, monotonic))
        ):
            raise ProviderError("wrike-connection-invalid")
        self.account_id, self.subject, self.revision, self.account_epoch = (
            account_id,
            subject,
            revision,
            account_epoch,
        )
        self.wrike_account_id, self.client_id, self.api_host, self.schedule_id = (
            wrike_account_id,
            client_id,
            api_host,
            schedule_id_value,
        )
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
            raise ProviderError("wrike-read-deadline")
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
            raise ProviderError("wrike-connection-unavailable") from None
        if (
            type(grant) is not WrikeGrant
            or grant.namespace != NAMESPACE
            or grant.account_id != self.account_id
            or grant.subject != self.subject
            or grant.wrike_account_id != self.wrike_account_id
            or grant.client_id != self.client_id
            or grant.api_host != self.api_host
            or grant.schedule_id != self.schedule_id
            or type(grant.revision) is not int
            or grant.revision != self.revision
            or type(grant.account_epoch) is not int
            or grant.account_epoch != self.account_epoch
            or (expected is not None and grant != expected)
        ):
            raise ProviderError("wrike-connection-changed")
        if type(grant.scopes) is not frozenset or grant.scopes != SCOPES:
            raise ProviderError("wrike-scope-missing-or-unapproved")
        if selected != self.schedule_id:
            raise ProviderError("wrike-schedule-not-admitted")
        if (
            type(grant.access_token) is not str
            or not 1 <= len(grant.access_token) <= 4096
            or not _TOKEN.fullmatch(grant.access_token)
        ):
            raise ProviderError("wrike-credential-invalid")
        now = self._clock()
        if (
            type(now) not in (int, float)
            or not math.isfinite(now)
            or type(grant.expires_at) not in (int, float)
            or not now < grant.expires_at <= min(253402300799, now + 3600)
            or not math.isfinite(grant.expires_at)
        ):
            raise ProviderError("wrike-reconnect-required")
        if not allowed():
            raise ProviderError("permission-revoked")
        return grant, self._remaining(deadline)

    def _get(self, kind, selected, grant, authorized, deadline):
        _, remaining = self._checkpoint(selected, authorized, deadline, grant)
        api = "https://" + self.api_host + "/api/v4"
        if kind == "identity":
            url, params = api + "/contacts", {"me": "true", "fields": '["workScheduleId"]'}
        elif kind == "schedule":
            url, params = api + "/workschedules/" + schedule_id(selected, argument=True), {}
        else:
            raise ProviderError("wrike-unsupported-read")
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
            if type(response.status_code) is not int or response.status_code != 200:
                code = (
                    {
                        401: "wrike-reconnect-required",
                        403: "wrike-access-denied",
                        404: "wrike-schedule-not-found",
                        429: "wrike-rate-limited",
                    }.get(response.status_code, "wrike-http-error")
                    if type(response.status_code) is int
                    else "wrike-http-error"
                )
                raise ProviderError(code)
            if response.headers.get("Content-Type", "").split(";", 1)[
                0
            ].strip().lower() != "application/json" or response.headers.get("Content-Encoding") not in (
                None,
                "identity",
            ):
                raise ProviderError("wrike-response-invalid")
            chunks, size = [], 0
            for chunk in response.iter_content(16384):
                self._checkpoint(selected, authorized, deadline, grant)
                if type(chunk) is not bytes:
                    raise ProviderError("wrike-response-invalid")
                size += len(chunk)
                if size > MAX_RESPONSE:
                    raise ProviderError("wrike-response-limit")
                chunks.append(chunk)
            raw = b"".join(chunks)
            value = json.loads(
                raw.decode("utf-8"),
                object_pairs_hook=_unique_json_object,
                parse_constant=_reject_json_constant,
            )
            if type(value) is not dict or "error" in value:
                raise ProviderError("wrike-response-invalid")
        except requests.RequestException:
            raise ProviderError("wrike-network-error") from None
        except (ValueError, UnicodeError, RecursionError, TypeError, AttributeError, OverflowError):
            raise ProviderError("wrike-response-invalid") from None
        finally:
            if response is not None:
                try:
                    response.close()
                except Exception:
                    pass
        self._checkpoint(selected, authorized, deadline, grant)
        return value, {"sha256": sha256(raw).hexdigest(), "retrieved_at": _utc(self._clock())}

    def _identity(self, selected, grant, authorized, deadline):
        value, proof = self._get("identity", selected, grant, authorized, deadline)
        _identity(value, grant)
        return proof

    def execute(self, operation, args, operation_id, authorized):
        selected = canonical_arguments(operation, args)["schedule_id"]
        deadline = self._monotonic() + MAX_SECONDS
        grant, _ = self._checkpoint(selected, authorized, deadline)
        identity_before = self._identity(selected, grant, authorized, deadline)
        raw, schedule_before = self._get("schedule", selected, grant, authorized, deadline)
        metadata = _schedule(raw, selected)
        raw, schedule_after = self._get("schedule", selected, grant, authorized, deadline)
        if metadata != _schedule(raw, selected):
            raise ProviderError("wrike-schedule-changed")
        identity_after = self._identity(selected, grant, authorized, deadline)
        self._checkpoint(selected, authorized, deadline, grant)
        return Evidence(
            PROVIDER,
            operation,
            selected,
            _utc(self._clock()),
            {
                "schedule_id": selected,
                "schedule": metadata,
                "account_id": self.account_id,
                "wrike_subject": self.subject,
                "wrike_account_id": self.wrike_account_id,
                "client_id": self.client_id,
                "api_host": self.api_host,
                "grant_namespace": NAMESPACE,
                "connection_revision": self.revision,
                "admission_epoch": self.account_epoch,
                "account_epoch": self.account_epoch,
                "identity_before": identity_before,
                "identity_after": identity_after,
                "schedule_before": schedule_before,
                "schedule_after": schedule_after,
                "metadata_retention": RETENTION,
                "source": SOURCE,
                "untrusted_content": True,
                "actual_availability_verified": False,
                "recipient_authorized": False,
                "auto_import": False,
            },
        )


_FIELDS = {
    "schedule_id",
    "schedule",
    "account_id",
    "wrike_subject",
    "wrike_account_id",
    "client_id",
    "api_host",
    "grant_namespace",
    "connection_revision",
    "admission_epoch",
    "account_epoch",
    "identity_before",
    "identity_after",
    "schedule_before",
    "schedule_after",
    "metadata_retention",
    "source",
    "untrusted_content",
    "actual_availability_verified",
    "recipient_authorized",
    "auto_import",
}
_ERR = (ProviderError, ValueError, KeyError, TypeError, AttributeError, OverflowError)


def _receipt_counts(operation, args, data):
    args = canonical_arguments(operation, args)
    if (
        type(data) is not dict
        or not _FIELDS <= set(data)
        or set(data) - _FIELDS - {"task_epoch"}
        or data["schedule_id"] != args["schedule_id"]
        or not _matches(data["account_id"], _ACCOUNT)
        or not _matches(data["wrike_subject"], _SUBJECT)
        or not _matches(data["wrike_account_id"], _SUBJECT)
        or not _matches(data["client_id"], _CLIENT)
        or type(data["api_host"]) is not str
        or data["api_host"] not in HOSTS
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
            for k in ("actual_availability_verified", "recipient_authorized", "auto_import")
        )
    ):
        raise ValueError()
    for key in ("identity_before", "identity_after", "schedule_before", "schedule_after"):
        _proof(data[key])
    value = data["schedule"]
    if (
        type(value) is not dict
        or set(value) != {"title", "schedule_type", "workdays"}
        or value["schedule_type"] not in ("Default", "Custom")
        or type(value["workdays"]) is not list
        or not 1 <= len(value["workdays"]) <= 7
    ):
        raise ValueError()
    _literal(value["title"], 512)
    last = -1
    for row in value["workdays"]:
        if (
            type(row) is not dict
            or set(row) != {"day", "capacity_minutes"}
            or row["day"] not in _DAYS
            or _DAYS.index(row["day"]) <= last
            or (
                row["capacity_minutes"] is not None
                and (type(row["capacity_minutes"]) is not int or not 0 < row["capacity_minutes"] <= 1440)
            )
        ):
            raise ValueError()
        last = _DAYS.index(row["day"])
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
        or evidence.external_id != canonical_arguments(operation, args)["schedule_id"]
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
                    "schedule": checked.data["schedule"],
                    "actual_availability_verified": False,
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


def render_wrike_receipt(operation, args, evidence, *, profile="friend"):
    try:
        _validated_evidence(operation, args, evidence)
        return "I checked your selected base Wrike work schedule. It does not establish actual availability."
    except _ERR:
        return None
