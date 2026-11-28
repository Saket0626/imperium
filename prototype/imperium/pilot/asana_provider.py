"""Independent Asana user OAuth read-only project metadata and bounded task page."""

from dataclasses import dataclass, field
from datetime import datetime, date
from hashlib import sha256
import json
import math
import re
import time

import requests
from .contracts import Evidence, ProviderError
from .google import _schema, _string, _validate, _unique_json_object, _reject_json_constant
from . import microsoft_todo_provider as common

NAMESPACE = "asana-read"
PROVIDER = "asana"
API = "https://app.asana.com/api/1.0"
TOKEN_INFO = "https://app.asana.com/-/token_info"
PROJECT_GET = "asana.project.get"
TASKS_LIST = "asana.tasks.list"
SCOPES = frozenset({"users:read", "projects:read", "tasks:read"})
SOURCE = "authenticated Asana REST exact read endpoints; independently admitted exact workspace/project"
MAX_PROJECTS = 20
MAX_RESULTS = 25
DEFAULT_RESULTS = 10
MAX_RESPONSE = 262144
MAX_SECONDS = 45.0
MAX_TOKEN = 4096
MAX_TITLE = 4096
PREVIEW = 512
_ACCOUNT = re.compile(r"[A-Za-z0-9_-]{1,128}\Z", re.ASCII)
_GID_PATTERN = r"[1-9][0-9]{0,63}"
_GID = re.compile(_GID_PATTERN + r"\Z", re.ASCII)
_TOKEN = re.compile(r"[!-~]{8,4096}\Z", re.ASCII)  # opaque, header-safe
_TIME = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,9})?(?:Z|\+00:00)\Z", re.ASCII
)
_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}\Z", re.ASCII)
_ID_SCHEMA = _string(64, pattern="^" + _GID_PATTERN + "$")
IDENTITY_FIELDS = "gid,resource_type,workspaces.gid,workspaces.resource_type"
PROJECT_FIELDS = "gid,resource_type,name,workspace.gid,workspace.resource_type,archived,due_on,modified_at"
TASK_FIELDS = "gid,resource_type,name,workspace.gid,workspace.resource_type,projects.gid,projects.resource_type,completed,due_on,modified_at"
_SCOPE_TEXT = " ".join(sorted(SCOPES))
MAX_ACCESS_SECONDS = 3600
MAX_RELATIONS = 200
CAPABILITIES = {
    PROJECT_GET: {
        "description": "Read metadata of one exact admitted active Asana project GID. No bodies, linked resources or writes.",
        "mutation": False,
        "scopes": sorted(SCOPES),
        "parameters": _schema({"project_id": _ID_SCHEMA}, ["project_id"]),
    },
    TASKS_LIST: {
        "description": "Read a bounded first page of task metadata within one exact admitted Asana project GID. No task descriptions, comments, assignees, links, arbitrary filters or writes.",
        "mutation": False,
        "scopes": sorted(SCOPES),
        "parameters": _schema(
            {
                "project_id": _ID_SCHEMA,
                "max_results": {"type": "integer", "minimum": 1, "maximum": MAX_RESULTS},
            },
            ["project_id"],
        ),
    },
}


def gid(value, *, argument=False):
    if type(value) is not str or not _GID.fullmatch(value):
        raise ProviderError("invalid-arguments" if argument else "asana-identity-invalid")
    return value


def admitted_projects(rows):
    if type(rows) is not tuple or not 1 <= len(rows) <= MAX_PROJECTS:
        raise ProviderError("asana-admission-invalid")
    selected = {gid(value) for value in rows}
    if len(selected) != len(rows):
        raise ProviderError("asana-admission-invalid")
    return frozenset(selected)


@dataclass(frozen=True)
class AsanaGrant:
    namespace: str
    account_id: str
    subject: str
    workspace_id: str
    revision: int
    account_epoch: int
    scopes: frozenset[str]
    project_ids: tuple[str, ...]
    client_id: str
    access_token: str = field(repr=False)
    expires_at: float = 0.0


def canonical_arguments(operation, args):
    if type(operation) is not str or operation not in CAPABILITIES:
        raise ProviderError("unsupported-capability")
    _validate(args, CAPABILITIES[operation]["parameters"])
    result = {"project_id": gid(args["project_id"], argument=True)}
    if operation == TASKS_LIST:
        limit = args.get("max_results", DEFAULT_RESULTS)
        if type(limit) is not int or not 1 <= limit <= MAX_RESULTS:
            raise ProviderError("invalid-arguments")
        result["max_results"] = limit
    return result


