"""Figma REST exact independently admitted design-file metadata only."""
from dataclasses import dataclass, field
from hashlib import sha256
import json
import math
import re
import time
import unicodedata
from urllib.parse import quote, urlsplit

import requests

from .contracts import Evidence, ProviderError
from .google import _schema, _string, _validate, _unique_json_object, _reject_json_constant
from .google_forms_provider import _proof, _utc, _timestamp


NAMESPACE = "figma-read"
PROVIDER = "figma"
API = "https://api.figma.com/v1"
FILE_GET = "figma.file.get"
SCOPES = frozenset({"current_user:read", "file_metadata:read"})
SOURCE = "authenticated Figma REST v1 exact independently admitted design-file metadata GET"
RETENTION = "transient-only"
MAX_TARGETS = 20
MAX_RESPONSE = 262144
MAX_SECONDS = 30.0
MAX_TOKEN = 4096
# Local lease, not a claim about the provider's token expiration behavior.
MAX_ACCESS_SECONDS = 86400
_ACCOUNT = re.compile(r"[A-Za-z0-9_-]{1,128}\Z", re.ASCII)
_ID_PATTERN = r"[A-Za-z0-9]{8,128}"
_ID = re.compile(_ID_PATTERN + r"\Z", re.ASCII)
_SUBJECT = re.compile(r"[0-9]{1,32}\Z", re.ASCII)
_TOKEN = re.compile(r"[A-Za-z0-9._~+/-]{8,4096}={0,2}\Z", re.ASCII)
_ERR = (ProviderError, ValueError, KeyError, TypeError, AttributeError, OverflowError, UnicodeError)
CAPABILITIES = {
    FILE_GET: {
        "description": "Read only the title, last-modified time and access role of one exact admitted Figma Design file. No file content, image, node, comments, link, folder/project, inventory, traversal or writes.",
        "mutation": False,
        "scopes": sorted(SCOPES),
        "parameters": _schema({"file_key": _string(128, pattern="^" + _ID_PATTERN + "$")}, ["file_key"]),
    }
}


def figma_id(value, *, argument=False):
    if type(value) is not str or not _ID.fullmatch(value):
        raise ProviderError("invalid-arguments" if argument else "figma-file-identity-invalid")
    return value


def subject_id(value):
    if type(value) is not str or not _SUBJECT.fullmatch(value):
        raise ProviderError("figma-account-identity-invalid")
    return value


def canonical_arguments(operation, args):
    if operation != FILE_GET:
        raise ProviderError("unsupported-capability")
    _validate(args, CAPABILITIES[operation]["parameters"])
    return {"file_key": figma_id(args["file_key"], argument=True)}


def admitted_targets(targets):
    if type(targets) is not tuple or not 1 <= len(targets) <= MAX_TARGETS:
        raise ProviderError("figma-admission-invalid")
    result = frozenset(figma_id(target) for target in targets)
    if len(result) != len(targets):
        raise ProviderError("figma-admission-invalid")
    return result


@dataclass(frozen=True)
class FigmaGrant:
    namespace: str
    account_id: str
    subject: str
    revision: int
    account_epoch: int
    scopes: frozenset[str]
    targets: tuple[str, ...]
    access_token: str = field(repr=False)
    expires_at: float = 0.0


def _admitted(grant, selected):
    return selected["file_key"] in admitted_targets(grant.targets)


def _preview(value):
    if (type(value) is not str or not value.strip() or len(value.encode("utf-8")) > 32768
        or any(unicodedata.category(ch).startswith("C") and ch not in "\u200c\u200d\t\r\n" for ch in value)):
        raise ProviderError("figma-response-invalid")
    return " ".join(value.split())[:240].rstrip()


def _modified_stamp(value):
    if (type(value) is not str or len(value) > 40
        or not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,9})?(?:Z|\+00:00)", value)):
        raise ProviderError("figma-response-invalid")
    _timestamp(value)
    return value


def _exact_url(value, file_key):
    # The documented metadata endpoint has no separate file key field. Check
    # the provider's URL against the reviewed key in memory, never follow it.
    if (type(value) is not str or not 1 <= len(value) <= 4096
        or any(ord(ch) < 32 or ord(ch) == 127 for ch in value) or "\\" in value):
        raise ProviderError("figma-file-identity-mismatch")
    try:
        parsed = urlsplit(value)
    except (ValueError, UnicodeError):
        raise ProviderError("figma-file-identity-mismatch") from None
    segments = parsed.path.split("/")
    if (parsed.scheme != "https" or parsed.netloc != "www.figma.com" or parsed.query or parsed.fragment
        or len(segments) not in (3, 4) or segments[0] != "" or segments[1] not in ("design", "file")
        or segments[2] != file_key or (len(segments) == 4 and not segments[3])):
        raise ProviderError("figma-file-identity-mismatch")


