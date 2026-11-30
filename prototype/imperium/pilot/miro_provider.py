"""Miro REST exact independently admitted own board metadata only."""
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


NAMESPACE = "miro-read"
PROVIDER = "miro"
API = "https://api.miro.com"
BOARD_GET = "miro.board.get"
SCOPES = frozenset({"boards:read"})
SOURCE = "authenticated Miro REST v2 exact independently admitted own board metadata GET"
RETENTION = "transient-only"
MAX_TARGETS = 20
MAX_RESPONSE = 262144
MAX_SECONDS = 30.0
MAX_TOKEN = 4096
# Local lease, not a claim about the provider's token expiration behavior.
MAX_ACCESS_SECONDS = 3600
_ACCOUNT = re.compile(r"[A-Za-z0-9_-]{1,128}\Z", re.ASCII)
_ID_PATTERN = r"[A-Za-z0-9_-]{8,126}={0,2}"
_ID = re.compile(_ID_PATTERN + r"\Z", re.ASCII)
_SUBJECT = re.compile(r"[0-9]{1,32}\Z", re.ASCII)
_TOKEN = re.compile(r"[A-Za-z0-9._~+/-]{8,4096}={0,2}\Z", re.ASCII)
_ERR = (ProviderError, ValueError, KeyError, TypeError, AttributeError, OverflowError, UnicodeError)
CAPABILITIES = {
    BOARD_GET: {
        "description": "Read only the title and creation/modification times of one exact admitted own Miro board. No board content, items, members, description, picture, URLs, export, inventory, traversal or writes.",
        "mutation": False,
        "scopes": sorted(SCOPES),
        "parameters": _schema({"board_id": _string(128, pattern="^" + _ID_PATTERN + "$")}, ["board_id"]),
    }
}


def miro_id(value, *, argument=False):
    if type(value) is not str or not _ID.fullmatch(value):
        raise ProviderError("invalid-arguments" if argument else "miro-board-identity-invalid")
    return value


def subject_id(value):
    if type(value) is not str or not _SUBJECT.fullmatch(value):
        raise ProviderError("miro-account-identity-invalid")
    return value


def canonical_arguments(operation, args):
    if operation != BOARD_GET:
        raise ProviderError("unsupported-capability")
    _validate(args, CAPABILITIES[operation]["parameters"])
    return {"board_id": miro_id(args["board_id"], argument=True)}


def admitted_targets(targets):
    if type(targets) is not tuple or not 1 <= len(targets) <= MAX_TARGETS:
        raise ProviderError("miro-admission-invalid")
    result = frozenset(miro_id(target) for target in targets)
    if len(result) != len(targets):
        raise ProviderError("miro-admission-invalid")
    return result


@dataclass(frozen=True)
class MiroGrant:
    namespace: str
    account_id: str
    subject: str
    team_id: str
    grant_context: str
    revision: int
    account_epoch: int
    scopes: frozenset[str]
    targets: tuple[str, ...]
    access_token: str = field(repr=False)
    expires_at: float = 0.0


def _admitted(grant, selected):
    return selected["board_id"] in admitted_targets(grant.targets)


def _preview(value):
    if value is None:
        return None
    if (type(value) is not str or len(value.encode("utf-8")) > 32768
        or any(unicodedata.category(ch).startswith("C") and ch not in "\u200c\u200d\t\r\n" for ch in value)):
        raise ProviderError("miro-response-invalid")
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
        raise ProviderError("miro-response-invalid")
    _timestamp(value)
    return value


def _identity_check(value, subject, team):
    # Current token context proves authenticated user/team and exact read scope.
    # It does not provide a signed client/expiry assertion. Trusted finite
    # expiring-user-token admission remains a separate prerequisite.
    if (type(value) is not dict or type(value.get("type")) is not str or not value["type"].strip()
        or len(value["type"]) > 100 or value.get("scopes") != ["boards:read"]):
        raise ProviderError("miro-identity-or-scope-mismatch")
    for key, expected in (("user", subject), ("createdBy", subject), ("team", team)):
        row = value.get(key)
        if type(row) is not dict or row.get("id") != expected:
            raise ProviderError("miro-identity-or-scope-mismatch")