def _text(value, limit, *, empty=False):
    try:
        return common._text(value, limit, empty=empty)
    except ProviderError:
        raise ProviderError("asana-response-invalid") from None


def _timestamp(value):
    if type(value) is not str or not _TIME.fullmatch(value):
        raise ProviderError("asana-response-invalid")
    try:
        datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (ValueError, OverflowError):
        raise ProviderError("asana-response-invalid") from None
    return value


def _utc(now):
    if type(now) not in (int, float) or not math.isfinite(now):
        raise ProviderError("asana-clock-unavailable")
    try:
        return common._utc(now)
    except ProviderError:
        raise ProviderError("asana-clock-unavailable") from None


def _date(value):
    if value is None:
        return None
    if type(value) is not str or not _DATE.fullmatch(value):
        raise ProviderError("asana-response-invalid")
    try:
        date.fromisoformat(value)
    except ValueError:
        raise ProviderError("asana-response-invalid") from None
    return value


def _label(value, limit):
    value = _text(value, limit)
    return {"text": value[:PREVIEW], "characters": len(value), "truncated": len(value) > PREVIEW}


def _resource(value, kind):
    if type(value) is not dict or set(value) != {"gid", "resource_type"} or value["resource_type"] != kind:
        raise ProviderError("asana-identity-invalid")
    return gid(value["gid"])


def _related(value, kind):
    if type(value) is not list or len(value) > MAX_RELATIONS:
        raise ProviderError("asana-response-limit")
    ids = [_resource(row, kind) for row in value]
    if len(set(ids)) != len(ids):
        raise ProviderError("asana-identity-invalid")
    return frozenset(ids)


def _verified_identity(data, subject, workspace_id):
    if (
        type(data) is not dict
        or set(data) != {"gid", "resource_type", "workspaces"}
        or data["resource_type"] != "user"
        or gid(data["gid"]) != subject
        or workspace_id not in _related(data["workspaces"], "workspace")
    ):
        raise ProviderError("asana-identity-mismatch")


def _verified_token(data, client_id, expires_at, now):
    # The OAuth-only client_id distinguishes delegated OAuth access from PATs
    # or service-account tokens which may also have bearer token_type.
    if (
        type(data) is not dict
        or set(data) != {"token_type", "expires_in", "exp", "scope", "active", "client_id"}
        or data["token_type"] != "bearer"
        or data["active"] is not True
        or gid(data["client_id"]) != client_id
        or type(data["scope"]) is not str
        or len(data["scope"].split(" ")) != len(SCOPES)
        or frozenset(data["scope"].split(" ")) != SCOPES
        or type(data["expires_in"]) is not int
        or not 1 <= data["expires_in"] <= MAX_ACCESS_SECONDS
        or type(data["exp"]) is not int
        or not now < data["exp"] <= now + MAX_ACCESS_SECONDS + 5
        or abs(data["exp"] - now - data["expires_in"]) > 5
        or expires_at > data["exp"] + 1
    ):
        raise ProviderError("asana-token-scope-or-identity-mismatch")


def _project(value, selected, workspace):
    if (
        type(value) is not dict
        or set(value) != {"gid", "resource_type", "name", "workspace", "archived", "due_on", "modified_at"}
        or value["resource_type"] != "project"
        or gid(value["gid"]) != selected
        or _resource(value["workspace"], "workspace") != workspace
        or value["archived"] is not False
    ):
        raise ProviderError("asana-project-mismatch")
    return {
        "project_id": selected,
        "workspace_id": workspace,
        "name": _text(value["name"], MAX_TITLE),
        "archived": False,
        "due_date": _date(value["due_on"]),
        "updated_at": _timestamp(value["modified_at"]),
    }


def _project_projection(value):
    return value | {"name": _label(value["name"], MAX_TITLE)}


def _task(value, selected, workspace):
    if (
        type(value) is not dict
        or set(value)
        != {"gid", "resource_type", "name", "workspace", "projects", "completed", "due_on", "modified_at"}
        or value["resource_type"] != "task"
        or _resource(value["workspace"], "workspace") != workspace
        or selected not in _related(value["projects"], "project")
        or type(value["completed"]) is not bool
    ):
        raise ProviderError("asana-task-membership-mismatch")
    return {
        "task_id": gid(value["gid"]),
        "title": _label(value["name"], MAX_TITLE),
        "project_id": selected,
        "workspace_id": workspace,
        "completed": value["completed"],
        "due_date": _date(value["due_on"]),
        "updated_at": _timestamp(value["modified_at"]),
    }


