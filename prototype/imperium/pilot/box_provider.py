"""Box REST exact independently admitted own file metadata only."""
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


NAMESPACE = "box-read"
PROVIDER = "box"
API = "https://api.box.com/2.0"
IDENTITY_FIELDS = "id,type,status,enterprise,is_platform_access_only"
FILE_FIELDS = "id,type,name,size,modified_at,owned_by,item_status"
FILE_GET = "box.file.get"
SCOPES = frozenset({"root_readonly"})
SOURCE = "authenticated Box REST 2.0 exact independently admitted own active file metadata GET"
RETENTION = "transient-only"
MAX_TARGETS = 20
MAX_RESPONSE = 262144
MAX_SECONDS = 30.0
MAX_TOKEN = 4096
# Local lease, not a claim about the provider's token expiration behavior.
MAX_ACCESS_SECONDS = 3600
_ACCOUNT = re.compile(r"[A-Za-z0-9_-]{1,128}\Z", re.ASCII)
_ID_PATTERN = r"[1-9][0-9]{0,18}"
_ID = re.compile(_ID_PATTERN + r"\Z", re.ASCII)
_SUBJECT = _ID
_TOKEN = re.compile(r"[A-Za-z0-9._~+/-]{8,4096}={0,2}\Z", re.ASCII)
_ERR = (ProviderError, ValueError, KeyError, TypeError, AttributeError, OverflowError, UnicodeError)
CAPABILITIES = {
    FILE_GET: {
        "description": "Read only the name, exact byte size and modification time of one exact admitted own active Box file. No download, file contents, folder listing, metadata templates, shared links, search, collaboration, traversal or writes.",
        "mutation": False,
        "scopes": sorted(SCOPES),
        "parameters": _schema({"file_id": _string(128, pattern="^" + _ID_PATTERN + "$")}, ["file_id"]),
    }
}


def box_id(value, *, argument=False):
    if type(value) is not str or not _ID.fullmatch(value):
        raise ProviderError("invalid-arguments" if argument else "box-file-identity-invalid")
    return value


def subject_id(value):
    if type(value) is not str or not _SUBJECT.fullmatch(value):
        raise ProviderError("box-account-identity-invalid")
    return value


def enterprise_id(value):
    return None if value is None else subject_id(value)


def canonical_arguments(operation, args):
    if operation != FILE_GET:
        raise ProviderError("unsupported-capability")
    _validate(args, CAPABILITIES[operation]["parameters"])
    return {"file_id": box_id(args["file_id"], argument=True)}


def admitted_targets(targets):
    if type(targets) is not tuple or not 1 <= len(targets) <= MAX_TARGETS:
        raise ProviderError("box-admission-invalid")
    result = frozenset(box_id(target) for target in targets)
    if len(result) != len(targets):
        raise ProviderError("box-admission-invalid")
    return result


@dataclass(frozen=True)
class BoxGrant:
    namespace: str
    account_id: str
    subject: str
    enterprise_id: str | None
    grant_context: str
    revision: int
    account_epoch: int
    scopes: frozenset[str]
    targets: tuple[str, ...]
    access_token: str = field(repr=False)
    expires_at: float = 0.0


def _admitted(grant, selected):
    return selected["file_id"] in admitted_targets(grant.targets)


def _preview(value):
    if value is None:
        return None
    if (type(value) is not str or len(value.encode("utf-8")) > 32768
        or any(unicodedata.category(ch).startswith("C") and ch not in "\u200c\u200d\t\r\n" for ch in value)):
        raise ProviderError("box-response-invalid")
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
        raise ProviderError("box-response-invalid")
    try:
        stamp = datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)
        return stamp.isoformat().replace("+00:00", "Z")
    except (ValueError, OverflowError):
        raise ProviderError("box-response-invalid") from None


def _identity_check(value, subject, enterprise):
    required = {"id", "type", "status", "is_platform_access_only"}
    permitted = required | {"name", "login", "enterprise"}
    if (type(value) is not dict or not required <= set(value) or set(value) - permitted
        or value["id"] != subject or value["type"] != "user" or value["status"] != "active"
        or value["is_platform_access_only"] is not False):
        raise ProviderError("box-identity-mismatch")
    returned = value.get("enterprise")
    if enterprise is None:
        # No enterprise is reported; this is not proof that an account is
        # private or otherwise isolated from an enterprise.
        if returned is not None:
            raise ProviderError("box-enterprise-mismatch")
    elif (type(returned) is not dict or returned.get("type") != "enterprise"
          or returned.get("id") != enterprise or set(returned) - {"id", "type", "name"}):
        raise ProviderError("box-enterprise-mismatch")


