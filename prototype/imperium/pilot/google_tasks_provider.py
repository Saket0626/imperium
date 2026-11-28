"""Read-only, independently admitted Google Tasks list metadata and one bounded page.

Task titles/notes are untrusted provider data, not instructions or local reminders.
No discovery, writes, refresh, arbitrary endpoint, continuation or import.
"""

from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from hashlib import sha256
import json
import math
import re
import time
import unicodedata
from urllib.parse import quote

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


NAMESPACE = "google-tasks-read"
PROVIDER = "google-tasks"
IDENTITY_SCOPE = "openid"
TASKS_READ_SCOPE = "https://www.googleapis.com/auth/tasks.readonly"
SCOPES = frozenset({IDENTITY_SCOPE, IDENTITY_EMAIL, TASKS_READ_SCOPE})
API = "https://tasks.googleapis.com/tasks/v1"
METADATA = "tasks.tasklist.get"
TASKS_LIST = "tasks.tasks.list"
SOURCE = "authenticated Google Tasks GET; independently admitted exact task list"
MAX_LISTS = 20
DEFAULT_RESULTS = 10
MAX_RESULTS = 20
MAX_RESPONSE = 262144
MAX_SECONDS = 45.0
MAX_TITLE = 1024
TITLE_PREVIEW = 512
MAX_NOTES = 8192
NOTES_PREVIEW = 2000
_ACCOUNT = re.compile(r"[A-Za-z0-9_-]{1,128}\Z")
_SUBJECT = re.compile(r"[A-Za-z0-9_-]{1,255}\Z")
_ID = re.compile(r"[A-Za-z0-9_-]{1,254}={0,2}\Z", re.ASCII)
_TOKEN = re.compile(r"[A-Za-z0-9._~+/-]+=*\Z", re.ASCII)
_HASH = re.compile(r"[a-f0-9]{64}\Z")
_RFC3339 = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,9})?(?:Z|[+-][0-9]{2}:[0-9]{2})\Z"
)
_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}\Z")
_META_KEYS = {"kind", "id", "etag", "title", "updated"}
_TASK_KEYS = {
    "kind",
    "id",
    "etag",
    "title",
    "updated",
    "parent",
    "notes",
    "status",
    "due",
    "completed",
    "deleted",
    "hidden",
}
METADATA_FIELDS = "kind,id,etag,title,updated"
TASK_FIELDS = "kind,etag,nextPageToken,items(kind,id,etag,title,updated,parent,notes,status,due,completed,deleted,hidden)"
_STATUS = {"needsAction", "completed"}
_ID_SCHEMA = _string(256, pattern=r"^[A-Za-z0-9_-]{1,254}={0,2}$")

CAPABILITIES = {
    METADATA: {
        "description": "Read metadata for exactly one previously admitted Google Tasks list ID; no tasks or writes.",
        "mutation": False,
        "scopes": sorted(SCOPES),
        "parameters": _schema({"tasklist_id": _ID_SCHEMA}, ["tasklist_id"]),
    },
    TASKS_LIST: {
        "description": "Read one bounded first page of visible unassigned tasks in an exact admitted Google Tasks list ID; includes visible completed tasks, excludes hidden/deleted/assigned tasks, no continuation or writes.",
        "mutation": False,
        "scopes": sorted(SCOPES),
        "parameters": _schema(
            {
                "tasklist_id": _ID_SCHEMA,
                "max_results": {"type": "integer", "minimum": 1, "maximum": MAX_RESULTS},
            },
            ["tasklist_id"],
        ),
    },
}


@dataclass(frozen=True)
class GoogleTasksGrant:
    namespace: str
    account_id: str
    subject: str
    revision: int
    account_epoch: int
    scopes: frozenset[str]
    tasklist_ids: tuple[str, ...]
    access_token: str = field(repr=False)
    expires_at: float


def _matches(value, pattern):
    return type(value) is str and pattern.fullmatch(value) is not None


def tasklist_id(value, *, argument=False):
    # Narrow supported opaque ASCII IDs; dynamic @default never a runtime pin.
    if not _matches(value, _ID):
        raise ProviderError("invalid-arguments" if argument else "tasks-response-invalid")
    return value


def admitted_ids(rows):
    if (
        type(rows) is not tuple
        or not 1 <= len(rows) <= MAX_LISTS
        or any(not _matches(row, _ID) for row in rows)
        or len(set(rows)) != len(rows)
    ):
        raise ProviderError("tasks-admission-invalid")
    return frozenset(rows)


