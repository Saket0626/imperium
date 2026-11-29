"""Independently admitted Google Tasks create-only capability.

The provider OAuth scope is broader than the one admitted operation. This
module never accepts existing readonly grants, refreshes a token, or offers
other mutations. A local host must supply explicit exact review authority.
"""

from dataclasses import dataclass, field
from datetime import date
from hashlib import sha256
import json
import math
import re
import time
from urllib.parse import quote

import requests

from . import google_tasks_provider as read
from .contracts import Evidence, ProviderError
from .google import IDENTITY_EMAIL, USERINFO_URL, _unique_json_object, _reject_json_constant

NAMESPACE = "google-tasks-create"
PROVIDER = "google-tasks-create"
CREATE = "tasks.task.create"
TASKS_WRITE_SCOPE = "https://www.googleapis.com/auth/tasks"
SCOPES = frozenset({"openid", IDENTITY_EMAIL, TASKS_WRITE_SCOPE})
API = "https://tasks.googleapis.com/tasks/v1"
SOURCE = "Google Tasks accepted creation and independently read exact task ID in admitted list"
MAX_TITLE = 200
MAX_RESPONSE = 65536
MAX_SECONDS = 35.0
_ID = re.compile(r"[a-f0-9]{32}\Z", re.ASCII)
_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}\Z", re.ASCII)
_FIELDS = "kind,id,etag,title,updated,status,due,parent,completed,deleted,hidden,notes,links,assignmentInfo"
_REQUIRED = {"kind", "id", "etag", "title", "updated", "status"}
_OPTIONAL = {"due", "parent", "completed", "deleted", "hidden", "notes", "links", "assignmentInfo"}
CAPABILITIES = {
    CREATE: {
        "description": "Create one exact owner-reviewed top-level task in an independently write-admitted Google Tasks list with literal title and optional date-only scheduled day. No other fields or mutations.",
        "mutation": True,
        "scopes": sorted(SCOPES),
        "parameters": {
            "type": "object",
            "properties": {
                "tasklist_id": read._ID_SCHEMA,
                "title": {"type": "string", "minLength": 1, "maxLength": MAX_TITLE},
                "due_date": {"type": "string", "pattern": "^[0-9]{4}-[0-9]{2}-[0-9]{2}$", "maxLength": 10},
            },
            "required": ["tasklist_id", "title"],
            "additionalProperties": False,
        },
    }
}


def _finite(value):
    return type(value) in (int, float) and abs(value) <= 253402300799 and math.isfinite(value)


def canonical_arguments(operation, args):
    if (
        operation != CREATE
        or type(args) is not dict
        or not {"tasklist_id", "title"} <= set(args)
        or set(args) - {"tasklist_id", "title", "due_date"}
    ):
        raise ProviderError("invalid-arguments")
    try:
        selected = {
            "tasklist_id": read.tasklist_id(args["tasklist_id"], argument=True),
            "title": read._literal(args["title"], MAX_TITLE),
        }
        if "due_date" in args:
            due = args["due_date"]
            if type(due) is not str or not _DATE.fullmatch(due) or date.fromisoformat(due).isoformat() != due:
                raise ValueError()
            selected["due_date"] = due
        return selected
    except (ProviderError, ValueError, UnicodeError, OverflowError):
        raise ProviderError("invalid-arguments") from None


def canonical_body(args):
    value = canonical_arguments(CREATE, args)
    result = {"title": value["title"]}
    if "due_date" in value:
        result["due"] = value["due_date"] + "T00:00:00.000Z"
    return result


def _json(value):
    return json.dumps(
        value, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":")
    ).encode("utf8")


def _digest(value):
    return sha256(_json(value)).hexdigest()


@dataclass(frozen=True)
class GoogleTasksCreateGrant:
    namespace: str
    account_id: str
    subject: str
    revision: int
    account_epoch: int
    scopes: frozenset[str]
    tasklist_ids: tuple[str, ...]
    access_token: str = field(repr=False)
    expires_at: float = 0.0


def _grant_value(grant, selected, now):
    if (
        type(grant) is not GoogleTasksCreateGrant
        or grant.namespace != NAMESPACE
        or not read._matches(grant.account_id, read._ACCOUNT)
        or not read._matches(grant.subject, read._SUBJECT)
        or type(grant.revision) is not int
        or grant.revision <= 0
        or type(grant.account_epoch) is not int
        or grant.account_epoch < 0
        or type(grant.scopes) is not frozenset
        or grant.scopes != SCOPES
        or type(grant.access_token) is not str
        or not 1 <= len(grant.access_token) <= 4096
        or not read._TOKEN.fullmatch(grant.access_token)
        or not _finite(now)
        or not _finite(grant.expires_at)
        or not now < grant.expires_at
        or selected not in read.admitted_ids(grant.tasklist_ids)
    ):
        raise ProviderError("tasks-create-grant-unavailable")
    return grant


