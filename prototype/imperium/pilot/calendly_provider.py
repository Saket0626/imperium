"""Calendly REST exact independently admitted event type metadata only."""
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


NAMESPACE = "calendly-read"
PROVIDER = "calendly"
API = "https://api.calendly.com"
OAUTH_API = "https://auth.calendly.com/oauth/introspect"
EVENT_TYPE_GET = "calendly.event_type.get"
SCOPES = frozenset({"users:read", "event_types:read"})
SOURCE = "authenticated Calendly REST v2 exact independently admitted own solo event type metadata GET"
RETENTION = "transient-only"
MAX_TARGETS = 20
MAX_RESPONSE = 262144
MAX_SECONDS = 30.0
MAX_TOKEN = 16384
# Local lease, not a claim about the provider's token expiration behavior.
MAX_ACCESS_SECONDS = 7200
_ACCOUNT = re.compile(r"[A-Za-z0-9_-]{1,128}\Z", re.ASCII)
_ID_PATTERN = r"[A-Za-z0-9_-]{8,128}"
_ID = re.compile(_ID_PATTERN + r"\Z", re.ASCII)
_SUBJECT = _ID
_TOKEN = re.compile(r"[A-Za-z0-9._~+/-]{8,16384}={0,2}\Z", re.ASCII)
_CLIENT = re.compile(r"[A-Za-z0-9._~-]{3,256}\Z", re.ASCII)
_ERR = (ProviderError, ValueError, KeyError, TypeError, AttributeError, OverflowError, UnicodeError)
CAPABILITIES = {
    EVENT_TYPE_GET: {
        "description": "Read only the name, reported duration, active status and solo meeting type of one exact admitted Calendly own standard event type. No booking, invites, private availability, locations, links, descriptions, host list, inventory, traversal or writes.",
        "mutation": False,
        "scopes": sorted(SCOPES),
        "parameters": _schema({"event_type_id": _string(128, pattern="^" + _ID_PATTERN + "$")}, ["event_type_id"]),
    }
}


def calendly_id(value, *, argument=False):
    if type(value) is not str or not _ID.fullmatch(value):
        raise ProviderError("invalid-arguments" if argument else "calendly-event-type-identity-invalid")
    return value


def subject_id(value):
    if type(value) is not str or not _SUBJECT.fullmatch(value):
        raise ProviderError("calendly-account-identity-invalid")
    return value


def client_id(value):
    if type(value) is not str or not _CLIENT.fullmatch(value):
        raise ProviderError("calendly-client-identity-invalid")
    return value


def canonical_arguments(operation, args):
    if operation != EVENT_TYPE_GET:
        raise ProviderError("unsupported-capability")
    _validate(args, CAPABILITIES[operation]["parameters"])
    return {"event_type_id": calendly_id(args["event_type_id"], argument=True)}


def admitted_targets(targets):
    if type(targets) is not tuple or not 1 <= len(targets) <= MAX_TARGETS:
        raise ProviderError("calendly-admission-invalid")
    result = frozenset(calendly_id(target) for target in targets)
    if len(result) != len(targets):
        raise ProviderError("calendly-admission-invalid")
    return result


@dataclass(frozen=True)
class CalendlyGrant:
    namespace: str
    account_id: str
    subject: str
    organization_id: str
    client_id: str
    revision: int
    account_epoch: int
    scopes: frozenset[str]
    targets: tuple[str, ...]
    access_token: str = field(repr=False)
    client_secret: str = field(repr=False)
    expires_at: float = 0.0


def _admitted(grant, selected):
    return selected["event_type_id"] in admitted_targets(grant.targets)


def _preview(value):
    if value is None:
        return None
    if (type(value) is not str or len(value.encode("utf-8")) > 32768
        or any(unicodedata.category(ch).startswith("C") and ch not in "\u200c\u200d\t\r\n" for ch in value)):
        raise ProviderError("calendly-response-invalid")
    text = " ".join(value.split())
    if not text:
        return None
    if (re.search(r"(?i)(?:https?://|www\.|@|\b(?:password|passcode|secret|token)\s*[:=])", text)
        or re.search(r"(?:\+?\d[().\-\s]*){7,}", text)):
        return "(Value withheld)"
    return text[:240].rstrip()


