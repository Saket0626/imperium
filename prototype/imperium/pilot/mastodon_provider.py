"""One exact local Mastodon owner personal list metadata, transient only."""

from dataclasses import dataclass, field
from hashlib import sha256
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

NAMESPACE = "mastodon-read"
PROVIDER = "mastodon"
SCOPES = frozenset({"profile", "read:lists"})
HOST = "mastodon.social"
ISSUER = "https://mastodon.social/"
LIST_GET = "mastodon.list.get"
SOURCE = "Mastodon 4.4+ exact local owner-only personal list settings; no members or timeline."
RETENTION = "transient-only"
MAX_RESPONSE, MAX_SECONDS = 16384, 30.0
MAX_LEASE = 86400  # local admission only; upstream token does not automatically expire
_ACCOUNT, _TOKEN = common._ACCOUNT, common._TOKEN
_ID_PATTERN = r"[1-9][0-9]{0,18}"
_ID = re.compile(_ID_PATTERN + r"\Z", re.ASCII)
_SUBJECT = re.compile(r"https://mastodon\.social/users/[A-Za-z0-9_]{1,30}\Z", re.ASCII)
_ID_SCHEMA = _string(19, pattern="^" + _ID_PATTERN + "$")
REPLIES = frozenset({"followed", "list", "none"})
CAPABILITIES = {
    LIST_GET: {
        "description": "Read one separately admitted own Mastodon personal list title and reply/home-feed settings. No account members, timeline, posts, relationships or changes.",
        "mutation": False,
        "scopes": sorted(SCOPES),
        "parameters": _schema({"list_id": _ID_SCHEMA}, ["list_id"]),
    }
}


@dataclass(frozen=True)
class MastodonGrant:
    namespace: str
    account_id: str
    subject: str
    list_id: str
    app_id: str
    revision: int
    account_epoch: int
    scopes: frozenset[str]
    access_token: str = field(repr=False)
    expires_at: float = 0.0


def _matches(value, pattern):
    return type(value) is str and pattern.fullmatch(value) is not None


def list_id(value, *, argument=False):
    if not _matches(value, _ID) or int(value) > 9223372036854775807:
        raise ProviderError("invalid-arguments" if argument else "mastodon-identifier-invalid")
    return value


def canonical_arguments(operation, args):
    if type(operation) is not str or operation != LIST_GET:
        raise ProviderError("unsupported-capability")
    _validate(args, CAPABILITIES[operation]["parameters"])
    return {"list_id": list_id(args["list_id"], argument=True)}


_utc, _timestamp, _literal, _proof = common._utc, common._timestamp, common._literal, common._check_proof


def _identity(value, grant):
    # OIDC userinfo may include public-profile URLs and display labels; do
    # not follow them or retain them. The fixed local actor URI is the pin.
    if (
        type(value) is not dict
        or set(value) - {"iss", "sub", "name", "preferred_username", "profile", "picture"}
        or value.get("iss") != ISSUER
        or value.get("sub") != grant.subject
        or type(value.get("preferred_username")) is not str
        or value["preferred_username"] != grant.subject.split("/")[-1]
    ):
        raise ProviderError("mastodon-current-actor-unverified")


def _app(value, grant):
    # This is the current same-token registered APPLICATION's scope set,
    # not live introspection of the individual token grant itself.
    if (
        type(value) is not dict
        or set(value) - {"id", "name", "website", "scopes", "redirect_uris", "redirect_uri", "vapid_key"}
        or value.get("id") != grant.app_id
        or type(value.get("scopes")) is not list
        or any(type(v) is not str for v in value["scopes"])
        or len(value["scopes"]) != len(SCOPES)
        or frozenset(value["scopes"]) != SCOPES
    ):
        raise ProviderError("mastodon-current-application-unverified")


def _list(value, grant):
    # This documented endpoint returns 200 only for a list the caller owns;
    # 404 cannot establish whether it exists, and is never retried as public.
    if (
        type(value) is not dict
        or set(value) != {"id", "title", "replies_policy", "exclusive"}
        or value["id"] != grant.list_id
        or type(value["replies_policy"]) is not str
        or value["replies_policy"] not in REPLIES
        or type(value["exclusive"]) is not bool
    ):
        raise ProviderError("mastodon-list-metadata-unverified")
    return {
        "title": _literal(value["title"], 512),
        "replies_policy": value["replies_policy"],
        "exclusive": value["exclusive"],
    }