@dataclass(frozen=True)
class TaskCreateApproval:
    """A trusted host approval, not authorization inferred from model text."""

    operation_id: str
    account_id: str
    subject: str = field(repr=False)
    revision: int
    admission_epoch: int
    task_epoch: int
    session_id: str = field(repr=False)
    review_id: str = field(repr=False)
    tasklist_id: str = field(repr=False)
    title: str = field(repr=False)
    due_date: str | None = field(repr=False)
    approved_at: float
    expires_at: float

    @property
    def args(self):
        return {"tasklist_id": self.tasklist_id, "title": self.title} | (
            {"due_date": self.due_date} if self.due_date is not None else {}
        )

    def binding(self):
        return {
            "namespace": NAMESPACE,
            "operation": CREATE,
            "operation_id": self.operation_id,
            "account_id": self.account_id,
            "subject": self.subject,
            "revision": self.revision,
            "admission_epoch": self.admission_epoch,
            "task_epoch": self.task_epoch,
            "session_id": self.session_id,
            "review_id": self.review_id,
            "args": self.args,
            "approved_at": self.approved_at,
            "expires_at": self.expires_at,
        }

    @property
    def digest(self):
        return _digest(self.binding())


def approve(grant, operation_id, args, *, task_epoch, session_id, review_id, owner_confirmed, now):
    """Host-only result of its exact reviewed owner confirmation screen."""
    selected = canonical_arguments(CREATE, args)
    _grant_value(grant, selected["tasklist_id"], now)
    if (
        owner_confirmed is not True
        or any(type(v) is not str or not _ID.fullmatch(v) for v in (operation_id, session_id, review_id))
        or type(task_epoch) is not int
        or task_epoch < 0
    ):
        raise ProviderError("tasks-create-exact-approval-required")
    return TaskCreateApproval(
        operation_id,
        grant.account_id,
        grant.subject,
        grant.revision,
        grant.account_epoch,
        task_epoch,
        session_id,
        review_id,
        selected["tasklist_id"],
        selected["title"],
        selected.get("due_date"),
        now,
        min(now + 120, grant.expires_at),
    )


def _approval(approval, grant, args, operation_id, now, *, recovery=False):
    selected = canonical_arguments(CREATE, args)
    if (
        type(approval) is not TaskCreateApproval
        or any(
            type(v) is not str or not _ID.fullmatch(v)
            for v in (approval.operation_id, approval.session_id, approval.review_id)
        )
        or approval.operation_id != operation_id
        or approval.args != selected
        or approval.account_id != grant.account_id
        or approval.subject != grant.subject
        or type(approval.revision) is not int
        or approval.revision != grant.revision
        or type(approval.admission_epoch) is not int
        or approval.admission_epoch != grant.account_epoch
        or type(approval.task_epoch) is not int
        or approval.task_epoch < 0
        or not _finite(approval.approved_at)
        or not _finite(approval.expires_at)
        or not approval.approved_at < approval.expires_at <= approval.approved_at + 120
        or not _finite(now)
        or now < approval.approved_at
        or (not recovery and now >= approval.expires_at)
    ):
        raise ProviderError("tasks-create-approval-changed")
    return approval


def _task_id(value):
    if type(value) is not dict or value.get("kind") != "tasks#task":
        raise ProviderError("tasks-create-response-invalid")
    return read.tasklist_id(value.get("id"))


def _verify_task(value, task_id, args):
    if (
        _task_id(value) != task_id
        or not _REQUIRED <= set(value)
        or set(value) - _REQUIRED - _OPTIONAL
        or value["title"] != args["title"]
        or value["status"] != "needsAction"
        or any(value.get(key) is not None for key in ("parent", "completed", "assignmentInfo"))
        or any(value[key] is not False for key in ("deleted", "hidden") if key in value)
        or value.get("notes") not in (None, "")
        or value.get("links") not in (None, [])
    ):
        raise ProviderError("tasks-create-verification-mismatch")
    due = read._timestamp(value["due"])[:10] if "due" in value else None
    if due != args.get("due_date"):
        raise ProviderError("tasks-create-verification-mismatch")
    return {
        "task_id": task_id,
        "etag": read._literal(value["etag"], 256),
        "updated_at": read._timestamp(value["updated"]),
        "title": args["title"],
        "due_date": due,
        "status": "needsAction",
    }


