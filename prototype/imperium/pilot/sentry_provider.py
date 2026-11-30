"""Exact Sentry owner-org metadata and one accepted error aggregate; transient only."""

from dataclasses import dataclass, field
from hashlib import sha256
import json
import math
import re
import time
from datetime import date, datetime, timezone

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

NAMESPACE = "sentry-read"
PROVIDER = "sentry"
SCOPES = frozenset({"org:read"})
API = "https://sentry.io/api/0/"
REGIONS = {"us": "https://us.sentry.io", "de": "https://de.sentry.io"}
ORG_GET = "sentry.organization.get"
ERROR_COUNT = "sentry.error_count.get"
SOURCE = "Sentry exact authenticated owner-filtered organization and accepted error ingestion aggregate as retrieved; no complete-error or vulnerability claim."
RETENTION = "transient-only"
MAX_RESPONSE, MAX_SECONDS = 131072, 30.0
_ACCOUNT, _TOKEN = common._ACCOUNT, common._TOKEN
_ID_PATTERN = r"[1-9][0-9]{0,18}"
_ID = re.compile(_ID_PATTERN + r"\Z", re.ASCII)
_CLIENT = re.compile(r"[A-Za-z0-9_-]{1,200}\Z", re.ASCII)
_ID_SCHEMA = _string(19, pattern="^" + _ID_PATTERN + "$")
_DATE_SCHEMA = _string(10, pattern="^[0-9]{4}-[0-9]{2}-[0-9]{2}$")
CAPABILITIES = {
    ORG_GET: {
        "description": "Read one exact independently admitted active Sentry owned organization title and creation timestamp; no members, projects, security settings or links.",
        "mutation": False,
        "scopes": sorted(SCOPES),
        "parameters": _schema({"organization_id": _ID_SCHEMA}, ["organization_id"]),
    },
    ERROR_COUNT: {
        "description": "Read one exact separately reviewed Sentry project accepted error ingestion aggregate for an explicit completed UTC day. No event, issue, trace or security payloads; not all errors.",
        "mutation": False,
        "scopes": sorted(SCOPES),
        "parameters": _schema(
            {"organization_id": _ID_SCHEMA, "project_id": _ID_SCHEMA, "date": _DATE_SCHEMA},
            ["organization_id", "project_id", "date"],
        ),
    },
}


@dataclass(frozen=True)
class SentryGrant:
    namespace: str
    account_id: str
    subject: str
    organization_id: str
    client_id: str
    region: str
    revision: int
    account_epoch: int
    scopes: frozenset[str]
    project_ids: tuple[str, ...]
    access_token: str = field(repr=False)
    expires_at: float = 0.0


def _matches(value, pattern):
    return type(value) is str and pattern.fullmatch(value) is not None


def resource_id(value, *, argument=False):
    if not _matches(value, _ID) or int(value) > 2**63 - 1:
        raise ProviderError("invalid-arguments" if argument else "sentry-identifier-invalid")
    return value


def admitted_ids(rows):
    if (
        type(rows) is not tuple
        or len(rows) > 20
        or any(not _matches(row, _ID) or int(row) > 2**63 - 1 for row in rows)
        or len(set(rows)) != len(rows)
    ):
        raise ProviderError("sentry-admission-invalid")
    return frozenset(rows)


def canonical_arguments(operation, args):
    if type(operation) is not str or operation not in CAPABILITIES:
        raise ProviderError("unsupported-capability")
    _validate(args, CAPABILITIES[operation]["parameters"])
    result = {"organization_id": resource_id(args["organization_id"], argument=True)}
    if operation == ERROR_COUNT:
        try:
            d = date.fromisoformat(args["date"])
        except (TypeError, ValueError):
            raise ProviderError("invalid-arguments") from None
        if d.isoformat() != args["date"]:
            raise ProviderError("invalid-arguments")
        result.update(project_id=resource_id(args["project_id"], argument=True), date=d.isoformat())
    return result


_utc, _timestamp, _literal, _proof = common._utc, common._timestamp, common._literal, common._check_proof
_OWNER_KEYS = {
    "id",
    "name",
    "slug",
    "dateCreated",
    "status",
    "links",
    "avatar",
    "features",
    "hasAuthProvider",
    "isEarlyAdopter",
    "allowMemberInvite",
    "allowMemberProjectCreation",
    "allowSuperuserAccess",
    "require2FA",
}

# Only known self-credential response shape, whose unavoidable private fields are discarded immediately.
_USER_KEYS = {
    "id",
    "name",
    "username",
    "email",
    "avatarUrl",
    "isActive",
    "isSuspended",
    "hasPasswordAuth",
    "isManaged",
    "dateJoined",
    "lastLogin",
    "has2fa",
    "lastActive",
    "isSuperuser",
    "isStaff",
    "emails",
    "experiments",
    "options",
    "flags",
    "avatar",
    "identities",
}


