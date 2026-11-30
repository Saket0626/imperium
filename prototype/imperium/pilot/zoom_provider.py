"""Zoom REST exact self-authorized first page of upcoming hosted meeting metadata."""
from dataclasses import dataclass, field
from datetime import datetime
from hashlib import sha256
import json
import math
import re
import time
import unicodedata

import requests

from .contracts import Evidence, ProviderError
from .google import _schema, _string, _validate, _unique_json_object, _reject_json_constant
from .google_forms_provider import _proof, _utc, _timestamp


NAMESPACE = "zoom-read"
PROVIDER = "zoom"
API = "https://api.zoom.us/v2"
MEETINGS_LIST = "zoom.meetings.list"
SCOPES = frozenset({"user:read:user", "meeting:read:list_meetings"})
SOURCE = "authenticated Zoom REST v2 user-managed exact self hosted upcoming meeting first page"
RETENTION = "transient-only"
MAX_RESULTS = 10
MAX_RESPONSE = 262144
MAX_SECONDS = 30.0
MAX_TOKEN = 4096
MAX_ACCESS_SECONDS = 3600
_ACCOUNT = re.compile(r"[A-Za-z0-9_-]{1,128}\Z", re.ASCII)
_ID_PATTERN = r"[A-Za-z0-9_-]{4,128}"
_ID = re.compile(_ID_PATTERN + r"\Z", re.ASCII)
_TOKEN = re.compile(r"[A-Za-z0-9._~+/-]{8,4096}={0,2}\Z", re.ASCII)
_ERR = (ProviderError, ValueError, KeyError, TypeError, AttributeError, OverflowError, UnicodeError)
CAPABILITIES = {
    MEETINGS_LIST: {
        "description": "Read a bounded first page of one's own upcoming hosted Zoom scheduled meetings, only future single-meeting topic, start and duration. No meeting detail, invitations, join links in output, passcodes, participants, recordings or writes.",
        "mutation": False,
        "scopes": sorted(SCOPES),
        "parameters": _schema({
            "user_id": _string(128, pattern="^" + _ID_PATTERN + "$"),
            "max_results": {"type": "integer", "minimum": 1, "maximum": MAX_RESULTS},
        }, ["user_id", "max_results"]),
    }
}


def zoom_id(value, *, argument=False):
    if (type(value) is not str or not _ID.fullmatch(value)
        or value.casefold() in {"self", "default", "users", "current", "admin", "owner"}):
        raise ProviderError("invalid-arguments" if argument else "zoom-identity-invalid")
    return value


def canonical_arguments(operation, args):
    if operation != MEETINGS_LIST:
        raise ProviderError("unsupported-capability")
    _validate(args, CAPABILITIES[operation]["parameters"])
    count = args["max_results"]
    if type(count) is not int or not 1 <= count <= MAX_RESULTS:
        raise ProviderError("invalid-arguments")
    return {"user_id": zoom_id(args["user_id"], argument=True), "max_results": count}


def admitted_targets(subject, targets):
    if type(targets) is not tuple or len(targets) != 1 or zoom_id(subject) != targets[0]:
        raise ProviderError("zoom-admission-invalid")
    return targets


@dataclass(frozen=True)
class ZoomGrant:
    namespace: str
    account_id: str
    subject: str
    zoom_account_id: str
    revision: int
    account_epoch: int
    scopes: frozenset[str]
    targets: tuple[str, ...]
    access_token: str = field(repr=False)
    expires_at: float = 0.0


def _admitted(grant, selected):
    return selected["user_id"] in admitted_targets(grant.subject, grant.targets)


def _preview(value):
    if (type(value) is not str or len(value.encode("utf-8")) > 32768
        or any(unicodedata.category(ch).startswith("C") and ch not in "\u200c\u200d\t\r\n" for ch in value)):
        raise ProviderError("zoom-response-invalid")
    text = " ".join(value.split())
    # A user-entered topic might itself contain a copied join link. Do not
    # present link/credential-like literals, even in this only allowed field.
    if re.search(r"(?i)\b(?:passcode|password|pwd)\s*[:=]", text):
        return "(Meeting topic withheld)"
    text = re.sub(r"(?i)(?:https?://|www\.|\bzoom\.us/)\S+", "[link hidden]", text)
    return text[:240].rstrip() or "(Untitled meeting)"