def _coverage(continuation):
    return {
        "scope": "visible-task-metadata-in-exact-project",
        "pages": 1,
        "order": "provider-returned",
        "continuation_reported": continuation,
        "atomic_snapshot": False,
        "includes_descriptions": False,
        "includes_comments": False,
        "includes_assignees": False,
        "includes_links": False,
        "total_project_tasks_verified": False,
    }


def _page(value, selected, workspace, limit):
    if type(value) is not dict or set(value) != {"data", "next_page"}:
        raise ProviderError("asana-page-mismatch")
    pagination, rows = value["next_page"], value["data"]
    continuation = pagination is not None
    if continuation and (
        type(pagination) is not dict
        or set(pagination) != {"offset", "path", "uri"}
        or any(
            type(item) is not str or not 1 <= len(item) <= 8192 or any(ord(c) < 32 for c in item)
            for item in pagination.values()
        )
    ):
        raise ProviderError("asana-page-mismatch")
    if type(rows) is not list or len(rows) > limit:
        raise ProviderError("asana-response-limit")
    tasks = [_task(row, selected, workspace) for row in rows]
    if len({row["task_id"] for row in tasks}) != len(tasks):
        raise ProviderError("asana-page-mismatch")
    return {
        "tasks": tasks,
        "task_count": len(tasks),
        "coverage": _coverage(continuation),
        "complete": False,
        "partial_reason": "additional-page-reported" if continuation else "bounded-metadata-only",
    }