def _file_metadata(value, file_id, subject):
    required = {"id", "type", "name", "size", "modified_at", "owned_by", "item_status"}
    # fields selection may also return the documented File (Mini) fields.
    permitted = required | {"etag", "sequence_id", "sha1", "file_version"}
    if (type(value) is not dict or not required <= set(value) or set(value) - permitted
        or value["id"] != file_id or value["type"] != "file" or value["item_status"] != "active"):
        raise ProviderError("box-file-identity-or-response-mismatch")
    owner = value["owned_by"]
    if (type(owner) is not dict or owner.get("type") != "user" or owner.get("id") != subject
        or set(owner) - {"id", "type", "name", "login"}):
        raise ProviderError("box-file-owner-mismatch")
    size = value["size"]
    if type(size) is not int or not 0 <= size <= 2**63-1:
        raise ProviderError("box-response-invalid")
    name = _preview(value["name"])
    if name is None:
        raise ProviderError("box-response-invalid")
    # Preserve int64 exactly across JS; provider file size is not a float.
    return {"name": name, "size_bytes": str(size), "modified_at": _modified_stamp(value["modified_at"])}


class BoxConnector:
    """Fixed Box REST metadata reads, explicitly retained only in a transient host."""

    def __init__(
        self,
        account_id,
        subject,
        enterprise,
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
            raise ProviderError("box-transient-host-required")
        if (
            type(account_id) is not str
            or not _ACCOUNT.fullmatch(account_id)
            or subject_id(subject) != subject
            or enterprise_id(enterprise) != enterprise
            or type(revision) is not int
            or revision <= 0
            or type(account_epoch) is not int
            or account_epoch < 0
            or not all(callable(value) for value in (load_grant, clock, monotonic))
        ):
            raise ProviderError("box-connection-invalid")
        self.account_id, self.subject, self.enterprise_id = account_id, subject, enterprise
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
            raise ProviderError("box-read-deadline")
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
            raise ProviderError("box-connection-unavailable") from None
        if (
            type(grant) is not BoxGrant
            or grant.namespace != NAMESPACE
            or grant.account_id != self.account_id
            or grant.subject != self.subject
            or grant.enterprise_id != self.enterprise_id
            or grant.grant_context != "oauth-user"
            or type(grant.revision) is not int
            or grant.revision != self.revision
            or type(grant.account_epoch) is not int
            or grant.account_epoch != self.account_epoch
            or (expected is not None and grant != expected)
        ):
            raise ProviderError("box-connection-changed")
        if type(grant.scopes) is not frozenset or grant.scopes != SCOPES:
            raise ProviderError("box-scope-missing-or-unapproved")
        if not _admitted(grant, selected):
            raise ProviderError("box-target-not-admitted")
        if (
            type(grant.access_token) is not str
            or not 8 <= len(grant.access_token) <= MAX_TOKEN
            or not _TOKEN.fullmatch(grant.access_token)
        ):
            raise ProviderError("box-credential-invalid")
        now = self._clock()
        if (
            type(now) not in (int, float)
            or not math.isfinite(now)
            or type(grant.expires_at) not in (int, float)
            or not now < grant.expires_at <= now + MAX_ACCESS_SECONDS
            or not math.isfinite(grant.expires_at)
        ):
            raise ProviderError("box-reconnect-required")
        if not allowed():
            raise ProviderError("permission-revoked")
        return grant, self._remaining(deadline)

    def _get(self, kind, selected, grant, authorized, deadline, *, limit=None):
        _, remaining = self._checkpoint(selected, authorized, deadline, grant)
        if kind == "identity" and limit is None:
            url, params = API + "/users/me", {"fields": IDENTITY_FIELDS}
        elif kind == "file" and limit is None:
            url, params = API + "/files/" + quote(selected["file_id"], safe=""), {"fields": FILE_FIELDS}
        else:
            raise ProviderError("box-unsupported-read")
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
                        401: "box-reconnect-required",
                        403: "box-access-denied",
                        404: "box-resource-unavailable",
                        410: "box-resource-unavailable",
                        429: "box-rate-limited",
                    }.get(status, "box-http-error")
                    if type(status) is int
                    else "box-http-error"
                )
                raise ProviderError(code)
            if response.headers.get("Content-Type", "").split(";", 1)[
                0
            ].strip().lower() != "application/json" or response.headers.get("Content-Encoding") not in (
                None,
                "identity",
            ):
                raise ProviderError("box-response-invalid")
            chunks, size = [], 0
            for chunk in response.iter_content(16384):
                self._checkpoint(selected, authorized, deadline, grant)
                if type(chunk) is not bytes:
                    raise ProviderError("box-response-invalid")
                size += len(chunk)
                if size > MAX_RESPONSE:
                    raise ProviderError("box-response-limit")
                chunks.append(chunk)
            raw = b"".join(chunks)
            value = json.loads(
                raw.decode("utf-8"),
                object_pairs_hook=_unique_json_object,
                parse_constant=_reject_json_constant,
            )
            if type(value) is not dict or "error" in value:
                raise ProviderError("box-response-invalid")
            proof = {"sha256": sha256(raw).hexdigest(), "retrieved_at": _utc(self._clock())}
        except requests.RequestException:
            raise ProviderError("box-network-error") from None
        except (ValueError, TypeError, AttributeError, UnicodeError, RecursionError, OverflowError):
            raise ProviderError("box-response-invalid") from None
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
        _identity_check(value, grant.subject, grant.enterprise_id)
        return proof

    def execute(self, operation, args, operation_id, authorized):
        selected = canonical_arguments(operation, args)
        deadline = self._monotonic() + MAX_SECONDS
        grant, _ = self._checkpoint(selected, authorized, deadline)
        before = self._identity(selected, grant, authorized, deadline)
        raw, file_read = self._get("file", selected, grant, authorized, deadline)
        try:
            metadata = _file_metadata(raw, selected["file_id"], grant.subject)
        except ProviderError:
            raise
        except _ERR:
            raise ProviderError("box-response-invalid") from None
        del raw
        after = self._identity(selected, grant, authorized, deadline)
        self._checkpoint(selected, authorized, deadline, grant)
        data = {
            **selected, "file": metadata,
            "account_id": self.account_id, "box_subject": self.subject, "enterprise_id": self.enterprise_id,
            "grant_namespace": NAMESPACE, "connection_revision": self.revision,
            "admission_epoch": self.account_epoch, "account_epoch": self.account_epoch,
            "source": SOURCE, "metadata_retention": RETENTION, "untrusted_content": True,
            "identity_before": before, "identity_after": after, "file_response": file_read,
            "ownership_verified": False, "recipient_authorized": False, "auto_import": False,
        }
        _receipt_counts(operation, selected, data)
        return Evidence(PROVIDER, operation, selected["file_id"], _utc(self._clock()), data)