def _event_metadata(raw, event_type_id, subject):
    if type(raw) is not dict or set(raw) != {"resource"} or type(raw["resource"]) is not dict:
        raise ProviderError("calendly-response-invalid")
    event = raw["resource"]
    profile = event.get("profile")
    if (event.get("uri") != API + "/event_types/" + event_type_id
        or type(profile) is not dict or profile.get("type") != "User"
        or profile.get("owner") != API + "/users/" + subject
        or event.get("kind") != "solo" or event.get("type") != "StandardEventType"
        or "deleted_at" not in event or event["deleted_at"] is not None):
        raise ProviderError("calendly-event-type-or-owner-mismatch")
    # Documented response includes links, notes, locations and many other
    # fields. Only these four fields are admitted; never traverse raw inputs.
    if (type(event.get("duration")) is not int or not 1 <= event["duration"] <= 1440
        or type(event.get("active")) is not bool or type(event.get("name")) is not str):
        raise ProviderError("calendly-response-invalid")
    name = _preview(event["name"])
    if name is None:
        raise ProviderError("calendly-response-invalid")
    return {"name": name, "duration_minutes": event["duration"], "active": event["active"], "meeting_type": "solo"}


def _identity_check(value, grant, now):
    # RFC7662-style documented response. Exact scopes; reject legacy
    # "default" permissions, false/expired, extra scopes or account drift.
    if (type(value) is not dict or value.get("active") is not True
        or value.get("token_type") != "Bearer" or value.get("client_id") != grant.client_id
        or value.get("owner") != API + "/users/" + grant.subject
        or value.get("organization") != API + "/organizations/" + grant.organization_id
        or type(value.get("scope")) is not str or sorted(value["scope"].split()) != sorted(SCOPES)
        or any(type(value.get(key)) not in (int, float) or not math.isfinite(value[key]) for key in ("exp", "iat"))
        or not value["iat"] <= now < value["exp"] <= value["iat"] + MAX_ACCESS_SECONDS
        or grant.expires_at > value["exp"] + 1):
        raise ProviderError("calendly-identity-scope-or-expiry-mismatch")
    return {"scope": sorted(SCOPES), "client_id": grant.client_id, "owner": grant.subject,
            "organization": grant.organization_id, "exp": value["exp"], "iat": value["iat"]}


def _user_check(value, grant):
    if type(value) is not dict or set(value) != {"resource"} or type(value["resource"]) is not dict:
        raise ProviderError("calendly-response-invalid")
    user = value["resource"]
    if (user.get("uri") != API + "/users/" + grant.subject
        or user.get("current_organization") != API + "/organizations/" + grant.organization_id
        or user.get("resource_type") != "User"):
        raise ProviderError("calendly-identity-mismatch")