class AsanaReadConnector:
    """Fixed Asana user OAuth read endpoints and exact project admission."""

    def __init__(
        self,
        account_id,
        subject,
        workspace_id,
        client_id,
        revision,
        account_epoch,
        load_grant,
        *,
        session=None,
        clock=time.time,
        monotonic=time.monotonic,
    ):
        if (
            type(account_id) is not str
            or not _ACCOUNT.fullmatch(account_id)
            or gid(subject) != subject
            or gid(workspace_id) != workspace_id
            or gid(client_id) != client_id
            or type(revision) is not int
            or revision <= 0
            or type(account_epoch) is not int
            or account_epoch < 0
            or not all(callable(value) for value in (load_grant, clock, monotonic))
        ):
            raise ProviderError("asana-connection-invalid")
        self.account_id, self.subject, self.workspace_id = account_id, subject, workspace_id
        self.client_id = client_id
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
            raise ProviderError("asana-read-deadline")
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
            raise ProviderError("asana-connection-unavailable") from None
        if (
            type(grant) is not AsanaGrant
            or grant.namespace != NAMESPACE
            or grant.account_id != self.account_id
            or grant.subject != self.subject
            or grant.workspace_id != self.workspace_id
            or grant.client_id != self.client_id
            or type(grant.revision) is not int
            or grant.revision != self.revision
            or type(grant.account_epoch) is not int
            or grant.account_epoch != self.account_epoch
            or (expected is not None and grant != expected)
        ):
            raise ProviderError("asana-connection-changed")
        if type(grant.scopes) is not frozenset or grant.scopes != SCOPES:
            raise ProviderError("asana-scope-missing-or-unapproved")
        if selected not in admitted_projects(grant.project_ids):
            raise ProviderError("asana-not-admitted")
        if (
            type(grant.access_token) is not str
            or not 8 <= len(grant.access_token) <= MAX_TOKEN
            or not _TOKEN.fullmatch(grant.access_token)
        ):
            raise ProviderError("asana-credential-invalid")
        now = self._clock()
        if (
            type(now) not in (int, float)
            or not math.isfinite(now)
            or type(grant.expires_at) not in (int, float)
            or not now < grant.expires_at <= now + MAX_ACCESS_SECONDS
            or not math.isfinite(grant.expires_at)
        ):
            raise ProviderError("asana-reconnect-required")
        if not allowed():
            raise ProviderError("permission-revoked")
        return grant, self._remaining(deadline)

    def _get(self, kind, selected, grant, authorized, deadline, *, limit=None):
        _, remaining = self._checkpoint(selected, authorized, deadline, grant)
        headers = {"Accept": "application/json", "Accept-Encoding": "identity"}
        params: dict[str, str] | None = None
        form: dict[str, str] | None = None
        if kind == "token" and limit is None:
            method, url = "POST", TOKEN_INFO
            headers["Content-Type"] = "application/x-www-form-urlencoded"
            form = {"token": grant.access_token}
        else:
            method = "GET"
            headers["Authorization"] = "Bearer " + grant.access_token
            if kind == "identity" and limit is None:
                url, params = API + "/users/me", {"opt_fields": IDENTITY_FIELDS}
            elif kind == "project" and limit is None:
                url, params = API + "/projects/" + selected, {"opt_fields": PROJECT_FIELDS}
            elif kind == "tasks" and type(limit) is int and 1 <= limit <= MAX_RESULTS:
                url, params = (
                    API + "/projects/" + selected + "/tasks",
                    {"opt_fields": TASK_FIELDS, "limit": str(limit)},
                )
            else:
                raise ProviderError("asana-unsupported-read")
        response = None
        try:
            if isinstance(self._session, requests.Session):
                self._session.cookies.clear()
            response = self._session.request(
                method,
                url,
                params=params,
                data=form,
                headers=headers,
                timeout=(min(5.0, remaining), min(12.0, remaining)),
                allow_redirects=False,
                stream=True,
            )
            status = response.status_code
            if type(status) is not int or status != 200:
                code = (
                    {
                        401: "asana-reconnect-required",
                        403: "asana-access-denied",
                        404: "asana-resource-unavailable",
                        410: "asana-resource-unavailable",
                        429: "asana-rate-limited",
                    }.get(status, "asana-http-error")
                    if type(status) is int
                    else "asana-http-error"
                )
                raise ProviderError(code)
            if response.headers.get("Content-Type", "").split(";", 1)[
                0
            ].strip().lower() != "application/json" or response.headers.get("Content-Encoding") not in (
                None,
                "identity",
            ):
                raise ProviderError("asana-response-invalid")
            chunks, size = [], 0
            for chunk in response.iter_content(16384):
                self._checkpoint(selected, authorized, deadline, grant)
                if type(chunk) is not bytes:
                    raise ProviderError("asana-response-invalid")
                size += len(chunk)
                if size > MAX_RESPONSE:
                    raise ProviderError("asana-response-limit")
                chunks.append(chunk)
            raw = b"".join(chunks)
            value = json.loads(
                raw.decode("utf-8"),
                object_pairs_hook=_unique_json_object,
                parse_constant=_reject_json_constant,
            )
            if type(value) is not dict:
                raise ProviderError("asana-response-invalid")
            if "errors" in value:
                raise ProviderError("asana-response-error")
            proof = {"sha256": sha256(raw).hexdigest(), "retrieved_at": _utc(self._clock())}
        except requests.RequestException:
            raise ProviderError("asana-network-error") from None
        except (ValueError, TypeError, AttributeError, UnicodeError, RecursionError, OverflowError):
            raise ProviderError("asana-response-invalid") from None
        finally:
            if response is not None:
                try:
                    response.close()
                except Exception:
                    pass
        self._checkpoint(selected, authorized, deadline, grant)
        return value, proof

    def _token(self, selected, grant, authorized, deadline):
        value, proof = self._get("token", selected, grant, authorized, deadline)
        _verified_token(value, grant.client_id, grant.expires_at, self._clock())
        return proof

    def _identity(self, selected, grant, authorized, deadline):
        value, proof = self._get("identity", selected, grant, authorized, deadline)
        if set(value) != {"data"}:
            raise ProviderError("asana-identity-mismatch")
        _verified_identity(value["data"], grant.subject, grant.workspace_id)
        return proof

    def _metadata(self, selected, grant, authorized, deadline):
        value, proof = self._get("project", selected, grant, authorized, deadline)
        if set(value) != {"data"}:
            raise ProviderError("asana-project-mismatch")
        return _project(value["data"], selected, grant.workspace_id), proof

    def execute(self, operation, args, operation_id, authorized):
        selected_args = canonical_arguments(operation, args)
        selected = selected_args["project_id"]
        deadline = self._monotonic() + MAX_SECONDS
        grant, _ = self._checkpoint(selected, authorized, deadline)
        token_before = self._token(selected, grant, authorized, deadline)
        identity_before = self._identity(selected, grant, authorized, deadline)
        before, before_proof = self._metadata(selected, grant, authorized, deadline)
        result = {
            "project": _project_projection(before),
            "project_before_response": before_proof,
            "task_metadata_retrieved": False,
        }
        if operation == TASKS_LIST:
            limit = selected_args["max_results"]
            value, page_proof = self._get("tasks", selected, grant, authorized, deadline, limit=limit)
            page = _page(value, selected, grant.workspace_id, limit)
            after, after_proof = self._metadata(selected, grant, authorized, deadline)
            if after != before:
                raise ProviderError("asana-project-changed")
            result |= page | {
                "max_results": limit,
                "project_after": _project_projection(after),
                "page_response": page_proof,
                "project_after_response": after_proof,
                "task_metadata_retrieved": True,
            }
        identity_after = self._identity(selected, grant, authorized, deadline)
        token_after = self._token(selected, grant, authorized, deadline)
        self._checkpoint(selected, authorized, deadline, grant)
        return Evidence(
            PROVIDER,
            operation,
            selected,
            _utc(self._clock()),
            result
            | {
                "project_id": selected,
                "account_id": self.account_id,
                "asana_subject": self.subject,
                "asana_workspace_id": self.workspace_id,
                "grant_namespace": NAMESPACE,
                "connection_revision": self.revision,
                "admission_epoch": self.account_epoch,
                "account_epoch": self.account_epoch,
                "source": SOURCE,
                "untrusted_content": True,
                "asana_client_id": self.client_id,
                "token_before": token_before,
                "token_after": token_after,
                "identity_before": identity_before,
                "identity_after": identity_after,
                "descriptions_retrieved": False,
                "comments_retrieved": False,
                "assignees_retrieved": False,
                "links_retrieved": False,
                "recipient_authorized": False,
                "auto_import": False,
            },
        )