class MastodonConnector:
    """One exact personal list metadata; no other accounts, posts or writes."""

    def __init__(
        self,
        account_id,
        subject,
        list_id_value,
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
            raise ProviderError("mastodon-transient-host-required")
        if (
            not _matches(account_id, _ACCOUNT)
            or not _matches(subject, _SUBJECT)
            or not _matches(list_id_value, _ID)
            or not _matches(app_id, _ID)
            or int(app_id) > 9223372036854775807
            or int(list_id_value) > 9223372036854775807
            or type(revision) is not int
            or revision <= 0
            or type(account_epoch) is not int
            or account_epoch < 0
            or not all(callable(value) for value in (load_grant, clock, monotonic))
        ):
            raise ProviderError("mastodon-connection-invalid")
        self.account_id, self.subject, self.revision, self.account_epoch = (
            account_id,
            subject,
            revision,
            account_epoch,
        )
        self.list_id, self.app_id = list_id_value, app_id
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
            raise ProviderError("mastodon-read-deadline")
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
            raise ProviderError("mastodon-connection-unavailable") from None
        if (
            type(grant) is not MastodonGrant
            or grant.namespace != NAMESPACE
            or grant.account_id != self.account_id
            or grant.subject != self.subject
            or grant.list_id != self.list_id
            or grant.app_id != self.app_id
            or type(grant.revision) is not int
            or grant.revision != self.revision
            or type(grant.account_epoch) is not int
            or grant.account_epoch != self.account_epoch
            or (expected is not None and grant != expected)
        ):
            raise ProviderError("mastodon-connection-changed")
        if type(grant.scopes) is not frozenset or grant.scopes != SCOPES:
            raise ProviderError("mastodon-scope-missing-or-unapproved")
        if selected != self.list_id:
            raise ProviderError("mastodon-list-not-admitted")
        if (
            type(grant.access_token) is not str
            or not 1 <= len(grant.access_token) <= 4096
            or not _TOKEN.fullmatch(grant.access_token)
        ):
            raise ProviderError("mastodon-credential-invalid")
        now = self._clock()
        if (
            type(now) not in (int, float)
            or not math.isfinite(now)
            or type(grant.expires_at) not in (int, float)
            or not now < grant.expires_at <= min(253402300799, now + MAX_LEASE)
            or not math.isfinite(grant.expires_at)
        ):
            raise ProviderError("mastodon-reconnect-required")
        if not allowed():
            raise ProviderError("permission-revoked")
        return grant, self._remaining(deadline)

    def _get(self, kind, selected, grant, authorized, deadline):
        _, remaining = self._checkpoint(selected, authorized, deadline, grant)
        api = "https://" + HOST
        if kind == "identity":
            url, params = api + "/oauth/userinfo", {}
        elif kind == "app":
            url, params = api + "/api/v1/apps/verify_credentials", {}
        elif kind == "list":
            url, params = api + "/api/v1/lists/" + list_id(selected, argument=True), {}
        else:
            raise ProviderError("mastodon-unsupported-read")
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
                        401: "mastodon-reconnect-required",
                        403: "mastodon-access-denied",
                        404: "mastodon-list-not-found",
                        429: "mastodon-rate-limited",
                    }.get(response.status_code, "mastodon-http-error")
                    if type(response.status_code) is int
                    else "mastodon-http-error"
                )
                raise ProviderError(code)
            if (
                response.headers.get("Retry-After") is not None
                or response.headers.get("X-RateLimit-Remaining") == "0"
            ):
                raise ProviderError("mastodon-backoff")
            if response.headers.get("Content-Type", "").split(";", 1)[
                0
            ].strip().lower() != "application/json" or response.headers.get("Content-Encoding") not in (
                None,
                "identity",
            ):
                raise ProviderError("mastodon-response-invalid")
            chunks, size = [], 0
            for chunk in response.iter_content(16384):
                self._checkpoint(selected, authorized, deadline, grant)
                if type(chunk) is not bytes:
                    raise ProviderError("mastodon-response-invalid")
                size += len(chunk)
                if size > MAX_RESPONSE:
                    raise ProviderError("mastodon-response-limit")
                chunks.append(chunk)
            raw = b"".join(chunks)
            value = json.loads(
                raw.decode("utf-8"),
                object_pairs_hook=_unique_json_object,
                parse_constant=_reject_json_constant,
            )
            if type(value) is not dict or "error" in value:
                raise ProviderError("mastodon-response-invalid")
        except requests.RequestException:
            raise ProviderError("mastodon-network-error") from None
        except (ValueError, UnicodeError, RecursionError, TypeError, AttributeError, ArithmeticError):
            raise ProviderError("mastodon-response-invalid") from None
        finally:
            if response is not None:
                try:
                    response.close()
                except Exception:
                    pass
        self._checkpoint(selected, authorized, deadline, grant)
        if kind == "identity":
            _identity(value, grant)
            projection = None
            verified = {"subject": grant.subject, "issuer": ISSUER}
        elif kind == "app":
            _app(value, grant)
            projection = None
            verified = {"app_id": grant.app_id, "registered_scopes": sorted(SCOPES)}
        else:
            projection = _list(value, grant)
            verified = {"list_id": selected, "projection": projection}
        digest = sha256(json.dumps(verified, sort_keys=True, ensure_ascii=True).encode()).hexdigest()
        return projection, {"sha256": digest, "retrieved_at": _utc(self._clock())}

    def execute(self, operation, args, operation_id, authorized):
        selected = canonical_arguments(operation, args)["list_id"]
        deadline = self._monotonic() + MAX_SECONDS
        grant, _ = self._checkpoint(selected, authorized, deadline)
        _, identity_before = self._get("identity", selected, grant, authorized, deadline)
        _, app_before = self._get("app", selected, grant, authorized, deadline)
        metadata, list_before = self._get("list", selected, grant, authorized, deadline)
        second, list_after = self._get("list", selected, grant, authorized, deadline)
        if metadata != second:
            raise ProviderError("mastodon-list-changed")
        _, app_after = self._get("app", selected, grant, authorized, deadline)
        _, identity_after = self._get("identity", selected, grant, authorized, deadline)
        self._checkpoint(selected, authorized, deadline, grant)
        return Evidence(
            PROVIDER,
            operation,
            selected,
            _utc(self._clock()),
            {
                "list_id": selected,
                "list": metadata,
                "account_id": self.account_id,
                "mastodon_subject": self.subject,
                "app_id": self.app_id,
                "grant_namespace": NAMESPACE,
                "connection_revision": self.revision,
                "admission_epoch": self.account_epoch,
                "account_epoch": self.account_epoch,
                "identity_before": identity_before,
                "app_before": app_before,
                "identity_after": identity_after,
                "app_after": app_after,
                "list_before": list_before,
                "list_after": list_after,
                "metadata_retention": RETENTION,
                "source": SOURCE,
                "untrusted_content": True,
                "member_or_timeline_retrieved": False,
                "recipient_authorized": False,
                "auto_import": False,
            },
        )


