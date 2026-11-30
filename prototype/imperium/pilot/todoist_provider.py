"""Todoist v1: a read-only, explicitly pinned personal project task page."""
from dataclasses import dataclass, field
from hashlib import sha256
from datetime import date
import json
import math
import re
import time
from urllib.parse import quote

import requests

from .contracts import Evidence, ProviderError
from .google import _schema, _string, _validate, _unique_json_object, _reject_json_constant
from .google_forms_provider import _proof, _utc, _timestamp

NAMESPACE = "todoist-read"
PROVIDER = "todoist"
API = "https://api.todoist.com/api/v1"
TASKS_LIST = "todoist.tasks.list"
SCOPES = frozenset({"data:read"})
SOURCE = "authenticated Todoist API v1 exact independently admitted personal project; bounded active tasks first page"
RETENTION = "transient-only"
MAX_TARGETS = 20
MAX_RESULTS = 10
MAX_RESPONSE = 262144
MAX_SECONDS = 45.0
MAX_TOKEN = 4096
MAX_ACCESS_SECONDS = 86400
_ACCOUNT = re.compile(r"[A-Za-z0-9_-]{1,128}\Z", re.ASCII)
_ID_PATTERN = r"[A-Za-z0-9]{1,64}"
_ID = re.compile(_ID_PATTERN + r"\Z", re.ASCII)
_TOKEN = re.compile(r"[A-Za-z0-9._~+/-]{8,4096}={0,2}\Z", re.ASCII)
_ERR = (ProviderError, ValueError, KeyError, TypeError, AttributeError, OverflowError)
CAPABILITIES = {
    TASKS_LIST: {
        "description": "Read one bounded first page of active tasks from one exact admitted private personal Todoist project. No shared/workspace projects, completed tasks, descriptions, comments, attachments, inventory, continuation or writes.",
        "mutation": False,
        "scopes": sorted(SCOPES),
        "parameters": _schema({
            "project_id": _string(64, pattern="^" + _ID_PATTERN + "$"),
            "max_results": {"type": "integer", "minimum": 1, "maximum": MAX_RESULTS},
        }, ["project_id", "max_results"]),
    }
}


def todoist_id(value, *, argument=False):
    if type(value) is not str or not _ID.fullmatch(value):
        raise ProviderError("invalid-arguments" if argument else "todoist-identity-invalid")
    return value


def canonical_arguments(operation, args):
    if operation != TASKS_LIST:
        raise ProviderError("unsupported-capability")
    _validate(args, CAPABILITIES[operation]["parameters"])
    count = args["max_results"]
    if type(count) is not int or not 1 <= count <= MAX_RESULTS:
        raise ProviderError("invalid-arguments")
    return {"project_id": todoist_id(args["project_id"], argument=True), "max_results": count}


def admitted_targets(targets):
    if type(targets) is not tuple or not 1 <= len(targets) <= MAX_TARGETS:
        raise ProviderError("todoist-admission-invalid")
    result = frozenset(todoist_id(target) for target in targets)
    if len(result) != len(targets):
        raise ProviderError("todoist-admission-invalid")
    return result


@dataclass(frozen=True)
class TodoistGrant:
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
    return selected["project_id"] in admitted_targets(grant.targets)


def _preview(value):
    if type(value) is not str or not value.strip() or len(value.encode("utf-8")) > 32768:
        raise ProviderError("todoist-response-invalid")
    # preserve literal content as an untrusted text preview, not instructions.
    return " ".join(value.split())[:240].rstrip()


def _project(value, project_id, subject):
    if (type(value) is not dict or value.get("id") != project_id
        or value.get("creator_uid") != subject
        or value.get("role") != "admin"
        or any(value.get(k) is not False for k in ("is_archived", "is_deleted", "is_frozen", "is_shared"))
        or value.get("workspace_id") is not None
        or value.get("access") is not None or value.get("parent_id") is not None):
        raise ProviderError("todoist-project-not-private")
    return {"name": _preview(value.get("name"))}


def _task_page(value, selected, subject):
    if type(value) is not dict or set(value) != {"results", "next_cursor"}:
        raise ProviderError("todoist-response-invalid")
    results, cursor = value["results"], value["next_cursor"]
    if (type(results) is not list or len(results) > selected["max_results"]
        or (cursor is not None and (type(cursor) is not str or not 1 <= len(cursor) <= 4096))):
        raise ProviderError("todoist-response-invalid")
    seen, rows = set(), []
    for task in results:
        if (type(task) is not dict or task.get("project_id") != selected["project_id"] or task.get("user_id") != subject
            or task.get("checked") is not False or task.get("is_deleted") is not False):
            raise ProviderError("todoist-task-not-active-or-project-mismatch")
        task_id = todoist_id(task.get("id"))
        priority = task.get("priority")
        if task_id in seen or type(priority) is not int or not 1 <= priority <= 4:
            raise ProviderError("todoist-response-invalid")
        seen.add(task_id)
        # Provider calendar-date only, no inference from a date-time or recurrence expression.
        due = task.get("due")
        day = None
        if due is not None:
            if type(due) is not dict or type(due.get("date")) is not str:
                raise ProviderError("todoist-response-invalid")
            literal = due["date"]
            if re.fullmatch(r"\d{4}-\d{2}-\d{2}", literal):
                day = date.fromisoformat(literal).isoformat()
            else:
                # Do not truncate an instant or reinterpret the provider's zone.
                if not re.fullmatch(r"\d{4}-\d{2}-\d{2}T[^\s]{1,40}", literal):
                    raise ProviderError("todoist-response-invalid")
        rows.append({"title": _preview(task.get("content")), "priority": priority, "due_date": day,
                     "due_precision": "date" if day else ("timed-not-shown" if due is not None else "none")})
    return {"rows": rows, "more_available": cursor is not None, "coverage": "bounded-first-page-unspecified-order"}