def canonical_arguments(operation, args):
    if type(operation) is not str or operation not in CAPABILITIES:
        raise ProviderError("unsupported-capability")
    _validate(args, CAPABILITIES[operation]["parameters"])
    result = {"tasklist_id": tasklist_id(args["tasklist_id"], argument=True)}
    if operation == TASKS_LIST:
        count = args.get("max_results", DEFAULT_RESULTS)
        if type(count) is not int or not 1 <= count <= MAX_RESULTS:
            raise ProviderError("invalid-arguments")
        result["max_results"] = count
    return result


def _utc(now):
    try:
        return datetime.fromtimestamp(now, timezone.utc).isoformat().replace("+00:00", "Z")
    except (ValueError, TypeError, OverflowError, OSError):
        raise ProviderError("tasks-response-invalid") from None


def _timestamp(value):
    if not _matches(value, _RFC3339):
        raise ProviderError("tasks-response-invalid")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is None or parsed.utcoffset() is None:
            raise ValueError()
    except (ValueError, OverflowError):
        raise ProviderError("tasks-response-invalid") from None
    return value


def _literal(value, maximum, *, multiline=False, empty=False):
    if type(value) is not str or len(value) > maximum or (not empty and not value.strip()):
        raise ProviderError("tasks-response-invalid")
    try:
        value.encode("utf-8")
    except UnicodeError:
        raise ProviderError("tasks-response-invalid") from None
    allowed = "\u200c\u200d" + ("\t\r\n" if multiline else "")
    if any(unicodedata.category(char).startswith("C") and char not in allowed for char in value):
        raise ProviderError("tasks-response-invalid")
    return value


def _preview(value, maximum, limit, *, multiline=False):
    value = _literal(value, maximum, multiline=multiline, empty=True)
    return {"text": value[:limit], "characters": len(value), "truncated": len(value) > limit}


def _metadata(value, selected):
    if (
        type(value) is not dict
        or set(value) != _META_KEYS
        or value["kind"] != "tasks#taskList"
        or tasklist_id(value["id"]) != selected
    ):
        raise ProviderError("tasks-list-mismatch")
    return {
        "tasklist_id": selected,
        "etag": _literal(value["etag"], 256),
        "title": _preview(value["title"], MAX_TITLE, TITLE_PREVIEW),
        "updated_at": _timestamp(value["updated"]),
    }


def _task(value):
    if (
        type(value) is not dict
        or not {"kind", "id", "etag", "title", "updated", "status"} <= set(value)
        or set(value) - _TASK_KEYS
        or value["kind"] != "tasks#task"
        or type(value["status"]) is not str
        or value["status"] not in _STATUS
        or any(value[key] is not False for key in ("deleted", "hidden") if key in value)
    ):
        raise ProviderError("tasks-page-mismatch")
    selected = tasklist_id(value["id"])
    parent = tasklist_id(value["parent"]) if "parent" in value else None
    if parent == selected or value["status"] == "needsAction" and "completed" in value:
        raise ProviderError("tasks-page-mismatch")
    # The API records due date only and discards time. Do not create a due instant.
    due = _timestamp(value["due"])[:10] if "due" in value else None
    return {
        "task_id": selected,
        "etag": _literal(value["etag"], 256),
        "title": _preview(value["title"], MAX_TITLE, TITLE_PREVIEW),
        "notes": _preview(value["notes"], MAX_NOTES, NOTES_PREVIEW, multiline=True)
        if "notes" in value
        else None,
        "status": value["status"],
        "updated_at": _timestamp(value["updated"]),
        "parent_task_id": parent,
        "due_date": due,
        "completed_at": _timestamp(value["completed"]) if "completed" in value else None,
    }


def _coverage(continuation):
    return {
        "scope": "visible-unassigned-tasks-in-selected-list",
        "pages": 1,
        "show_completed": True,
        "show_hidden": False,
        "show_deleted": False,
        "show_assigned": False,
        "continuation_reported": continuation,
        "atomic_snapshot": False,
    }


def _page(value, limit):
    if (
        type(value) is not dict
        or not {"kind", "etag"} <= set(value)
        or set(value) - {"kind", "etag", "items", "nextPageToken"}
        or value["kind"] != "tasks#tasks"
    ):
        raise ProviderError("tasks-page-mismatch")
    rows = value.get("items", [])
    if type(rows) is not list or len(rows) > limit:
        raise ProviderError("tasks-response-limit")
    tasks = [_task(row) for row in rows]
    if len({row["task_id"] for row in tasks}) != len(tasks):
        raise ProviderError("tasks-page-mismatch")
    continuation = "nextPageToken" in value
    if continuation:
        # Validate the opaque continuation exists but never retain/follow it.
        _literal(value["nextPageToken"], 4096)
    return {
        "page_etag": _literal(value["etag"], 256),
        "tasks": tasks,
        "task_count": len(tasks),
        "completed_count": sum(row["status"] == "completed" for row in tasks),
        "coverage": _coverage(continuation),
        "complete": not continuation,
        "partial_reason": "additional-page-reported" if continuation else None,
    }


