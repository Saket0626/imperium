"""Jira REST exact independently admitted issue metadata only."""
from dataclasses import dataclass, field
from datetime import datetime, timezone
from hashlib import sha256
import json
import math
import re
import time
import unicodedata
from urllib.parse import quote

import requests

from .contracts import Evidence, ProviderError
from .google import _schema, _string, _validate, _unique_json_object, _reject_json_constant
from .google_forms_provider import _proof, _utc, _timestamp


NAMESPACE = "jira-read"
PROVIDER = "jira"
API = "https://api.atlassian.com"
ISSUE_GET = "jira.issue.get"
SCOPES = frozenset({"read:jira-user", "read:jira-work"})
SOURCE = "authenticated Jira Cloud REST v3 exact independently admitted issue metadata GET"
RETENTION = "transient-only"
MAX_TARGETS = 20
MAX_RESPONSE = 262144
MAX_SECONDS = 30.0
MAX_TOKEN = 16384
# Local lease, not a claim about the provider's token expiration behavior.
MAX_ACCESS_SECONDS = 3600
_ACCOUNT = re.compile(r"[A-Za-z0-9_-]{1,128}\Z", re.ASCII)
_ID_PATTERN = r"[1-9][0-9]{0,18}"
_ID = re.compile(_ID_PATTERN + r"\Z", re.ASCII)
_SUBJECT = re.compile(r"[A-Za-z0-9:_-]{8,128}\Z", re.ASCII)
_TOKEN = re.compile(r"[A-Za-z0-9._~+/-]{8,16384}={0,2}\Z", re.ASCII)
_SITE = re.compile(r"https://[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.atlassian\.net\Z", re.ASCII)
_CLOUD = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\Z", re.ASCII)
_ERR = (ProviderError, ValueError, KeyError, TypeError, AttributeError, OverflowError, UnicodeError)
CAPABILITIES = {
    ISSUE_GET: {
        "description": "Read only summary, status, issue type and creation/modification times of one exact admitted Jira Cloud issue ID. No descriptions, comments, attachments, links, assignees, search, inventory, traversal or writes.",
        "mutation": False,
        "scopes": sorted(SCOPES),
        "parameters": _schema({"issue_id": _string(128, pattern="^" + _ID_PATTERN + "$")}, ["issue_id"]),
    }
}


def jira_id(value, *, argument=False):
    if type(value) is not str or not _ID.fullmatch(value):
        raise ProviderError("invalid-arguments" if argument else "jira-issue-identity-invalid")
    return value


def subject_id(value):
    if type(value) is not str or not _SUBJECT.fullmatch(value):
        raise ProviderError("jira-account-identity-invalid")
    return value


def cloud_id(value):
    if type(value) is not str or not _CLOUD.fullmatch(value):
        raise ProviderError("jira-cloud-identity-invalid")
    return value


def site_url(value):
    if type(value) is not str or not _SITE.fullmatch(value):
        raise ProviderError("jira-site-identity-invalid")
    return value


def canonical_arguments(operation, args):
    if operation != ISSUE_GET:
        raise ProviderError("unsupported-capability")
    _validate(args, CAPABILITIES[operation]["parameters"])
    return {"issue_id": jira_id(args["issue_id"], argument=True)}


def admitted_targets(targets):
    if type(targets) is not tuple or not 1 <= len(targets) <= MAX_TARGETS:
        raise ProviderError("jira-admission-invalid")
    result = frozenset(jira_id(target) for target in targets)
    if len(result) != len(targets):
        raise ProviderError("jira-admission-invalid")
    return result


@dataclass(frozen=True)
class JiraGrant:
    namespace: str
    account_id: str
    subject: str
    cloud_id: str
    site_url: str
    grant_context: str
    revision: int
    account_epoch: int
    scopes: frozenset[str]
    targets: tuple[str, ...]
    access_token: str = field(repr=False)
    expires_at: float = 0.0


def _admitted(grant, selected):
    return selected["issue_id"] in admitted_targets(grant.targets)


def _preview(value):
    if value is None:
        return None
    if (type(value) is not str or len(value.encode("utf-8")) > 32768
        or any(unicodedata.category(ch).startswith("C") and ch not in "\u200c\u200d\t\r\n" for ch in value)):
        raise ProviderError("jira-response-invalid")
    text = " ".join(value.split())
    if not text:
        return None
    if (re.search(r"(?i)(?:https?://|www\.|@|\b(?:password|passcode|secret|token)\s*[:=])", text)
        or re.search(r"(?:\+?\d[().\-\s]*){7,}", text)):
        return "(Value withheld)"
    return text[:240].rstrip()