def _file_metadata(value, file_key):
    if type(value) is not dict or set(value) != {"file"}:
        raise ProviderError("figma-response-invalid")
    raw = value["file"]
    required = {"name", "last_touched_at", "editorType", "role", "url", "creator"}
    permitted = required | {"folder_name", "last_touched_by", "thumbnail_url", "version", "link_access"}
    if type(raw) is not dict or not required <= set(raw) or set(raw) - permitted:
        raise ProviderError("figma-response-invalid")
    if raw["editorType"] != "figma" or raw["role"] not in ("owner", "editor", "viewer"):
        raise ProviderError("figma-design-file-or-role-unverified")
    _exact_url(raw["url"], file_key)
    stamp = _modified_stamp(raw["last_touched_at"])
    return {"name": _preview(raw["name"]), "last_modified_at": stamp,
            "editor_type": "figma", "role": raw["role"]}


class FigmaConnector:
    """Fixed Figma REST metadata reads, explicitly retained only in a transient host."""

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
        if transient_output is not True:
            raise ProviderError("figma-transient-host-required")
        if (
            type(account_id) is not str
            or not _ACCOUNT.fullmatch(account_id)
            or subject_id(subject) != subject
            or type(revision) is not int
            or revision <= 0
            or type(account_epoch) is not int
            or account_epoch < 0
            or not all(callable(value) for value in (load_grant, clock, monotonic))
        ):
            raise ProviderError("figma-connection-invalid")
        self.account_id, self.subject = account_id, subject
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
            raise ProviderError("figma-read-deadline")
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
            raise ProviderError("figma-connection-unavailable") from None
        if (
            type(grant) is not FigmaGrant
            or grant.namespace != NAMESPACE
            or grant.account_id != self.account_id
            or grant.subject != self.subject
            or type(grant.revision) is not int
            or grant.revision != self.revision
            or type(grant.account_epoch) is not int
            or grant.account_epoch != self.account_epoch
            or (expected is not None and grant != expected)
        ):
            raise ProviderError("figma-connection-changed")
        if type(grant.scopes) is not frozenset or grant.scopes != SCOPES:
            raise ProviderError("figma-scope-missing-or-unapproved")
        if not _admitted(grant, selected):
            raise ProviderError("figma-target-not-admitted")
        if (
            type(grant.access_token) is not str
            or not 8 <= len(grant.access_token) <= MAX_TOKEN
            or not _TOKEN.fullmatch(grant.access_token)
        ):
            raise ProviderError("figma-credential-invalid")
        now = self._clock()
        if (
            type(now) not in (int, float)
            or not math.isfinite(now)
            or type(grant.expires_at) not in (int, float)
            or not now < grant.expires_at <= now + MAX_ACCESS_SECONDS
            or not math.isfinite(grant.expires_at)
        ):
            raise ProviderError("figma-reconnect-required")
        if not allowed():
            raise ProviderError("permission-revoked")
        return grant, self._remaining(deadline)

    def _get(self, kind, selected, grant, authorized, deadline, *, limit=None):
        _, remaining = self._checkpoint(selected, authorized, deadline, grant)
        if kind == "identity" and limit is None:
            url, params = API + "/me", {}
        elif kind == "file" and limit is None:
            url, params = API + "/files/" + quote(selected["file_key"], safe="") + "/meta", {}
        else:
            raise ProviderError("figma-unsupported-read")
        headers = {
            "Authorization": "Bearer " + grant.access_token,
            "Accept": "application/json",
            "Accept-Encoding": "identity",
        }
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
                        401: "figma-reconnect-required",
                        403: "figma-access-denied",
                        404: "figma-resource-unavailable",
                        410: "figma-resource-unavailable",
                        429: "figma-rate-limited",
                    }.get(status, "figma-http-error")
                    if type(status) is int
                    else "figma-http-error"
                )
                raise ProviderError(code)
            if response.headers.get("Content-Type", "").split(";", 1)[
                0
            ].strip().lower() != "application/json" or response.headers.get("Content-Encoding") not in (
                None,
                "identity",
            ):
                raise ProviderError("figma-response-invalid")
            chunks, size = [], 0
            for chunk in response.iter_content(16384):
                self._checkpoint(selected, authorized, deadline, grant)
                if type(chunk) is not bytes:
                    raise ProviderError("figma-response-invalid")
                size += len(chunk)
                if size > MAX_RESPONSE:
                    raise ProviderError("figma-response-limit")
                chunks.append(chunk)
            raw = b"".join(chunks)
            value = json.loads(
                raw.decode("utf-8"),
                object_pairs_hook=_unique_json_object,
                parse_constant=_reject_json_constant,
            )
            if type(value) is not dict or "error" in value:
                raise ProviderError("figma-response-invalid")
            proof = {"sha256": sha256(raw).hexdigest(), "retrieved_at": _utc(self._clock())}
        except requests.RequestException:
            raise ProviderError("figma-network-error") from None
        except (ValueError, TypeError, AttributeError, UnicodeError, RecursionError, OverflowError):
            raise ProviderError("figma-response-invalid") from None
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
        if subject_id(value.get("id")) != grant.subject:
            raise ProviderError("figma-identity-mismatch")
        return proof

    def execute(self, operation, args, operation_id, authorized):
        selected = canonical_arguments(operation, args)
        deadline = self._monotonic() + MAX_SECONDS
        grant, _ = self._checkpoint(selected, authorized, deadline)
        before = self._identity(selected, grant, authorized, deadline)
        raw, file_read = self._get("file", selected, grant, authorized, deadline)
        try:
            metadata = _file_metadata(raw, selected["file_key"])
        except ProviderError:
            raise
        except _ERR:
            raise ProviderError("figma-response-invalid") from None
        del raw
        after = self._identity(selected, grant, authorized, deadline)
        self._checkpoint(selected, authorized, deadline, grant)
        data = {
            **selected, "file": metadata,
            "account_id": self.account_id, "figma_subject": self.subject,
            "grant_namespace": NAMESPACE, "connection_revision": self.revision,
            "admission_epoch": self.account_epoch, "account_epoch": self.account_epoch,
            "source": SOURCE, "metadata_retention": RETENTION, "untrusted_content": True,
            "identity_before": before, "identity_after": after, "file_response": file_read,
            "ownership_verified": False, "recipient_authorized": False, "auto_import": False,
        }
        _receipt_counts(operation, selected, data)
        return Evidence(PROVIDER, operation, selected["file_key"], _utc(self._clock()), data)


