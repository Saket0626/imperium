"""Confluence REST exact independently admitted own page metadata only."""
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


NAMESPACE = "confluence-read"
PROVIDER = "confluence"
API = "https://api.atlassian.com"
PAGE_GET = "confluence.page.get"
SCOPES = frozenset({"read:content-details:confluence", "read:page:confluence"})
SOURCE = "authenticated Confluence Cloud REST v2 exact independently admitted own current page metadata GET"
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
PAGE_PARAMS = {
    "status": "current", "get-draft": "false", "include-labels": "false",
    "include-properties": "false", "include-operations": "false", "include-likes": "false",
    "include-versions": "false", "include-version": "true",
    "include-favorited-by-current-user-status": "false", "include-webresources": "false",
    "include-collaborators": "false", "include-direct-children": "false",
}
CAPABILITIES = {
    PAGE_GET: {
        "description": "Read only title, creation/current-version modification times and version number of one exact admitted own current Confluence Cloud page. No page body, expansion, attachments, comments, links, search, inventory, traversal or writes.",
        "mutation": False,
        "scopes": sorted(SCOPES),
        "parameters": _schema({"page_id": _string(128, pattern="^" + _ID_PATTERN + "$")}, ["page_id"]),
    }
}


def confluence_id(value, *, argument=False):
    if type(value) is not str or not _ID.fullmatch(value) or int(value) > 2**63-1:
        raise ProviderError("invalid-arguments" if argument else "confluence-page-identity-invalid")
    return value


def subject_id(value):
    if type(value) is not str or not _SUBJECT.fullmatch(value):
        raise ProviderError("confluence-account-identity-invalid")
    return value


def cloud_id(value):
    if type(value) is not str or not _CLOUD.fullmatch(value):
        raise ProviderError("confluence-cloud-identity-invalid")
    return value


def site_url(value):
    if type(value) is not str or not _SITE.fullmatch(value):
        raise ProviderError("confluence-site-identity-invalid")
    return value


def canonical_arguments(operation, args):
    if operation != PAGE_GET:
        raise ProviderError("unsupported-capability")
    _validate(args, CAPABILITIES[operation]["parameters"])
    return {"page_id": confluence_id(args["page_id"], argument=True)}


def admitted_targets(targets):
    if type(targets) is not tuple or not 1 <= len(targets) <= MAX_TARGETS:
        raise ProviderError("confluence-admission-invalid")
    result = frozenset(confluence_id(target) for target in targets)
    if len(result) != len(targets):
        raise ProviderError("confluence-admission-invalid")
    return result


@dataclass(frozen=True)
class ConfluenceGrant:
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
    return selected["page_id"] in admitted_targets(grant.targets)


def _preview(value):
    if value is None:
        return None
    if (type(value) is not str or len(value.encode("utf-8")) > 32768
        or any(unicodedata.category(ch).startswith("C") and ch not in "\u200c\u200d\t\r\n" for ch in value)):
        raise ProviderError("confluence-response-invalid")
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
        raise ProviderError("confluence-response-invalid")
    try:
        stamp = datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)
        return stamp.isoformat().replace("+00:00", "Z")
    except (ValueError, OverflowError):
        raise ProviderError("confluence-response-invalid") from None


def _empty_body(value):
    if value is None:
        return True
    return (type(value) is dict and set(value) <= {"storage", "atlas_doc_format", "view"}
            and all(child is None or child == {} for child in value.values()))


def _page_metadata(raw, page_id, subject):
    required = {"id", "status", "title", "spaceId", "ownerId", "createdAt", "version"}
    permitted = required | {"parentId", "parentType", "position", "authorId", "lastOwnerId",
                            "body", "_links", "labels", "properties", "operations", "likes", "versions"}
    if (type(raw) is not dict or not required <= set(raw) or set(raw) - permitted
        or raw["id"] != page_id or raw["status"] != "current" or raw["ownerId"] != subject
        or confluence_id(raw["spaceId"]) != raw["spaceId"]
        or not _empty_body(raw.get("body"))
        or any(raw.get(key) not in (None, {}, []) for key in ("labels", "properties", "operations", "likes", "versions"))):
        raise ProviderError("confluence-page-owner-status-or-response-mismatch")
    version = raw["version"]
    if (type(version) is not dict or not {"number", "createdAt"} <= set(version)
        or set(version) - {"number", "createdAt", "message", "minorEdit", "authorId"}
        or type(version["number"]) is not int or not 1 <= version["number"] <= 2**31-1):
        raise ProviderError("confluence-version-invalid")
    title = _preview(raw["title"])
    if title is None:
        raise ProviderError("confluence-response-invalid")
    return {"title": title, "created_at": _modified_stamp(raw["createdAt"]),
            "updated_at": _modified_stamp(version["createdAt"]), "version": version["number"]}