def _modified_stamp(value):
    if (type(value) is not str or len(value) > 40
        or not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|[+-]\d{2}:?\d{2})", value)):
        raise ProviderError("jira-response-invalid")
    try:
        stamp = datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)
        return stamp.isoformat().replace("+00:00", "Z")
    except (ValueError, OverflowError):
        raise ProviderError("jira-response-invalid") from None


def _issue_metadata(raw, issue_id):
    required = {"id", "fields"}
    if (type(raw) is not dict or not required <= set(raw)
        or set(raw) - required - {"key", "self", "expand"}
        or raw["id"] != issue_id):
        raise ProviderError("jira-issue-identity-or-response-mismatch")
    fields = raw["fields"]
    if type(fields) is not dict or set(fields) != {"summary", "status", "issuetype", "created", "updated"}:
        raise ProviderError("jira-fields-unapproved")
    status, issue_type = fields["status"], fields["issuetype"]
    # Names only. Documented nested metadata may include descriptions and URL
    # fields; never follow or present them.
    if (type(status) is not dict or type(issue_type) is not dict
        or set(status) - {"self", "description", "iconUrl", "name", "id", "statusCategory"}
        or set(issue_type) - {"self", "id", "description", "iconUrl", "name", "subtask", "avatarId", "entityId", "hierarchyLevel", "scope"}
        or type(status.get("name")) is not str or type(issue_type.get("name")) is not str
        or type(fields["summary"]) is not str):
        raise ProviderError("jira-response-invalid")
    summary, status_name, type_name = _preview(fields["summary"]), _preview(status["name"]), _preview(issue_type["name"])
    if any(value is None for value in (summary, status_name, type_name)):
        raise ProviderError("jira-response-invalid")
    return {"summary": summary, "status": status_name, "issue_type": type_name,
            "created_at": _modified_stamp(fields["created"]), "updated_at": _modified_stamp(fields["updated"])}


def _resource_check(value, grant):
    # Require exactly one returned Jira site (no duplicate IDs, additional
    # resources or scope expansion). Trusted admission separately establishes
    # resource-level consent; a singleton response alone does not prove grant type.
    if type(value) is not list or len(value) != 1:
        raise ProviderError("jira-resource-or-scope-mismatch")
    row = value[0]
    if (type(row) is not dict or row.get("id") != grant.cloud_id or row.get("url") != grant.site_url
        or type(row.get("scopes")) is not list or any(type(scope) is not str for scope in row["scopes"])
        or sorted(row["scopes"]) != sorted(SCOPES)):
        raise ProviderError("jira-resource-or-scope-mismatch")


def _identity_check(value, grant):
    if (type(value) is not dict or value.get("accountId") != grant.subject
        or value.get("active") is not True or value.get("accountType") != "atlassian"):
        raise ProviderError("jira-identity-mismatch")


