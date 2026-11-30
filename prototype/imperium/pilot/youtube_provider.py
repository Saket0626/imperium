"""Exact selected own YouTube video metadata; transient only."""

from dataclasses import dataclass, field
from hashlib import sha256
import json
import math
import re
import time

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

NAMESPACE = "youtube-read"
PROVIDER = "youtube"
SCOPES = frozenset({"openid", IDENTITY_EMAIL, "https://www.googleapis.com/auth/youtube.readonly"})
API = "https://www.googleapis.com/youtube/v3"
VIDEO_GET = "youtube.video.get"
SOURCE = "YouTube Data API exact own channel/video selected metadata; provider-reported relationship, no ownership or control authority."
RETENTION = "transient-only"
MAX_RESPONSE, MAX_SECONDS = 65536, 30.0
_ACCOUNT, _SUBJECT, _TOKEN = common._ACCOUNT, common._SUBJECT, common._TOKEN
_ID_PATTERN = r"[A-Za-z0-9_-]{11}"
_ID = re.compile(_ID_PATTERN + r"\Z", re.ASCII)
_CHANNEL = re.compile(r"UC[A-Za-z0-9_-]{22}\Z", re.ASCII)
_ID_SCHEMA = _string(11, pattern="^" + _ID_PATTERN + "$")
CHANNEL_FIELDS = "kind,nextPageToken,prevPageToken,pageInfo(totalResults,resultsPerPage),items(id)"
VIDEO_FIELDS = "kind,nextPageToken,prevPageToken,pageInfo(totalResults,resultsPerPage),items(id,snippet(channelId,title),status(uploadStatus,privacyStatus))"
CAPABILITIES = {
    VIDEO_GET: {
        "description": "Read title, upload status and visibility of one exact independently admitted own YouTube video; no media, descriptions, links, comments, analytics, or writes.",
        "mutation": False,
        "scopes": sorted(SCOPES),
        "parameters": _schema({"video_id": _ID_SCHEMA}, ["video_id"]),
    }
}


@dataclass(frozen=True)
class YouTubeGrant:
    namespace: str
    account_id: str
    subject: str
    channel_id: str
    revision: int
    account_epoch: int
    scopes: frozenset[str]
    video_ids: tuple[str, ...]
    access_token: str = field(repr=False)
    expires_at: float = 0.0


def _matches(value, pattern):
    return type(value) is str and pattern.fullmatch(value) is not None


def video_id(value, *, argument=False):
    if not _matches(value, _ID):
        raise ProviderError("invalid-arguments" if argument else "youtube-response-invalid")
    return value


def channel_id(value):
    if not _matches(value, _CHANNEL):
        raise ProviderError("youtube-channel-invalid")
    return value


def admitted_ids(rows):
    if (
        type(rows) is not tuple
        or not 1 <= len(rows) <= 20
        or any(not _matches(row, _ID) for row in rows)
        or len(set(rows)) != len(rows)
    ):
        raise ProviderError("youtube-admission-invalid")
    return frozenset(rows)


def canonical_arguments(operation, args):
    if type(operation) is not str or operation != VIDEO_GET:
        raise ProviderError("unsupported-capability")
    _validate(args, CAPABILITIES[operation]["parameters"])
    return {"video_id": video_id(args["video_id"], argument=True)}


_utc, _timestamp, _literal, _proof = common._utc, common._timestamp, common._literal, common._check_proof


def _identity(value, subject):
    if (
        type(value) is not dict
        or not {"sub", "email", "email_verified"} <= set(value)
        or set(value) - {"sub", "email", "email_verified", "hd"}
        or value["sub"] != subject
        or value["email_verified"] is not True
    ):
        raise ProviderError("youtube-identity-mismatch")
    _literal(value["email"], 512)
    if "hd" in value:
        _literal(value["hd"], 255)


def _single(value, kind):
    if (
        type(value) is not dict
        or set(value) != {"kind", "pageInfo", "items"}
        or value["kind"] != kind
        or type(value["pageInfo"]) is not dict
        or set(value["pageInfo"]) != {"totalResults", "resultsPerPage"}
        or any(type(v) is not int or v != 1 for v in value["pageInfo"].values())
        or type(value["items"]) is not list
        or len(value["items"]) != 1
        or type(value["items"][0]) is not dict
    ):
        raise ProviderError("youtube-singleton-unverified")
    return value["items"][0]