def _resource_check(value, grant):
    # Require exactly one returned Confluence site (no duplicate IDs, additional
    # resources or scope expansion). Trusted admission separately establishes
    # resource-level consent; a singleton response alone does not prove grant type.
    if type(value) is not list or len(value) != 1:
        raise ProviderError("confluence-resource-or-scope-mismatch")
    row = value[0]
    if (type(row) is not dict or row.get("id") != grant.cloud_id or row.get("url") != grant.site_url
        or type(row.get("scopes")) is not list or any(type(scope) is not str for scope in row["scopes"])
        or sorted(row["scopes"]) != sorted(SCOPES)):
        raise ProviderError("confluence-resource-or-scope-mismatch")


def _identity_check(value, grant):
    # Current logged-in site's user, not an undocumented activation flag.
    # No expansion is requested; reject unexpectedly expanded identity data.
    allowed = {"type", "username", "userKey", "accountId", "accountType", "email",
               "publicName", "profilePicture", "displayName", "timeZone", "externalCollaborator",
               "isExternalCollaborator", "isGuest", "operations", "details", "personalSpace",
               "_expandable", "_links"}
    if (type(value) is not dict or set(value) - allowed or value.get("accountId") != grant.subject
        or value.get("type") != "known" or value.get("accountType") != "atlassian"
        or any(value.get(key) not in (None, {}, []) for key in ("operations", "details", "personalSpace"))
        or any(key in value and value[key] is not False for key in ("isGuest", "externalCollaborator", "isExternalCollaborator"))):
        raise ProviderError("confluence-identity-mismatch")


class ConfluenceConnector:
    """Fixed Confluence REST metadata reads, explicitly retained only in a transient host."""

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
            raise ProviderError("confluence-transient-host-required")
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
            raise ProviderError("confluence-connection-invalid")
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
            raise ProviderError("confluence-read-deadline")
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
            raise ProviderError("confluence-connection-unavailable") from None
        if (
            type(grant) is not ConfluenceGrant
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
            raise ProviderError("confluence-connection-changed")
        if type(grant.scopes) is not frozenset or grant.scopes != SCOPES:
            raise ProviderError("confluence-scope-missing-or-unapproved")
        if not _admitted(grant, selected):
            raise ProviderError("confluence-target-not-admitted")
        if (
            type(grant.access_token) is not str
            or not 8 <= len(grant.access_token) <= MAX_TOKEN
            or not _TOKEN.fullmatch(grant.access_token)

        ):
            raise ProviderError("confluence-credential-invalid")
        now = self._clock()
        if (
            type(now) not in (int, float)
            or not math.isfinite(now)
            or type(grant.expires_at) not in (int, float)
            or not now < grant.expires_at <= now + MAX_ACCESS_SECONDS
            or not math.isfinite(grant.expires_at)
        ):
            raise ProviderError("confluence-reconnect-required")
        if not allowed():
            raise ProviderError("permission-revoked")
        return grant, self._remaining(deadline)

    def _get(self, kind, selected, grant, authorized, deadline, *, limit=None):
        _, remaining = self._checkpoint(selected, authorized, deadline, grant)
        root = API + "/ex/confluence/" + self.cloud_id + "/wiki"
        if kind == "resource" and limit is None:
            url, params = API + "/oauth/token/accessible-resources", {}
        elif kind == "identity" and limit is None:
            url, params = root + "/rest/api/user/current", {}
        elif kind == "page" and limit is None:
            url, params = root + "/api/v2/pages/" + quote(selected["page_id"], safe=""), dict(PAGE_PARAMS)
        else:
            raise ProviderError("confluence-unsupported-read")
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
                        401: "confluence-reconnect-required",
                        403: "confluence-access-denied",
                        404: "confluence-resource-unavailable",
                        410: "confluence-resource-unavailable",
                        429: "confluence-rate-limited",
                    }.get(status, "confluence-http-error")
                    if type(status) is int
                    else "confluence-http-error"
                )
                raise ProviderError(code)
            if response.headers.get("Content-Type", "").split(";", 1)[
                0
            ].strip().lower() != "application/json" or response.headers.get("Content-Encoding") not in (
                None,
                "identity",
            ):
                raise ProviderError("confluence-response-invalid")
            chunks, size = [], 0
            for chunk in response.iter_content(16384):
                self._checkpoint(selected, authorized, deadline, grant)
                if type(chunk) is not bytes:
                    raise ProviderError("confluence-response-invalid")
                size += len(chunk)
                if size > MAX_RESPONSE:
                    raise ProviderError("confluence-response-limit")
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
                raise ProviderError("confluence-response-invalid")
            proof = {"sha256": sha256(raw).hexdigest(), "retrieved_at": _utc(self._clock())}
        except requests.RequestException:
            raise ProviderError("confluence-network-error") from None
        except (ValueError, TypeError, AttributeError, UnicodeError, RecursionError, OverflowError):
            raise ProviderError("confluence-response-invalid") from None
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
        raw, page_read = self._get("page", selected, grant, authorized, deadline)
        try:
            metadata = _page_metadata(raw, selected["page_id"], grant.subject)
        except ProviderError:
            raise
        except _ERR:
            raise ProviderError("confluence-response-invalid") from None
        del raw
        after = self._identity(selected, grant, authorized, deadline)
        _, resource_after = self._get("resource", selected, grant, authorized, deadline)
        self._checkpoint(selected, authorized, deadline, grant)
        data = {
            **selected, "page": metadata,
            "account_id": self.account_id, "confluence_subject": self.subject,
            "cloud_id": self.cloud_id, "site_url": self.site_url,
            "grant_namespace": NAMESPACE, "connection_revision": self.revision,
            "admission_epoch": self.account_epoch, "account_epoch": self.account_epoch,
            "source": SOURCE, "metadata_retention": RETENTION, "untrusted_content": True,
            "identity_before": before, "identity_after": after, "resource_before": resource_before, "resource_after": resource_after, "page_response": page_read,
            "ownership_verified": False, "recipient_authorized": False, "auto_import": False,
        }
        _receipt_counts(operation, selected, data)
        return Evidence(PROVIDER, operation, selected["page_id"], _utc(self._clock()), data)