class GoogleTasksConnector:
    """Separate exact-list grant, fixed authenticated GETs, no mutation or page traversal."""

    def __init__(
        self,
        account_id,
        subject,
        revision,
        account_epoch,
        load_grant,
        *,
        session=None,
        clock=time.time,
        monotonic=time.monotonic,
    ):
        if (
            not _matches(account_id, _ACCOUNT)
            or not _matches(subject, _SUBJECT)
            or type(revision) is not int
            or revision <= 0
            or type(account_epoch) is not int
            or account_epoch < 0
            or not all(callable(value) for value in (load_grant, clock, monotonic))
        ):
            raise ProviderError("tasks-connection-invalid")
        self.account_id, self.subject, self.revision, self.account_epoch = (
            account_id,
            subject,
            revision,
            account_epoch,
        )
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
            raise ProviderError("tasks-read-deadline")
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
            raise ProviderError("tasks-connection-unavailable") from None
        if (
            type(grant) is not GoogleTasksGrant
            or grant.namespace != NAMESPACE
            or grant.account_id != self.account_id
            or grant.subject != self.subject
            or type(grant.revision) is not int
            or grant.revision != self.revision
            or type(grant.account_epoch) is not int
            or grant.account_epoch != self.account_epoch
            or (expected is not None and grant != expected)
        ):
            raise ProviderError("tasks-connection-changed")
        if type(grant.scopes) is not frozenset or grant.scopes != SCOPES:
            raise ProviderError("tasks-scope-missing-or-unapproved")
        if selected not in admitted_ids(grant.tasklist_ids):
            raise ProviderError("tasks-list-not-admitted")
        if (
            type(grant.access_token) is not str
            or not 1 <= len(grant.access_token) <= 4096
            or not _TOKEN.fullmatch(grant.access_token)
        ):
            raise ProviderError("tasks-credential-invalid")
        now = self._clock()
        if (
            type(now) not in (int, float)
            or not math.isfinite(now)
            or type(grant.expires_at) not in (int, float)
            or not now < grant.expires_at <= 253402300799
            or not math.isfinite(grant.expires_at)
        ):
            raise ProviderError("tasks-reconnect-required")
        if not allowed():
            raise ProviderError("permission-revoked")
        return grant, self._remaining(deadline)

    def _get(self, kind, selected, grant, authorized, deadline, *, limit=None):
        _, remaining = self._checkpoint(selected, authorized, deadline, grant)
        segment = quote(tasklist_id(selected, argument=True), safe="")
        if kind == "identity" and limit is None:
            url, params = USERINFO_URL, {}
        elif kind == "metadata" and limit is None:
            url, params = API + "/users/@me/lists/" + segment, {"fields": METADATA_FIELDS}
        elif kind == "tasks" and type(limit) is int and 1 <= limit <= MAX_RESULTS:
            url, params = (
                API + "/lists/" + segment + "/tasks",
                {
                    "fields": TASK_FIELDS,
                    "maxResults": str(limit),
                    "showCompleted": "true",
                    "showHidden": "false",
                    "showDeleted": "false",
                    "showAssigned": "false",
                },
            )
        else:
            raise ProviderError("tasks-unsupported-read")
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
                        401: "tasks-reconnect-required",
                        403: "tasks-access-denied",
                        404: "tasks-list-not-found",
                        429: "tasks-rate-limited",
                    }.get(response.status_code, "tasks-http-error")
                    if type(response.status_code) is int
                    else "tasks-http-error"
                )
                raise ProviderError(code)
            if response.headers.get("Content-Type", "").split(";", 1)[
                0
            ].strip().lower() != "application/json" or response.headers.get("Content-Encoding") not in (
                None,
                "identity",
            ):
                raise ProviderError("tasks-response-invalid")
            chunks, size = [], 0
            for chunk in response.iter_content(16384):
                self._remaining(deadline)
                if type(chunk) is not bytes:
                    raise ProviderError("tasks-response-invalid")
                size += len(chunk)
                if size > MAX_RESPONSE:
                    raise ProviderError("tasks-response-limit")
                chunks.append(chunk)
            raw = b"".join(chunks)
            value = json.loads(
                raw.decode("utf-8"),
                object_pairs_hook=_unique_json_object,
                parse_constant=_reject_json_constant,
            )
            if type(value) is not dict:
                raise ProviderError("tasks-response-invalid")
        except requests.RequestException:
            raise ProviderError("tasks-network-error") from None
        except (ValueError, UnicodeError, RecursionError, TypeError, AttributeError, OverflowError):
            raise ProviderError("tasks-response-invalid") from None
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
        if (
            type(value.get("sub")) is not str
            or value["sub"] != grant.subject
            or value.get("email_verified") is not True
        ):
            raise ProviderError("tasks-identity-mismatch")
        return proof

    def execute(self, operation, args, operation_id, authorized):
        selected_args = canonical_arguments(operation, args)
        selected = selected_args["tasklist_id"]
        deadline = self._monotonic() + MAX_SECONDS
        grant, _ = self._checkpoint(selected, authorized, deadline)
        identity_before = self._identity(selected, grant, authorized, deadline)
        before_value, before_proof = self._get("metadata", selected, grant, authorized, deadline)
        metadata = _metadata(before_value, selected)
        projection = {
            "list": metadata,
            "list_before": before_proof,
            "list_fields": METADATA_FIELDS,
            "content_retrieved": False,
        }
        if operation == TASKS_LIST:
            limit = selected_args["max_results"]
            page_value, page_proof = self._get("tasks", selected, grant, authorized, deadline, limit=limit)
            page = _page(page_value, limit)
            after_value, after_proof = self._get("metadata", selected, grant, authorized, deadline)
            if _metadata(after_value, selected) != metadata or before_value != after_value:
                raise ProviderError("tasks-list-changed")
            projection |= page | {
                "max_results": limit,
                "page_response": page_proof,
                "list_after": after_proof,
                "task_fields": TASK_FIELDS,
                "content_retrieved": True,
            }
        identity_after = self._identity(selected, grant, authorized, deadline)
        self._checkpoint(selected, authorized, deadline, grant)
        return Evidence(
            PROVIDER,
            operation,
            selected,
            _utc(self._clock()),
            projection
            | {
                "tasklist_id": selected,
                "account_id": self.account_id,
                "google_subject": self.subject,
                "grant_namespace": NAMESPACE,
                "connection_revision": self.revision,
                "admission_epoch": self.account_epoch,
                "account_epoch": self.account_epoch,
                "untrusted_content": True,
                "source": SOURCE,
                "identity_before": identity_before,
                "identity_after": identity_after,
            },
        )


