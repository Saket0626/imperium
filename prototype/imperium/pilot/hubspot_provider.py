"""HubSpot REST exact independently admitted company metadata only."""
from dataclasses import dataclass, field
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


NAMESPACE = "hubspot-read"
PROVIDER = "hubspot"
API = "https://api.hubapi.com"
OAUTH_API = "https://api.hubspot.com/oauth/2026-09/token/introspect"
COMPANY_GET = "hubspot.company.get"
SCOPES = frozenset({"oauth", "crm.objects.companies.read"})
SOURCE = "authenticated HubSpot CRM 2026-09 exact independently admitted company metadata GET"
RETENTION = "transient-only"
MAX_TARGETS = 20
MAX_RESPONSE = 262144
MAX_SECONDS = 30.0
MAX_TOKEN = 16384
# Local lease, not a claim about the provider's token expiration behavior.
MAX_ACCESS_SECONDS = 1800
_ACCOUNT = re.compile(r"[A-Za-z0-9_-]{1,128}\Z", re.ASCII)
_ID_PATTERN = r"[1-9][0-9]{0,18}"
_ID = re.compile(_ID_PATTERN + r"\Z", re.ASCII)
_SUBJECT = re.compile(r"[1-9][0-9]{0,18}\Z", re.ASCII)
_TOKEN = re.compile(r"[A-Za-z0-9._~+/-]{8,16384}={0,2}\Z", re.ASCII)
_CLIENT = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\Z", re.ASCII)
_ERR = (ProviderError, ValueError, KeyError, TypeError, AttributeError, OverflowError, UnicodeError)
CAPABILITIES = {
    COMPANY_GET: {
        "description": "Read only the name, industry and creation/modification times of one exact admitted HubSpot company record. No contacts, associations, domains, phone, email, notes, deals, search, inventory, traversal or writes.",
        "mutation": False,
        "scopes": sorted(SCOPES),
        "parameters": _schema({"company_id": _string(128, pattern="^" + _ID_PATTERN + "$")}, ["company_id"]),
    }
}


def hubspot_id(value, *, argument=False):
    if type(value) is not str or not _ID.fullmatch(value):
        raise ProviderError("invalid-arguments" if argument else "hubspot-company-identity-invalid")
    return value


def subject_id(value):
    if type(value) is not str or not _SUBJECT.fullmatch(value):
        raise ProviderError("hubspot-account-identity-invalid")
    return value


def client_id(value):
    if type(value) is not str or not _CLIENT.fullmatch(value):
        raise ProviderError("hubspot-client-identity-invalid")
    return value


def canonical_arguments(operation, args):
    if operation != COMPANY_GET:
        raise ProviderError("unsupported-capability")
    _validate(args, CAPABILITIES[operation]["parameters"])
    return {"company_id": hubspot_id(args["company_id"], argument=True)}


def admitted_targets(targets):
    if type(targets) is not tuple or not 1 <= len(targets) <= MAX_TARGETS:
        raise ProviderError("hubspot-admission-invalid")
    result = frozenset(hubspot_id(target) for target in targets)
    if len(result) != len(targets):
        raise ProviderError("hubspot-admission-invalid")
    return result


@dataclass(frozen=True)
class HubSpotGrant:
    namespace: str
    account_id: str
    subject: str
    portal_id: str
    app_id: str
    client_id: str
    revision: int
    account_epoch: int
    scopes: frozenset[str]
    targets: tuple[str, ...]
    access_token: str = field(repr=False)
    client_secret: str = field(repr=False)
    expires_at: float = 0.0


def _admitted(grant, selected):
    return selected["company_id"] in admitted_targets(grant.targets)


def _preview(value):
    if value is None:
        return None
    if (type(value) is not str or len(value.encode("utf-8")) > 32768
        or any(unicodedata.category(ch).startswith("C") and ch not in "\u200c\u200d\t\r\n" for ch in value)):
        raise ProviderError("hubspot-response-invalid")
    text = " ".join(value.split())
    if not text:
        return None
    if (re.search(r"(?i)(?:https?://|www\.|@|\b(?:password|passcode|secret|token)\s*[:=])", text)
        or re.search(r"(?:\+?\d[().\-\s]*){7,}", text)):
        return "(Value withheld)"
    return text[:240].rstrip()


