"""One exact Zotero personal bibliographic item, transient only."""

from dataclasses import dataclass, field
from hashlib import sha256
from hmac import compare_digest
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

NAMESPACE = "zotero-read"
PROVIDER = "zotero"
# Local capability labels for Zotero's effective read privileges, not OAuth scope strings.
SCOPES = frozenset({"personal-library-read", "personal-files-read"})
ITEM_GET = "zotero.item.get"
SOURCE = "Zotero API v3 exact current authorized personal library book or journal article metadata only; no content or source authenticity proof."
RETENTION = "transient-only"
MAX_RESPONSE, MAX_SECONDS = 131072, 30.0
MAX_LEASE = 86400  # local admission only; upstream key is indefinitely valid until revoked
_ACCOUNT = common._ACCOUNT
_TOKEN = re.compile(r"[A-Za-z0-9]{24}\Z", re.ASCII)
_SUBJECT = re.compile(r"[1-9][0-9]{0,9}\Z", re.ASCII)
_ID_PATTERN = r"[23456789ABCDEFGHIJKLMNPQRSTUVWXYZ]{8}"
_ID = re.compile(_ID_PATTERN + r"\Z", re.ASCII)
ITEM_TYPES = frozenset({"book", "journalArticle"})
_ID_SCHEMA = _string(8, pattern="^" + _ID_PATTERN + "$")
CAPABILITIES = {
    ITEM_GET: {
        "description": "Read one independently admitted personal library book or journal article title, creator summary, entered publication date and version. No notes, files, abstracts or browsing.",
        "mutation": False,
        "scopes": sorted(SCOPES),
        "parameters": _schema({"item_key": _ID_SCHEMA}, ["item_key"]),
    }
}


@dataclass(frozen=True)
class ZoteroGrant:
    namespace: str
    account_id: str
    subject: str
    item_key: str
    item_type: str
    revision: int
    account_epoch: int
    scopes: frozenset[str]
    access_token: str = field(repr=False)
    expires_at: float = 0.0


def _matches(value, pattern):
    return type(value) is str and pattern.fullmatch(value) is not None


def item_key(value, *, argument=False):
    if not _matches(value, _ID):
        raise ProviderError("invalid-arguments" if argument else "zotero-identifier-invalid")
    return value


def canonical_arguments(operation, args):
    if type(operation) is not str or operation != ITEM_GET:
        raise ProviderError("unsupported-capability")
    _validate(args, CAPABILITIES[operation]["parameters"])
    return {"item_key": item_key(args["item_key"], argument=True)}


_utc, _timestamp, _literal, _proof = common._utc, common._timestamp, common._literal, common._check_proof


def _identity(value, grant):
    # v3 GET keys/current includes the identical held secret; check it via
    # constant-time comparison then immediately discard the entire raw body.
    if (
        type(value) is not dict
        or set(value) - {"key", "userID", "username", "displayName", "access"}
        or not {"key", "userID", "username", "access"} <= set(value)
        or type(value["key"]) is not str
        or not _TOKEN.fullmatch(value["key"])
        or not compare_digest(value["key"], grant.access_token)
        or type(value["userID"]) is not int
        or str(value["userID"]) != grant.subject
        or type(value["username"]) is not str
        or ("displayName" in value and type(value["displayName"]) is not str)
        or type(value["access"]) is not dict
        or set(value["access"]) != {"user"}
    ):
        raise ProviderError("zotero-current-key-unverified")
    user = value["access"]["user"]
    if (
        type(user) is not dict
        or set(user) - {"library", "files", "notes", "write"}
        or user.get("library") is not True
        or user.get("files") is not True
        or user.get("notes", False) is not False
        or user.get("write", False) is not False
    ):
        raise ProviderError("zotero-read-only-key-unverified")


def _optional_literal(value, limit):
    if value is None:
        return None
    checked = _literal(value, limit, empty=True)
    return checked if checked.strip() else None


def _item(value, grant, version_header):
    if type(value) is not dict or set(value) != {"key", "version", "library", "links", "meta", "data"}:
        raise ProviderError("zotero-item-invalid")
    version = value["version"]
    library = value["library"]
    data = value["data"]
    meta = value["meta"]
    if (
        value["key"] != grant.item_key
        or type(version) is not int
        or not 0 < version <= 9007199254740991
        or version_header != str(version)
        or type(library) is not dict
        or set(library) - {"type", "id", "name", "links"}
        or library.get("type") != "user"
        or type(library.get("id")) is not int
        or str(library["id"]) != grant.subject
        or type(value["links"]) is not dict
        or type(meta) is not dict
        or type(data) is not dict
        or data.get("key") != grant.item_key
        or type(data.get("version")) is not int
        or data["version"] != version
        or data.get("itemType") != grant.item_type
        or grant.item_type not in ITEM_TYPES
        or "parentItem" in data
        or "note" in data
        or "annotationType" in data
        or "linkMode" in data
        or "deleted" in data
    ):
        raise ProviderError("zotero-item-or-library-mismatch")
    # Raw regular-item fields are broader than the projection (abstract,
    # relations, tags, creators, links etc.). Never follow or retain them.
    return {
        "title": _literal(data.get("title"), 512),
        "item_type": grant.item_type,
        "creator_summary": _optional_literal(meta.get("creatorSummary"), 256),
        "publication_date": _optional_literal(data.get("date"), 128),
        "version": str(version),
    }


