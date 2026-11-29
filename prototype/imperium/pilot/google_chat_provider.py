"""Exact admitted Google Chat named-space metadata only.

No direct/group messages, members, links, descriptions or writes. Transient host only.
"""

from dataclasses import dataclass, field
from hashlib import sha256
import json
import math
import re
import time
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

NAMESPACE = "google-chat-read"
PROVIDER = "google-chat"
IDENTITY_SCOPE = "openid"
CHAT_READ_SCOPE = "https://www.googleapis.com/auth/chat.spaces.readonly"
SCOPES = frozenset({IDENTITY_SCOPE, IDENTITY_EMAIL, CHAT_READ_SCOPE})
API = "https://chat.googleapis.com/v1"
SPACE_GET = "chat.space.get"
SOURCE = "authenticated Google Chat v1 exact independently admitted named-space metadata; access, not ownership or membership authority"
RETENTION = "transient-only"
MAX_SPACES = 20
MAX_RESPONSE = 65536
MAX_SECONDS = 30.0
MAX_TITLE = 128
_ACCOUNT = common._ACCOUNT
_SUBJECT = common._SUBJECT
_TOKEN = common._TOKEN
# Closed literal space ID alphabet and local length bound, no URL or aliases.
_ID_PATTERN = r"[A-Za-z0-9_-]{1,256}"
_ID = re.compile(_ID_PATTERN + r"\Z", re.ASCII)
_ID_SCHEMA = _string(256, pattern="^" + _ID_PATTERN + "$")
SPACE_FIELDS = "name,spaceType,displayName,createTime"
CAPABILITIES = {
    SPACE_GET: {
        "description": "Read basic name/type/creation metadata of one exact independently admitted Google Chat named space. No direct/group messages, members, descriptions, pins, links or writes.",
        "mutation": False,
        "scopes": sorted(SCOPES),
        "parameters": _schema({"space_id": _ID_SCHEMA}, ["space_id"]),
    },
}


@dataclass(frozen=True)
class GoogleChatGrant:
    namespace: str
    account_id: str
    subject: str
    revision: int
    account_epoch: int
    scopes: frozenset[str]
    space_ids: tuple[str, ...]
    access_token: str = field(repr=False)
    expires_at: float = 0.0


def _matches(value, pattern):
    return type(value) is str and pattern.fullmatch(value) is not None


def space_id(value, *, argument=False):
    if not _matches(value, _ID):
        raise ProviderError("invalid-arguments" if argument else "chat-response-invalid")
    return value


def admitted_ids(rows):
    if (
        type(rows) is not tuple
        or not 1 <= len(rows) <= MAX_SPACES
        or any(not _matches(row, _ID) for row in rows)
        or len(set(rows)) != len(rows)
    ):
        raise ProviderError("chat-admission-invalid")
    return frozenset(rows)


def canonical_arguments(operation, args):
    if type(operation) is not str or operation != SPACE_GET:
        raise ProviderError("unsupported-capability")
    _validate(args, CAPABILITIES[operation]["parameters"])
    return {"space_id": space_id(args["space_id"], argument=True)}


def _utc(value):
    try:
        return common._utc(value)
    except ProviderError:
        raise ProviderError("chat-response-invalid") from None


def _timestamp(value):
    try:
        if type(value) is not str or not re.fullmatch(
            r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,9})?(?:Z|\+00:00)",
            value,
            re.ASCII,
        ):
            raise ProviderError("chat-response-invalid")
        return common._timestamp(value)
    except ProviderError:
        raise ProviderError("chat-response-invalid") from None


def _literal(value, maximum, *, empty=False):
    try:
        return common._literal(value, maximum, empty=empty)
    except ProviderError:
        raise ProviderError("chat-response-invalid") from None


def _identity(value, subject):
    if (
        type(value) is not dict
        or not {"sub", "email", "email_verified", "hd"} <= set(value)
        or set(value) - {"sub", "email", "email_verified", "hd"}
        or value["sub"] != subject
        or value["email_verified"] is not True
    ):
        raise ProviderError("chat-identity-mismatch")
    _literal(value["email"], 512)
    domain = _literal(value["hd"], 253)
    if not re.fullmatch(
        r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)+",
        domain,
        re.ASCII,
    ):
        raise ProviderError("chat-identity-mismatch")
    return domain.casefold()


def _space(value, selected):
    if (
        type(value) is not dict
        or not {"name", "spaceType", "displayName"} <= set(value)
        or set(value) - set(SPACE_FIELDS.split(","))
        or value["name"] != "spaces/" + selected
        or value["spaceType"] != "SPACE"
    ):
        raise ProviderError("chat-space-mismatch")
    created = _timestamp(value["createTime"]) if "createTime" in value else None
    return {
        "space_id": selected,
        "display_name": _literal(value["displayName"], MAX_TITLE),
        "space_type": "SPACE",
        "created_at": created,
    }