def _receipt_counts(operation, args, data):
    selected = canonical_arguments(operation, args)
    proofs = {"identity_before", "identity_after", "resource_before", "resource_after", "page_response"}
    required = set(selected) | proofs | {
        "page", "account_id", "confluence_subject", "cloud_id", "site_url", "grant_namespace", "connection_revision",
        "admission_epoch", "account_epoch", "source", "metadata_retention", "untrusted_content",
        "ownership_verified", "recipient_authorized", "auto_import",
    }
    if (type(data) is not dict or not required <= set(data) or set(data) - required - {"task_epoch"}
        or ("task_epoch" in data and (type(data["task_epoch"]) is not int or data["task_epoch"] < 0))
        or canonical_arguments(operation, {k:data[k] for k in selected}) != selected
        or type(data["account_id"]) is not str or not _ACCOUNT.fullmatch(data["account_id"])
        or subject_id(data["confluence_subject"]) != data["confluence_subject"]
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
    page = data["page"]
    if (type(page) is not dict or set(page) != {"title", "created_at", "updated_at", "version"}
        or type(page["title"]) is not str or _preview(page["title"]) != page["title"]
        or type(page["version"]) is not int or not 1 <= page["version"] <= 2**31-1
        or any(_modified_stamp(page[key]) != page[key] for key in ("created_at", "updated_at"))):
        raise ValueError()
    return 1


def _validated_evidence(operation, args, evidence):
    if type(evidence) is dict:
        evidence = Evidence(**evidence)
    if (type(evidence) is not Evidence or evidence.provider != PROVIDER or evidence.operation != operation
        or evidence.external_id != canonical_arguments(operation, args)["page_id"] or evidence.verified is not True):
        raise ValueError()
    _timestamp(evidence.retrieved_at)
    _receipt_counts(operation, args, evidence.data)
    return evidence


def transient_display(operation, args, evidence):
    try:
        data = _validated_evidence(operation, args, evidence).data
        return json.loads(json.dumps({
            "metadata_retention": RETENTION, "page": data["page"],
            "ownership_verified": False, "recipient_authorized": False, "auto_import": False,
        }, ensure_ascii=True))
    except _ERR:
        return None


def durable_audit_receipt(operation, args, evidence):
    try:
        checked = _validated_evidence(operation, args, evidence)
        return {"provider": PROVIDER, "operation": PAGE_GET, "verified": True,
                "retrieved_at": checked.retrieved_at, "provider_metadata_persisted": False}
    except _ERR:
        return None


def render_confluence_receipt(operation, args, evidence, *, profile="friend"):
    if durable_audit_receipt(operation, args, evidence) is not None:
        return "I checked the reviewed Confluence page's metadata. Only its temporary title, version and creation/modification times are shown."
    return None
