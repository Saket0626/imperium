"""One exact Vimeo owner standard video processing record, transient only."""

from dataclasses import dataclass, field
from hashlib import sha256
from datetime import datetime, timezone
from decimal import Decimal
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

NAMESPACE = "vimeo-read"
PROVIDER = "vimeo"
SCOPES = frozenset({"public", "private"})
VIDEO_GET = "vimeo.video.get"
SOURCE = "Vimeo API v3.4 exact current owner standard video metadata; no media or playback verification."
RETENTION = "transient-only"
MAX_RESPONSE, MAX_SECONDS = 65536, 30.0
MAX_LEASE = 86400  # bounded local admission, not provider token-lifetime assertion
_ACCOUNT, _TOKEN = common._ACCOUNT, common._TOKEN
_ID_PATTERN = r"[1-9][0-9]{0,18}"
_ID = re.compile(_ID_PATTERN + r"\Z", re.ASCII)
_SUBJECT = _ID
_ID_SCHEMA = _string(19, pattern="^" + _ID_PATTERN + "$")
STATUS = frozenset({"available", "failed", "processing", "quota_exceeded", "total_cap_exceeded"})
VERIFY_FIELDS = "app.uri,scope,token_type,user.uri,expires_on"
VIDEO_FIELDS = "uri,user.uri,type,name,status,duration,modified_time"
CAPABILITIES = {
    VIDEO_GET: {
        "description": "Read one independently admitted standard owner Vimeo video title, processing status, reported duration and modification time. No playable media, files, links, analytics or changes.",
        "mutation": False,
        "scopes": sorted(SCOPES),
        "parameters": _schema({"video_id": _ID_SCHEMA}, ["video_id"]),
    }
}


@dataclass(frozen=True)
class VimeoGrant:
    namespace: str
    account_id: str
    subject: str
    video_id: str
    app_id: str
    revision: int
    account_epoch: int
    scopes: frozenset[str]
    access_token: str = field(repr=False)
    expires_at: float = 0.0


def _matches(value, pattern):
    return type(value) is str and pattern.fullmatch(value) is not None


def video_id(value, *, argument=False):
    if not _matches(value, _ID) or int(value) > 9223372036854775807:
        raise ProviderError("invalid-arguments" if argument else "vimeo-identifier-invalid")
    return value


def canonical_arguments(operation, args):
    if type(operation) is not str or operation != VIDEO_GET:
        raise ProviderError("unsupported-capability")
    _validate(args, CAPABILITIES[operation]["parameters"])
    return {"video_id": video_id(args["video_id"], argument=True)}


_utc, _timestamp, _literal, _proof = common._utc, common._timestamp, common._literal, common._check_proof


def _identity(value, grant, now):
    # Ask for nested fields only. A full auth representation can contain
    # credentials, so reject unexpected fields and never retain the raw body.
    if (
        type(value) is not dict
        or set(value) - {"app", "user", "scope", "token_type", "expires_on"}
        or not {"app", "user", "scope", "token_type"} <= set(value)
        or value["app"] != {"uri": "/apps/" + grant.app_id}
        or value["user"] != {"uri": "/users/" + grant.subject}
        or type(value["scope"]) is not str
        or len(value["scope"].split()) != len(SCOPES)
        or frozenset(value["scope"].split()) != SCOPES
        or value["token_type"] != "bearer"
    ):
        raise ProviderError("vimeo-current-token-app-or-scope-unverified")
    if "expires_on" in value:
        expiry = value["expires_on"]
        if (
            type(expiry) is not str
            or not re.fullmatch(r"[1-9][0-9]{0,11}", expiry, re.ASCII)
            or not now < int(expiry) <= 253402300799
            or int(expiry) < grant.expires_at
        ):
            raise ProviderError("vimeo-provider-token-expiry-unverified")


def _duration(value):
    if type(value) is int:
        if not 0 <= value <= 604800:
            raise ProviderError("vimeo-duration-invalid")
        return str(value) if value else None
    if (
        type(value) is Decimal
        and value.is_finite()
        and 0 <= value <= 604800
        and len(value.as_tuple().digits) <= 32
        and abs(value.as_tuple().exponent) <= 32
    ):
        text = format(value, "f")
        if len(text) <= 64:
            return text if value else None
    raise ProviderError("vimeo-duration-invalid")


def _modified(value):
    checked = _timestamp(value)
    try:
        return (
            datetime.fromisoformat(checked.replace("Z", "+00:00"))
            .astimezone(timezone.utc)
            .isoformat()
            .replace("+00:00", "Z")
        )
    except (ValueError, OverflowError):
        raise ProviderError("vimeo-modified-time-invalid") from None


