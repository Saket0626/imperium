"""Exact Search Console property permission and one finalized search aggregate; transient only."""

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

NAMESPACE = "google-search-console-read"
PROVIDER = "google-search-console"
SCOPES = frozenset({"openid", IDENTITY_EMAIL, "https://www.googleapis.com/auth/webmasters.readonly"})
API = "https://www.googleapis.com/webmasters/v3/sites/"
PROPERTY_GET = "search-console.property.get"
PERFORMANCE_GET = "search-console.performance.get"
SOURCE = "Authenticated Search Console exact admitted property and provider permission; provider-reported finalized web search aggregate only. Not complete web traffic."
RETENTION = "transient-only"
MAX_RESPONSE, MAX_SECONDS = 65536, 30.0
_ACCOUNT, _SUBJECT, _TOKEN = common._ACCOUNT, common._SUBJECT, common._TOKEN
_LABEL = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
_HOST = rf"(?:{_LABEL}\.)+[a-z](?:[a-z0-9-]{{0,61}}[a-z0-9])?"
_ID_PATTERN = rf"(?:sc-domain:{_HOST}|https://{_HOST}/)"
_ID = re.compile(_ID_PATTERN + r"\Z", re.ASCII)
_ID_SCHEMA = _string(263, pattern="^" + _ID_PATTERN + "$")
_DATE_SCHEMA = _string(10, pattern="^[0-9]{4}-[0-9]{2}-[0-9]{2}$")
CAPABILITIES = {
    PROPERTY_GET: {
        "description": "Read one exact admitted Search Console Domain or root HTTPS property and its current reported full/owner access. No discovery or external URLs.",
        "mutation": False,
        "scopes": sorted(SCOPES),
        "parameters": _schema({"site_property": _ID_SCHEMA}, ["site_property"]),
    },
    PERFORMANCE_GET: {
        "description": "Read one finalized Google web search property-level clicks and impressions aggregate for an explicit completed Pacific day. Not all traffic, no dimensions or writes.",
        "mutation": False,
        "scopes": sorted(SCOPES),
        "parameters": _schema({"site_property": _ID_SCHEMA, "date": _DATE_SCHEMA}, ["site_property", "date"]),
    },
}


@dataclass(frozen=True)
class GoogleSearchConsoleGrant:
    namespace: str
    account_id: str
    subject: str
    revision: int
    account_epoch: int
    scopes: frozenset[str]
    property_ids: tuple[str, ...]
    access_token: str = field(repr=False)
    expires_at: float = 0.0


def _matches(value, pattern):
    return type(value) is str and pattern.fullmatch(value) is not None


def property_id(value, *, argument=False):
    if (
        not _matches(value, _ID)
        or len(value.removeprefix("sc-domain:").removeprefix("https://").removesuffix("/")) > 253
    ):
        raise ProviderError("invalid-arguments" if argument else "search-console-response-invalid")
    return value


def admitted_ids(rows):
    if (
        type(rows) is not tuple
        or not 1 <= len(rows) <= 20
        or any(type(row) is not str for row in rows)
        or len(set(rows)) != len(rows)
    ):
        raise ProviderError("search-console-admission-invalid")
    return frozenset(property_id(row) for row in rows)


def canonical_arguments(operation, args):
    if type(operation) is not str or operation not in CAPABILITIES:
        raise ProviderError("unsupported-capability")
    _validate(args, CAPABILITIES[operation]["parameters"])
    result = {"site_property": property_id(args["site_property"], argument=True)}
    if operation == PERFORMANCE_GET:
        try:
            d = date.fromisoformat(args["date"])
        except (TypeError, ValueError):
            raise ProviderError("invalid-arguments") from None
        if d.isoformat() != args["date"]:
            raise ProviderError("invalid-arguments")
        result["date"] = d.isoformat()
    return result


_utc, _timestamp, _literal, _proof = common._utc, common._timestamp, common._literal, common._check_proof


def _identity(value, subject):
    if (
        type(value) is not dict
        or not {"sub", "email", "email_verified"} <= set(value)
        or set(value) - {"sub", "email", "email_verified", "hd"}
        or value["sub"] != subject
        or value["email_verified"] is not True
    ):
        raise ProviderError("search-console-identity-mismatch")
    _literal(value["email"], 512)
    if "hd" in value:
        _literal(value["hd"], 255)


def _property(value, selected):
    if (
        type(value) is not dict
        or set(value) != {"siteUrl", "permissionLevel"}
        or value["siteUrl"] != selected
        or value["permissionLevel"] not in ("siteFullUser", "siteOwner")
    ):
        raise ProviderError("search-console-property-access-mismatch")
    return {
        "property_kind": "domain" if selected.startswith("sc-domain:") else "https-prefix",
        "permission": value["permissionLevel"],
    }


def _count(value):
    # API documents double, not arbitrary-precision integer. Do not certify rounded counts.
    if (
        type(value) not in (int, float)
        or not 0 <= value <= 2**53 - 1
        or not math.isfinite(value)
        or int(value) != value
    ):
        raise ProviderError("search-console-count-invalid")
    return str(int(value))