def _identity(value, subject):
    if (
        type(value) is not dict
        or set(value) != {"version", "auth", "user"}
        or value["version"] != "0"
        or type(value["auth"]) is not dict
        or set(value["auth"]) != {"scopes"}
        or value["auth"]["scopes"] != ["org:read"]
        or type(value["user"]) is not dict
    ):
        raise ProviderError("sentry-identity-or-scope-mismatch")
    user = value["user"]
    if (
        set(user) - _USER_KEYS
        or user.get("id") != subject
        or user.get("isActive") is not True
        or user.get("isSuspended") is not False
        or user.get("isSuperuser") is not False
        or user.get("isStaff") is not False
    ):
        raise ProviderError("sentry-identity-or-scope-mismatch")


# The header is an evidence flag, never a navigation instruction. First page and exact owner filter must have neither continuation.
_LINK_PART = re.compile(
    r'<https://(?:sentry\.io|us\.sentry\.io|de\.sentry\.io)/api/0/organizations/\?[^<>\r\n]{1,4096}>;\s*rel="(previous|next)";\s*results="false"(?:;\s*cursor="[0-9:]{1,100}")?\Z',
    re.ASCII,
)


def _closed_page(link):
    if type(link) is not str or len(link) > 10000:
        raise ProviderError("sentry-organization-page-unverified")
    parts = link.split(",")
    matches = [_LINK_PART.fullmatch(part.strip()) for part in parts]
    if (
        len(matches) != 2
        or any(m is None for m in matches)
        or {m[1] for m in matches} != {"previous", "next"}
    ):
        raise ProviderError("sentry-organization-page-unverified")


def _organization(value, organization, region):
    if type(value) is not list or len(value) != 1 or type(value[0]) is not dict:
        raise ProviderError("sentry-organization-mismatch")
    row = value[0]
    if (
        set(row) - _OWNER_KEYS
        or not {"id", "name", "dateCreated", "status", "links"} <= set(row)
        or row["id"] != organization
        or row["status"] != {"id": "active", "name": "active"}
        or type(row["links"]) is not dict
        or set(row["links"]) - {"organizationUrl", "regionUrl"}
        or row["links"].get("regionUrl") != REGIONS[region]
    ):
        raise ProviderError("sentry-organization-mismatch")
    return {
        "title": _literal(row["name"], 512),
        "created_at": _timestamp(row["dateCreated"]),
        "status": "active",
    }


_OUTCOMES = {
    "accepted",
    "filtered",
    "rate_limited",
    "invalid",
    "abuse",
    "client_discard",
    "cardinality_limited",
}


def _count(value):
    if type(value) is not int or not 0 <= value <= 2**63 - 1:
        raise ProviderError("sentry-report-count-invalid")
    return value


def _report(value, args):
    start, end = args["date"] + "T00:00:00Z", args["date"] + "T23:59:59Z"
    if (
        type(value) is not dict
        or set(value) != {"start", "end", "projects"}
        or value["start"] != start
        or value["end"] != end
        or type(value["projects"]) is not list
        or len(value["projects"]) != 1
    ):
        raise ProviderError("sentry-report-coverage-unverified")
    project = value["projects"][0]
    if (
        type(project) is not dict
        or set(project) != {"id", "slug", "stats"}
        or type(project["id"]) is not int
        or str(project["id"]) != args["project_id"]
        or type(project["stats"]) is not list
        or len(project["stats"]) != 1
    ):
        raise ProviderError("sentry-report-project-unverified")
    stat = project["stats"][0]
    if (
        type(stat) is not dict
        or set(stat) != {"category", "outcomes", "totals"}
        or stat["category"] != "error"
        or type(stat["outcomes"]) is not dict
        or set(stat["outcomes"]) - _OUTCOMES
        or "accepted" not in stat["outcomes"]
        or type(stat["totals"]) is not dict
        or set(stat["totals"]) != {"dropped", "sum(quantity)"}
    ):
        raise ProviderError("sentry-report-coverage-unverified")
    accepted = _count(stat["outcomes"]["accepted"])
    if (
        any(_count(count) != 0 for key, count in stat["outcomes"].items() if key != "accepted")
        or _count(stat["totals"]["dropped"]) != 0
        or _count(stat["totals"]["sum(quantity)"]) != accepted
    ):
        raise ProviderError("sentry-report-coverage-unverified")
    return {
        "date": args["date"],
        "time_zone": "UTC",
        "accepted_errors": str(accepted),
        "metric": "accepted-error-ingestion",
    }