def _video(value, grant):
    if (
        type(value) is not dict
        or set(value) != {"uri", "user", "type", "name", "status", "duration", "modified_time"}
        or value["uri"] != "/videos/" + grant.video_id
        or value["user"] != {"uri": "/users/" + grant.subject}
        or value["type"] != "video"
        or type(value["status"]) is not str
        or value["status"] not in STATUS
    ):
        raise ProviderError("vimeo-video-owner-or-type-mismatch")
    return {
        "title": _literal(value["name"], 512),
        "status": value["status"],
        "duration_seconds": _duration(value["duration"]),
        "modified_at": _modified(value["modified_time"]),
    }


class VimeoConnector:
    """One exact standard video metadata; no other media or writes."""

    def __init__(
        self,
        account_id,
        subject,
        video_id_value,
        app_id,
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
            raise ProviderError("vimeo-transient-host-required")
        if (
            not _matches(account_id, _ACCOUNT)
            or not _matches(subject, _SUBJECT)
            or not _matches(video_id_value, _ID)
            or not _matches(app_id, _ID)
            or int(app_id) > 9223372036854775807
            or int(subject) > 9223372036854775807
            or int(video_id_value) > 9223372036854775807
            or type(revision) is not int
            or revision <= 0
            or type(account_epoch) is not int
            or account_epoch < 0
            or not all(callable(value) for value in (load_grant, clock, monotonic))
        ):
            raise ProviderError("vimeo-connection-invalid")
        self.account_id, self.subject, self.revision, self.account_epoch = (
            account_id,
            subject,
            revision,
            account_epoch,
        )
        self.video_id, self.app_id = video_id_value, app_id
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
            raise ProviderError("vimeo-read-deadline")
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
            raise ProviderError("vimeo-connection-unavailable") from None
        if (
            type(grant) is not VimeoGrant
            or grant.namespace != NAMESPACE
            or grant.account_id != self.account_id
            or grant.subject != self.subject
            or grant.video_id != self.video_id
            or grant.app_id != self.app_id
            or type(grant.revision) is not int
            or grant.revision != self.revision
            or type(grant.account_epoch) is not int
            or grant.account_epoch != self.account_epoch
            or (expected is not None and grant != expected)
        ):
            raise ProviderError("vimeo-connection-changed")
        if type(grant.scopes) is not frozenset or grant.scopes != SCOPES:
            raise ProviderError("vimeo-scope-missing-or-unapproved")
        if selected != self.video_id:
            raise ProviderError("vimeo-video-not-admitted")
        if (
            type(grant.access_token) is not str
            or not 1 <= len(grant.access_token) <= 4096
            or not _TOKEN.fullmatch(grant.access_token)
        ):
            raise ProviderError("vimeo-credential-invalid")
        now = self._clock()
        if (
            type(now) not in (int, float)
            or not math.isfinite(now)
            or type(grant.expires_at) not in (int, float)
            or not now < grant.expires_at <= min(253402300799, now + MAX_LEASE)
            or not math.isfinite(grant.expires_at)
        ):
            raise ProviderError("vimeo-reconnect-required")
        if not allowed():
            raise ProviderError("permission-revoked")
        return grant, self._remaining(deadline)

    def _get(self, kind, selected, grant, authorized, deadline):
        _, remaining = self._checkpoint(selected, authorized, deadline, grant)
        api = "https://api.vimeo.com"
        if kind == "identity":
            url, params = api + "/oauth/verify", {"fields": VERIFY_FIELDS}
        elif kind == "video":
            url, params = api + "/videos/" + video_id(selected, argument=True), {"fields": VIDEO_FIELDS}
        else:
            raise ProviderError("vimeo-unsupported-read")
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
                    "Accept": "application/vnd.vimeo.*+json;version=3.4",
                    "Accept-Encoding": "identity",
                },
                timeout=(min(5.0, remaining), min(15.0, remaining)),
                allow_redirects=False,
                stream=True,
            )
            if type(response.status_code) is not int or response.status_code != 200:
                code = (
                    {
                        401: "vimeo-reconnect-required",
                        403: "vimeo-access-denied",
                        404: "vimeo-video-not-found",
                        429: "vimeo-rate-limited",
                    }.get(response.status_code, "vimeo-http-error")
                    if type(response.status_code) is int
                    else "vimeo-http-error"
                )
                raise ProviderError(code)
            if (
                response.headers.get("Retry-After") is not None
                or response.headers.get("X-RateLimit-Remaining") == "0"
            ):
                raise ProviderError("vimeo-backoff")
            media = (
                "application/vnd.vimeo.auth+json"
                if kind == "identity"
                else "application/vnd.vimeo.video+json"
            )
            if response.headers.get("Content-Type", "").split(";", 1)[0].strip().lower() not in (
                "application/json",
                media,
            ) or response.headers.get("Content-Encoding") not in (None, "identity"):
                raise ProviderError("vimeo-response-invalid")
            chunks, size = [], 0
            for chunk in response.iter_content(16384):
                self._checkpoint(selected, authorized, deadline, grant)
                if type(chunk) is not bytes:
                    raise ProviderError("vimeo-response-invalid")
                size += len(chunk)
                if size > MAX_RESPONSE:
                    raise ProviderError("vimeo-response-limit")
                chunks.append(chunk)
            raw = b"".join(chunks)
            value = json.loads(
                raw.decode("utf-8"),
                object_pairs_hook=_unique_json_object,
                parse_constant=_reject_json_constant,
                parse_float=Decimal,
            )
            if type(value) is not dict or "error" in value:
                raise ProviderError("vimeo-response-invalid")
        except requests.RequestException:
            raise ProviderError("vimeo-network-error") from None
        except (ValueError, UnicodeError, RecursionError, TypeError, AttributeError, ArithmeticError):
            raise ProviderError("vimeo-response-invalid") from None
        finally:
            if response is not None:
                try:
                    response.close()
                except Exception:
                    pass
        self._checkpoint(selected, authorized, deadline, grant)
        if kind == "identity":
            _identity(value, grant, self._clock())
            # Never hash or return the raw response or credentials.
            projection = None
            verified = {"user": grant.subject, "app": grant.app_id, "effective": sorted(SCOPES)}
        else:
            projection = _video(value, grant)
            verified = {"video_id": selected, "video": projection}
        digest = sha256(json.dumps(verified, sort_keys=True, ensure_ascii=True).encode()).hexdigest()
        return projection, {"sha256": digest, "retrieved_at": _utc(self._clock())}

    def _identity(self, selected, grant, authorized, deadline):
        _, proof = self._get("identity", selected, grant, authorized, deadline)
        return proof

    def execute(self, operation, args, operation_id, authorized):
        selected = canonical_arguments(operation, args)["video_id"]
        deadline = self._monotonic() + MAX_SECONDS
        grant, _ = self._checkpoint(selected, authorized, deadline)
        identity_before = self._identity(selected, grant, authorized, deadline)
        metadata, video_before = self._get("video", selected, grant, authorized, deadline)
        second, video_after = self._get("video", selected, grant, authorized, deadline)
        if metadata != second:
            raise ProviderError("vimeo-video-changed")
        identity_after = self._identity(selected, grant, authorized, deadline)
        self._checkpoint(selected, authorized, deadline, grant)
        return Evidence(
            PROVIDER,
            operation,
            selected,
            _utc(self._clock()),
            {
                "video_id": selected,
                "video": metadata,
                "account_id": self.account_id,
                "vimeo_subject": self.subject,
                "app_id": self.app_id,
                "grant_namespace": NAMESPACE,
                "connection_revision": self.revision,
                "admission_epoch": self.account_epoch,
                "account_epoch": self.account_epoch,
                "identity_before": identity_before,
                "identity_after": identity_after,
                "video_before": video_before,
                "video_after": video_after,
                "metadata_retention": RETENTION,
                "source": SOURCE,
                "untrusted_content": True,
                "playback_verified": False,
                "recipient_authorized": False,
                "auto_import": False,
            },
        )