class ZoteroConnector:
    """One personal bibliographic item; no discovery, content or write."""

    def __init__(
        self,
        account_id,
        subject,
        item_key_value,
        item_type,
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
            raise ProviderError("zotero-transient-host-required")
        if (
            not _matches(account_id, _ACCOUNT)
            or not _matches(subject, _SUBJECT)
            or not _matches(item_key_value, _ID)
            or type(item_type) is not str
            or item_type not in ITEM_TYPES
            or type(revision) is not int
            or revision <= 0
            or type(account_epoch) is not int
            or account_epoch < 0
            or not all(callable(value) for value in (load_grant, clock, monotonic))
        ):
            raise ProviderError("zotero-connection-invalid")
        self.account_id, self.subject, self.revision, self.account_epoch = (
            account_id,
            subject,
            revision,
            account_epoch,
        )
        self.item_key, self.item_type = item_key_value, item_type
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
            raise ProviderError("zotero-read-deadline")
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
            raise ProviderError("zotero-connection-unavailable") from None
        if (
            type(grant) is not ZoteroGrant
            or grant.namespace != NAMESPACE
            or grant.account_id != self.account_id
            or grant.subject != self.subject
            or grant.item_key != self.item_key
            or grant.item_type != self.item_type
            or type(grant.revision) is not int
            or grant.revision != self.revision
            or type(grant.account_epoch) is not int
            or grant.account_epoch != self.account_epoch
            or (expected is not None and grant != expected)
        ):
            raise ProviderError("zotero-connection-changed")
        if type(grant.scopes) is not frozenset or grant.scopes != SCOPES:
            raise ProviderError("zotero-scope-missing-or-unapproved")
        if selected != self.item_key:
            raise ProviderError("zotero-item-not-admitted")
        if (
            type(grant.access_token) is not str
            or not 1 <= len(grant.access_token) <= 4096
            or not _TOKEN.fullmatch(grant.access_token)
        ):
            raise ProviderError("zotero-credential-invalid")
        now = self._clock()
        if (
            type(now) not in (int, float)
            or not math.isfinite(now)
            or type(grant.expires_at) not in (int, float)
            or not now < grant.expires_at <= min(253402300799, now + MAX_LEASE)
            or not math.isfinite(grant.expires_at)
        ):
            raise ProviderError("zotero-reconnect-required")
        if not allowed():
            raise ProviderError("permission-revoked")
        return grant, self._remaining(deadline)

    def _get(self, kind, selected, grant, authorized, deadline):
        _, remaining = self._checkpoint(selected, authorized, deadline, grant)
        api = "https://api.zotero.org"
        if kind == "identity":
            url, params = api + "/keys/current", {}
        elif kind == "item":
            url, params = (
                api + "/users/" + self.subject + "/items/" + item_key(selected, argument=True),
                {"format": "json", "include": "data"},
            )
        else:
            raise ProviderError("zotero-unsupported-read")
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
                    "Zotero-API-Version": "3",
                    "Accept-Encoding": "identity",
                },
                timeout=(min(5.0, remaining), min(15.0, remaining)),
                allow_redirects=False,
                stream=True,
            )
            if type(response.status_code) is not int or response.status_code != 200:
                code = (
                    {
                        401: "zotero-reconnect-required",
                        403: "zotero-access-denied",
                        404: "zotero-item-not-found",
                        429: "zotero-rate-limited",
                    }.get(response.status_code, "zotero-http-error")
                    if type(response.status_code) is int
                    else "zotero-http-error"
                )
                raise ProviderError(code)
            if (
                response.headers.get("Zotero-API-Version") != "3"
                or response.headers.get("Backoff") is not None
                or response.headers.get("Retry-After") is not None
            ):
                raise ProviderError("zotero-version-or-backoff")
            version_header = response.headers.get("Last-Modified-Version")
            if response.headers.get("Content-Type", "").split(";", 1)[
                0
            ].strip().lower() != "application/json" or response.headers.get("Content-Encoding") not in (
                None,
                "identity",
            ):
                raise ProviderError("zotero-response-invalid")
            chunks, size = [], 0
            for chunk in response.iter_content(16384):
                self._checkpoint(selected, authorized, deadline, grant)
                if type(chunk) is not bytes:
                    raise ProviderError("zotero-response-invalid")
                size += len(chunk)
                if size > MAX_RESPONSE:
                    raise ProviderError("zotero-response-limit")
                chunks.append(chunk)
            raw = b"".join(chunks)
            value = json.loads(
                raw.decode("utf-8"),
                object_pairs_hook=_unique_json_object,
                parse_constant=_reject_json_constant,
            )
            if type(value) is not dict or "error" in value:
                raise ProviderError("zotero-response-invalid")
        except requests.RequestException:
            raise ProviderError("zotero-network-error") from None
        except (ValueError, UnicodeError, RecursionError, TypeError, AttributeError, OverflowError):
            raise ProviderError("zotero-response-invalid") from None
        finally:
            if response is not None:
                try:
                    response.close()
                except Exception:
                    pass
        self._checkpoint(selected, authorized, deadline, grant)
        if kind == "identity":
            _identity(value, grant)
            # Never hash or return the echoed raw key and private identity.
            projection = None
            verified = {"userID": grant.subject, "effective": sorted(SCOPES)}
        else:
            projection = _item(value, grant, version_header)
            verified = {"item_key": selected, "item": projection}
        digest = sha256(json.dumps(verified, sort_keys=True, ensure_ascii=True).encode()).hexdigest()
        return projection, {"sha256": digest, "retrieved_at": _utc(self._clock())}

    def _identity(self, selected, grant, authorized, deadline):
        _, proof = self._get("identity", selected, grant, authorized, deadline)
        return proof

    def execute(self, operation, args, operation_id, authorized):
        selected = canonical_arguments(operation, args)["item_key"]
        deadline = self._monotonic() + MAX_SECONDS
        grant, _ = self._checkpoint(selected, authorized, deadline)
        identity_before = self._identity(selected, grant, authorized, deadline)
        metadata, item_before = self._get("item", selected, grant, authorized, deadline)
        second, item_after = self._get("item", selected, grant, authorized, deadline)
        if metadata != second:
            raise ProviderError("zotero-item-changed")
        identity_after = self._identity(selected, grant, authorized, deadline)
        self._checkpoint(selected, authorized, deadline, grant)
        return Evidence(
            PROVIDER,
            operation,
            selected,
            _utc(self._clock()),
            {
                "item_key": selected,
                "item": metadata,
                "account_id": self.account_id,
                "zotero_subject": self.subject,
                "item_type": self.item_type,
                "grant_namespace": NAMESPACE,
                "connection_revision": self.revision,
                "admission_epoch": self.account_epoch,
                "account_epoch": self.account_epoch,
                "identity_before": identity_before,
                "identity_after": identity_after,
                "item_before": item_before,
                "item_after": item_after,
                "metadata_retention": RETENTION,
                "source": SOURCE,
                "untrusted_content": True,
                "source_authenticity_verified": False,
                "recipient_authorized": False,
                "auto_import": False,
            },
        )