class JiraConnector:
    """Fixed Jira REST metadata reads, explicitly retained only in a transient host."""

    def __init__(
        self,
        account_id,
        subject,
        cloud,
        site,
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
            raise ProviderError("jira-transient-host-required")
        if (
            type(account_id) is not str
            or not _ACCOUNT.fullmatch(account_id)
            or subject_id(subject) != subject
            or cloud_id(cloud) != cloud
            or site_url(site) != site
            or type(revision) is not int
            or revision <= 0
            or type(account_epoch) is not int
            or account_epoch < 0
            or not all(callable(value) for value in (load_grant, clock, monotonic))
        ):
            raise ProviderError("jira-connection-invalid")
        self.account_id, self.subject = account_id, subject
        self.cloud_id, self.site_url = cloud, site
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
            raise ProviderError("jira-read-deadline")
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
            raise ProviderError("jira-connection-unavailable") from None
        if (
            type(grant) is not JiraGrant
            or grant.namespace != NAMESPACE
            or grant.account_id != self.account_id
            or grant.subject != self.subject
            or grant.cloud_id != self.cloud_id
            or grant.site_url != self.site_url
            or grant.grant_context != "site-restricted"
            or type(grant.revision) is not int
            or grant.revision != self.revision
            or type(grant.account_epoch) is not int
            or grant.account_epoch != self.account_epoch
            or (expected is not None and grant != expected)
        ):
            raise ProviderError("jira-connection-changed")
        if type(grant.scopes) is not frozenset or grant.scopes != SCOPES:
            raise ProviderError("jira-scope-missing-or-unapproved")
        if not _admitted(grant, selected):
            raise ProviderError("jira-target-not-admitted")
        if (
            type(grant.access_token) is not str
            or not 8 <= len(grant.access_token) <= MAX_TOKEN
            or not _TOKEN.fullmatch(grant.access_token)

        ):
            raise ProviderError("jira-credential-invalid")
        now = self._clock()
        if (
            type(now) not in (int, float)
            or not math.isfinite(now)
            or type(grant.expires_at) not in (int, float)
            or not now < grant.expires_at <= now + MAX_ACCESS_SECONDS
            or not math.isfinite(grant.expires_at)
        ):
            raise ProviderError("jira-reconnect-required")
        if not allowed():
            raise ProviderError("permission-revoked")
        return grant, self._remaining(deadline)

    def _get(self, kind, selected, grant, authorized, deadline, *, limit=None):
        _, remaining = self._checkpoint(selected, authorized, deadline, grant)
        root = API + "/ex/jira/" + self.cloud_id + "/rest/api/3"
        if kind == "resource" and limit is None:
            url, params = API + "/oauth/token/accessible-resources", {}
        elif kind == "identity" and limit is None:
            url, params = root + "/myself", {}
        elif kind == "issue" and limit is None:
            url, params = root + "/issue/" + quote(selected["issue_id"], safe=""), {
                "fields": "summary,status,issuetype,created,updated", "fieldsByKeys": "false"}
        else:
            raise ProviderError("jira-unsupported-read")
        headers = {"Accept": "application/json", "Accept-Encoding": "identity",
                   "Authorization": "Bearer " + grant.access_token}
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
                        401: "jira-reconnect-required",
                        403: "jira-access-denied",
                        404: "jira-resource-unavailable",
                        410: "jira-resource-unavailable",
                        429: "jira-rate-limited",
                    }.get(status, "jira-http-error")
                    if type(status) is int
                    else "jira-http-error"
                )
                raise ProviderError(code)
            if response.headers.get("Content-Type", "").split(";", 1)[
                0
            ].strip().lower() != "application/json" or response.headers.get("Content-Encoding") not in (
                None,
                "identity",
            ):
                raise ProviderError("jira-response-invalid")
            chunks, size = [], 0
            for chunk in response.iter_content(16384):
                self._checkpoint(selected, authorized, deadline, grant)
                if type(chunk) is not bytes:
                    raise ProviderError("jira-response-invalid")
                size += len(chunk)
                if size > MAX_RESPONSE:
                    raise ProviderError("jira-response-limit")
                chunks.append(chunk)
            raw = b"".join(chunks)
            value = json.loads(
                raw.decode("utf-8"),
                object_pairs_hook=_unique_json_object,
                parse_constant=_reject_json_constant,
            )
            if kind == "resource":
                _resource_check(value, grant)
            elif type(value) is not dict or "error" in value:
                raise ProviderError("jira-response-invalid")
            proof = {"sha256": sha256(raw).hexdigest(), "retrieved_at": _utc(self._clock())}
        except requests.RequestException:
            raise ProviderError("jira-network-error") from None
        except (ValueError, TypeError, AttributeError, UnicodeError, RecursionError, OverflowError):
            raise ProviderError("jira-response-invalid") from None
        finally:
            if response is not None:
                try:
                    response.close()
                except Exception:
                    pass
        self._checkpoint(selected, authorized, deadline, grant)
        return value, proof


    def _identity(self, selected, grant, authorized, deadline):
        value, proof = self._get("identity", selected, grant, authorized, deadline)
        _identity_check(value, grant)
        return proof

    def execute(self, operation, args, operation_id, authorized):
        selected = canonical_arguments(operation, args)
        deadline = self._monotonic() + MAX_SECONDS
        grant, _ = self._checkpoint(selected, authorized, deadline)
        _, resource_before = self._get("resource", selected, grant, authorized, deadline)
        before = self._identity(selected, grant, authorized, deadline)
        raw, issue_read = self._get("issue", selected, grant, authorized, deadline)
        try:
            metadata = _issue_metadata(raw, selected["issue_id"])
        except ProviderError:
            raise
        except _ERR:
            raise ProviderError("jira-response-invalid") from None
        del raw
        after = self._identity(selected, grant, authorized, deadline)
        _, resource_after = self._get("resource", selected, grant, authorized, deadline)
        self._checkpoint(selected, authorized, deadline, grant)
        data = {
            **selected, "issue": metadata,
            "account_id": self.account_id, "jira_subject": self.subject,
            "cloud_id": self.cloud_id, "site_url": self.site_url,
            "grant_namespace": NAMESPACE, "connection_revision": self.revision,
            "admission_epoch": self.account_epoch, "account_epoch": self.account_epoch,
            "source": SOURCE, "metadata_retention": RETENTION, "untrusted_content": True,
            "identity_before": before, "identity_after": after, "resource_before": resource_before, "resource_after": resource_after, "issue_response": issue_read,
            "ownership_verified": False, "recipient_authorized": False, "auto_import": False,
        }
        _receipt_counts(operation, selected, data)
        return Evidence(PROVIDER, operation, selected["issue_id"], _utc(self._clock()), data)