def _finite(value, lower, upper):
    return type(value) in (int, float) and lower <= value <= upper and math.isfinite(value)


def _report(value, args):
    if (
        type(value) is not dict
        or not {"rows", "responseAggregationType"} <= set(value)
        or set(value) - {"rows", "responseAggregationType", "metadata"}
        or value["responseAggregationType"] != "byProperty"
        or value.get("metadata", {}) != {}
        or type(value["rows"]) is not list
        or len(value["rows"]) != 1
    ):
        raise ProviderError("search-console-report-unverified")
    row = value["rows"][0]
    if (
        type(row) is not dict
        or not {"clicks", "impressions", "ctr", "position"} <= set(row)
        or set(row) - {"keys", "clicks", "impressions", "ctr", "position"}
        or row.get("keys", []) != []
        or not _finite(row["ctr"], 0, 1)
        or not _finite(row["position"], 0, 2**53 - 1)
    ):
        raise ProviderError("search-console-report-unverified")
    clicks, impressions = _count(row["clicks"]), _count(row["impressions"])
    if int(clicks) > int(impressions):
        raise ProviderError("search-console-report-unverified")
    # Native count definitions; no zero inferred from absent results. CTR/position discarded.
    expected = int(clicks) / int(impressions) if int(impressions) else 0
    if not math.isclose(row["ctr"], expected, rel_tol=1e-7, abs_tol=1e-12):
        raise ProviderError("search-console-report-unverified")
    return {
        "date": args["date"],
        "time_zone": "America/Los_Angeles",
        "clicks": clicks,
        "impressions": impressions,
        "search_type": "web",
        "data_state": "final",
    }