def _board_metadata(value, board_id, subject, team):
    if (type(value) is not dict or value.get("id") != board_id or value.get("type") != "board"
        or type(value.get("owner")) is not dict or value["owner"].get("id") != subject
        or value["owner"].get("type") != "user"
        or type(value.get("team")) is not dict or value["team"].get("id") != team
        or type(value.get("currentUserMembership")) is not dict
        or value["currentUserMembership"].get("id") != subject
        or value["currentUserMembership"].get("role") != "owner"
        or value["currentUserMembership"].get("type") != "board_member"):
        raise ProviderError("miro-board-owner-or-team-mismatch")
    allowed = {"id", "name", "description", "team", "project", "picture", "policy", "viewLink",
               "owner", "currentUserMembership", "createdAt", "createdBy", "lastOpenedAt", "lastOpenedBy",
               "modifiedAt", "modifiedBy", "links", "type"}
    if set(value) - allowed:
        raise ProviderError("miro-response-invalid")
    name = _preview(value.get("name"))
    if name is None:
        raise ProviderError("miro-response-invalid")
    return {"name": name, "created_at": _modified_stamp(value.get("createdAt")),
            "modified_at": _modified_stamp(value.get("modifiedAt"))}


class MiroConnector:
    """Fixed Miro REST metadata reads, explicitly retained only in a transient host."""

    def __init__(
        self,
        account_id,
        subject,
        team,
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
            raise ProviderError("miro-transient-host-required")
        if (
            type(account_id) is not str
            or not _ACCOUNT.fullmatch(account_id)
            or subject_id(subject) != subject
            or subject_id(team) != team
            or type(revision) is not int
            or revision <= 0
            or type(account_epoch) is not int
            or account_epoch < 0
            or not all(callable(value) for value in (load_grant, clock, monotonic))
        ):
            raise ProviderError("miro-connection-invalid")
        self.account_id, self.subject, self.team_id = account_id, subject, team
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
            raise ProviderError("miro-read-deadline")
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
            raise ProviderError("miro-connection-unavailable") from None
        if (
            type(grant) is not MiroGrant
            or grant.namespace != NAMESPACE
            or grant.account_id != self.account_id
            or grant.subject != self.subject
            or grant.team_id != self.team_id
            or grant.grant_context != "expiring-user-oauth"
            or type(grant.revision) is not int
            or grant.revision != self.revision
            or type(grant.account_epoch) is not int
            or grant.account_epoch != self.account_epoch
            or (expected is not None and grant != expected)
        ):
            raise ProviderError("miro-connection-changed")
        if type(grant.scopes) is not frozenset or grant.scopes != SCOPES:
            raise ProviderError("miro-scope-missing-or-unapproved")
        if not _admitted(grant, selected):
            raise ProviderError("miro-target-not-admitted")
        if (
            type(grant.access_token) is not str
            or not 8 <= len(grant.access_token) <= MAX_TOKEN
            or not _TOKEN.fullmatch(grant.access_token)
        ):
            raise ProviderError("miro-credential-invalid")
        now = self._clock()
        if (
            type(now) not in (int, float)
            or not math.isfinite(now)
            or type(grant.expires_at) not in (int, float)
            or not now < grant.expires_at <= now + MAX_ACCESS_SECONDS
            or not math.isfinite(grant.expires_at)
        ):
            raise ProviderError("miro-reconnect-required")
        if not allowed():
            raise ProviderError("permission-revoked")
        return grant, self._remaining(deadline)

    def _get(self, kind, selected, grant, authorized, deadline, *, limit=None):
        _, remaining = self._checkpoint(selected, authorized, deadline, grant)
        if kind == "identity" and limit is None:
            url, params = API + "/v1/oauth-token", {}
        elif kind == "board" and limit is None:
            url, params = API + "/v2/boards/" + quote(selected["board_id"], safe=""), {}
        else:
            raise ProviderError("miro-unsupported-read")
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
                        401: "miro-reconnect-required",
                        403: "miro-access-denied",
                        404: "miro-resource-unavailable",
                        410: "miro-resource-unavailable",
                        429: "miro-rate-limited",
                    }.get(status, "miro-http-error")
                    if type(status) is int
                    else "miro-http-error"
                )
                raise ProviderError(code)
            if response.headers.get("Content-Type", "").split(";", 1)[
                0
            ].strip().lower() != "application/json" or response.headers.get("Content-Encoding") not in (
                None,
                "identity",
            ):
                raise ProviderError("miro-response-invalid")
            chunks, size = [], 0
            for chunk in response.iter_content(16384):
                self._checkpoint(selected, authorized, deadline, grant)
                if type(chunk) is not bytes:
                    raise ProviderError("miro-response-invalid")
                size += len(chunk)
                if size > MAX_RESPONSE:
                    raise ProviderError("miro-response-limit")
                chunks.append(chunk)
            raw = b"".join(chunks)
            value = json.loads(
                raw.decode("utf-8"),
                object_pairs_hook=_unique_json_object,
                parse_constant=_reject_json_constant,
            )
            if type(value) is not dict or "error" in value:
                raise ProviderError("miro-response-invalid")
            proof = {"sha256": sha256(raw).hexdigest(), "retrieved_at": _utc(self._clock())}
        except requests.RequestException:
            raise ProviderError("miro-network-error") from None
        except (ValueError, TypeError, AttributeError, UnicodeError, RecursionError, OverflowError):
            raise ProviderError("miro-response-invalid") from None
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
        _identity_check(value, grant.subject, grant.team_id)
        return proof

    def execute(self, operation, args, operation_id, authorized):
        selected = canonical_arguments(operation, args)
        deadline = self._monotonic() + MAX_SECONDS
        grant, _ = self._checkpoint(selected, authorized, deadline)
        before = self._identity(selected, grant, authorized, deadline)
        raw, board_read = self._get("board", selected, grant, authorized, deadline)
        try:
            metadata = _board_metadata(raw, selected["board_id"], grant.subject, grant.team_id)
        except ProviderError:
            raise
        except _ERR:
            raise ProviderError("miro-response-invalid") from None
        del raw
        after = self._identity(selected, grant, authorized, deadline)
        self._checkpoint(selected, authorized, deadline, grant)
        data = {
            **selected, "board": metadata,
            "account_id": self.account_id, "miro_subject": self.subject, "team_id": self.team_id,
            "grant_namespace": NAMESPACE, "connection_revision": self.revision,
            "admission_epoch": self.account_epoch, "account_epoch": self.account_epoch,
            "source": SOURCE, "metadata_retention": RETENTION, "untrusted_content": True,
            "identity_before": before, "identity_after": after, "board_response": board_read,
            "ownership_verified": False, "recipient_authorized": False, "auto_import": False,
        }
        _receipt_counts(operation, selected, data)
        return Evidence(PROVIDER, operation, selected["board_id"], _utc(self._clock()), data)