def _modified_stamp(value):
    if (type(value) is not str or len(value) > 40
        or not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,9})?(?:Z|\+00:00)", value)):
        raise ProviderError("hubspot-response-invalid")
    _timestamp(value)
    return value


def _company_metadata(raw, company_id):
    required = {"id", "properties", "createdAt", "updatedAt", "archived"}
    if (type(raw) is not dict or not required <= set(raw)
        or set(raw) - required - {"url", "associations", "propertiesWithHistory", "archivedAt", "objectWriteTraceId", "warnings"}
        or raw["id"] != company_id or raw["archived"] is not False
        or raw.get("associations") not in (None, {}) or raw.get("propertiesWithHistory") not in (None, {})
        or raw.get("archivedAt") is not None or raw.get("warnings") not in (None, [])):
        raise ProviderError("hubspot-company-identity-or-response-mismatch")
    props = raw["properties"]
    if (type(props) is not dict or set(props) - {"name", "industry", "hs_object_id", "createdate", "hs_lastmodifieddate"}
        or props.get("hs_object_id", company_id) != company_id):
        raise ProviderError("hubspot-properties-unapproved")
    return {"name": _preview(props.get("name")), "industry": _preview(props.get("industry")),
            "created_at": _modified_stamp(raw["createdAt"]), "updated_at": _modified_stamp(raw["updatedAt"])}


def _identity_check(value, grant):
    # Introspection identifies the installation subject, not current individual
    # CRM permissions. VANCE's independent exact-target approval is mandatory.
    if (type(value) is not dict or value.get("active") is not True
        or value.get("token_use") != "access_token" or value.get("token_type") != "Bearer"
        or value.get("token") != grant.access_token
        or value.get("client_id") != grant.client_id
        or type(value.get("hub_id")) is not int or str(value["hub_id"]) != grant.portal_id
        or type(value.get("user_id")) is not int or str(value["user_id"]) != grant.subject
        or type(value.get("app_id")) is not int or str(value["app_id"]) != grant.app_id
        or type(value.get("expires_in")) is not int or not 0 < value["expires_in"] <= MAX_ACCESS_SECONDS
        or type(value.get("scopes")) is not list or any(type(scope) is not str for scope in value["scopes"])
        or sorted(value["scopes"]) != sorted(SCOPES)):
        raise ProviderError("hubspot-identity-scope-or-expiry-mismatch")
    # The response also contains the echoed token, private user/domain and
    # signed credential fields. They never enter any projection.
    return {"hub_id": value["hub_id"], "user_id": value["user_id"],
            "app_id": value["app_id"], "client_id": value["client_id"],
            "active": True, "scopes": sorted(SCOPES), "expires_in": value["expires_in"]}


