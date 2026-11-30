"""Exact GA4 property metadata and one aggregate activeUsers report; transient only."""

from dataclasses import dataclass, field
from hashlib import sha256
import json
import math
import re
import time
from datetime import date, datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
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


from . import google_tasks_provider as common

NAMESPACE = "google-analytics-read"
PROVIDER = "google-analytics"
SCOPES = frozenset({"openid", IDENTITY_EMAIL, "https://www.googleapis.com/auth/analytics.readonly"})
ADMIN = "https://analyticsadmin.googleapis.com/v1beta"
DATA = "https://analyticsdata.googleapis.com/v1beta"
PROPERTY_GET = "analytics.property.get"
ACTIVE_USERS = "analytics.active_users.get"
SOURCE = "Authenticated GA4 exact admitted account/property access; not ownership. Report is provider aggregate as retrieved."
RETENTION = "transient-only"
MAX_RESPONSE, MAX_SECONDS = 65536, 30.0
_ACCOUNT, _SUBJECT, _TOKEN = common._ACCOUNT, common._SUBJECT, common._TOKEN
_ID_PATTERN = r"[1-9][0-9]{0,18}"
_ID = re.compile(_ID_PATTERN + r"\Z", re.ASCII)
_ID_SCHEMA = _string(19, pattern="^" + _ID_PATTERN + "$")
_DATE_SCHEMA = _string(10, pattern="^[0-9]{4}-[0-9]{2}-[0-9]{2}$")
PROPERTY_FIELDS = (
    "name,parent,account,propertyType,displayName,timeZone,currencyCode,serviceLevel,deleteTime,expireTime"
)
CAPABILITIES = {
    PROPERTY_GET: {
        "description": "Read exact admitted ordinary standard GA4 property metadata; no discovery or personal analytics data.",
        "mutation": False,
        "scopes": sorted(SCOPES),
        "parameters": _schema({"property_id": _ID_SCHEMA}, ["property_id"]),
    },
    ACTIVE_USERS: {
        "description": "Read one undimensioned GA4 activeUsers aggregate for an explicit range of up to 31 completed property-local days; no user-level data or writes.",
        "mutation": False,
        "scopes": sorted(SCOPES),
        "parameters": _schema(
            {"property_id": _ID_SCHEMA, "start_date": _DATE_SCHEMA, "end_date": _DATE_SCHEMA},
            ["property_id", "start_date", "end_date"],
        ),
    },
}


@dataclass(frozen=True)
class GoogleAnalyticsGrant:
    namespace: str
    account_id: str
    subject: str
    analytics_account_id: str
    revision: int
    account_epoch: int
    scopes: frozenset[str]
    property_ids: tuple[str, ...]
    access_token: str = field(repr=False)
    expires_at: float = 0.0


def _matches(value, pattern):
    return type(value) is str and pattern.fullmatch(value) is not None


def property_id(value, *, argument=False):
    if not _matches(value, _ID):
        raise ProviderError("invalid-arguments" if argument else "analytics-response-invalid")
    return value


def admitted_ids(rows):
    if (
        type(rows) is not tuple
        or not 1 <= len(rows) <= 20
        or any(not _matches(row, _ID) for row in rows)
        or len(set(rows)) != len(rows)
    ):
        raise ProviderError("analytics-admission-invalid")
    return frozenset(rows)


def canonical_arguments(operation, args):
    if operation not in CAPABILITIES:
        raise ProviderError("unsupported-capability")
    _validate(args, CAPABILITIES[operation]["parameters"])
    selected = {"property_id": property_id(args["property_id"], argument=True)}
    if operation == ACTIVE_USERS:
        try:
            start, end = date.fromisoformat(args["start_date"]), date.fromisoformat(args["end_date"])
        except (TypeError, ValueError):
            raise ProviderError("invalid-arguments") from None
        if (
            not 0 <= (end - start).days < 31
            or start.isoformat() != args["start_date"]
            or end.isoformat() != args["end_date"]
        ):
            raise ProviderError("invalid-arguments")
        selected.update(start_date=start.isoformat(), end_date=end.isoformat())
    return selected


_utc, _timestamp, _literal, _proof = common._utc, common._timestamp, common._literal, common._check_proof


def _identity(value, subject):
    if (
        type(value) is not dict
        or not {"sub", "email", "email_verified"} <= set(value)
        or set(value) - {"sub", "email", "email_verified", "hd"}
        or value["sub"] != subject
        or value["email_verified"] is not True
    ):
        raise ProviderError("analytics-identity-mismatch")
    _literal(value["email"], 512)
    if "hd" in value:
        _literal(value["hd"], 255)