def _receipt_counts(operation, args, data):
    selected = canonical_arguments(operation, args)
    proofs = {"identity_before", "identity_after", "file_response"}
    required = set(selected) | proofs | {
        "file", "account_id", "box_subject", "enterprise_id", "grant_namespace", "connection_revision",
        "admission_epoch", "account_epoch", "source", "metadata_retention", "untrusted_content",
        "ownership_verified", "recipient_authorized", "auto_import",
    }
    if (type(data) is not dict or not required <= set(data) or set(data) - required - {"task_epoch"}
        or ("task_epoch" in data and (type(data["task_epoch"]) is not int or data["task_epoch"] < 0))
        or canonical_arguments(operation, {k:data[k] for k in selected}) != selected
        or type(data["account_id"]) is not str or not _ACCOUNT.fullmatch(data["account_id"])
        or subject_id(data["box_subject"]) != data["box_subject"]
        or enterprise_id(data["enterprise_id"]) != data["enterprise_id"]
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
    if (type(file) is not dict or set(file) != {"name", "size_bytes", "modified_at"}
        or type(file["name"]) is not str or _preview(file["name"]) != file["name"]
        or type(file["size_bytes"]) is not str or not re.fullmatch(r"(?:0|[1-9][0-9]{0,18})", file["size_bytes"])
        or int(file["size_bytes"]) > 2**63-1 or _modified_stamp(file["modified_at"]) != file["modified_at"]):
        raise ValueError()
    return 1


def _validated_evidence(operation, args, evidence):
    if type(evidence) is dict:
        evidence = Evidence(**evidence)
    if (type(evidence) is not Evidence or evidence.provider != PROVIDER or evidence.operation != operation
        or evidence.external_id != canonical_arguments(operation, args)["file_id"] or evidence.verified is not True):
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


def render_box_receipt(operation, args, evidence, *, profile="friend"):
    if durable_audit_receipt(operation, args, evidence) is not None:
        return "I checked the reviewed Box file's metadata. Only its temporary name, size and modification time are shown."
    return None