def _channel(value, expected):
    row = _single(value, "youtube#channelListResponse")
    if set(row) != {"id"} or row["id"] != expected:
        raise ProviderError("youtube-channel-mismatch")


def _title(value):
    value = _literal(value, 100)
    if "<" in value or ">" in value:
        raise ProviderError("youtube-title-invalid")
    return value


def _video(value, selected, expected_channel):
    row = _single(value, "youtube#videoListResponse")
    if (
        set(row) != {"id", "snippet", "status"}
        or row["id"] != selected
        or type(row["snippet"]) is not dict
        or set(row["snippet"]) != {"channelId", "title"}
        or row["snippet"]["channelId"] != expected_channel
        or type(row["status"]) is not dict
        or set(row["status"]) != {"uploadStatus", "privacyStatus"}
        or row["status"]["uploadStatus"] not in ("uploaded", "processed")
        or row["status"]["privacyStatus"] not in ("public", "private", "unlisted")
    ):
        raise ProviderError("youtube-video-mismatch")
    return {
        "title": _title(row["snippet"]["title"]),
        "upload_status": row["status"]["uploadStatus"],
        "visibility": row["status"]["privacyStatus"],
    }


class YouTubeConnector:
    """Exact admitted own-channel YouTube video; fixed metadata GETs."""

    def __init__(
        self,
        account_id,
        subject,
        channel_id,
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
            raise ProviderError("youtube-transient-host-required")
        if (
            not _matches(account_id, _ACCOUNT)
            or not _matches(subject, _SUBJECT)
            or not _matches(channel_id, _CHANNEL)
            or type(revision) is not int
            or revision <= 0
            or type(account_epoch) is not int
            or account_epoch < 0
            or not all(callable(value) for value in (load_grant, clock, monotonic))
        ):
            raise ProviderError("youtube-connection-invalid")
        self.account_id, self.subject, self.revision, self.account_epoch = (
            account_id,
            subject,
            revision,
            account_epoch,
        )
        self.channel_id = channel_id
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
            raise ProviderError("youtube-read-deadline")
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
            raise ProviderError("youtube-connection-unavailable") from None
        if (
            type(grant) is not YouTubeGrant
            or grant.namespace != NAMESPACE
            or grant.account_id != self.account_id
            or grant.subject != self.subject
            or grant.channel_id != self.channel_id
            or type(grant.revision) is not int
            or grant.revision != self.revision
            or type(grant.account_epoch) is not int
            or grant.account_epoch != self.account_epoch
            or (expected is not None and grant != expected)
        ):
            raise ProviderError("youtube-connection-changed")
        if type(grant.scopes) is not frozenset or grant.scopes != SCOPES:
            raise ProviderError("youtube-scope-missing-or-unapproved")
        if selected not in admitted_ids(grant.video_ids):
            raise ProviderError("youtube-video-not-admitted")
        if (
            type(grant.access_token) is not str
            or not 1 <= len(grant.access_token) <= 4096
            or not _TOKEN.fullmatch(grant.access_token)
        ):
            raise ProviderError("youtube-credential-invalid")
        now = self._clock()
        if (
            type(now) not in (int, float)
            or not math.isfinite(now)
            or type(grant.expires_at) not in (int, float)
            or not now < grant.expires_at <= 253402300799
            or not math.isfinite(grant.expires_at)
        ):
            raise ProviderError("youtube-reconnect-required")
        if not allowed():
            raise ProviderError("permission-revoked")
        return grant, self._remaining(deadline)

    def _get(self, kind, selected, grant, authorized, deadline):
        _, remaining = self._checkpoint(selected, authorized, deadline, grant)
        if kind == "identity":
            url, params = USERINFO_URL, {}
        elif kind == "channel":
            url, params = (
                API + "/channels",
                {"part": "id", "mine": "true", "maxResults": 1, "fields": CHANNEL_FIELDS},
            )
        elif kind == "video":
            url, params = (
                API + "/videos",
                {"part": "snippet,status", "id": video_id(selected, argument=True), "fields": VIDEO_FIELDS},
            )
        else:
            raise ProviderError("youtube-unsupported-read")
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
                        401: "youtube-reconnect-required",
                        403: "youtube-access-denied",
                        404: "youtube-video-not-found",
                        429: "youtube-rate-limited",
                    }.get(response.status_code, "youtube-http-error")
                    if type(response.status_code) is int
                    else "youtube-http-error"
                )
                raise ProviderError(code)
            if response.headers.get("Content-Type", "").split(";", 1)[
                0
            ].strip().lower() != "application/json" or response.headers.get("Content-Encoding") not in (
                None,
                "identity",
            ):
                raise ProviderError("youtube-response-invalid")
            chunks, size = [], 0
            for chunk in response.iter_content(16384):
                self._checkpoint(selected, authorized, deadline, grant)
                if type(chunk) is not bytes:
                    raise ProviderError("youtube-response-invalid")
                size += len(chunk)
                if size > MAX_RESPONSE:
                    raise ProviderError("youtube-response-limit")
                chunks.append(chunk)
            raw = b"".join(chunks)
            value = json.loads(
                raw.decode("utf-8"),
                object_pairs_hook=_unique_json_object,
                parse_constant=_reject_json_constant,
            )
            if type(value) is not dict or "error" in value:
                raise ProviderError("youtube-response-invalid")
        except requests.RequestException:
            raise ProviderError("youtube-network-error") from None
        except (ValueError, UnicodeError, RecursionError, TypeError, AttributeError, OverflowError):
            raise ProviderError("youtube-response-invalid") from None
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
        selected = canonical_arguments(operation, args)["video_id"]
        deadline = self._monotonic() + MAX_SECONDS
        grant, _ = self._checkpoint(selected, authorized, deadline)
        identity_before = self._identity(selected, grant, authorized, deadline)
        raw, channel_before = self._get("channel", selected, grant, authorized, deadline)
        _channel(raw, self.channel_id)
        raw, video_before = self._get("video", selected, grant, authorized, deadline)
        metadata = _video(raw, selected, self.channel_id)
        raw, video_after = self._get("video", selected, grant, authorized, deadline)
        if metadata != _video(raw, selected, self.channel_id):
            raise ProviderError("youtube-video-changed")
        raw, channel_after = self._get("channel", selected, grant, authorized, deadline)
        _channel(raw, self.channel_id)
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
                "google_subject": self.subject,
                "channel_id": self.channel_id,
                "grant_namespace": NAMESPACE,
                "connection_revision": self.revision,
                "admission_epoch": self.account_epoch,
                "account_epoch": self.account_epoch,
                "identity_before": identity_before,
                "identity_after": identity_after,
                "channel_before": channel_before,
                "channel_after": channel_after,
                "video_before": video_before,
                "video_after": video_after,
                "metadata_retention": RETENTION,
                "source": SOURCE,
                "untrusted_content": True,
                "ownership_verified": False,
                "recipient_authorized": False,
                "auto_import": False,
            },
        )


_FIELDS = {
    "video_id",
    "video",
    "account_id",
    "google_subject",
    "channel_id",
    "grant_namespace",
    "connection_revision",
    "admission_epoch",
    "account_epoch",
    "identity_before",
    "identity_after",
    "channel_before",
    "channel_after",
    "video_before",
    "video_after",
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
        or data["video_id"] != args["video_id"]
        or not _matches(data["account_id"], _ACCOUNT)
        or not _matches(data["google_subject"], _SUBJECT)
        or not _matches(data["channel_id"], _CHANNEL)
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
        "channel_before",
        "channel_after",
        "video_before",
        "video_after",
    ):
        _proof(data[key])
    video = data["video"]
    if (
        type(video) is not dict
        or set(video) != {"title", "upload_status", "visibility"}
        or video["upload_status"] not in ("uploaded", "processed")
        or video["visibility"] not in ("public", "private", "unlisted")
    ):
        raise ValueError()
    _title(video["title"])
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


def render_youtube_receipt(operation, args, evidence, *, profile="friend"):
    try:
        _validated_evidence(operation, args, evidence)
        return "I checked that video's YouTube metadata. No media or content was retrieved."
    except _ERR:
        return None