def _account(value, account):
    if (
        type(value) is not dict
        or set(value) - {"name", "deleted"}
        or value.get("name") != "accounts/" + account
        or value.get("deleted", False) is not False
    ):
        raise ProviderError("analytics-account-mismatch")


def _zone(value):
    if type(value) is not str or len(value) > 128 or not re.fullmatch(r"[A-Za-z0-9_+/-]+", value, re.ASCII):
        raise ProviderError("analytics-timezone-invalid")
    try:
        return ZoneInfo(value)
    except (ZoneInfoNotFoundError, ValueError):
        raise ProviderError("analytics-timezone-invalid") from None


def _property(value, selected, account):
    if (
        type(value) is not dict
        or set(value) != set(PROPERTY_FIELDS.split(",")) - {"deleteTime", "expireTime"}
        or value["name"] != "properties/" + selected
        or value["parent"] != "accounts/" + account
        or value["account"] != value["parent"]
        or value["propertyType"] != "PROPERTY_TYPE_ORDINARY"
        or value["serviceLevel"] != "GOOGLE_ANALYTICS_STANDARD"
    ):
        raise ProviderError("analytics-property-mismatch")
    _zone(value["timeZone"])
    if type(value["currencyCode"]) is not str or not re.fullmatch(
        r"[A-Z]{3}", value["currencyCode"], re.ASCII
    ):
        raise ProviderError("analytics-response-invalid")
    return {
        "title": _literal(value["displayName"], 512),
        "time_zone": value["timeZone"],
        "currency": value["currencyCode"],
        "service_level": "standard",
    }


def _count(value):
    if (
        type(value) is not str
        or not re.fullmatch(r"0|[1-9][0-9]{0,18}", value, re.ASCII)
        or int(value) > 2**63 - 1
    ):
        raise ProviderError("analytics-count-invalid")
    return value


def _report(value, args, prop):
    if (
        type(value) is not dict
        or not {"metricHeaders", "rows", "rowCount", "metadata", "kind"} <= set(value)
        or set(value) - {"metricHeaders", "rows", "rowCount", "metadata", "kind", "dimensionHeaders"}
        or value.get("dimensionHeaders", []) != []
        or value["kind"] != "analyticsData#runReport"
        or value["metricHeaders"] != [{"name": "activeUsers", "type": "TYPE_INTEGER"}]
        or type(value["rowCount"]) is not int
        or value["rowCount"] != 1
        or type(value["rows"]) is not list
        or len(value["rows"]) != 1
    ):
        raise ProviderError("analytics-report-unverified")
    row, meta = value["rows"][0], value["metadata"]
    if (
        type(row) is not dict
        or set(row) - {"metricValues", "dimensionValues"}
        or row.get("dimensionValues", []) != []
        or type(row.get("metricValues")) is not list
        or len(row["metricValues"]) != 1
        or type(row["metricValues"][0]) is not dict
        or set(row["metricValues"][0]) != {"value"}
    ):
        raise ProviderError("analytics-report-unverified")
    if (
        type(meta) is not dict
        or set(meta)
        - {
            "timeZone",
            "currencyCode",
            "dataLossFromOtherRow",
            "samplingMetadatas",
            "dataTruncationReasons",
            "schemaRestrictionResponse",
            "emptyReason",
            "subjectToThresholding",
        }
        or meta.get("timeZone") != prop["time_zone"]
        or meta.get("currencyCode", prop["currency"]) != prop["currency"]
        or any(meta.get(k, False) is not False for k in ("dataLossFromOtherRow", "subjectToThresholding"))
        or any(meta.get(k, []) != [] for k in ("samplingMetadatas", "dataTruncationReasons"))
        or meta.get("emptyReason", "") != ""
        or meta.get("schemaRestrictionResponse", {}) not in ({}, {"activeMetricRestrictions": []})
    ):
        raise ProviderError("analytics-report-coverage-unverified")
    return {
        "start_date": args["start_date"],
        "end_date": args["end_date"],
        "time_zone": prop["time_zone"],
        "active_users": _count(row["metricValues"][0]["value"]),
    }