class GoogleTasksCreateConnector:
    """One exact insert, durable acceptance, read-only reconciliation."""

    def __init__(
        self,
        account_id,
        subject,
        revision,
        account_epoch,
        load_grant,
        journal,
        *,
        clock=time.time,
        monotonic=time.monotonic,
    ):
        self.account_id, self.subject, self.revision, self.account_epoch = (
            account_id,
            subject,
            revision,
            account_epoch,
        )
        self._load, self._journal, self._clock, self._mono = load_grant, journal, clock, monotonic
        self._closed = False

    def close(self):
        self._closed = True

    def _duration(self, deadline):
        remaining = deadline - self._mono()
        if not _finite(remaining) or remaining <= 0:
            raise ProviderError("tasks-create-deadline")
        return remaining

    def _checkpoint(self, args, approval, authorized, deadline, expected=None, *, recovery=False):
        self._duration(deadline)
        try:
            valid = not self._closed and authorized() is True
            grant = self._load(self.account_id) if valid else None
        except Exception:
            raise ProviderError("tasks-create-grant-unavailable") from None
        if not valid:
            raise ProviderError("permission-revoked")
        grant = _grant_value(grant, args["tasklist_id"], self._clock())
        if (
            grant.account_id != self.account_id
            or grant.subject != self.subject
            or grant.revision != self.revision
            or grant.account_epoch != self.account_epoch
            or expected is not None
            and expected != grant
        ):
            raise ProviderError("tasks-create-grant-changed")
        _approval(approval, grant, args, approval.operation_id, self._clock(), recovery=recovery)
        try:
            if self._closed or authorized() is not True:
                raise ProviderError("permission-revoked")
        except ProviderError:
            raise
        except Exception:
            raise ProviderError("permission-revoked") from None
        return grant

    def _request(self, kind, args, approved, grant, authorized, deadline, *, task_id=None, recovery=False):
        self._checkpoint(args, approved, authorized, deadline, grant, recovery=recovery)
        list_id = quote(args["tasklist_id"], safe="")
        path = API + "/lists/" + list_id + "/tasks"
        params = {"fields": _FIELDS}
        method = "GET"
        kwargs = {}
        if kind == "identity":
            url, params = USERINFO_URL, {}
        elif kind == "list":
            url, params = API + "/users/@me/lists/" + list_id, {"fields": read.METADATA_FIELDS}
        elif kind == "insert" and task_id is None and not recovery:
            url, method = path, "POST"
            kwargs = {"json": canonical_body(args)}
        elif kind == "task" and task_id is not None:
            url = path + "/" + quote(read.tasklist_id(task_id), safe="")
        else:
            raise ProviderError("tasks-create-unsupported-request")
        response = None
        try:
            remaining = self._duration(deadline)
            with requests.Session() as session:
                session.trust_env = False
                session.auth = None
                session.proxies.clear()
                session.cert = None
                session.verify = True
                response = session.request(
                    method,
                    url,
                    params=params,
                    headers={
                        "Authorization": "Bearer " + grant.access_token,
                        "Accept": "application/json",
                        "Accept-Encoding": "identity",
                    },
                    timeout=(min(5, remaining), min(10, remaining)),
                    stream=True,
                    allow_redirects=False,
                    **kwargs,
                )
                if response.status_code not in ((200, 201) if method == "POST" else (200,)):
                    raise ProviderError("tasks-create-http-error")
                if response.headers.get("Content-Type", "").split(";", 1)[
                    0
                ].strip().lower() != "application/json" or response.headers.get("Content-Encoding") not in (
                    None,
                    "identity",
                ):
                    raise ProviderError("tasks-create-response-invalid")
                size, chunks = 0, []
                for chunk in response.iter_content(16384):
                    self._duration(deadline)
                    # After dispatch preserve any authentic returned task ID
                    # even if local authorization was revoked meanwhile.
                    if method != "POST":
                        self._checkpoint(args, approved, authorized, deadline, grant, recovery=recovery)
                    size += len(chunk)
                    if size > MAX_RESPONSE:
                        raise ProviderError("tasks-create-response-limit")
                    chunks.append(chunk)
                value = json.loads(
                    b"".join(chunks).decode("utf8"),
                    object_pairs_hook=_unique_json_object,
                    parse_constant=_reject_json_constant,
                )
                if type(value) is not dict:
                    raise ProviderError("tasks-create-response-invalid")
        except ProviderError:
            raise
        except requests.RequestException:
            raise ProviderError("tasks-create-network-error") from None
        except (ValueError, UnicodeError, RecursionError, TypeError, AttributeError, OverflowError):
            raise ProviderError("tasks-create-response-invalid") from None
        finally:
            if response is not None:
                try:
                    response.close()
                except Exception:
                    pass
        if method != "POST":
            self._checkpoint(args, approved, authorized, deadline, grant, recovery=recovery)
        return value

    def _identity_list(self, args, approved, grant, authorized, deadline, *, recovery=False):
        value = self._request("identity", args, approved, grant, authorized, deadline, recovery=recovery)
        if value.get("sub") != grant.subject or value.get("email_verified") is not True:
            raise ProviderError("tasks-create-identity-mismatch")
        read._metadata(
            self._request("list", args, approved, grant, authorized, deadline, recovery=recovery),
            args["tasklist_id"],
        )

    def _verified(self, args, approval, grant, authorized, deadline, task_id, *, recovery=False):
        checked = _verify_task(
            self._request(
                "task", args, approval, grant, authorized, deadline, task_id=task_id, recovery=recovery
            ),
            task_id,
            args,
        )
        self._identity_list(args, approval, grant, authorized, deadline, recovery=recovery)
        self._checkpoint(args, approval, authorized, deadline, grant, recovery=recovery)
        now = read._utc(self._clock())
        evidence = Evidence(
            PROVIDER,
            CREATE,
            task_id,
            now,
            {
                "source": SOURCE,
                "tasklist_id": args["tasklist_id"],
                "task": checked,
                "account_id": grant.account_id,
                "google_subject": grant.subject,
                "grant_namespace": NAMESPACE,
                "connection_revision": grant.revision,
                "admission_epoch": grant.account_epoch,
                "task_epoch": approval.task_epoch,
                "operation_id": approval.operation_id,
                "approval_digest": approval.digest,
                "provider_accepted": True,
                "externally_verified": True,
                "reconciliation": recovery,
            },
        )

        self._journal.verified(approval, task_id, now, _digest(evidence.as_dict()))
        self._checkpoint(args, approval, authorized, deadline, grant, recovery=recovery)
        return evidence

    def execute(self, operation, args, operation_id, authorized, *, approval, before_insert=None):
        selected = canonical_arguments(operation, args)
        if type(approval) is not TaskCreateApproval or approval.operation_id != operation_id:
            raise ProviderError("tasks-create-exact-approval-required")
        deadline = self._mono() + MAX_SECONDS
        grant = self._checkpoint(selected, approval, authorized, deadline)
        self._journal.prepare(approval)
        try:
            self._identity_list(selected, approval, grant, authorized, deadline)
            self._checkpoint(selected, approval, authorized, deadline, grant)
        except ProviderError:
            self._journal.not_dispatched(approval)
            raise
        self._journal.issuing(approval)
        try:
            # Verify again after durable issuing; an early cancellation here
            # provides exact local no-dispatch proof.
            self._checkpoint(selected, approval, authorized, deadline, grant)
            # The primary broker must durably enter its own issuing state
            # before the adapter can cross the network write boundary.
            if before_insert is not None:
                if not callable(before_insert) or before_insert() is not True:
                    raise ProviderError("tasks-create-broker-reservation-refused")
            self._checkpoint(selected, approval, authorized, deadline, grant)
        except ProviderError:
            self._journal.not_dispatched(approval, issuing=True)
            raise
        try:
            result = self._request("insert", selected, approval, grant, authorized, deadline)
            task_id = _task_id(result)
            # Durable ID before verification; never retry this operation.
            self._journal.accepted(approval, task_id)
        except ProviderError:
            # Never overwrite a durable known ID with a generic failure. If
            # recording itself fails, leave issuing/erased as non-replayable.
            try:
                state = self._journal.status(approval)
                if state is not None and state["state"] == "accepted":
                    raise ProviderError("tasks-create-accepted-unverified", uncertain=True)
                if state is not None and state["state"] == "issuing":
                    self._journal.uncertain(approval)
            except ProviderError as error:
                if error.code == "tasks-create-accepted-unverified":
                    raise
            raise ProviderError("tasks-create-uncertain", uncertain=True) from None
        try:
            _verify_task(result, task_id, selected)
            return self._verified(selected, approval, grant, authorized, deadline, task_id)
        except ProviderError:
            raise ProviderError("tasks-create-accepted-unverified", uncertain=True) from None

    def reconcile(self, operation, args, operation_id, authorized, *, approval, read_only_reviewed):
        """No POST, even for an unresolved issuing state. Fresh host authority."""
        selected = canonical_arguments(operation, args)
        if (
            read_only_reviewed is not True
            or type(approval) is not TaskCreateApproval
            or approval.operation_id != operation_id
        ):
            raise ProviderError("tasks-create-reconciliation-review-required")
        deadline = self._mono() + MAX_SECONDS
        grant = self._checkpoint(selected, approval, authorized, deadline, recovery=True)
        state = self._journal.status(approval)
        if state is None or state["state"] not in ("accepted", "verified") or not state.get("task_id"):
            raise ProviderError("tasks-create-uncertain", uncertain=True)
        try:
            self._identity_list(selected, approval, grant, authorized, deadline, recovery=True)
            return self._verified(
                selected, approval, grant, authorized, deadline, state["task_id"], recovery=True
            )
        except ProviderError:
            raise ProviderError("tasks-create-accepted-unverified", uncertain=True) from None