def _receipt_counts(operation, args, data):
    selected = canonical_arguments(operation, args)
    proofs = {"identity_before", "identity_after", "board_response"}
    required = set(selected) | proofs | {
        "board", "account_id", "miro_subject", "team_id", "grant_namespace", "connection_revision",
        "admission_epoch", "account_epoch", "source", "metadata_retention", "untrusted_content",
        "ownership_verified", "recipient_authorized", "auto_import",
    }
    if (type(data) is not dict or not required <= set(data) or set(data) - required - {"task_epoch"}
        or ("task_epoch" in data and (type(data["task_epoch"]) is not int or data["task_epoch"] < 0))
        or canonical_arguments(operation, {k:data[k] for k in selected}) != selected
        or type(data["account_id"]) is not str or not _ACCOUNT.fullmatch(data["account_id"])
        or subject_id(data["miro_subject"]) != data["miro_subject"]
        or subject_id(data["team_id"]) != data["team_id"]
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
    board = data["board"]
    if (type(board) is not dict or set(board) != {"name", "created_at", "modified_at"}
        or type(board["name"]) is not str or _preview(board["name"]) != board["name"]):
        raise ValueError()
    _modified_stamp(board["created_at"])
    _modified_stamp(board["modified_at"])
    return 1


def _validated_evidence(operation, args, evidence):
    if type(evidence) is dict:
        evidence = Evidence(**evidence)
    if (type(evidence) is not Evidence or evidence.provider != PROVIDER or evidence.operation != operation
        or evidence.external_id != canonical_arguments(operation, args)["board_id"] or evidence.verified is not True):
        raise ValueError()
    _timestamp(evidence.retrieved_at)
    _receipt_counts(operation, args, evidence.data)
    return evidence


def transient_display(operation, args, evidence):
    try:
        data = _validated_evidence(operation, args, evidence).data
        return json.loads(json.dumps({
            "metadata_retention": RETENTION, "board": data["board"],
            "ownership_verified": False, "recipient_authorized": False, "auto_import": False,
        }, ensure_ascii=True))
    except _ERR:
        return None


def durable_audit_receipt(operation, args, evidence):
    try:
        checked = _validated_evidence(operation, args, evidence)
        return {"provider": PROVIDER, "operation": BOARD_GET, "verified": True,
                "retrieved_at": checked.retrieved_at, "provider_metadata_persisted": False}
    except _ERR:
        return None


def render_miro_receipt(operation, args, evidence, *, profile="friend"):
    if durable_audit_receipt(operation, args, evidence) is not None:
        return "I checked the reviewed Miro board's metadata. Only its temporary title, creation and modification times are shown."
    return None