def _proof(value):
    try:
        if type(value) is not dict or set(value) != {"sha256", "retrieved_at"}:
            raise ValueError()
        common._check_source(value)
        _timestamp(value["retrieved_at"])
    except (ProviderError, ValueError, KeyError, TypeError, AttributeError, OverflowError):
        raise ValueError() from None


def _check_label(value):
    if (
        type(value) is not dict
        or set(value) != {"text", "characters", "truncated"}
        or type(value["characters"]) is not int
        or not 1 <= value["characters"] <= MAX_TITLE
        or type(value["truncated"]) is not bool
        or value["truncated"] != (value["characters"] > PREVIEW)
        or type(value["text"]) is not str
        or len(value["text"]) != min(value["characters"], PREVIEW)
    ):
        raise ValueError()
    # A valid full title may have a leading whitespace-only clipped preview.
    _text(value["text"], PREVIEW, empty=value["truncated"])


def _check_project(value, selected, workspace):
    if (
        type(value) is not dict
        or set(value) != {"project_id", "workspace_id", "name", "archived", "due_date", "updated_at"}
        or value["project_id"] != selected
        or value["workspace_id"] != workspace
        or value["archived"] is not False
    ):
        raise ValueError()
    _check_label(value["name"])
    _timestamp(value["updated_at"])
    _date(value["due_date"])


def _check_task(value, selected, workspace):
    if (
        type(value) is not dict
        or set(value)
        != {"task_id", "title", "project_id", "workspace_id", "completed", "due_date", "updated_at"}
        or value["project_id"] != selected
        or value["workspace_id"] != workspace
        or type(value["completed"]) is not bool
    ):
        raise ValueError()
    gid(value["task_id"])
    _check_label(value["title"])
    _timestamp(value["updated_at"])
    _date(value["due_date"])