class CalendlyConnector:
    """Fixed Calendly REST metadata reads, explicitly retained only in a transient host."""

    def __init__(
        self,
        account_id,
        subject,
        organization_id,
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
            raise ProviderError("calendly-transient-host-required")
        if (
            type(account_id) is not str
            or not _ACCOUNT.fullmatch(account_id)
            or subject_id(subject) != subject
            or subject_id(organization_id) != organization_id
            or client_id(client) != client
            or type(revision) is not int
            or revision <= 0
            or type(account_epoch) is not int
            or account_epoch < 0
            or not all(callable(value) for value in (load_grant, clock, monotonic))
        ):
            raise ProviderError("calendly-connection-invalid")
        self.account_id, self.subject = account_id, subject
        self.organization_id, self.client_id = organization_id, client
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
            raise ProviderError("calendly-read-deadline")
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
            raise ProviderError("calendly-connection-unavailable") from None
        if (
            type(grant) is not CalendlyGrant
            or grant.namespace != NAMESPACE
            or grant.account_id != self.account_id
            or grant.subject != self.subject
            or grant.organization_id != self.organization_id
            or grant.client_id != self.client_id
            or type(grant.revision) is not int
            or grant.revision != self.revision
            or type(grant.account_epoch) is not int
            or grant.account_epoch != self.account_epoch
            or (expected is not None and grant != expected)
        ):
            raise ProviderError("calendly-connection-changed")
        if type(grant.scopes) is not frozenset or grant.scopes != SCOPES:
            raise ProviderError("calendly-scope-missing-or-unapproved")
        if not _admitted(grant, selected):
            raise ProviderError("calendly-target-not-admitted")
        if (
            type(grant.access_token) is not str
            or not 8 <= len(grant.access_token) <= MAX_TOKEN
            or not _TOKEN.fullmatch(grant.access_token)
            or type(grant.client_secret) is not str
            or not _TOKEN.fullmatch(grant.client_secret)
        ):
            raise ProviderError("calendly-credential-invalid")
        now = self._clock()
        if (
            type(now) not in (int, float)
            or not math.isfinite(now)
            or type(grant.expires_at) not in (int, float)
            or not now < grant.expires_at <= now + MAX_ACCESS_SECONDS
            or not math.isfinite(grant.expires_at)
        ):
            raise ProviderError("calendly-reconnect-required")
        if not allowed():
            raise ProviderError("permission-revoked")
        return grant, self._remaining(deadline)

    def _get(self, kind, selected, grant, authorized, deadline, *, limit=None):
        _, remaining = self._checkpoint(selected, authorized, deadline, grant)
        headers = {"Accept": "application/json", "Accept-Encoding": "identity"}
        if kind == "identity" and limit is None:
            method, url, params = "POST", OAUTH_API, {}
            body = {"client_id": grant.client_id, "client_secret": grant.client_secret, "token": grant.access_token}
        elif kind == "user" and limit is None:
            method, url, params, body = "GET", API + "/users/me", {}, None
            headers["Authorization"] = "Bearer " + grant.access_token
        elif kind == "event" and limit is None:
            method, url = "GET", API + "/event_types/" + quote(selected["event_type_id"], safe="")
            params, body = {}, None
            headers["Authorization"] = "Bearer " + grant.access_token
        else:
            raise ProviderError("calendly-unsupported-read")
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
                        401: "calendly-reconnect-required",
                        403: "calendly-access-denied",
                        404: "calendly-resource-unavailable",
                        410: "calendly-resource-unavailable",
                        429: "calendly-rate-limited",
                    }.get(status, "calendly-http-error")
                    if type(status) is int
                    else "calendly-http-error"
                )
                raise ProviderError(code)
            if response.headers.get("Content-Type", "").split(";", 1)[
                0
            ].strip().lower() != "application/json" or response.headers.get("Content-Encoding") not in (
                None,
                "identity",
            ):
                raise ProviderError("calendly-response-invalid")
            chunks, size = [], 0
            for chunk in response.iter_content(16384):
                self._checkpoint(selected, authorized, deadline, grant)
                if type(chunk) is not bytes:
                    raise ProviderError("calendly-response-invalid")
                size += len(chunk)
                if size > MAX_RESPONSE:
                    raise ProviderError("calendly-response-limit")
                chunks.append(chunk)
            raw = b"".join(chunks)
            value = json.loads(
                raw.decode("utf-8"),
                object_pairs_hook=_unique_json_object,
                parse_constant=_reject_json_constant,
            )
            if type(value) is not dict or "error" in value:
                raise ProviderError("calendly-response-invalid")
            # Introspection proof is over its nonsecret authenticated identity projection.
            proof_data = json.dumps(_identity_check(value, grant, self._clock()), sort_keys=True).encode() if kind == "identity" else raw
            proof = {"sha256": sha256(proof_data).hexdigest(), "retrieved_at": _utc(self._clock())}
        except requests.RequestException:
            raise ProviderError("calendly-network-error") from None
        except (ValueError, TypeError, AttributeError, UnicodeError, RecursionError, OverflowError):
            raise ProviderError("calendly-response-invalid") from None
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
        _identity_check(value, grant, self._clock())
        return proof

    def _user(self, selected, grant, authorized, deadline):
        value, proof = self._get("user", selected, grant, authorized, deadline)
        _user_check(value, grant)
        return proof

    def execute(self, operation, args, operation_id, authorized):
        selected = canonical_arguments(operation, args)
        deadline = self._monotonic() + MAX_SECONDS
        grant, _ = self._checkpoint(selected, authorized, deadline)
        before = self._identity(selected, grant, authorized, deadline)
        user_before = self._user(selected, grant, authorized, deadline)
        raw, event_read = self._get("event", selected, grant, authorized, deadline)
        try:
            metadata = _event_metadata(raw, selected["event_type_id"], self.subject)
        except ProviderError:
            raise
        except _ERR:
            raise ProviderError("calendly-response-invalid") from None
        del raw
        user_after = self._user(selected, grant, authorized, deadline)
        after = self._identity(selected, grant, authorized, deadline)
        self._checkpoint(selected, authorized, deadline, grant)
        data = {
            **selected, "event_type": metadata,
            "account_id": self.account_id, "calendly_subject": self.subject,
            "organization_id": self.organization_id, "client_id": self.client_id,
            "grant_namespace": NAMESPACE, "connection_revision": self.revision,
            "admission_epoch": self.account_epoch, "account_epoch": self.account_epoch,
            "source": SOURCE, "metadata_retention": RETENTION, "untrusted_content": True,
            "identity_before": before, "identity_after": after, "user_before": user_before, "user_after": user_after, "event_response": event_read,
            "ownership_verified": False, "recipient_authorized": False, "auto_import": False,
        }
        _receipt_counts(operation, selected, data)
        return Evidence(PROVIDER, operation, selected["event_type_id"], _utc(self._clock()), data)