def _receipt_counts(operation, args, data):
    selected = canonical_arguments(operation, args)
    proofs = {"identity_before", "identity_after", "file_response"}
    required = set(selected) | proofs | {
        "file", "account_id", "figma_subject", "grant_namespace", "connection_revision",
        "admission_epoch", "account_epoch", "source", "metadata_retention", "untrusted_content",
        "ownership_verified", "recipient_authorized", "auto_import",
    }
    if (type(data) is not dict or not required <= set(data) or set(data) - required - {"task_epoch"}
        or ("task_epoch" in data and (type(data["task_epoch"]) is not int or data["task_epoch"] < 0))
        or canonical_arguments(operation, {k:data[k] for k in selected}) != selected
        or type(data["account_id"]) is not str or not _ACCOUNT.fullmatch(data["account_id"])
        or subject_id(data["figma_subject"]) != data["figma_subject"]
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
    file = data["file"]
    if (type(file) is not dict or set(file) != {"name", "last_modified_at", "editor_type", "role"}
        or _preview(file["name"]) != file["name"] or file["editor_type"] != "figma"
        or file["role"] not in ("owner", "editor", "viewer")):
        raise ValueError()
    _modified_stamp(file["last_modified_at"])
    return 1


def _validated_evidence(operation, args, evidence):
    if type(evidence) is dict:
        evidence = Evidence(**evidence)
    if (type(evidence) is not Evidence or evidence.provider != PROVIDER or evidence.operation != operation
        or evidence.external_id != canonical_arguments(operation, args)["file_key"] or evidence.verified is not True):
        raise ValueError()
    _timestamp(evidence.retrieved_at)
    _receipt_counts(operation, args, evidence.data)
    return evidence


def transient_display(operation, args, evidence):
    try:
        data = _validated_evidence(operation, args, evidence).data
        return json.loads(json.dumps({
            "metadata_retention": RETENTION, "file": data["file"],
            "ownership_verified": False, "recipient_authorized": False, "auto_import": False,
        }, ensure_ascii=True))
    except _ERR:
        return None


def durable_audit_receipt(operation, args, evidence):
    try:
        checked = _validated_evidence(operation, args, evidence)
        return {"provider": PROVIDER, "operation": FILE_GET, "verified": True,
                "retrieved_at": checked.retrieved_at, "provider_metadata_persisted": False}
    except _ERR:
        return None


def render_figma_receipt(operation, args, evidence, *, profile="friend"):
    if durable_audit_receipt(operation, args, evidence) is not None:
        return "I checked the reviewed Figma file's metadata. Only its temporary title, modification time and reported access role are shown."
    return None