_FIELDS = {
    "list_id",
    "list",
    "account_id",
    "mastodon_subject",
    "app_id",
    "grant_namespace",
    "connection_revision",
    "admission_epoch",
    "account_epoch",
    "identity_before",
    "identity_after",
    "app_before",
    "app_after",
    "list_before",
    "list_after",
    "metadata_retention",
    "source",
    "untrusted_content",
    "member_or_timeline_retrieved",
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
        or data["list_id"] != args["list_id"]
        or not _matches(data["account_id"], _ACCOUNT)
        or not _matches(data["mastodon_subject"], _SUBJECT)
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
        or any(
            data[k] is not False
            for k in ("member_or_timeline_retrieved", "recipient_authorized", "auto_import")
        )
    ):
        raise ValueError()
    for key in ("identity_before", "identity_after", "app_before", "app_after", "list_before", "list_after"):
        _proof(data[key])
    value = data["list"]
    if (
        type(value) is not dict
        or set(value) != {"title", "replies_policy", "exclusive"}
        or type(value["replies_policy"]) is not str
        or value["replies_policy"] not in REPLIES
        or type(value["exclusive"]) is not bool
    ):
        raise ValueError()
    _literal(value["title"], 512)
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
        or evidence.external_id != canonical_arguments(operation, args)["list_id"]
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
                    "list": checked.data["list"],
                    "member_or_timeline_retrieved": False,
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


def render_mastodon_receipt(operation, args, evidence, *, profile="friend"):
    try:
        _validated_evidence(operation, args, evidence)
        return "I checked your selected Mastodon list settings. No members or timeline were read."
    except _ERR:
        return None