class HubSpotConnector:
    """Fixed HubSpot REST metadata reads, explicitly retained only in a transient host."""

    def __init__(
        self,
        account_id,
        subject,
        portal_id,
        app_id,
        client,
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
            raise ProviderError("hubspot-transient-host-required")
        if (
            type(account_id) is not str
            or not _ACCOUNT.fullmatch(account_id)
            or subject_id(subject) != subject
            or subject_id(portal_id) != portal_id
            or subject_id(app_id) != app_id
            or client_id(client) != client
            or type(revision) is not int
            or revision <= 0
            or type(account_epoch) is not int
            or account_epoch < 0
            or not all(callable(value) for value in (load_grant, clock, monotonic))
        ):
            raise ProviderError("hubspot-connection-invalid")
        self.account_id, self.subject = account_id, subject
        self.portal_id, self.app_id, self.client_id = portal_id, app_id, client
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
            raise ProviderError("hubspot-read-deadline")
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
            raise ProviderError("hubspot-connection-unavailable") from None
        if (
            type(grant) is not HubSpotGrant
            or grant.namespace != NAMESPACE
            or grant.account_id != self.account_id
            or grant.subject != self.subject
            or grant.portal_id != self.portal_id
            or grant.app_id != self.app_id
            or grant.client_id != self.client_id
            or type(grant.revision) is not int
            or grant.revision != self.revision
            or type(grant.account_epoch) is not int
            or grant.account_epoch != self.account_epoch
            or (expected is not None and grant != expected)
        ):
            raise ProviderError("hubspot-connection-changed")
        if type(grant.scopes) is not frozenset or grant.scopes != SCOPES:
            raise ProviderError("hubspot-scope-missing-or-unapproved")
        if not _admitted(grant, selected):
            raise ProviderError("hubspot-target-not-admitted")
        if (
            type(grant.access_token) is not str
            or not 8 <= len(grant.access_token) <= MAX_TOKEN
            or not _TOKEN.fullmatch(grant.access_token)
            or type(grant.client_secret) is not str
            or not _CLIENT.fullmatch(grant.client_secret)
        ):
            raise ProviderError("hubspot-credential-invalid")
        now = self._clock()
        if (
            type(now) not in (int, float)
            or not math.isfinite(now)
            or type(grant.expires_at) not in (int, float)
            or not now < grant.expires_at <= now + MAX_ACCESS_SECONDS
            or not math.isfinite(grant.expires_at)
        ):
            raise ProviderError("hubspot-reconnect-required")
        if not allowed():
            raise ProviderError("permission-revoked")
        return grant, self._remaining(deadline)

    def _get(self, kind, selected, grant, authorized, deadline, *, limit=None):
        _, remaining = self._checkpoint(selected, authorized, deadline, grant)
        headers = {"Accept": "application/json", "Accept-Encoding": "identity"}
        if kind == "identity" and limit is None:
            method, url, params = "POST", OAUTH_API, {}
            body = {"client_id": grant.client_id, "client_secret": grant.client_secret,
                    "token_type_hint": "access_token", "token": grant.access_token}
        elif kind == "company" and limit is None:
            method, url = "GET", API + "/crm/objects/2026-09/companies/" + quote(selected["company_id"], safe="")
            params, body = {"properties": "name,industry", "archived": "false"}, None
            headers["Authorization"] = "Bearer " + grant.access_token
        else:
            raise ProviderError("hubspot-unsupported-read")
        response = None
        try:
            if isinstance(self._session, requests.Session):
                self._session.cookies.clear()
            response = self._session.request(
                method,
                url,
                params=params,
                data=body,
                headers=headers,
                timeout=(min(5.0, remaining), min(12.0, remaining)),
                allow_redirects=False,
                stream=True,
            )
            status = response.status_code
            if type(status) is not int or status != 200:
                code = (
                    {
                        401: "hubspot-reconnect-required",
                        403: "hubspot-access-denied",
                        404: "hubspot-resource-unavailable",
                        410: "hubspot-resource-unavailable",
                        429: "hubspot-rate-limited",
                    }.get(status, "hubspot-http-error")
                    if type(status) is int
                    else "hubspot-http-error"
                )
                raise ProviderError(code)
            if response.headers.get("Content-Type", "").split(";", 1)[
                0
            ].strip().lower() != "application/json" or response.headers.get("Content-Encoding") not in (
                None,
                "identity",
            ):
                raise ProviderError("hubspot-response-invalid")
            chunks, size = [], 0
            for chunk in response.iter_content(16384):
                self._checkpoint(selected, authorized, deadline, grant)
                if type(chunk) is not bytes:
                    raise ProviderError("hubspot-response-invalid")
                size += len(chunk)
                if size > MAX_RESPONSE:
                    raise ProviderError("hubspot-response-limit")
                chunks.append(chunk)
            raw = b"".join(chunks)
            value = json.loads(
                raw.decode("utf-8"),
                object_pairs_hook=_unique_json_object,
                parse_constant=_reject_json_constant,
            )
            if type(value) is not dict or "error" in value:
                raise ProviderError("hubspot-response-invalid")
            # Introspection proof is over its nonsecret authenticated identity projection.
            proof_data = json.dumps(_identity_check(value, grant), sort_keys=True).encode() if kind == "identity" else raw
            proof = {"sha256": sha256(proof_data).hexdigest(), "retrieved_at": _utc(self._clock())}
        except requests.RequestException:
            raise ProviderError("hubspot-network-error") from None
        except (ValueError, TypeError, AttributeError, UnicodeError, RecursionError, OverflowError):
            raise ProviderError("hubspot-response-invalid") from None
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
        before = self._identity(selected, grant, authorized, deadline)
        raw, company_read = self._get("company", selected, grant, authorized, deadline)
        try:
            metadata = _company_metadata(raw, selected["company_id"])
        except ProviderError:
            raise
        except _ERR:
            raise ProviderError("hubspot-response-invalid") from None
        del raw
        after = self._identity(selected, grant, authorized, deadline)
        self._checkpoint(selected, authorized, deadline, grant)
        data = {
            **selected, "company": metadata,
            "account_id": self.account_id, "hubspot_subject": self.subject,
            "portal_id": self.portal_id, "app_id": self.app_id, "client_id": self.client_id,
            "grant_namespace": NAMESPACE, "connection_revision": self.revision,
            "admission_epoch": self.account_epoch, "account_epoch": self.account_epoch,
            "source": SOURCE, "metadata_retention": RETENTION, "untrusted_content": True,
            "identity_before": before, "identity_after": after, "company_response": company_read,
            "ownership_verified": False, "recipient_authorized": False, "auto_import": False,
        }
        _receipt_counts(operation, selected, data)
        return Evidence(PROVIDER, operation, selected["company_id"], _utc(self._clock()), data)


def _receipt_counts(operation, args, data):
    selected = canonical_arguments(operation, args)
    proofs = {"identity_before", "identity_after", "company_response"}
    required = set(selected) | proofs | {
        "company", "account_id", "hubspot_subject", "portal_id", "app_id", "client_id", "grant_namespace", "connection_revision",
        "admission_epoch", "account_epoch", "source", "metadata_retention", "untrusted_content",
        "ownership_verified", "recipient_authorized", "auto_import",
    }
    if (type(data) is not dict or not required <= set(data) or set(data) - required - {"task_epoch"}
        or ("task_epoch" in data and (type(data["task_epoch"]) is not int or data["task_epoch"] < 0))
        or canonical_arguments(operation, {k:data[k] for k in selected}) != selected
        or type(data["account_id"]) is not str or not _ACCOUNT.fullmatch(data["account_id"])
        or subject_id(data["hubspot_subject"]) != data["hubspot_subject"]
        or subject_id(data["portal_id"]) != data["portal_id"]
        or subject_id(data["app_id"]) != data["app_id"]
        or client_id(data["client_id"]) != data["client_id"]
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
    company = data["company"]
    if (type(company) is not dict or set(company) != {"name", "industry", "created_at", "updated_at"}
        or _preview(company["name"]) != company["name"] or _preview(company["industry"]) != company["industry"]):
        raise ValueError()
    _modified_stamp(company["created_at"])
    _modified_stamp(company["updated_at"])
    return 1


def _validated_evidence(operation, args, evidence):
    if type(evidence) is dict:
        evidence = Evidence(**evidence)
    if (type(evidence) is not Evidence or evidence.provider != PROVIDER or evidence.operation != operation
        or evidence.external_id != canonical_arguments(operation, args)["company_id"] or evidence.verified is not True):
        raise ValueError()
    _timestamp(evidence.retrieved_at)
    _receipt_counts(operation, args, evidence.data)
    return evidence


def transient_display(operation, args, evidence):
    try:
        data = _validated_evidence(operation, args, evidence).data
        return json.loads(json.dumps({
            "metadata_retention": RETENTION, "company": data["company"],
            "ownership_verified": False, "recipient_authorized": False, "auto_import": False,
        }, ensure_ascii=True))
    except _ERR:
        return None


def durable_audit_receipt(operation, args, evidence):
    try:
        checked = _validated_evidence(operation, args, evidence)
        return {"provider": PROVIDER, "operation": COMPANY_GET, "verified": True,
                "retrieved_at": checked.retrieved_at, "provider_metadata_persisted": False}
    except _ERR:
        return None


def render_hubspot_receipt(operation, args, evidence, *, profile="friend"):
    if durable_audit_receipt(operation, args, evidence) is not None:
        return "I checked the reviewed HubSpot company's metadata. Only its temporary name, industry and creation/modification times are shown."
    return None