def _receipt_counts(operation, args, data):
    selected = canonical_arguments(operation, args)
    proofs = {"identity_before", "identity_after", "user_before", "user_after", "event_response"}
    required = set(selected) | proofs | {
        "event_type", "account_id", "calendly_subject", "organization_id", "client_id", "grant_namespace", "connection_revision",
        "admission_epoch", "account_epoch", "source", "metadata_retention", "untrusted_content",
        "ownership_verified", "recipient_authorized", "auto_import",
    }
    if (type(data) is not dict or not required <= set(data) or set(data) - required - {"task_epoch"}
        or ("task_epoch" in data and (type(data["task_epoch"]) is not int or data["task_epoch"] < 0))
        or canonical_arguments(operation, {k:data[k] for k in selected}) != selected
        or type(data["account_id"]) is not str or not _ACCOUNT.fullmatch(data["account_id"])
        or subject_id(data["calendly_subject"]) != data["calendly_subject"]
        or subject_id(data["organization_id"]) != data["organization_id"]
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
    event = data["event_type"]
    if (type(event) is not dict or set(event) != {"name", "duration_minutes", "active", "meeting_type"}
        or type(event["name"]) is not str or _preview(event["name"]) != event["name"]
        or type(event["duration_minutes"]) is not int or not 1 <= event["duration_minutes"] <= 1440
        or type(event["active"]) is not bool or event["meeting_type"] != "solo"):
        raise ValueError()
    return 1


def _validated_evidence(operation, args, evidence):
    if type(evidence) is dict:
        evidence = Evidence(**evidence)
    if (type(evidence) is not Evidence or evidence.provider != PROVIDER or evidence.operation != operation
        or evidence.external_id != canonical_arguments(operation, args)["event_type_id"] or evidence.verified is not True):
        raise ValueError()
    _timestamp(evidence.retrieved_at)
    _receipt_counts(operation, args, evidence.data)
    return evidence


def transient_display(operation, args, evidence):
    try:
        data = _validated_evidence(operation, args, evidence).data
        return json.loads(json.dumps({
            "metadata_retention": RETENTION, "event_type": data["event_type"],
            "ownership_verified": False, "recipient_authorized": False, "auto_import": False,
        }, ensure_ascii=True))
    except _ERR:
        return None


def durable_audit_receipt(operation, args, evidence):
    try:
        checked = _validated_evidence(operation, args, evidence)
        return {"provider": PROVIDER, "operation": EVENT_TYPE_GET, "verified": True,
                "retrieved_at": checked.retrieved_at, "provider_metadata_persisted": False}
    except _ERR:
        return None


def render_calendly_receipt(operation, args, evidence, *, profile="friend"):
    if durable_audit_receipt(operation, args, evidence) is not None:
        return "I checked the reviewed Calendly event type's metadata. Only its temporary name, reported duration, active flag and solo meeting type are shown."
    return None