class GoogleChatConnector:
    """Separate exact admitted named-space grant; fixed metadata-only GETs."""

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
            raise ProviderError("chat-transient-host-required")
        if (
            not _matches(account_id, _ACCOUNT)
            or not _matches(subject, _SUBJECT)
            or type(revision) is not int
            or revision <= 0
            or type(account_epoch) is not int
            or account_epoch < 0
            or not all(callable(value) for value in (load_grant, clock, monotonic))
        ):
            raise ProviderError("chat-connection-invalid")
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
            raise ProviderError("chat-read-deadline")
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
            raise ProviderError("chat-connection-unavailable") from None
        if (
            type(grant) is not GoogleChatGrant
            or grant.namespace != NAMESPACE
            or grant.account_id != self.account_id
            or grant.subject != self.subject
            or type(grant.revision) is not int
            or grant.revision != self.revision
            or type(grant.account_epoch) is not int
            or grant.account_epoch != self.account_epoch
            or (expected is not None and grant != expected)
        ):
            raise ProviderError("chat-connection-changed")
        if type(grant.scopes) is not frozenset or grant.scopes != SCOPES:
            raise ProviderError("chat-scope-missing-or-unapproved")
        if selected not in admitted_ids(grant.space_ids):
            raise ProviderError("chat-space-not-admitted")
        if (
            type(grant.access_token) is not str
            or not 1 <= len(grant.access_token) <= 4096
            or not _TOKEN.fullmatch(grant.access_token)
        ):
            raise ProviderError("chat-credential-invalid")
        now = self._clock()
        if (
            type(now) not in (int, float)
            or not math.isfinite(now)
            or type(grant.expires_at) not in (int, float)
            or not now < grant.expires_at <= 253402300799
            or not math.isfinite(grant.expires_at)
        ):
            raise ProviderError("chat-reconnect-required")
        if not allowed():
            raise ProviderError("permission-revoked")
        return grant, self._remaining(deadline)

    def _get(self, kind, selected, grant, authorized, deadline):
        _, remaining = self._checkpoint(selected, authorized, deadline, grant)
        segment = quote(space_id(selected, argument=True), safe="")
        if kind == "identity":
            url, params = USERINFO_URL, {}
        elif kind == "metadata":
            url, params = API + "/spaces/" + segment, {"fields": SPACE_FIELDS}
        else:
            raise ProviderError("chat-unsupported-read")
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
                        401: "chat-reconnect-required",
                        403: "chat-access-denied",
                        404: "chat-space-not-found",
                        429: "chat-rate-limited",
                    }.get(response.status_code, "chat-http-error")
                    if type(response.status_code) is int
                    else "chat-http-error"
                )
                raise ProviderError(code)
            if response.headers.get("Content-Type", "").split(";", 1)[
                0
            ].strip().lower() != "application/json" or response.headers.get("Content-Encoding") not in (
                None,
                "identity",
            ):
                raise ProviderError("chat-response-invalid")
            chunks, size = [], 0
            for chunk in response.iter_content(16384):
                self._checkpoint(selected, authorized, deadline, grant)
                if type(chunk) is not bytes:
                    raise ProviderError("chat-response-invalid")
                size += len(chunk)
                if size > MAX_RESPONSE:
                    raise ProviderError("chat-response-limit")
                chunks.append(chunk)
            raw = b"".join(chunks)
            value = json.loads(
                raw.decode("utf-8"),
                object_pairs_hook=_unique_json_object,
                parse_constant=_reject_json_constant,
            )
            if type(value) is not dict or "error" in value:
                raise ProviderError("chat-response-invalid")
        except requests.RequestException:
            raise ProviderError("chat-network-error") from None
        except (ValueError, UnicodeError, RecursionError, TypeError, AttributeError, OverflowError):
            raise ProviderError("chat-response-invalid") from None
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
        domain = _identity(value, grant.subject)
        return proof, domain

    def execute(self, operation, args, operation_id, authorized):
        selected = canonical_arguments(operation, args)["space_id"]
        deadline = self._monotonic() + MAX_SECONDS
        grant, _ = self._checkpoint(selected, authorized, deadline)
        identity_before, before_domain = self._identity(selected, grant, authorized, deadline)
        raw, before_proof = self._get("metadata", selected, grant, authorized, deadline)
        before = _space(raw, selected)
        raw, after_proof = self._get("metadata", selected, grant, authorized, deadline)
        after = _space(raw, selected)
        if before != after:
            raise ProviderError("chat-space-changed")
        identity_after, after_domain = self._identity(selected, grant, authorized, deadline)
        if before_domain != after_domain:
            raise ProviderError("chat-identity-mismatch")
        self._checkpoint(selected, authorized, deadline, grant)
        return Evidence(
            PROVIDER,
            operation,
            selected,
            _utc(self._clock()),
            {
                "space_id": selected,
                "space": before,
                "space_before_response": before_proof,
                "space_after_response": after_proof,
                "account_id": self.account_id,
                "google_subject": self.subject,
                "grant_namespace": NAMESPACE,
                "connection_revision": self.revision,
                "admission_epoch": self.account_epoch,
                "account_epoch": self.account_epoch,
                "untrusted_content": True,
                "source": SOURCE,
                "identity_before": identity_before,
                "identity_after": identity_after,
                "metadata_retention": RETENTION,
                "ownership_verified": False,
                "user_membership_verified": False,
                "messages_retrieved": False,
                "members_retrieved": False,
                "descriptions_retrieved": False,
                "pins_retrieved": False,
                "links_retrieved": False,
                "recipient_authorized": False,
                "auto_import": False,
            },
        )