class GoogleAnalyticsConnector:
    """Separate exact admitted form grant; fixed metadata-only GETs."""

    def __init__(
        self,
        account_id,
        subject,
        analytics_account_id,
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
            raise ProviderError("analytics-transient-host-required")
        if (
            not _matches(account_id, _ACCOUNT)
            or not _matches(subject, _SUBJECT)
            or not _matches(analytics_account_id, _ID)
            or type(revision) is not int
            or revision <= 0
            or type(account_epoch) is not int
            or account_epoch < 0
            or not all(callable(value) for value in (load_grant, clock, monotonic))
        ):
            raise ProviderError("analytics-connection-invalid")
        self.account_id, self.subject, self.revision, self.account_epoch = (
            account_id,
            subject,
            revision,
            account_epoch,
        )
        self.analytics_account_id = analytics_account_id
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
            raise ProviderError("analytics-read-deadline")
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
            raise ProviderError("analytics-connection-unavailable") from None
        if (
            type(grant) is not GoogleAnalyticsGrant
            or grant.namespace != NAMESPACE
            or grant.account_id != self.account_id
            or grant.subject != self.subject
            or grant.analytics_account_id != self.analytics_account_id
            or type(grant.revision) is not int
            or grant.revision != self.revision
            or type(grant.account_epoch) is not int
            or grant.account_epoch != self.account_epoch
            or (expected is not None and grant != expected)
        ):
            raise ProviderError("analytics-connection-changed")
        if type(grant.scopes) is not frozenset or grant.scopes != SCOPES:
            raise ProviderError("analytics-scope-missing-or-unapproved")
        if selected not in admitted_ids(grant.property_ids):
            raise ProviderError("analytics-form-not-admitted")
        if (
            type(grant.access_token) is not str
            or not 1 <= len(grant.access_token) <= 4096
            or not _TOKEN.fullmatch(grant.access_token)
        ):
            raise ProviderError("analytics-credential-invalid")
        now = self._clock()
        if (
            type(now) not in (int, float)
            or not math.isfinite(now)
            or type(grant.expires_at) not in (int, float)
            or not now < grant.expires_at <= 253402300799
            or not math.isfinite(grant.expires_at)
        ):
            raise ProviderError("analytics-reconnect-required")
        if not allowed():
            raise ProviderError("permission-revoked")
        return grant, self._remaining(deadline)

    def _get(self, kind, selected, grant, authorized, deadline, report_args=None):
        _, remaining = self._checkpoint(selected, authorized, deadline, grant)
        segment = quote(property_id(selected, argument=True), safe="")
        method, body = "GET", None
        if kind == "identity":
            url, params = USERINFO_URL, {}
        elif kind == "account":
            url, params = ADMIN + "/accounts/" + grant.analytics_account_id, {"fields": "name,deleted"}
        elif kind == "metadata":
            url, params = ADMIN + "/properties/" + segment, {"fields": PROPERTY_FIELDS}
        elif kind == "report":
            method = "POST"
            url, params = DATA + "/properties/" + segment + ":runReport", {}
            body = {
                "metrics": [{"name": "activeUsers"}],
                "dateRanges": [{"startDate": report_args["start_date"], "endDate": report_args["end_date"]}],
                "limit": "1",
                "keepEmptyRows": True,
            }
        else:
            raise ProviderError("analytics-unsupported-read")
        response = None
        try:
            if isinstance(self._session, requests.Session):
                self._session.cookies.clear()
            response = self._session.request(
                method,
                url,
                **({"json": body} if body is not None else {}),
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
                        401: "analytics-reconnect-required",
                        403: "analytics-access-denied",
                        404: "analytics-form-not-found",
                        429: "analytics-rate-limited",
                    }.get(response.status_code, "analytics-http-error")
                    if type(response.status_code) is int
                    else "analytics-http-error"
                )
                raise ProviderError(code)
            if response.headers.get("Content-Type", "").split(";", 1)[
                0
            ].strip().lower() != "application/json" or response.headers.get("Content-Encoding") not in (
                None,
                "identity",
            ):
                raise ProviderError("analytics-response-invalid")
            chunks, size = [], 0
            for chunk in response.iter_content(16384):
                self._checkpoint(selected, authorized, deadline, grant)
                if type(chunk) is not bytes:
                    raise ProviderError("analytics-response-invalid")
                size += len(chunk)
                if size > MAX_RESPONSE:
                    raise ProviderError("analytics-response-limit")
                chunks.append(chunk)
            raw = b"".join(chunks)
            value = json.loads(
                raw.decode("utf-8"),
                object_pairs_hook=_unique_json_object,
                parse_constant=_reject_json_constant,
            )
            if type(value) is not dict or "error" in value:
                raise ProviderError("analytics-response-invalid")
        except requests.RequestException:
            raise ProviderError("analytics-network-error") from None
        except (ValueError, UnicodeError, RecursionError, TypeError, AttributeError, OverflowError):
            raise ProviderError("analytics-response-invalid") from None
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
        selected = args["property_id"]
        deadline = self._monotonic() + MAX_SECONDS
        grant, _ = self._checkpoint(selected, authorized, deadline)
        identity_before = self._identity(selected, grant, authorized, deadline)
        raw, account_before = self._get("account", selected, grant, authorized, deadline)
        _account(raw, grant.analytics_account_id)
        raw, property_before = self._get("metadata", selected, grant, authorized, deadline)
        prop = _property(raw, selected, grant.analytics_account_id)
        report, report_response = None, None
        if operation == ACTIVE_USERS:
            if (
                date.fromisoformat(args["end_date"])
                >= datetime.fromtimestamp(self._clock(), _zone(prop["time_zone"])).date()
            ):
                raise ProviderError("analytics-completed-days-required")
            raw, report_response = self._get("report", selected, grant, authorized, deadline, args)
            report = _report(raw, args, prop)
        raw, property_after = self._get("metadata", selected, grant, authorized, deadline)
        if prop != _property(raw, selected, grant.analytics_account_id):
            raise ProviderError("analytics-property-changed")
        raw, account_after = self._get("account", selected, grant, authorized, deadline)
        _account(raw, grant.analytics_account_id)
        identity_after = self._identity(selected, grant, authorized, deadline)
        self._checkpoint(selected, authorized, deadline, grant)
        return Evidence(
            PROVIDER,
            operation,
            selected,
            _utc(self._clock()),
            {
                "property_id": selected,
                "property": prop,
                "report": report,
                "report_response": report_response,
                "account_id": self.account_id,
                "google_subject": self.subject,
                "analytics_account_id": self.analytics_account_id,
                "grant_namespace": NAMESPACE,
                "connection_revision": self.revision,
                "admission_epoch": self.account_epoch,
                "account_epoch": self.account_epoch,
                "identity_before": identity_before,
                "identity_after": identity_after,
                "account_before": account_before,
                "account_after": account_after,
                "property_before": property_before,
                "property_after": property_after,
                "metadata_retention": RETENTION,
                "source": SOURCE,
                "untrusted_content": True,
                "ownership_verified": False,
                "recipient_authorized": False,
                "auto_import": False,
            },
        )