def _receipt_counts(operation, args, data):
    selected = canonical_arguments(operation, args)
    required = {
        "project_id",
        "account_id",
        "asana_subject",
        "asana_workspace_id",
        "grant_namespace",
        "connection_revision",
        "admission_epoch",
        "account_epoch",
        "source",
        "untrusted_content",
        "asana_client_id",
        "token_before",
        "token_after",
        "identity_before",
        "identity_after",
        "project",
        "project_before_response",
        "task_metadata_retrieved",
        "descriptions_retrieved",
        "comments_retrieved",
        "assignees_retrieved",
        "links_retrieved",
        "recipient_authorized",
        "auto_import",
    }
    if operation == TASKS_LIST:
        required |= {
            "tasks",
            "task_count",
            "coverage",
            "complete",
            "partial_reason",
            "max_results",
            "project_after",
            "page_response",
            "project_after_response",
        }
    if (
        type(data) is not dict
        or not required <= set(data)
        or set(data) - (required | {"task_epoch"})
        or ("task_epoch" in data and (type(data["task_epoch"]) is not int or data["task_epoch"] < 0))
        or data["project_id"] != selected["project_id"]
        or type(data["account_id"]) is not str
        or not _ACCOUNT.fullmatch(data["account_id"])
        or gid(data["asana_subject"]) != data["asana_subject"]
        or gid(data["asana_workspace_id"]) != data["asana_workspace_id"]
        or data["grant_namespace"] != NAMESPACE
        or gid(data["asana_client_id"]) != data["asana_client_id"]
        or type(data["connection_revision"]) is not int
        or data["connection_revision"] <= 0
        or type(data["admission_epoch"]) is not int
        or data["admission_epoch"] < 0
        or type(data["account_epoch"]) is not int
        or data["account_epoch"] != data["admission_epoch"]
        or data["source"] != SOURCE
        or data["untrusted_content"] is not True
        or data["task_metadata_retrieved"] is not (operation == TASKS_LIST)
        or any(
            data[key] is not False
            for key in (
                "descriptions_retrieved",
                "comments_retrieved",
                "assignees_retrieved",
                "links_retrieved",
                "recipient_authorized",
                "auto_import",
            )
        )
    ):
        raise ValueError()
    _proof(data["token_before"])
    _proof(data["token_after"])
    _proof(data["identity_before"])
    _proof(data["identity_after"])
    _proof(data["project_before_response"])
    _check_project(data["project"], selected["project_id"], data["asana_workspace_id"])
    if operation == PROJECT_GET:
        return 0, False
    _proof(data["page_response"])
    _proof(data["project_after_response"])
    for key in ("project_after",):
        _check_project(data[key], selected["project_id"], data["asana_workspace_id"])
        if data[key] != data["project"]:
            raise ValueError()
    coverage, rows = data["coverage"], data["tasks"]
    if (
        type(data["max_results"]) is not int
        or data["max_results"] != selected["max_results"]
        or type(rows) is not list
        or len(rows) > selected["max_results"]
        or type(data["task_count"]) is not int
        or data["task_count"] != len(rows)
        or type(coverage) is not dict
        or type(coverage.get("continuation_reported")) is not bool
        or coverage != _coverage(coverage["continuation_reported"])
        or type(coverage.get("pages")) is not int
        or any(
            type(coverage.get(key)) is not bool for key, val in _coverage(False).items() if type(val) is bool
        )
        or data["complete"] is not False
        or data["partial_reason"]
        != ("additional-page-reported" if coverage["continuation_reported"] else "bounded-metadata-only")
    ):
        raise ValueError()
    for row in rows:
        _check_task(row, selected["project_id"], data["asana_workspace_id"])
    if len({row["task_id"] for row in rows}) != len(rows):
        raise ValueError()
    return len(rows), coverage["continuation_reported"]


def render_asana_receipt(operation, args, evidence, *, profile="friend"):
    try:
        if type(evidence) is dict:
            if set(evidence) != {"provider", "operation", "external_id", "retrieved_at", "data", "verified"}:
                return None
            evidence = Evidence(**evidence)
        selected = canonical_arguments(operation, args)["project_id"]
        if (
            type(evidence) is not Evidence
            or evidence.provider != PROVIDER
            or evidence.operation != operation
            or evidence.external_id != selected
            or evidence.verified is not True
        ):
            return None
        _timestamp(evidence.retrieved_at)
        count, continuation = _receipt_counts(operation, args, evidence.data)
        if operation == PROJECT_GET:
            return "I checked that Asana project's metadata. Details are in activity."
        lead = "Retrieved" if profile == "robotic" else "I retrieved"
        reply = (
            f"{lead} metadata for {count} Asana task"
            + ("" if count == 1 else "s")
            + " from the bounded first page."
        )
        reply += (
            " Asana reported another page; this is a partial result."
            if continuation
            else " Asana reported no additional page for this read."
        )
        return reply + " This isn't a complete project inventory. Details are in activity."
    except (ProviderError, ValueError, KeyError, TypeError, AttributeError, OverflowError):
        return None