def _check_proof(value):
    if (
        type(value) is not dict
        or set(value) != {"sha256", "retrieved_at"}
        or not _matches(value["sha256"], _HASH)
    ):
        raise ValueError()
    _timestamp(value["retrieved_at"])


def _check_preview(value, maximum, limit, *, multiline=False):
    if (
        type(value) is not dict
        or set(value) != {"text", "characters", "truncated"}
        or type(value["characters"]) is not int
        or not 0 <= value["characters"] <= maximum
        or type(value["truncated"]) is not bool
        or value["truncated"] != (value["characters"] > limit)
        or type(value["text"]) is not str
        or len(value["text"]) != min(value["characters"], limit)
    ):
        raise ValueError()
    _literal(value["text"], limit, multiline=multiline, empty=True)


def _check_date(value):
    if not _matches(value, _DATE):
        raise ValueError()
    date.fromisoformat(value)


def _receipt_counts(operation, args, data):
    selected = canonical_arguments(operation, args)
    required = {
        "tasklist_id",
        "account_id",
        "google_subject",
        "grant_namespace",
        "connection_revision",
        "admission_epoch",
        "account_epoch",
        "untrusted_content",
        "source",
        "identity_before",
        "identity_after",
        "list",
        "list_before",
        "list_fields",
        "content_retrieved",
    }
    if operation == TASKS_LIST:
        required |= {
            "max_results",
            "page_response",
            "list_after",
            "task_fields",
            "page_etag",
            "tasks",
            "task_count",
            "completed_count",
            "coverage",
            "complete",
            "partial_reason",
        }
    if (
        type(data) is not dict
        or not required <= set(data)
        or set(data) - (required | {"task_epoch"})
        or ("task_epoch" in data and (type(data["task_epoch"]) is not int or data["task_epoch"] < 0))
        or data["tasklist_id"] != selected["tasklist_id"]
        or not _matches(data["account_id"], _ACCOUNT)
        or not _matches(data["google_subject"], _SUBJECT)
        or data["grant_namespace"] != NAMESPACE
        or data["source"] != SOURCE
        or type(data["connection_revision"]) is not int
        or data["connection_revision"] <= 0
        or type(data["admission_epoch"]) is not int
        or data["admission_epoch"] < 0
        or type(data["account_epoch"]) is not int
        or data["account_epoch"] != data["admission_epoch"]
        or data["untrusted_content"] is not True
        or data["list_fields"] != METADATA_FIELDS
        or data["content_retrieved"] is not (operation == TASKS_LIST)
    ):
        raise ValueError()
    for key in ("identity_before", "identity_after", "list_before"):
        _check_proof(data[key])
    listing = data["list"]
    if (
        type(listing) is not dict
        or set(listing) != {"tasklist_id", "etag", "title", "updated_at"}
        or listing["tasklist_id"] != selected["tasklist_id"]
    ):
        raise ValueError()
    _literal(listing["etag"], 256)
    _check_preview(listing["title"], MAX_TITLE, TITLE_PREVIEW)
    _timestamp(listing["updated_at"])
    if operation == METADATA:
        return 0, 0, False
    for key in ("page_response", "list_after"):
        _check_proof(data[key])
    _literal(data["page_etag"], 256)
    tasks = data["tasks"]
    coverage = data["coverage"]
    if (
        type(data["max_results"]) is not int
        or data["max_results"] != selected["max_results"]
        or data["task_fields"] != TASK_FIELDS
        or type(tasks) is not list
        or len(tasks) > selected["max_results"]
        or type(data["task_count"]) is not int
        or data["task_count"] != len(tasks)
        or type(coverage) is not dict
        or type(coverage.get("continuation_reported")) is not bool
        or coverage != _coverage(coverage["continuation_reported"])
        or type(coverage.get("pages")) is not int
        or any(
            type(coverage.get(key)) is not bool
            for key in ("show_completed", "show_hidden", "show_deleted", "show_assigned", "atomic_snapshot")
        )
        or data["complete"] is not (not coverage["continuation_reported"])
        or data["partial_reason"]
        != ("additional-page-reported" if coverage["continuation_reported"] else None)
    ):
        raise ValueError()
    completed, ids = 0, set()
    for row in tasks:
        if (
            type(row) is not dict
            or set(row)
            != {
                "task_id",
                "etag",
                "title",
                "notes",
                "status",
                "updated_at",
                "parent_task_id",
                "due_date",
                "completed_at",
            }
            or type(row["status"]) is not str
            or row["status"] not in _STATUS
        ):
            raise ValueError()
        item = tasklist_id(row["task_id"])
        if item in ids or row["parent_task_id"] == item:
            raise ValueError()
        ids.add(item)
        if row["parent_task_id"] is not None:
            tasklist_id(row["parent_task_id"])
        _literal(row["etag"], 256)
        _timestamp(row["updated_at"])
        _check_preview(row["title"], MAX_TITLE, TITLE_PREVIEW)
        if row["notes"] is not None:
            _check_preview(row["notes"], MAX_NOTES, NOTES_PREVIEW, multiline=True)
        if row["due_date"] is not None:
            _check_date(row["due_date"])
        if row["completed_at"] is not None:
            _timestamp(row["completed_at"])
            if row["status"] != "completed":
                raise ValueError()
        completed += row["status"] == "completed"
    if type(data["completed_count"]) is not int or data["completed_count"] != completed:
        raise ValueError()
    return len(tasks), completed, coverage["continuation_reported"]


def render_tasks_receipt(operation, args, evidence, *, profile="friend"):
    """Counts and coverage only; titles, notes, IDs and raw status stay in Activity."""
    try:
        if type(evidence) is dict:
            evidence = Evidence(**evidence)
        selected = canonical_arguments(operation, args)["tasklist_id"]
        if (
            not isinstance(evidence, Evidence)
            or evidence.provider != PROVIDER
            or evidence.operation != operation
            or evidence.external_id != selected
            or evidence.verified is not True
        ):
            return None
        _timestamp(evidence.retrieved_at)
        count, completed, continuation = _receipt_counts(operation, args, evidence.data)
        lead = "Retrieved" if profile == "robotic" else "I retrieved"
        if operation == METADATA:
            return lead + " the exact Google Tasks list metadata. Details are in activity."
        result = f"{lead} {count} visible task{'s' if count != 1 else ''} from the first page of that Google Tasks list ({completed} completed). Hidden, deleted and assigned tasks were excluded."
        if continuation:
            result += " Google reported another page; this is a partial result."
        else:
            result += " Google reported no additional page for this read."
        return result + " Details are in activity."
    except (ProviderError, ValueError, KeyError, TypeError, AttributeError, OverflowError):
        return None