class SentryConnector:
    """Separate organization-scoped reader; fixed exact owner and aggregate GETs."""

    def __init__(
        self,
        account_id,
        subject,
        organization_id,
        client_id,
        region,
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
            raise ProviderError("sentry-transient-host-required")
        if (
            not _matches(account_id, _ACCOUNT)
            or not _matches(subject, _ID)
            or int(subject) > 2**63 - 1
            or not _matches(organization_id, _ID)
            or int(organization_id) > 2**63 - 1
            or not _matches(client_id, _CLIENT)
            or type(region) is not str
            or region not in REGIONS
            or type(revision) is not int
            or revision <= 0
            or type(account_epoch) is not int
            or account_epoch < 0
            or not all(callable(value) for value in (load_grant, clock, monotonic))
        ):
            raise ProviderError("sentry-connection-invalid")
        self.account_id, self.subject, self.revision, self.account_epoch = (
            account_id,
            subject,
            revision,
            account_epoch,
        )
        self.organization_id, self.client_id, self.region = organization_id, client_id, region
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
            raise ProviderError("sentry-read-deadline")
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
            raise ProviderError("sentry-connection-unavailable") from None
        if (
            type(grant) is not SentryGrant
            or grant.namespace != NAMESPACE
            or grant.account_id != self.account_id
            or grant.subject != self.subject
            or grant.organization_id != self.organization_id
            or grant.client_id != self.client_id
            or grant.region != self.region
            or type(grant.revision) is not int
            or grant.revision != self.revision
            or type(grant.account_epoch) is not int
            or grant.account_epoch != self.account_epoch
            or (expected is not None and grant != expected)
        ):
            raise ProviderError("sentry-connection-changed")
        if type(grant.scopes) is not frozenset or grant.scopes != SCOPES:
            raise ProviderError("sentry-scope-missing-or-unapproved")
        if selected["organization_id"] != self.organization_id or (
            "project_id" in selected and selected["project_id"] not in admitted_ids(grant.project_ids)
        ):
            raise ProviderError("sentry-target-not-admitted")
        if (
            type(grant.access_token) is not str
            or not 1 <= len(grant.access_token) <= 4096
            or not _TOKEN.fullmatch(grant.access_token)
        ):
            raise ProviderError("sentry-credential-invalid")
        now = self._clock()
        if (
            type(now) not in (int, float)
            or not math.isfinite(now)
            or type(grant.expires_at) not in (int, float)
            or not now < grant.expires_at <= 253402300799
            or not math.isfinite(grant.expires_at)
        ):
            raise ProviderError("sentry-reconnect-required")
        if not allowed():
            raise ProviderError("permission-revoked")
        return grant, self._remaining(deadline)

    def _get(self, kind, selected, grant, authorized, deadline):
        _, remaining = self._checkpoint(selected, authorized, deadline, grant)
        if kind == "identity":
            url, params = API, {}
        elif kind == "organization":
            url, params = (
                REGIONS[self.region] + "/api/0/organizations/",
                {"owner": "true", "query": "id:" + self.organization_id, "per_page": 1},
            )
        elif kind == "report":
            url, params = (
                REGIONS[self.region] + "/api/0/organizations/" + self.organization_id + "/stats-summary/",
                {
                    "project": selected["project_id"],
                    "category": "error",
                    "outcome": "accepted",
                    "field": "sum(quantity)",
                    "start": selected["date"] + "T00:00:00Z",
                    "end": selected["date"] + "T23:59:59Z",
                    "interval": "1d",
                },
            )
        else:
            raise ProviderError("sentry-unsupported-read")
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
                        401: "sentry-reconnect-required",
                        403: "sentry-access-denied",
                        404: "sentry-resource-not-found",
                        429: "sentry-rate-limited",
                    }.get(response.status_code, "sentry-http-error")
                    if type(response.status_code) is int
                    else "sentry-http-error"
                )
                raise ProviderError(code)
            if response.headers.get("Content-Type", "").split(";", 1)[
                0
            ].strip().lower() != "application/json" or response.headers.get("Content-Encoding") not in (
                None,
                "identity",
            ):
                raise ProviderError("sentry-response-invalid")
            if kind == "organization":
                _closed_page(response.headers.get("Link"))
            chunks, size = [], 0
            for chunk in response.iter_content(16384):
                self._checkpoint(selected, authorized, deadline, grant)
                if type(chunk) is not bytes:
                    raise ProviderError("sentry-response-invalid")
                size += len(chunk)
                if size > MAX_RESPONSE:
                    raise ProviderError("sentry-response-limit")
                chunks.append(chunk)
            raw = b"".join(chunks)
            value = json.loads(
                raw.decode("utf-8"),
                object_pairs_hook=_unique_json_object,
                parse_constant=_reject_json_constant,
            )
            if (kind == "organization" and type(value) is not list) or (
                kind != "organization" and (type(value) is not dict or "error" in value)
            ):
                raise ProviderError("sentry-response-invalid")
        except requests.RequestException:
            raise ProviderError("sentry-network-error") from None
        except (ValueError, UnicodeError, RecursionError, TypeError, AttributeError, OverflowError):
            raise ProviderError("sentry-response-invalid") from None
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
        _identity(value, grant.subject)
        return proof

    def execute(self, operation, args, operation_id, authorized):
        args = canonical_arguments(operation, args)
        deadline = self._monotonic() + MAX_SECONDS
        grant, _ = self._checkpoint(args, authorized, deadline)
        identity_before = self._identity(args, grant, authorized, deadline)
        raw, org_before = self._get("organization", args, grant, authorized, deadline)
        org = _organization(raw, self.organization_id, self.region)
        report, report_response = None, None
        if operation == ERROR_COUNT:
            if date.fromisoformat(args["date"]) >= datetime.fromtimestamp(self._clock(), timezone.utc).date():
                raise ProviderError("sentry-completed-day-required")
            raw, report_response = self._get("report", args, grant, authorized, deadline)
            report = _report(raw, args)
        raw, org_after = self._get("organization", args, grant, authorized, deadline)
        if org != _organization(raw, self.organization_id, self.region):
            raise ProviderError("sentry-organization-changed")
        identity_after = self._identity(args, grant, authorized, deadline)
        self._checkpoint(args, authorized, deadline, grant)
        return Evidence(
            PROVIDER,
            operation,
            args.get("project_id", self.organization_id),
            _utc(self._clock()),
            {
                "arguments": args,
                "organization": org,
                "report": report,
                "report_response": report_response,
                "account_id": self.account_id,
                "sentry_subject": self.subject,
                "organization_id": self.organization_id,
                "client_id": self.client_id,
                "region": self.region,
                "grant_namespace": NAMESPACE,
                "connection_revision": self.revision,
                "admission_epoch": self.account_epoch,
                "account_epoch": self.account_epoch,
                "identity_before": identity_before,
                "identity_after": identity_after,
                "org_before": org_before,
                "org_after": org_after,
                "metadata_retention": RETENTION,
                "source": SOURCE,
                "untrusted_content": True,
                "ownership_verified": False,
                "recipient_authorized": False,
                "auto_import": False,
            },
        )


