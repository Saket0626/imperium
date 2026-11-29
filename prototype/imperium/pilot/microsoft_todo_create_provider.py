"""Independently admitted Microsoft To Do create-only capability.

The provider OAuth scope is broader than the one admitted operation. This
module never accepts existing readonly grants, refreshes a token, or offers
other mutations. A local host must supply explicit exact review authority.
"""

from dataclasses import dataclass, field
from datetime import datetime, timezone
from hashlib import sha256
import json
import math
import re
import time
from urllib.parse import quote

import requests

from . import microsoft_todo_provider as read
from .contracts import Evidence, ProviderError
from .google import _unique_json_object, _reject_json_constant

NAMESPACE = "microsoft-todo-create"
PROVIDER = "microsoft-todo-create"
CREATE = "microsoft.todo.task.create"
TASKS_WRITE_SCOPE = "Tasks.ReadWrite"
SCOPES = frozenset({"User.Read", TASKS_WRITE_SCOPE})
API = read.API
SOURCE = "Microsoft To Do accepted creation and independently read exact task ID in admitted list"
MAX_TITLE = 200
MAX_RESPONSE = 65536
MAX_SECONDS = 35.0
_ID = re.compile(r"[a-f0-9]{32}\Z", re.ASCII)
_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z\Z", re.ASCII)
_FIELDS = "id,title,body,status,isReminderOn,dueDateTime,reminderDateTime,recurrence,categories,hasAttachments,completedDateTime,startDateTime,lastModifiedDateTime"
_REQUIRED = {"id", "title", "status", "isReminderOn", "lastModifiedDateTime"}
_OPTIONAL = set(_FIELDS.split(",")) - _REQUIRED
_ANNOTATIONS = {"@odata.context", "@odata.etag", "@odata.type"}
# POST response may include documented provider-generated defaults; no arbitrary data.
_POST_DEFAULTS = {"importance", "createdDateTime", "bodyLastModifiedDateTime"}
CAPABILITIES = {
    CREATE: {
        "description": "Create one exact owner-reviewed top-level task in an independently write-admitted Microsoft To Do list with literal title and optional exact reviewed UTC due instant. No other fields or mutations.",
        "mutation": True,
        "scopes": sorted(SCOPES),
        "parameters": {
            "type": "object",
            "properties": {
                "list_id": {"type": "string", "minLength": 1, "maxLength": read.MAX_ID},
                "title": {"type": "string", "minLength": 1, "maxLength": MAX_TITLE},
                "due_utc": {
                    "type": "string",
                    "pattern": "^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$",
                    "maxLength": 20,
                },
            },
            "required": ["list_id", "title"],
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
        or not {"list_id", "title"} <= set(args)
        or set(args) - {"list_id", "title", "due_utc"}
    ):
        raise ProviderError("invalid-arguments")
    try:
        selected = {
            "list_id": read.list_id(args["list_id"], argument=True),
            "title": read._text(args["title"], MAX_TITLE),
        }
        if "due_utc" in args:
            due = args["due_utc"]
            if type(due) is not str or not _DATE.fullmatch(due):
                raise ValueError()
            if (
                datetime.strptime(due, "%Y-%m-%dT%H:%M:%SZ")
                .replace(tzinfo=timezone.utc)
                .isoformat()
                .replace("+00:00", "Z")
                != due
            ):
                raise ValueError()
            selected["due_utc"] = due
        return selected
    except (ProviderError, ValueError, UnicodeError, OverflowError):
        raise ProviderError("invalid-arguments") from None


def canonical_body(args):
    value = canonical_arguments(CREATE, args)
    result = {"title": value["title"], "isReminderOn": False}
    if "due_utc" in value:
        result["dueDateTime"] = {"dateTime": value["due_utc"][:-1], "timeZone": "UTC"}
    return result


def _json(value):
    return json.dumps(
        value, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":")
    ).encode("utf8")


def _digest(value):
    return sha256(_json(value)).hexdigest()


@dataclass(frozen=True)
class MicrosoftTodoCreateGrant:
    namespace: str
    account_id: str
    subject: str
    tenant_id: str
    revision: int
    account_epoch: int
    scopes: frozenset[str]
    list_ids: tuple[str, ...]
    access_token: str = field(repr=False)
    expires_at: float = 0.0


def admitted_ids(ids):
    if type(ids) is not tuple or not 1 <= len(ids) <= read.MAX_LISTS:
        raise ProviderError("todo-create-grant-unavailable")
    checked = tuple(read.list_id(identifier, argument=True) for identifier in ids)
    if len(set(checked)) != len(checked):
        raise ProviderError("todo-create-grant-unavailable")
    return frozenset(checked)


def _grant_value(grant, selected, now):
    if (
        type(grant) is not MicrosoftTodoCreateGrant
        or grant.namespace != NAMESPACE
        or type(grant.account_id) is not str
        or not read._ACCOUNT.fullmatch(grant.account_id)
        or read.principal_id(grant.subject) != grant.subject
        or read.principal_id(grant.tenant_id) != grant.tenant_id
        or type(grant.revision) is not int
        or grant.revision <= 0
        or type(grant.account_epoch) is not int
        or grant.account_epoch < 0
        or type(grant.scopes) is not frozenset
        or grant.scopes != SCOPES
        or type(grant.access_token) is not str
        or not 8 <= len(grant.access_token) <= read.MAX_TOKEN
        or not read._TOKEN.fullmatch(grant.access_token)
        or not _finite(now)
        or not _finite(grant.expires_at)
        or not now < grant.expires_at
        or selected not in admitted_ids(grant.list_ids)
    ):
        raise ProviderError("todo-create-grant-unavailable")
    return grant


@dataclass(frozen=True)
class TodoCreateApproval:
    """A trusted host approval, not authorization inferred from model text."""

    operation_id: str
    account_id: str
    subject: str = field(repr=False)
    tenant_id: str = field(repr=False)
    revision: int
    admission_epoch: int
    task_epoch: int
    session_id: str = field(repr=False)
    review_id: str = field(repr=False)
    list_id: str = field(repr=False)
    title: str = field(repr=False)
    due_utc: str | None = field(repr=False)
    approved_at: float
    expires_at: float

    @property
    def args(self):
        return {"list_id": self.list_id, "title": self.title} | (
            {"due_utc": self.due_utc} if self.due_utc is not None else {}
        )

    def binding(self):
        return {
            "namespace": NAMESPACE,
            "operation": CREATE,
            "operation_id": self.operation_id,
            "account_id": self.account_id,
            "subject": self.subject,
            "tenant_id": self.tenant_id,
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
    _grant_value(grant, selected["list_id"], now)
    if (
        owner_confirmed is not True
        or any(type(v) is not str or not _ID.fullmatch(v) for v in (operation_id, session_id, review_id))
        or type(task_epoch) is not int
        or task_epoch < 0
    ):
        raise ProviderError("todo-create-exact-approval-required")
    return TodoCreateApproval(
        operation_id,
        grant.account_id,
        grant.subject,
        grant.tenant_id,
        grant.revision,
        grant.account_epoch,
        task_epoch,
        session_id,
        review_id,
        selected["list_id"],
        selected["title"],
        selected.get("due_utc"),
        now,
        min(now + 120, grant.expires_at),
    )


def _approval(approval, grant, args, operation_id, now, *, recovery=False):
    selected = canonical_arguments(CREATE, args)
    if (
        type(approval) is not TodoCreateApproval
        or any(
            type(v) is not str or not _ID.fullmatch(v)
            for v in (approval.operation_id, approval.session_id, approval.review_id)
        )
        or approval.operation_id != operation_id
        or approval.args != selected
        or approval.account_id != grant.account_id
        or approval.subject != grant.subject
        or approval.tenant_id != grant.tenant_id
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
        raise ProviderError("todo-create-approval-changed")
    return approval


def _task_id(value):
    if (
        type(value) is not dict
        or value.get("@odata.type", "#microsoft.graph.todoTask") != "#microsoft.graph.todoTask"
    ):
        raise ProviderError("todo-create-response-invalid")
    return read.list_id(value.get("id"))


def _due(value):
    if value is None:
        return None
    if type(value) is not dict or set(value) != {"dateTime", "timeZone"} or value["timeZone"] != "UTC":
        raise ProviderError("todo-create-verification-mismatch")
    raw = value["dateTime"]
    if type(raw) is not str or not re.fullmatch(
        r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.0{1,7})?(?:Z|\+00:00)?", raw
    ):
        raise ProviderError("todo-create-verification-mismatch")
    try:
        result = raw[:19] + "Z"
        return canonical_arguments(CREATE, {"list_id": "fixture", "title": "fixture", "due_utc": result})[
            "due_utc"
        ]
    except ProviderError:
        raise ProviderError("todo-create-verification-mismatch") from None


def _verify_task(value, task_id, args, *, post=False):
    if (
        _task_id(value) != task_id
        or not _REQUIRED <= set(value)
        or set(value) - _REQUIRED - _OPTIONAL - _ANNOTATIONS - (_POST_DEFAULTS if post else set())
        or value["title"] != args["title"]
        or value["status"] != "notStarted"
        or value["isReminderOn"] is not False
        or any(
            value.get(key) is not None
            for key in ("completedDateTime", "startDateTime", "reminderDateTime", "recurrence")
        )
        or value.get("categories") not in (None, [])
        or value.get("hasAttachments", False) is not False
        or value.get("body")
        not in (None, {"content": "", "contentType": "text"}, {"content": "", "contentType": "html"})
    ):
        raise ProviderError("todo-create-verification-mismatch")
    if _due(value.get("dueDateTime")) != args.get("due_utc"):
        raise ProviderError("todo-create-verification-mismatch")
    for key in _ANNOTATIONS - {"@odata.type"}:
        if key in value:
            read._text(value[key], 4096)
    return {
        "task_id": task_id,
        "updated_at": read._timestamp(value["lastModifiedDateTime"]),
        "title": args["title"],
        "due_utc": args.get("due_utc"),
        "status": "notStarted",
        "reminder_on": False,
    }


class MicrosoftTodoCreateConnector:
    """One exact insert, durable acceptance, read-only reconciliation."""

    def __init__(
        self,
        account_id,
        subject,
        tenant_id,
        revision,
        account_epoch,
        load_grant,
        journal,
        *,
        clock=time.time,
        monotonic=time.monotonic,
    ):
        self.account_id, self.subject, self.tenant_id, self.revision, self.account_epoch = (
            account_id,
            subject,
            tenant_id,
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
            raise ProviderError("todo-create-deadline")
        return remaining

    def _checkpoint(self, args, approval, authorized, deadline, expected=None, *, recovery=False):
        self._duration(deadline)
        try:
            valid = not self._closed and authorized() is True
            grant = self._load(self.account_id) if valid else None
        except Exception:
            raise ProviderError("todo-create-grant-unavailable") from None
        if not valid:
            raise ProviderError("permission-revoked")
        grant = _grant_value(grant, args["list_id"], self._clock())
        if (
            grant.account_id != self.account_id
            or grant.subject != self.subject
            or grant.tenant_id != self.tenant_id
            or grant.revision != self.revision
            or grant.account_epoch != self.account_epoch
            or expected is not None
            and expected != grant
        ):
            raise ProviderError("todo-create-grant-changed")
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
        list_id = quote(args["list_id"], safe="")
        path = API + "/me/todo/lists/" + list_id + "/tasks"
        params = {"$select": _FIELDS}
        method = "GET"
        kwargs = {}
        if kind == "identity":
            url, params = API + "/me", {"$select": "id"}
        elif kind == "organization":
            url, params = API + "/organization", {"$select": "id"}
        elif kind == "list":
            url, params = API + "/me/todo/lists/" + list_id, {"$select": read._LIST_FIELDS}
        elif kind == "insert" and task_id is None and not recovery:
            url, method, params = path, "POST", {}
            kwargs = {"json": canonical_body(args)}
        elif kind == "task" and task_id is not None:
            url = path + "/" + quote(read.list_id(task_id), safe="")
        else:
            raise ProviderError("todo-create-unsupported-request")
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
                if response.status_code not in ((201,) if method == "POST" else (200,)):
                    raise ProviderError("todo-create-http-error")
                if response.headers.get("Content-Type", "").split(";", 1)[
                    0
                ].strip().lower() != "application/json" or response.headers.get("Content-Encoding") not in (
                    None,
                    "identity",
                ):
                    raise ProviderError("todo-create-response-invalid")
                size, chunks = 0, []
                for chunk in response.iter_content(16384):
                    self._duration(deadline)
                    # After dispatch preserve any authentic returned task ID
                    # even if local authorization was revoked meanwhile.
                    if method != "POST":
                        self._checkpoint(args, approved, authorized, deadline, grant, recovery=recovery)
                    size += len(chunk)
                    if size > MAX_RESPONSE:
                        raise ProviderError("todo-create-response-limit")
                    chunks.append(chunk)
                value = json.loads(
                    b"".join(chunks).decode("utf8"),
                    object_pairs_hook=_unique_json_object,
                    parse_constant=_reject_json_constant,
                )
                if type(value) is not dict:
                    raise ProviderError("todo-create-response-invalid")
        except ProviderError:
            raise
        except requests.RequestException:
            raise ProviderError("todo-create-network-error") from None
        except (ValueError, UnicodeError, RecursionError, TypeError, AttributeError, OverflowError):
            raise ProviderError("todo-create-response-invalid") from None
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
        if set(value) - {"id", "@odata.context"} or read.principal_id(value.get("id")) != grant.subject:
            raise ProviderError("todo-create-identity-mismatch")
        if grant.tenant_id != read.PERSONAL_TENANT:
            org = self._request(
                "organization", args, approved, grant, authorized, deadline, recovery=recovery
            )
            rows = org.get("value")
            if (
                set(org) - {"value", "@odata.context"}
                or type(rows) is not list
                or len(rows) != 1
                or type(rows[0]) is not dict
                or set(rows[0]) != {"id"}
                or read.principal_id(rows[0]["id"]) != grant.tenant_id
            ):
                raise ProviderError("todo-create-identity-mismatch")
        raw = self._request("list", args, approved, grant, authorized, deadline, recovery=recovery)
        value = read._list_metadata(raw, args["list_id"])
        if (
            set(raw) - set(read._LIST_FIELDS.split(",")) - {"@odata.context", "@odata.etag", "@odata.type"}
            or value["is_shared"] is not False
            or value["well_known"] not in ("none", "defaultList")
        ):
            raise ProviderError("todo-create-list-not-private")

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
                "list_id": args["list_id"],
                "task": checked,
                "account_id": grant.account_id,
                "microsoft_subject": grant.subject,
                "microsoft_tenant_id": grant.tenant_id,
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
        if type(approval) is not TodoCreateApproval or approval.operation_id != operation_id:
            raise ProviderError("todo-create-exact-approval-required")
        if not callable(before_insert):
            raise ProviderError("todo-create-broker-reservation-refused")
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
            if not callable(before_insert) or before_insert() is not True:
                raise ProviderError("todo-create-broker-reservation-refused")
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
                    raise ProviderError("todo-create-accepted-unverified", uncertain=True)
                if state is not None and state["state"] == "issuing":
                    self._journal.uncertain(approval)
            except ProviderError as error:
                if error.code == "todo-create-accepted-unverified":
                    raise
            raise ProviderError("todo-create-uncertain", uncertain=True) from None
        try:
            _verify_task(result, task_id, selected, post=True)
            return self._verified(selected, approval, grant, authorized, deadline, task_id)
        except ProviderError:
            raise ProviderError("todo-create-accepted-unverified", uncertain=True) from None

    def reconcile(self, operation, args, operation_id, authorized, *, approval, read_only_reviewed):
        """No POST, even for an unresolved issuing state. Fresh host authority."""
        selected = canonical_arguments(operation, args)
        if (
            read_only_reviewed is not True
            or type(approval) is not TodoCreateApproval
            or approval.operation_id != operation_id
        ):
            raise ProviderError("todo-create-reconciliation-review-required")
        deadline = self._mono() + MAX_SECONDS
        grant = self._checkpoint(selected, approval, authorized, deadline, recovery=True)
        state = self._journal.status(approval)
        if state is None or state["state"] not in ("accepted", "verified") or not state.get("task_id"):
            raise ProviderError("todo-create-uncertain", uncertain=True)
        try:
            self._identity_list(selected, approval, grant, authorized, deadline, recovery=True)
            return self._verified(
                selected, approval, grant, authorized, deadline, state["task_id"], recovery=True
            )
        except ProviderError:
            raise ProviderError("todo-create-accepted-unverified", uncertain=True) from None


def receipt_matches(grant, approval, evidence, journal, *, now=None):
    """Validate the exact current grant and durable verified operation boundary.

    The host still must enforce its current session/task epoch and permission
    before presenting the receipt. Evidence alone cannot create proof.
    """
    try:
        if type(approval) is not TodoCreateApproval:
            raise ValueError()
        now = time.time() if now is None else now
        _grant_value(grant, approval.list_id, now)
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
        task_id = read.list_id(evidence.external_id)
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
                "list_id",
                "task",
                "account_id",
                "microsoft_subject",
                "microsoft_tenant_id",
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
            or data["list_id"] != approval.list_id
            or data["account_id"] != grant.account_id
            or data["microsoft_subject"] != grant.subject
            or data["microsoft_tenant_id"] != grant.tenant_id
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
            or set(task) != {"task_id", "updated_at", "title", "due_utc", "status", "reminder_on"}
            or task["task_id"] != task_id
            or task["title"] != approval.title
            or task["due_utc"] != approval.due_utc
            or task["status"] != "notStarted"
            or task["reminder_on"] is not False
        ):
            raise ValueError()
        read._timestamp(task["updated_at"])
        return True
    except (ProviderError, ValueError, TypeError, KeyError, AttributeError, OverflowError, RecursionError):
        return False


def render_todo_create_receipt(grant, approval, evidence, journal, *, now=None, profile="friend"):
    if not receipt_matches(grant, approval, evidence, journal, now=now):
        return None
    wording = {
        "butler": "I've created the Microsoft To Do task and confirmed it in your selected list.",
        "robotic": "Microsoft To Do task created and verified in the selected list.",
        "friend": "I created the task and checked it in Microsoft To Do.",
    }
    first = wording.get(profile, wording["friend"])
    return first + (
        " No due date was set."
        if approval.due_utc is None
        else " Due " + approval.due_utc.replace("T", " ").replace("Z", " UTC") + "."
    )