class TodoistConnector:
    """Fixed Todoist REST reads, explicitly retained only in a transient host."""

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
            raise ProviderError("todoist-transient-host-required")
        if (
            type(account_id) is not str
            or not _ACCOUNT.fullmatch(account_id)
            or todoist_id(subject) != subject
            or type(revision) is not int
            or revision <= 0
            or type(account_epoch) is not int
            or account_epoch < 0
            or not all(callable(value) for value in (load_grant, clock, monotonic))
        ):
            raise ProviderError("todoist-connection-invalid")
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
            raise ProviderError("todoist-read-deadline")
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
            raise ProviderError("todoist-connection-unavailable") from None
        if (
            type(grant) is not TodoistGrant
            or grant.namespace != NAMESPACE
            or grant.account_id != self.account_id
            or grant.subject != self.subject
            or type(grant.revision) is not int
            or grant.revision != self.revision
            or type(grant.account_epoch) is not int
            or grant.account_epoch != self.account_epoch
            or (expected is not None and grant != expected)
        ):
            raise ProviderError("todoist-connection-changed")
        if type(grant.scopes) is not frozenset or grant.scopes != SCOPES:
            raise ProviderError("todoist-scope-missing-or-unapproved")
        if not _admitted(grant, selected):
            raise ProviderError("todoist-target-not-admitted")
        if (
            type(grant.access_token) is not str
            or not 8 <= len(grant.access_token) <= MAX_TOKEN
            or not _TOKEN.fullmatch(grant.access_token)
        ):
            raise ProviderError("todoist-credential-invalid")
        now = self._clock()
        if (
            type(now) not in (int, float)
            or not math.isfinite(now)
            or type(grant.expires_at) not in (int, float)
            or not now < grant.expires_at <= now + MAX_ACCESS_SECONDS
            or not math.isfinite(grant.expires_at)
        ):
            raise ProviderError("todoist-reconnect-required")
        if not allowed():
            raise ProviderError("permission-revoked")
        return grant, self._remaining(deadline)

    def _get(self, kind, selected, grant, authorized, deadline, *, limit=None):
        _, remaining = self._checkpoint(selected, authorized, deadline, grant)
        if kind == "identity" and limit is None:
            url, params = API + "/user", {}
        elif kind == "project" and limit is None:
            url, params = API + "/projects/" + quote(selected["project_id"], safe=""), {}
        elif kind == "page" and limit is None:
            url, params = API + "/tasks", {"project_id": selected["project_id"], "limit": selected["max_results"]}
        else:
            raise ProviderError("todoist-unsupported-read")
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
                        401: "todoist-reconnect-required",
                        403: "todoist-access-denied",
                        404: "todoist-resource-unavailable",
                        410: "todoist-resource-unavailable",
                        429: "todoist-rate-limited",
                    }.get(status, "todoist-http-error")
                    if type(status) is int
                    else "todoist-http-error"
                )
                raise ProviderError(code)
            if response.headers.get("Content-Type", "").split(";", 1)[
                0
            ].strip().lower() != "application/json" or response.headers.get("Content-Encoding") not in (
                None,
                "identity",
            ):
                raise ProviderError("todoist-response-invalid")
            chunks, size = [], 0
            for chunk in response.iter_content(16384):
                self._checkpoint(selected, authorized, deadline, grant)
                if type(chunk) is not bytes:
                    raise ProviderError("todoist-response-invalid")
                size += len(chunk)
                if size > MAX_RESPONSE:
                    raise ProviderError("todoist-response-limit")
                chunks.append(chunk)
            raw = b"".join(chunks)
            value = json.loads(
                raw.decode("utf-8"),
                object_pairs_hook=_unique_json_object,
                parse_constant=_reject_json_constant,
            )
            if type(value) is not dict or "error" in value:
                raise ProviderError("todoist-response-invalid")
            proof = {"sha256": sha256(raw).hexdigest(), "retrieved_at": _utc(self._clock())}
        except requests.RequestException:
            raise ProviderError("todoist-network-error") from None
        except (ValueError, TypeError, AttributeError, UnicodeError, RecursionError, OverflowError):
            raise ProviderError("todoist-response-invalid") from None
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
        if todoist_id(value.get("id")) != grant.subject:
            raise ProviderError("todoist-identity-mismatch")
        return proof

    def execute(self, operation, args, operation_id, authorized):
        selected = canonical_arguments(operation, args)
        deadline = self._monotonic() + MAX_SECONDS
        grant, _ = self._checkpoint(selected, authorized, deadline)
        before = self._identity(selected, grant, authorized, deadline)
        raw, project_before = self._get("project", selected, grant, authorized, deadline)
        project = _project(raw, selected["project_id"], grant.subject)
        raw, page_read = self._get("page", selected, grant, authorized, deadline)
        try:
            page = _task_page(raw, selected, grant.subject)
        except _ERR:
            raise ProviderError("todoist-response-invalid") from None
        raw, project_after = self._get("project", selected, grant, authorized, deadline)
        if _project(raw, selected["project_id"], grant.subject) != project:
            raise ProviderError("todoist-project-changed")
        after = self._identity(selected, grant, authorized, deadline)
        self._checkpoint(selected, authorized, deadline, grant)
        data = {
            **selected, "page": page, "project": project,
            "account_id": self.account_id, "todoist_subject": self.subject,
            "grant_namespace": NAMESPACE, "connection_revision": self.revision,
            "admission_epoch": self.account_epoch, "account_epoch": self.account_epoch,
            "source": SOURCE, "metadata_retention": RETENTION, "untrusted_content": True,
            "identity_before": before, "identity_after": after,
            "project_before": project_before, "project_after": project_after, "page_response": page_read,
            "ownership_verified": False, "recipient_authorized": False, "auto_import": False,
        }
        _receipt_counts(operation, selected, data)
        return Evidence(PROVIDER, operation, selected["project_id"], _utc(self._clock()), data)