def _start_stamp(value):
    if (type(value) is not str or len(value) > 40
        or not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,9})?(?:Z|\+00:00)", value)):
        raise ProviderError("zoom-response-invalid")
    _timestamp(value)
    return value, datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()


def _identity_check(value, subject, tenant):
    # User-managed OAuth addresses only me. Check both account pins and
    # actual Basic (1) or Licensed (2) active user status.
    if (type(value) is not dict or value.get("id") != subject or value.get("account_id") != tenant
        or type(value.get("type")) is not int or value["type"] not in (1, 2)
        or value.get("status") != "active"):
        raise ProviderError("zoom-identity-or-entitlement-mismatch")
    return value["type"]


def _meeting_page(value, selected, retrieved_epoch):
    required = {"meetings", "next_page_token", "page_size"}
    permitted = required | {"page_count", "page_number", "total_records"}
    if (type(value) is not dict or not required <= set(value) or set(value) - permitted
        or type(value["page_size"]) is not int or not 0 <= value["page_size"] <= selected["max_results"]
        or value.get("page_number", 1) != 1
        or type(value["meetings"]) is not list or len(value["meetings"]) > value["page_size"]
        or type(value["next_page_token"]) is not str or len(value["next_page_token"]) > 4096
        or (value["page_size"] == 0 and bool(value["next_page_token"]))):
        raise ProviderError("zoom-response-invalid")
    for key in ("page_count", "total_records", "page_number"):
        if key in value and (type(value[key]) is not int or not 0 <= value[key] <= 2**31-1):
            raise ProviderError("zoom-response-invalid")
    permitted_row = {"agenda", "created_at", "duration", "host_id", "id", "join_url", "pmi",
                     "start_time", "timezone", "topic", "type", "uuid"}
    seen, rows, omitted = set(), [], 0
    for meeting in value["meetings"]:
        if (type(meeting) is not dict or set(meeting) - permitted_row
            or meeting.get("host_id") != selected["user_id"]):
            raise ProviderError("zoom-meeting-host-or-shape-mismatch")
        identifier, kind = meeting.get("id"), meeting.get("type")
        if (type(identifier) is not int or not 1 <= identifier <= 2**63-1 or identifier in seen
            or type(kind) is not int or kind not in (2, 3, 8)):
            raise ProviderError("zoom-response-invalid")
        seen.add(identifier)
        # The provider's upcoming filter includes live meetings. Do not
        # infer recurrence, live status, or personal-room availability.
        if kind != 2 or meeting.get("pmi") not in (None, ""):
            omitted += 1
            continue
        stamp, start = _start_stamp(meeting.get("start_time"))
        if start <= retrieved_epoch:
            omitted += 1
            continue
        duration = meeting.get("duration")
        if type(duration) is not int or not 1 <= duration <= 1440:
            raise ProviderError("zoom-response-invalid")
        rows.append({"topic": _preview(meeting.get("topic")), "start_at": stamp, "duration_minutes": duration})
    return {"rows": rows, "omitted_count": omitted, "more_available": bool(value["next_page_token"]),
            "coverage": "bounded-first-page-future-single-hosted-meetings"}