def _receipt_counts(operation, args, data):
    selected = canonical_arguments(operation, args)
    proofs = {"identity_before", "identity_after", "resource_before", "resource_after", "issue_response"}
    required = set(selected) | proofs | {
        "issue", "account_id", "jira_subject", "cloud_id", "site_url", "grant_namespace", "connection_revision",
        "admission_epoch", "account_epoch", "source", "metadata_retention", "untrusted_content",
        "ownership_verified", "recipient_authorized", "auto_import",
    }
    if (type(data) is not dict or not required <= set(data) or set(data) - required - {"task_epoch"}
        or ("task_epoch" in data and (type(data["task_epoch"]) is not int or data["task_epoch"] < 0))
        or canonical_arguments(operation, {k:data[k] for k in selected}) != selected
        or type(data["account_id"]) is not str or not _ACCOUNT.fullmatch(data["account_id"])
        or subject_id(data["jira_subject"]) != data["jira_subject"]
        or cloud_id(data["cloud_id"]) != data["cloud_id"]
        or site_url(data["site_url"]) != data["site_url"]
        or data["grant_namespace"] != NAMESPACE
        or type(data["connection_revision"]) is not int or data["connection_revision"] <= 0
        or type(data["admission_epoch"]) is not int or data["admission_epoch"] < 0
        or type(data["account_epoch"]) is not int or data["account_epoch"] != data["admission_epoch"]
        or data["source"] != SOURCE or data["metadata_retention"] != RETENTION
        or data["untrusted_content"] is not True
        or any(data[k] is not False for k in ("ownership_verified", "recipient_authorized", "auto_import"))):
        raise ValueError()
    for key in proofs:
        _proof(data[key])
    issue = data["issue"]
    if (type(issue) is not dict or set(issue) != {"summary", "status", "issue_type", "created_at", "updated_at"}
        or any(type(issue[key]) is not str or _preview(issue[key]) != issue[key] for key in ("summary", "status", "issue_type"))
        or any(_modified_stamp(issue[key]) != issue[key] for key in ("created_at", "updated_at"))):
        raise ValueError()
    return 1


def _validated_evidence(operation, args, evidence):
    if type(evidence) is dict:
        evidence = Evidence(**evidence)
    if (type(evidence) is not Evidence or evidence.provider != PROVIDER or evidence.operation != operation
        or evidence.external_id != canonical_arguments(operation, args)["issue_id"] or evidence.verified is not True):
        raise ValueError()
    _timestamp(evidence.retrieved_at)
    _receipt_counts(operation, args, evidence.data)
    return evidence


def transient_display(operation, args, evidence):
    try:
        data = _validated_evidence(operation, args, evidence).data
        return json.loads(json.dumps({
            "metadata_retention": RETENTION, "issue": data["issue"],
            "ownership_verified": False, "recipient_authorized": False, "auto_import": False,
        }, ensure_ascii=True))
    except _ERR:
        return None


def durable_audit_receipt(operation, args, evidence):
    try:
        checked = _validated_evidence(operation, args, evidence)
        return {"provider": PROVIDER, "operation": ISSUE_GET, "verified": True,
                "retrieved_at": checked.retrieved_at, "provider_metadata_persisted": False}
    except _ERR:
        return None


def render_jira_receipt(operation, args, evidence, *, profile="friend"):
    if durable_audit_receipt(operation, args, evidence) is not None:
        return "I checked the reviewed Jira issue's metadata. Only its temporary summary, status, issue type and creation/modification times are shown."
    return None