def _receipt_counts(operation, args, data):
    selected = canonical_arguments(operation, args)
    proofs = {"identity_before", "identity_after", "project_before", "project_after", "page_response"}
    required = set(selected) | proofs | {
        "page", "project", "account_id", "todoist_subject", "grant_namespace", "connection_revision",
        "admission_epoch", "account_epoch", "source", "metadata_retention", "untrusted_content",
        "ownership_verified", "recipient_authorized", "auto_import",
    }
    if (type(data) is not dict or not required <= set(data) or set(data) - required - {"task_epoch"}
        or ("task_epoch" in data and (type(data["task_epoch"]) is not int or data["task_epoch"] < 0))
        or canonical_arguments(operation, {k: data[k] for k in selected}) != selected
        or type(data["account_id"]) is not str or not _ACCOUNT.fullmatch(data["account_id"])
        or todoist_id(data["todoist_subject"]) != data["todoist_subject"]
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
    project = data["project"]
    if type(project) is not dict or set(project) != {"name"} or _preview(project["name"]) != project["name"]:
        raise ValueError()
    page = data["page"]
    if (type(page) is not dict or set(page) != {"rows", "more_available", "coverage"}
        or type(page["more_available"]) is not bool or page["coverage"] != "bounded-first-page-unspecified-order"
        or type(page["rows"]) is not list or len(page["rows"]) > selected["max_results"]):
        raise ValueError()
    for row in page["rows"]:
        if (type(row) is not dict or set(row) != {"title", "priority", "due_date", "due_precision"}
            or _preview(row["title"]) != row["title"] or type(row["priority"]) is not int
            or not 1 <= row["priority"] <= 4 or row["due_precision"] not in ("date", "timed-not-shown", "none")
            or (row["due_precision"] == "date" and
                (type(row["due_date"]) is not str or date.fromisoformat(row["due_date"]).isoformat() != row["due_date"]))
            or (row["due_precision"] != "date" and row["due_date"] is not None)):
            raise ValueError()
    return len(page["rows"]), page["more_available"]


def _validated_evidence(operation, args, evidence):
    if type(evidence) is dict:
        evidence = Evidence(**evidence)
    if (type(evidence) is not Evidence or evidence.provider != PROVIDER or evidence.operation != operation
        or evidence.external_id != canonical_arguments(operation, args)["project_id"] or evidence.verified is not True):
        raise ValueError()
    _timestamp(evidence.retrieved_at)
    _receipt_counts(operation, args, evidence.data)
    return evidence


def transient_display(operation, args, evidence):
    try:
        data = _validated_evidence(operation, args, evidence).data
        return json.loads(json.dumps({
            "metadata_retention": RETENTION, "project": data["project"], "page": data["page"],
            "ownership_verified": False, "recipient_authorized": False, "auto_import": False,
        }, ensure_ascii=True))
    except _ERR:
        return None


def durable_audit_receipt(operation, args, evidence):
    try:
        checked = _validated_evidence(operation, args, evidence)
        return {"provider": PROVIDER, "operation": TASKS_LIST, "verified": True,
                "retrieved_at": checked.retrieved_at, "provider_metadata_persisted": False}
    except _ERR:
        return None


def render_todoist_receipt(operation, args, evidence, *, profile="friend"):
    if durable_audit_receipt(operation, args, evidence) is not None:
        return "I checked the reviewed Todoist project's active tasks. The temporary result is a first page, not a full project inventory."
    return None