class ZoomConnector:
    """Fixed Zoom REST metadata reads, explicitly retained only in a transient host."""

    def __init__(
        self,
        account_id,
        subject,
        zoom_account_id,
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
            raise ProviderError("zoom-transient-host-required")
        if (
            type(account_id) is not str
            or not _ACCOUNT.fullmatch(account_id)
            or zoom_id(subject) != subject
            or zoom_id(zoom_account_id) != zoom_account_id
            or type(revision) is not int
            or revision <= 0
            or type(account_epoch) is not int
            or account_epoch < 0
            or not all(callable(value) for value in (load_grant, clock, monotonic))
        ):
            raise ProviderError("zoom-connection-invalid")
        self.account_id, self.subject, self.zoom_account_id = account_id, subject, zoom_account_id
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
            raise ProviderError("zoom-read-deadline")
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
            raise ProviderError("zoom-connection-unavailable") from None
        if (
            type(grant) is not ZoomGrant
            or grant.namespace != NAMESPACE
            or grant.account_id != self.account_id
            or grant.subject != self.subject
            or grant.zoom_account_id != self.zoom_account_id
            or type(grant.revision) is not int
            or grant.revision != self.revision
            or type(grant.account_epoch) is not int
            or grant.account_epoch != self.account_epoch
            or (expected is not None and grant != expected)
        ):
            raise ProviderError("zoom-connection-changed")
        if type(grant.scopes) is not frozenset or grant.scopes != SCOPES:
            raise ProviderError("zoom-scope-missing-or-unapproved")
        if not _admitted(grant, selected):
            raise ProviderError("zoom-target-not-admitted")
        if (
            type(grant.access_token) is not str
            or not 8 <= len(grant.access_token) <= MAX_TOKEN
            or not _TOKEN.fullmatch(grant.access_token)
        ):
            raise ProviderError("zoom-credential-invalid")
        now = self._clock()
        if (
            type(now) not in (int, float)
            or not math.isfinite(now)
            or type(grant.expires_at) not in (int, float)
            or not now < grant.expires_at <= now + MAX_ACCESS_SECONDS
            or not math.isfinite(grant.expires_at)
        ):
            raise ProviderError("zoom-reconnect-required")
        if not allowed():
            raise ProviderError("permission-revoked")
        return grant, self._remaining(deadline)

    def _get(self, kind, selected, grant, authorized, deadline, *, limit=None):
        _, remaining = self._checkpoint(selected, authorized, deadline, grant)
        if kind == "identity" and limit is None:
            url, params = API + "/users/me", {}
        elif kind == "page" and limit is None:
            url, params = API + "/users/me/meetings", {"type": "upcoming", "page_size": selected["max_results"]}
        else:
            raise ProviderError("zoom-unsupported-read")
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
                        401: "zoom-reconnect-required",
                        403: "zoom-access-denied",
                        404: "zoom-resource-unavailable",
                        410: "zoom-resource-unavailable",
                        429: "zoom-rate-limited",
                    }.get(status, "zoom-http-error")
                    if type(status) is int
                    else "zoom-http-error"
                )
                raise ProviderError(code)
            if response.headers.get("Content-Type", "").split(";", 1)[
                0
            ].strip().lower() != "application/json" or response.headers.get("Content-Encoding") not in (
                None,
                "identity",
            ):
                raise ProviderError("zoom-response-invalid")
            chunks, size = [], 0
            for chunk in response.iter_content(16384):
                self._checkpoint(selected, authorized, deadline, grant)
                if type(chunk) is not bytes:
                    raise ProviderError("zoom-response-invalid")
                size += len(chunk)
                if size > MAX_RESPONSE:
                    raise ProviderError("zoom-response-limit")
                chunks.append(chunk)
            raw = b"".join(chunks)
            value = json.loads(
                raw.decode("utf-8"),
                object_pairs_hook=_unique_json_object,
                parse_constant=_reject_json_constant,
            )
            if type(value) is not dict or "error" in value:
                raise ProviderError("zoom-response-invalid")
            proof = {"sha256": sha256(raw).hexdigest(), "retrieved_at": _utc(self._clock())}
        except requests.RequestException:
            raise ProviderError("zoom-network-error") from None
        except (ValueError, TypeError, AttributeError, UnicodeError, RecursionError, OverflowError):
            raise ProviderError("zoom-response-invalid") from None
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
        plan = _identity_check(value, grant.subject, grant.zoom_account_id)
        return plan, proof

    def execute(self, operation, args, operation_id, authorized):
        selected = canonical_arguments(operation, args)
        deadline = self._monotonic() + MAX_SECONDS
        grant, _ = self._checkpoint(selected, authorized, deadline)
        entitlement, before = self._identity(selected, grant, authorized, deadline)
        raw, page_read = self._get("page", selected, grant, authorized, deadline)
        try:
            page = _meeting_page(raw, selected, self._clock())
        except ProviderError:
            raise
        except _ERR:
            raise ProviderError("zoom-response-invalid") from None
        del raw
        after_entitlement, after = self._identity(selected, grant, authorized, deadline)
        if after_entitlement != entitlement:
            raise ProviderError("zoom-entitlement-changed")
        self._checkpoint(selected, authorized, deadline, grant)
        retrieved_at = _utc(self._clock())
        _, completion_epoch = _start_stamp(retrieved_at)
        still_future = [row for row in page["rows"] if _start_stamp(row["start_at"])[1] > completion_epoch]
        page["omitted_count"] += len(page["rows"]) - len(still_future)
        page["rows"] = still_future
        data = {
            **selected, "page": page, "account_id": self.account_id, "zoom_subject": self.subject,
            "zoom_account_id": self.zoom_account_id, "grant_namespace": NAMESPACE,
            "connection_revision": self.revision, "admission_epoch": self.account_epoch,
            "account_epoch": self.account_epoch, "source": SOURCE, "metadata_retention": RETENTION,
            "untrusted_content": True, "identity_before": before, "identity_after": after,
            "page_response": page_read, "ownership_verified": False, "recipient_authorized": False,
            "auto_import": False,
        }
        _receipt_counts(operation, selected, data)
        return Evidence(PROVIDER, operation, selected["user_id"], retrieved_at, data)