_FIELDS = {
    "video_id",
    "video",
    "account_id",
    "vimeo_subject",
    "app_id",
    "grant_namespace",
    "connection_revision",
    "admission_epoch",
    "account_epoch",
    "identity_before",
    "identity_after",
    "video_before",
    "video_after",
    "metadata_retention",
    "source",
    "untrusted_content",
    "playback_verified",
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
        or data["video_id"] != args["video_id"]
        or not _matches(data["account_id"], _ACCOUNT)
        or not _matches(data["vimeo_subject"], _SUBJECT)
        or not _matches(data["app_id"], _ID)
        or int(data["app_id"]) > 9223372036854775807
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
        or any(data[k] is not False for k in ("playback_verified", "recipient_authorized", "auto_import"))
    ):
        raise ValueError()
    for key in ("identity_before", "identity_after", "video_before", "video_after"):
        _proof(data[key])
    value = data["video"]
    if (
        type(value) is not dict
        or set(value) != {"title", "status", "duration_seconds", "modified_at"}
        or type(value["status"]) is not str
        or value["status"] not in STATUS
        or _modified(value["modified_at"]) != value["modified_at"]
    ):
        raise ValueError()
    _literal(value["title"], 512)
    seconds = value["duration_seconds"]
    if seconds is not None:
        if (
            type(seconds) is not str
            or not 1 <= len(seconds) <= 64
            or not re.fullmatch(r"(?:0|[1-9][0-9]*)(?:\.[0-9]+)?", seconds, re.ASCII)
            or not 0 < Decimal(seconds) <= 604800
        ):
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
        or evidence.external_id != canonical_arguments(operation, args)["video_id"]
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
                    "video": checked.data["video"],
                    "playback_verified": False,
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


def render_vimeo_receipt(operation, args, evidence, *, profile="friend"):
    try:
        _validated_evidence(operation, args, evidence)
        return "I checked the selected Vimeo video metadata. Playback or distribution has not been verified."
    except _ERR:
        return None