def receipt_matches(grant, approval, evidence, journal, *, now=None):
    """Validate the exact current grant and durable verified operation boundary.

    The host still must enforce its current session/task epoch and permission
    before presenting the receipt. Evidence alone cannot create proof.
    """
    try:
        if type(approval) is not TaskCreateApproval:
            raise ValueError()
        now = time.time() if now is None else now
        _grant_value(grant, approval.tasklist_id, now)
        _approval(approval, grant, approval.args, approval.operation_id, now, recovery=True)
        if type(evidence) is dict:
            if set(evidence) != {"provider", "operation", "external_id", "retrieved_at", "data", "verified"}:
                raise ValueError()
            evidence = Evidence(**evidence)
        if (
            type(evidence) is not Evidence
            or evidence.provider != PROVIDER
            or evidence.operation != CREATE
            or evidence.verified is not True
        ):
            raise ValueError()
        task_id = read.tasklist_id(evidence.external_id)
        read._timestamp(evidence.retrieved_at)
        state = journal.status(approval)
        data = evidence.data
        if (
            not state
            or state["state"] != "verified"
            or state["task_id"] != task_id
            or state["receipt_digest"] != _digest(evidence.as_dict())
            or state["last_verified_at"] != evidence.retrieved_at
            or type(data) is not dict
            or set(data)
            != {
                "source",
                "tasklist_id",
                "task",
                "account_id",
                "google_subject",
                "grant_namespace",
                "connection_revision",
                "admission_epoch",
                "task_epoch",
                "operation_id",
                "approval_digest",
                "provider_accepted",
                "externally_verified",
                "reconciliation",
            }
            or data["source"] != SOURCE
            or data["tasklist_id"] != approval.tasklist_id
            or data["account_id"] != grant.account_id
            or data["google_subject"] != grant.subject
            or data["grant_namespace"] != NAMESPACE
            or type(data["connection_revision"]) is not int
            or data["connection_revision"] != grant.revision
            or type(data["admission_epoch"]) is not int
            or data["admission_epoch"] != grant.account_epoch
            or type(data["task_epoch"]) is not int
            or data["task_epoch"] != approval.task_epoch
            or data["operation_id"] != approval.operation_id
            or data["approval_digest"] != approval.digest
            or data["provider_accepted"] is not True
            or data["externally_verified"] is not True
            or type(data["reconciliation"]) is not bool
        ):
            raise ValueError()
        task = data["task"]
        if (
            type(task) is not dict
            or set(task) != {"task_id", "etag", "updated_at", "title", "due_date", "status"}
            or task["task_id"] != task_id
            or task["title"] != approval.title
            or task["due_date"] != approval.due_date
            or task["status"] != "needsAction"
        ):
            raise ValueError()
        read._literal(task["etag"], 256)
        read._timestamp(task["updated_at"])
        return True
    except (ProviderError, ValueError, TypeError, KeyError, AttributeError, OverflowError, RecursionError):
        return False


def render_tasks_create_receipt(grant, approval, evidence, journal, *, now=None, profile="friend"):
    if not receipt_matches(grant, approval, evidence, journal, now=now):
        return None
    wording = {
        "butler": "I've created the Google task and confirmed it in your selected list.",
        "robotic": "Google task created and verified in the selected list.",
        "friend": "I created the task and checked it in Google Tasks.",
    }
    first = wording.get(profile, wording["friend"])
    if approval.due_date is None:
        return first + " No due date was set."
    due = date.fromisoformat(approval.due_date)
    months = (
        "January",
        "February",
        "March",
        "April",
        "May",
        "June",
        "July",
        "August",
        "September",
        "October",
        "November",
        "December",
    )
    return first + f" Due {months[due.month - 1]} {due.day}, {due.year} (date only)."