def _receipt_counts(operation, args, data):
    selected = canonical_arguments(operation, args)
    proofs = {"identity_before", "identity_after", "page_response"}
    required = set(selected) | proofs | {
        "page", "account_id", "zoom_subject", "zoom_account_id", "grant_namespace", "connection_revision",
        "admission_epoch", "account_epoch", "source", "metadata_retention", "untrusted_content",
        "ownership_verified", "recipient_authorized", "auto_import",
    }
    if (type(data) is not dict or not required <= set(data) or set(data) - required - {"task_epoch"}
        or ("task_epoch" in data and (type(data["task_epoch"]) is not int or data["task_epoch"] < 0))
        or canonical_arguments(operation, {k:data[k] for k in selected}) != selected
        or type(data["account_id"]) is not str or not _ACCOUNT.fullmatch(data["account_id"])
        or zoom_id(data["zoom_subject"]) != selected["user_id"]
        or zoom_id(data["zoom_account_id"]) != data["zoom_account_id"]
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
    page = data["page"]
    if (type(page) is not dict or set(page) != {"rows", "omitted_count", "more_available", "coverage"}
        or type(page["more_available"]) is not bool or page["coverage"] != "bounded-first-page-future-single-hosted-meetings"
        or type(page["rows"]) is not list or type(page["omitted_count"]) is not int
        or not 0 <= page["omitted_count"] <= selected["max_results"]
        or len(page["rows"]) + page["omitted_count"] > selected["max_results"]):
        raise ValueError()
    for row in page["rows"]:
        if (type(row) is not dict or set(row) != {"topic", "start_at", "duration_minutes"}
            or _preview(row["topic"]) != row["topic"] or type(row["duration_minutes"]) is not int
            or not 1 <= row["duration_minutes"] <= 1440):
            raise ValueError()
        _start_stamp(row["start_at"])
    return len(page["rows"]), page["omitted_count"]


def _validated_evidence(operation, args, evidence):
    if type(evidence) is dict:
        evidence = Evidence(**evidence)
    if (type(evidence) is not Evidence or evidence.provider != PROVIDER or evidence.operation != operation
        or evidence.external_id != canonical_arguments(operation, args)["user_id"] or evidence.verified is not True):
        raise ValueError()
    _, retrieved_epoch = _start_stamp(evidence.retrieved_at)
    _receipt_counts(operation, args, evidence.data)
    if any(_start_stamp(row["start_at"])[1] <= retrieved_epoch for row in evidence.data["page"]["rows"]):
        raise ValueError()
    return evidence


def transient_display(operation, args, evidence):
    try:
        data = _validated_evidence(operation, args, evidence).data
        return json.loads(json.dumps({
            "metadata_retention": RETENTION, "page": data["page"],
            "ownership_verified": False, "recipient_authorized": False, "auto_import": False,
        }, ensure_ascii=True))
    except _ERR:
        return None


def durable_audit_receipt(operation, args, evidence):
    try:
        checked = _validated_evidence(operation, args, evidence)
        return {"provider": PROVIDER, "operation": MEETINGS_LIST, "verified": True,
                "retrieved_at": checked.retrieved_at, "provider_metadata_persisted": False}
    except _ERR:
        return None


def render_zoom_receipt(operation, args, evidence, *, profile="friend"):
    if durable_audit_receipt(operation, args, evidence) is not None:
        return "I checked one reviewed page of your hosted Zoom meetings. The temporary result shows future single-meeting metadata, not a complete schedule."
    return None