class GoogleSearchConsoleConnector:
    """Separate exact admitted property grant; fixed GET and one read-only query."""

    def __init__(
        self,
        account_id,
        subject,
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
            raise ProviderError("search-console-transient-host-required")
        if (
            not _matches(account_id, _ACCOUNT)
            or not _matches(subject, _SUBJECT)
            or type(revision) is not int
            or revision <= 0
            or type(account_epoch) is not int
            or account_epoch < 0
            or not all(callable(value) for value in (load_grant, clock, monotonic))
        ):
            raise ProviderError("search-console-connection-invalid")
        self.account_id, self.subject, self.revision, self.account_epoch = (
            account_id,
            subject,
            revision,
            account_epoch,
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
            raise ProviderError("search-console-read-deadline")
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
            raise ProviderError("search-console-connection-unavailable") from None
        if (
            type(grant) is not GoogleSearchConsoleGrant
            or grant.namespace != NAMESPACE
            or grant.account_id != self.account_id
            or grant.subject != self.subject
            or type(grant.revision) is not int
            or grant.revision != self.revision
            or type(grant.account_epoch) is not int
            or grant.account_epoch != self.account_epoch
            or (expected is not None and grant != expected)
        ):
            raise ProviderError("search-console-connection-changed")
        if type(grant.scopes) is not frozenset or grant.scopes != SCOPES:
            raise ProviderError("search-console-scope-missing-or-unapproved")
        if selected not in admitted_ids(grant.property_ids):
            raise ProviderError("search-console-property-not-admitted")
        if (
            type(grant.access_token) is not str
            or not 1 <= len(grant.access_token) <= 4096
            or not _TOKEN.fullmatch(grant.access_token)
        ):
            raise ProviderError("search-console-credential-invalid")
        now = self._clock()
        if (
            type(now) not in (int, float)
            or not math.isfinite(now)
            or type(grant.expires_at) not in (int, float)
            or not now < grant.expires_at <= 253402300799
            or not math.isfinite(grant.expires_at)
        ):
            raise ProviderError("search-console-reconnect-required")
        if not allowed():
            raise ProviderError("permission-revoked")
        return grant, self._remaining(deadline)

    def _get(self, kind, selected, grant, authorized, deadline, report_args=None):
        _, remaining = self._checkpoint(selected, authorized, deadline, grant)
        segment = quote(property_id(selected, argument=True), safe="")
        method, body = "GET", None
        if kind == "identity":
            url, params = USERINFO_URL, {}
        elif kind == "metadata":
            url, params = API + segment, {}
        elif kind == "report":
            method = "POST"
            url, params = API + segment + "/searchAnalytics/query", {}
            body = {
                "startDate": report_args["date"],
                "endDate": report_args["date"],
                "dimensions": [],
                "type": "web",
                "aggregationType": "byProperty",
                "rowLimit": 1,
                "startRow": 0,
                "dataState": "final",
            }
        else:
            raise ProviderError("search-console-unsupported-read")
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
                        401: "search-console-reconnect-required",
                        403: "search-console-access-denied",
                        404: "search-console-property-not-found",
                        429: "search-console-rate-limited",
                    }.get(response.status_code, "search-console-http-error")
                    if type(response.status_code) is int
                    else "search-console-http-error"
                )
                raise ProviderError(code)
            if response.headers.get("Content-Type", "").split(";", 1)[
                0
            ].strip().lower() != "application/json" or response.headers.get("Content-Encoding") not in (
                None,
                "identity",
            ):
                raise ProviderError("search-console-response-invalid")
            chunks, size = [], 0
            for chunk in response.iter_content(16384):
                self._checkpoint(selected, authorized, deadline, grant)
                if type(chunk) is not bytes:
                    raise ProviderError("search-console-response-invalid")
                size += len(chunk)
                if size > MAX_RESPONSE:
                    raise ProviderError("search-console-response-limit")
                chunks.append(chunk)
            raw = b"".join(chunks)
            value = json.loads(
                raw.decode("utf-8"),
                object_pairs_hook=_unique_json_object,
                parse_constant=_reject_json_constant,
            )
            if type(value) is not dict or "error" in value:
                raise ProviderError("search-console-response-invalid")
        except requests.RequestException:
            raise ProviderError("search-console-network-error") from None
        except (ValueError, UnicodeError, RecursionError, TypeError, AttributeError, OverflowError):
            raise ProviderError("search-console-response-invalid") from None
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
        selected = args["site_property"]
        deadline = self._monotonic() + MAX_SECONDS
        grant, _ = self._checkpoint(selected, authorized, deadline)
        identity_before = self._identity(selected, grant, authorized, deadline)
        raw, property_before = self._get("metadata", selected, grant, authorized, deadline)
        prop = _property(raw, selected)
        report, report_response = None, None
        if operation == PERFORMANCE_GET:
            try:
                completed = (
                    date.fromisoformat(args["date"])
                    < datetime.fromtimestamp(self._clock(), ZoneInfo("America/Los_Angeles")).date()
                )
            except (ValueError, ZoneInfoNotFoundError, OverflowError):
                raise ProviderError("search-console-timezone-unavailable") from None
            if not completed:
                raise ProviderError("search-console-completed-day-required")
            raw, report_response = self._get("report", selected, grant, authorized, deadline, args)
            report = _report(raw, args)
        raw, property_after = self._get("metadata", selected, grant, authorized, deadline)
        if prop != _property(raw, selected):
            raise ProviderError("search-console-property-changed")
        identity_after = self._identity(selected, grant, authorized, deadline)
        self._checkpoint(selected, authorized, deadline, grant)
        return Evidence(
            PROVIDER,
            operation,
            selected,
            _utc(self._clock()),
            {
                "site_property": selected,
                "property": prop,
                "report": report,
                "report_response": report_response,
                "account_id": self.account_id,
                "google_subject": self.subject,
                "grant_namespace": NAMESPACE,
                "connection_revision": self.revision,
                "admission_epoch": self.account_epoch,
                "account_epoch": self.account_epoch,
                "identity_before": identity_before,
                "identity_after": identity_after,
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
    "site_property",
    "property",
    "report",
    "report_response",
    "account_id",
    "google_subject",
    "grant_namespace",
    "connection_revision",
    "admission_epoch",
    "account_epoch",
    "identity_before",
    "identity_after",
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
        or data["site_property"] != args["site_property"]
        or not _matches(data["account_id"], _ACCOUNT)
        or not _matches(data["google_subject"], _SUBJECT)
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
    for key in ("identity_before", "identity_after", "property_before", "property_after"):
        _proof(data[key])
    prop = data["property"]
    expected = "domain" if args["site_property"].startswith("sc-domain:") else "https-prefix"
    if (
        type(prop) is not dict
        or set(prop) != {"property_kind", "permission"}
        or prop["property_kind"] != expected
        or prop["permission"] not in ("siteOwner", "siteFullUser")
    ):
        raise ValueError()
    report = data["report"]
    if operation == PERFORMANCE_GET:
        _proof(data["report_response"])
        if (
            type(report) is not dict
            or set(report) != {"date", "time_zone", "data_state", "search_type", "clicks", "impressions"}
            or report["date"] != args["date"]
            or report["time_zone"] != "America/Los_Angeles"
            or report["data_state"] != "final"
            or report["search_type"] != "web"
        ):
            raise ValueError()
        for k in ("clicks", "impressions"):
            if (
                type(report[k]) is not str
                or not re.fullmatch(r"0|[1-9][0-9]{0,15}", report[k], re.ASCII)
                or int(report[k]) > 2**53 - 1
            ):
                raise ValueError()
        if int(report["clicks"]) > int(report["impressions"]):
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
        or evidence.external_id != canonical_arguments(operation, args)["site_property"]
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


def render_search_console_receipt(operation, args, evidence, *, profile="friend"):
    try:
        _validated_evidence(operation, args, evidence)
        return (
            "I checked the selected Search Console property."
            if operation == PROPERTY_GET
            else "I checked the selected finalized web-search aggregate. The temporary result is in Activity."
        )
    except _ERR:
        return None