_FIELDS = {
    "arguments",
    "organization",
    "report",
    "report_response",
    "account_id",
    "sentry_subject",
    "organization_id",
    "client_id",
    "region",
    "grant_namespace",
    "connection_revision",
    "admission_epoch",
    "account_epoch",
    "identity_before",
    "identity_after",
    "org_before",
    "org_after",
    "metadata_retention",
    "source",
    "untrusted_content",
    "ownership_verified",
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
        or data["arguments"] != args
        or data["organization_id"] != args["organization_id"]
        or not _matches(data["account_id"], _ACCOUNT)
        or not _matches(data["sentry_subject"], _ID)
        or not _matches(data["client_id"], _CLIENT)
        or type(data["region"]) is not str
        or data["region"] not in REGIONS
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
        or any(data[k] is not False for k in ("ownership_verified", "recipient_authorized", "auto_import"))
    ):
        raise ValueError()
    for key in ("identity_before", "identity_after", "org_before", "org_after"):
        _proof(data[key])
    org = data["organization"]
    report = data["report"]
    if type(org) is not dict or set(org) != {"title", "created_at", "status"} or org["status"] != "active":
        raise ValueError()
    _literal(org["title"], 512)
    _timestamp(org["created_at"])
    if operation == ERROR_COUNT:
        _proof(data["report_response"])
        if (
            type(report) is not dict
            or set(report) != {"date", "time_zone", "accepted_errors", "metric"}
            or report["date"] != args["date"]
            or report["time_zone"] != "UTC"
            or report["metric"] != "accepted-error-ingestion"
            or type(report["accepted_errors"]) is not str
            or not re.fullmatch(r"0|[1-9][0-9]{0,18}", report["accepted_errors"], re.ASCII)
            or int(report["accepted_errors"]) > 2**63 - 1
        ):
            raise ValueError()
    elif report is not None or data["report_response"] is not None:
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
        or evidence.external_id
        != canonical_arguments(operation, args).get("project_id", args["organization_id"])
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
                    "organization": checked.data["organization"],
                    "report": checked.data["report"],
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


def render_sentry_receipt(operation, args, evidence, *, profile="friend"):
    try:
        _validated_evidence(operation, args, evidence)
        return (
            "I checked the selected Sentry organization."
            if operation == ORG_GET
            else "I checked the selected Sentry accepted error aggregate. The temporary result is in Activity."
        )
    except _ERR:
        return None