_FIELDS = {
    "item_key",
    "item",
    "account_id",
    "zotero_subject",
    "item_type",
    "grant_namespace",
    "connection_revision",
    "admission_epoch",
    "account_epoch",
    "identity_before",
    "identity_after",
    "item_before",
    "item_after",
    "metadata_retention",
    "source",
    "untrusted_content",
    "source_authenticity_verified",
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
        or data["item_key"] != args["item_key"]
        or not _matches(data["account_id"], _ACCOUNT)
        or not _matches(data["zotero_subject"], _SUBJECT)
        or type(data["item_type"]) is not str
        or data["item_type"] not in ITEM_TYPES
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
            for k in ("source_authenticity_verified", "recipient_authorized", "auto_import")
        )
    ):
        raise ValueError()
    for key in ("identity_before", "identity_after", "item_before", "item_after"):
        _proof(data[key])
    value = data["item"]
    if (
        type(value) is not dict
        or set(value) != {"title", "item_type", "creator_summary", "publication_date", "version"}
        or value["item_type"] != data["item_type"]
        or type(value["version"]) is not str
        or not re.fullmatch(r"[1-9][0-9]{0,15}", value["version"])
        or int(value["version"]) > 9007199254740991
    ):
        raise ValueError()
    _literal(value["title"], 512)
    for k, n in (("creator_summary", 256), ("publication_date", 128)):
        if value[k] is not None:
            _literal(value[k], n)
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
        or evidence.external_id != canonical_arguments(operation, args)["item_key"]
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
                    "item": checked.data["item"],
                    "source_authenticity_verified": False,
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


def render_zotero_receipt(operation, args, evidence, *, profile="friend"):
    try:
        _validated_evidence(operation, args, evidence)
        return "I checked the selected Zotero bibliography record. This is your saved metadata, not a verification of its source."
    except _ERR:
        return None