_FIELDS = {
    "property_id",
    "property",
    "report",
    "report_response",
    "account_id",
    "google_subject",
    "analytics_account_id",
    "grant_namespace",
    "connection_revision",
    "admission_epoch",
    "account_epoch",
    "identity_before",
    "identity_after",
    "account_before",
    "account_after",
    "property_before",
    "property_after",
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
        or data["property_id"] != args["property_id"]
        or not _matches(data["account_id"], _ACCOUNT)
        or not _matches(data["google_subject"], _SUBJECT)
        or not _matches(data["analytics_account_id"], _ID)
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
    for key in (
        "identity_before",
        "identity_after",
        "account_before",
        "account_after",
        "property_before",
        "property_after",
    ):
        _proof(data[key])
    prop = data["property"]
    if (
        type(prop) is not dict
        or set(prop) != {"title", "time_zone", "currency", "service_level"}
        or prop["service_level"] != "standard"
        or type(prop["currency"]) is not str
        or not re.fullmatch(r"[A-Z]{3}", prop["currency"], re.ASCII)
    ):
        raise ValueError()
    _literal(prop["title"], 512)
    _zone(prop["time_zone"])
    report = data["report"]
    if operation == ACTIVE_USERS:
        _proof(data["report_response"])
        if (
            type(report) is not dict
            or set(report) != {"start_date", "end_date", "time_zone", "active_users"}
            or any(report[k] != args[k] for k in ("start_date", "end_date"))
            or report["time_zone"] != prop["time_zone"]
        ):
            raise ValueError()
        _count(report["active_users"])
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
        or evidence.external_id != canonical_arguments(operation, args)["property_id"]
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
                    "property": checked.data["property"],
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


def render_analytics_receipt(operation, args, evidence, *, profile="friend"):
    try:
        _validated_evidence(operation, args, evidence)
        return (
            "I checked the selected Analytics property."
            if operation == PROPERTY_GET
            else "I checked the selected Analytics active-user aggregate. The temporary result is in Activity."
        )
    except _ERR:
        return None