def _proof(value):
    try:
        common._check_proof(value)
    except (ProviderError, ValueError, TypeError, KeyError, AttributeError):
        raise ValueError() from None


def _check_space(value, selected):
    if (
        type(value) is not dict
        or set(value) != {"space_id", "display_name", "space_type", "created_at"}
        or value["space_id"] != selected
        or value["space_type"] != "SPACE"
    ):
        raise ValueError()
    _literal(value["display_name"], MAX_TITLE)
    if value["created_at"] is not None:
        _timestamp(value["created_at"])


def _receipt_counts(operation, args, data):
    selected = canonical_arguments(operation, args)["space_id"]
    required = {
        "space_id",
        "space",
        "account_id",
        "google_subject",
        "grant_namespace",
        "connection_revision",
        "admission_epoch",
        "account_epoch",
        "untrusted_content",
        "source",
        "metadata_retention",
        "identity_before",
        "identity_after",
        "space_before_response",
        "space_after_response",
        "ownership_verified",
        "user_membership_verified",
        "messages_retrieved",
        "members_retrieved",
        "descriptions_retrieved",
        "pins_retrieved",
        "links_retrieved",
        "recipient_authorized",
        "auto_import",
    }
    if (
        type(data) is not dict
        or not required <= set(data)
        or set(data) - required - {"task_epoch"}
        or "task_epoch" in data
        and (type(data["task_epoch"]) is not int or data["task_epoch"] < 0)
        or data["space_id"] != selected
        or not _matches(data["account_id"], _ACCOUNT)
        or not _matches(data["google_subject"], _SUBJECT)
        or data["grant_namespace"] != NAMESPACE
        or type(data["connection_revision"]) is not int
        or data["connection_revision"] <= 0
        or type(data["admission_epoch"]) is not int
        or data["admission_epoch"] < 0
        or type(data["account_epoch"]) is not int
        or data["account_epoch"] != data["admission_epoch"]
        or data["untrusted_content"] is not True
        or data["source"] != SOURCE
        or data["metadata_retention"] != RETENTION
        or any(
            data[key] is not False
            for key in (
                "ownership_verified",
                "user_membership_verified",
                "messages_retrieved",
                "members_retrieved",
                "descriptions_retrieved",
                "pins_retrieved",
                "links_retrieved",
                "recipient_authorized",
                "auto_import",
            )
        )
    ):
        raise ValueError()
    for key in ("identity_before", "identity_after", "space_before_response", "space_after_response"):
        _proof(data[key])
    _check_space(data["space"], selected)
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
        or evidence.external_id != canonical_arguments(operation, args)["space_id"]
        or evidence.verified is not True
    ):
        raise ValueError()
    _timestamp(evidence.retrieved_at)
    _receipt_counts(operation, args, evidence.data)
    return evidence, 0, False


def transient_display(operation, args, evidence):
    """Detached owner-only metadata; no raw provider IDs, hashes or authority."""
    try:
        checked, _, _ = _validated_evidence(operation, args, evidence)
        space = checked.data["space"]
        display = {
            "metadata_retention": RETENTION,
            "space": {key: space[key] for key in ("display_name", "space_type", "created_at")},
            "ownership_verified": False,
            "user_membership_verified": False,
            "recipient_authorized": False,
            "auto_import": False,
        }
        return json.loads(json.dumps(display, ensure_ascii=True))
    except (ProviderError, ValueError, KeyError, TypeError, AttributeError, OverflowError):
        return None


def durable_audit_receipt(operation, args, evidence):
    """Closed audit-only projection; no provider-derived literal or count persists.

    Host must validate current grant/revision before invoking. This is not Evidence
    and cannot be passed back to the execution/receipt path. It records host
    dispatch/verification only; not the underlying provider data.
    """
    try:
        checked, _, _ = _validated_evidence(operation, args, evidence)
        return {
            "provider": PROVIDER,
            "operation": operation,
            "verified": True,
            "retrieved_at": checked.retrieved_at,
            "provider_metadata_persisted": False,
        }
    except (ProviderError, ValueError, KeyError, TypeError, AttributeError, OverflowError):
        return None


def render_chat_receipt(operation, args, evidence, *, profile="friend"):
    """Generic confirmation; private metadata belongs in transient owner view."""
    try:
        _validated_evidence(operation, args, evidence)
        return "I checked that named space's metadata. No messages or members were retrieved."
    except (ProviderError, ValueError, KeyError, TypeError, AttributeError, OverflowError):
        return None
