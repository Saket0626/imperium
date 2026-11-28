"""GitLab.com delegated read_api exact member-project/issue metadata only."""

from dataclasses import dataclass, field
from datetime import date
from hashlib import sha256
import json
import math
import re
import time
from typing import Any

import requests

from .contracts import Evidence, ProviderError
from .google import _schema, _string, _validate, _unique_json_object, _reject_json_constant
from . import microsoft_todo_provider as common


NAMESPACE = "gitlab-read"
PROVIDER = "gitlab"
API = "https://gitlab.com/api/graphql"
TOKEN_INFO = "https://gitlab.com/oauth/token/info"
PROJECT_GET = "gitlab.project.get"
ISSUES_LIST = "gitlab.issues.list"
SCOPES = frozenset({"read_api"})
SOURCE = "authenticated GitLab.com OAuth token info and fixed GraphQL member-project metadata queries; exact independently admitted project path and GID"
RETENTION = "transient-only"
MAX_PROJECTS = 20
MAX_RESULTS = 25
DEFAULT_RESULTS = 10
MAX_RESPONSE = 262144
MAX_SECONDS = 45.0
MAX_TOKEN = 8192
MAX_ACCESS_SECONDS = 7200
MAX_NAME = 4096
PREVIEW = 512
MAX_PATH = 256
_ACCOUNT = re.compile(r"[A-Za-z0-9_-]{1,128}\Z", re.ASCII)
_PART = r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}"
_PATH_PATTERN = rf"{_PART}(?:/{_PART}){{1,5}}"
_PATH = re.compile(_PATH_PATTERN + r"\Z", re.ASCII)
_NUMBER = re.compile(r"[1-9][0-9]{0,18}\Z", re.ASCII)
_CLIENT = re.compile(r"[0-9a-f]{64}\Z", re.ASCII)
_TOKEN = common._TOKEN
# Only these fixed read query documents are available. Project full path is a
# JSON variable, never interpolated into a GraphQL document or URL.
PROJECT_QUERY = "query VanceGitLabProject($path: String!) { currentUser { id bot human state } projects(fullPaths: [$path], membership: true, minAccessLevel: REPORTER, active: true, first: 1) { nodes { id fullPath name archived lastActivityAt } pageInfo { hasNextPage } } }"
ISSUES_QUERY = "query VanceGitLabIssues($path: String!, $first: Int!) { currentUser { id bot human state } projects(fullPaths: [$path], membership: true, minAccessLevel: REPORTER, active: true, first: 1) { nodes { id fullPath name archived lastActivityAt issues(first: $first, confidential: false, types: [ISSUE]) { nodes { id iid projectId title state type confidential hidden moved dueDate updatedAt } pageInfo { hasNextPage } } } pageInfo { hasNextPage } } }"
_PATH_SCHEMA = _string(MAX_PATH, pattern="^" + _PATH_PATTERN + "$")
CAPABILITIES = {
    PROJECT_GET: {
        "description": "Read metadata of one exact admitted active GitLab.com project with positive current project membership. No repository content or writes.",
        "mutation": False,
        "scopes": sorted(SCOPES),
        "parameters": _schema({"project_path": _PATH_SCHEMA}, ["project_path"]),
    },
    ISSUES_LIST: {
        "description": "Read one bounded first page of ordinary nonconfidential issue metadata within one exact admitted active GitLab.com project. No issue body, comments, links, repositories, security incidents or writes.",
        "mutation": False,
        "scopes": sorted(SCOPES),
        "parameters": _schema(
            {
                "project_path": _PATH_SCHEMA,
                "max_results": {"type": "integer", "minimum": 1, "maximum": MAX_RESULTS},
            },
            ["project_path"],
        ),
    },
}


def project_path(value, *, argument=False):
    if (
        type(value) is not str
        or len(value) > MAX_PATH
        or not _PATH.fullmatch(value)
        or any(part.endswith((".", ".git")) or part in (".", "..") for part in value.split("/"))
    ):
        raise ProviderError("invalid-arguments" if argument else "gitlab-project-path-invalid")
    return value


def _numeric(value, maximum=2**63 - 1):
    if type(value) is not str or not _NUMBER.fullmatch(value) or not 0 < int(value) <= maximum:
        raise ProviderError("gitlab-id-invalid")
    return value


def gid(value, kind):
    prefix = "gid://gitlab/" + kind + "/"
    if type(value) is not str or not value.startswith(prefix):
        raise ProviderError("gitlab-id-invalid")
    _numeric(value[len(prefix) :], 2**31 - 1 if kind == "Project" else 2**63 - 1)
    return value


def project_gid(value):
    return gid(value, "Project")


def subject_gid(value):
    return gid(value, "User")


def client_uid(value):
    if type(value) is not str or not _CLIENT.fullmatch(value):
        raise ProviderError("gitlab-client-invalid")
    return value


@dataclass(frozen=True)
class ProjectBinding:
    full_path: str
    project_id: str


def admitted_projects(rows):
    if type(rows) is not tuple or not 1 <= len(rows) <= MAX_PROJECTS:
        raise ProviderError("gitlab-admission-invalid")
    selected: dict[str, str] = {}
    gids = set()
    for row in rows:
        if type(row) is not ProjectBinding:
            raise ProviderError("gitlab-admission-invalid")
        path, identifier = project_path(row.full_path), project_gid(row.project_id)
        if path in selected or identifier in gids or path.casefold() in {key.casefold() for key in selected}:
            raise ProviderError("gitlab-admission-invalid")
        selected[path] = identifier
        gids.add(identifier)
    return selected


@dataclass(frozen=True)
class GitLabGrant:
    namespace: str
    account_id: str
    subject: str
    client_id: str
    revision: int
    account_epoch: int
    scopes: frozenset[str]
    projects: tuple[ProjectBinding, ...]
    access_token: str = field(repr=False)
    expires_at: float = 0.0


def canonical_arguments(operation, args):
    if type(operation) is not str or operation not in CAPABILITIES:
        raise ProviderError("unsupported-capability")
    _validate(args, CAPABILITIES[operation]["parameters"])
    result = {"project_path": project_path(args["project_path"], argument=True)}
    if operation == ISSUES_LIST:
        limit = args.get("max_results", DEFAULT_RESULTS)
        if type(limit) is not int or not 1 <= limit <= MAX_RESULTS:
            raise ProviderError("invalid-arguments")
        result["max_results"] = limit
    return result


def _admitted(grant, selected):
    return selected["project_path"] in admitted_projects(grant.projects)


def _text(value, limit, *, empty=False):
    try:
        return common._text(value, limit, empty=empty)
    except ProviderError:
        raise ProviderError("gitlab-response-invalid") from None


def _timestamp(value):
    try:
        value = common._timestamp(value)
        if not re.fullmatch(
            r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,9})?(?:Z|\+00:00)",
            value,
            re.ASCII,
        ):
            raise ValueError()
        return value
    except (ProviderError, ValueError):
        raise ProviderError("gitlab-response-invalid") from None


def _utc(now):
    try:
        return common._utc(now)
    except ProviderError:
        raise ProviderError("gitlab-clock-unavailable") from None


def _label(value):
    value = _text(value, MAX_NAME, empty=True)
    return {"text": value[:PREVIEW], "characters": len(value), "truncated": len(value) > PREVIEW}


def _due(value):
    if value is None:
        return None
    if type(value) is str and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value, re.ASCII):
        try:
            date.fromisoformat(value)
            return value
        except ValueError:
            raise ProviderError("gitlab-response-invalid") from None
    return _timestamp(value)


def _token_info(value, grant, now):
    allowed = {"resource_owner_id", "scope", "expires_in", "application", "created_at"}
    if (
        type(value) is not dict
        or not allowed <= set(value)
        or set(value) - allowed - {"scopes", "expires_in_seconds"}
    ):
        raise ProviderError("gitlab-token-scope-or-identity-mismatch")
    owner, scope, remaining, app, created = (
        value[key] for key in ("resource_owner_id", "scope", "expires_in", "application", "created_at")
    )
    if (
        type(owner) is not int
        or not 0 < owner <= 2**63 - 1
        or subject_gid("gid://gitlab/User/" + str(owner)) != grant.subject
        or type(scope) is not list
        or scope != ["read_api"]
        or type(remaining) is not int
        or not 1 <= remaining <= MAX_ACCESS_SECONDS
        or type(app) is not dict
        or set(app) != {"uid"}
        or app["uid"] != grant.client_id
        or type(created) is not int
        or not 0 < created <= now + 5
        or now >= grant.expires_at
        or grant.expires_at > now + remaining + 5
        or grant.expires_at > created + MAX_ACCESS_SECONDS + 5
        or now + remaining > created + MAX_ACCESS_SECONDS + 5
        or "scopes" in value
        and value["scopes"] != scope
        or "expires_in_seconds" in value
        and (type(value["expires_in_seconds"]) is not int or value["expires_in_seconds"] != remaining)
    ):
        raise ProviderError("gitlab-token-scope-or-identity-mismatch")
    return created


def _verified_identity(value, subject):
    if (
        type(value) is not dict
        or set(value) != {"id", "bot", "human", "state"}
        or subject_gid(value["id"]) != subject
        or value["bot"] is not False
        or value["human"] is not True
        or value["state"] != "active"
    ):
        raise ProviderError("gitlab-identity-mismatch")


def _project(value, path, identifier):
    if type(value) is not dict or set(value) != {"id", "fullPath", "name", "archived", "lastActivityAt"}:
        raise ProviderError("gitlab-response-invalid")
    if (
        project_gid(value["id"]) != identifier
        or project_path(value["fullPath"]) != path
        or value["archived"] is not False
    ):
        raise ProviderError("gitlab-project-membership-mismatch")
    return {
        "project_id": identifier,
        "project_path": path,
        "name": _text(value["name"], MAX_NAME),
        "archived": False,
        "last_activity_at": None if value["lastActivityAt"] is None else _timestamp(value["lastActivityAt"]),
    }


def _projection(value):
    return value | {"name": _label(value["name"])}


def _coverage(continuation):
    return {
        "scope": "one-bounded-first-page-of-regular-nonconfidential-issues-in-exact-member-project",
        "pages": 1,
        "order": "provider-returned",
        "continuation_reported": continuation,
        "total_verified": False,
        "atomic_snapshot": False,
        "includes_body": False,
        "includes_comments": False,
        "includes_links": False,
        "includes_confidential": False,
    }


def _issue(value, project):
    if type(value) is not dict or set(value) != {
        "id",
        "iid",
        "projectId",
        "title",
        "state",
        "type",
        "confidential",
        "hidden",
        "moved",
        "dueDate",
        "updatedAt",
    }:
        raise ProviderError("gitlab-response-invalid")
    if type(value["projectId"]) is not int or value["projectId"] != int(project.rsplit("/", 1)[1]):
        raise ProviderError("gitlab-issue-membership-mismatch")
    if (
        value["type"] != "ISSUE"
        or value["confidential"] is not False
        or value["hidden"] is not False
        or value["moved"] is not False
    ):
        raise ProviderError("gitlab-issue-type-unapproved")
    if value["state"] not in ("opened", "closed", "locked"):
        raise ProviderError("gitlab-response-invalid")
    return {
        "issue_id": gid(value["id"], "Issue"),
        "iid": _numeric(value["iid"]),
        "project_id": project,
        "title": _label(value["title"]),
        "state": value["state"],
        "issue_type": "ISSUE",
        "confidential": False,
        "hidden": False,
        "moved": False,
        "due_at": _due(value["dueDate"]),
        "updated_at": _timestamp(value["updatedAt"]),
    }


def _page(value, project, limit):
    if type(value) is not dict or set(value) != {"nodes", "pageInfo"}:
        raise ProviderError("gitlab-response-invalid")
    rows, info = value["nodes"], value["pageInfo"]
    if type(rows) is not list or len(rows) > limit:
        raise ProviderError("gitlab-response-limit")
    if type(info) is not dict or set(info) != {"hasNextPage"} or type(info["hasNextPage"]) is not bool:
        raise ProviderError("gitlab-response-invalid")
    issues = [_issue(row, project) for row in rows]
    if len({row["issue_id"] for row in issues}) != len(issues) or len({row["iid"] for row in issues}) != len(
        issues
    ):
        raise ProviderError("gitlab-response-invalid")
    more = info["hasNextPage"]
    return {
        "issues": issues,
        "issue_count": len(issues),
        "coverage": _coverage(more),
        "complete": False,
        "partial_reason": "additional-page-reported" if more else "bounded-first-page-only",
    }


def _project_response(value, grant, path, identifier, *, limit=None):
    # Reject errors or extensions alongside data; no partial success.
    if (
        type(value) is not dict
        or set(value) != {"data"}
        or type(value["data"]) is not dict
        or set(value["data"]) != {"currentUser", "projects"}
    ):
        raise ProviderError("gitlab-graphql-response-invalid")
    data = value["data"]
    _verified_identity(data["currentUser"], grant.subject)
    projects = data["projects"]
    if (
        type(projects) is not dict
        or set(projects) != {"nodes", "pageInfo"}
        or type(projects["pageInfo"]) is not dict
        or set(projects["pageInfo"]) != {"hasNextPage"}
        or projects["pageInfo"]["hasNextPage"] is not False
        or type(projects["nodes"]) is not list
        or len(projects["nodes"]) != 1
    ):
        raise ProviderError("gitlab-membership-unverified")
    node = projects["nodes"][0]
    if limit is None:
        return _project(node, path, identifier), None
    if type(node) is not dict or "issues" not in node:
        raise ProviderError("gitlab-response-invalid")
    project = _project({key: item for key, item in node.items() if key != "issues"}, path, identifier)
    return project, _page(node["issues"], identifier, limit)


class GitLabReadConnector:
    """Fixed Graph reads, explicitly retained only in a transient host."""

    def __init__(
        self,
        account_id,
        subject,
        client_id,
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
            raise ProviderError("gitlab-transient-host-required")
        if (
            type(account_id) is not str
            or not _ACCOUNT.fullmatch(account_id)
            or subject_gid(subject) != subject
            or client_uid(client_id) != client_id
            or type(revision) is not int
            or revision <= 0
            or type(account_epoch) is not int
            or account_epoch < 0
            or not all(callable(value) for value in (load_grant, clock, monotonic))
        ):
            raise ProviderError("gitlab-connection-invalid")
        self.account_id, self.subject, self.client_id = account_id, subject, client_id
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
            raise ProviderError("gitlab-read-deadline")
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
            raise ProviderError("gitlab-connection-unavailable") from None
        if (
            type(grant) is not GitLabGrant
            or grant.namespace != NAMESPACE
            or grant.account_id != self.account_id
            or grant.subject != self.subject
            or grant.client_id != self.client_id
            or type(grant.revision) is not int
            or grant.revision != self.revision
            or type(grant.account_epoch) is not int
            or grant.account_epoch != self.account_epoch
            or (expected is not None and grant != expected)
        ):
            raise ProviderError("gitlab-connection-changed")
        if type(grant.scopes) is not frozenset or grant.scopes != SCOPES:
            raise ProviderError("gitlab-scope-missing-or-unapproved")
        if not _admitted(grant, selected):
            raise ProviderError("gitlab-target-not-admitted")
        if (
            type(grant.access_token) is not str
            or not 8 <= len(grant.access_token) <= MAX_TOKEN
            or not _TOKEN.fullmatch(grant.access_token)
        ):
            raise ProviderError("gitlab-credential-invalid")
        now = self._clock()
        if (
            type(now) not in (int, float)
            or not math.isfinite(now)
            or type(grant.expires_at) not in (int, float)
            or not now < grant.expires_at <= now + MAX_ACCESS_SECONDS
            or not math.isfinite(grant.expires_at)
        ):
            raise ProviderError("gitlab-reconnect-required")
        if not allowed():
            raise ProviderError("permission-revoked")
        return grant, self._remaining(deadline)

    def _get(self, kind, selected, grant, authorized, deadline, *, limit=None):
        _, remaining = self._checkpoint(selected, authorized, deadline, grant)
        options: dict[str, Any] = {}
        if kind == "token" and limit is None:
            method, url = "GET", TOKEN_INFO
        elif kind == "project" and limit is None:
            method, url = "POST", API
            options["json"] = {"query": PROJECT_QUERY, "variables": {"path": selected["project_path"]}}
        elif kind == "issues" and type(limit) is int and 1 <= limit <= MAX_RESULTS:
            method, url = "POST", API
            options["json"] = {
                "query": ISSUES_QUERY,
                "variables": {"path": selected["project_path"], "first": limit},
            }
        else:
            raise ProviderError("gitlab-unsupported-read")
        headers = {
            "Authorization": "Bearer " + grant.access_token,
            "Accept": "application/json",
            "Accept-Encoding": "identity",
        }
        if method == "POST":
            headers["Content-Type"] = "application/json"
        response = None
        try:
            if isinstance(self._session, requests.Session):
                self._session.cookies.clear()
            response = self._session.request(
                method,
                url,
                headers=headers,
                timeout=(min(5.0, remaining), min(12.0, remaining)),
                allow_redirects=False,
                stream=True,
                **options,
            )
            status = response.status_code
            if type(status) is not int or status != 200:
                code = (
                    {
                        401: "gitlab-reconnect-required",
                        403: "gitlab-access-denied",
                        404: "gitlab-resource-unavailable",
                        410: "gitlab-resource-unavailable",
                        429: "gitlab-rate-limited",
                    }.get(status, "gitlab-http-error")
                    if type(status) is int
                    else "gitlab-http-error"
                )
                raise ProviderError(code)
            if response.headers.get("Content-Type", "").split(";", 1)[
                0
            ].strip().lower() != "application/json" or response.headers.get("Content-Encoding") not in (
                None,
                "identity",
            ):
                raise ProviderError("gitlab-response-invalid")
            chunks, size = [], 0
            for chunk in response.iter_content(16384):
                self._checkpoint(selected, authorized, deadline, grant)
                if type(chunk) is not bytes:
                    raise ProviderError("gitlab-response-invalid")
                size += len(chunk)
                if size > MAX_RESPONSE:
                    raise ProviderError("gitlab-response-limit")
                chunks.append(chunk)
            raw = b"".join(chunks)
            value = json.loads(
                raw.decode("utf-8"),
                object_pairs_hook=_unique_json_object,
                parse_constant=_reject_json_constant,
            )
            if type(value) is not dict or "error" in value:
                raise ProviderError("gitlab-response-invalid")
            proof = {"sha256": sha256(raw).hexdigest(), "retrieved_at": _utc(self._clock())}
        except requests.RequestException:
            raise ProviderError("gitlab-network-error") from None
        except (ValueError, TypeError, AttributeError, UnicodeError, RecursionError, OverflowError):
            raise ProviderError("gitlab-response-invalid") from None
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
        created = _token_info(value, grant, self._clock())
        return created, proof

    def execute(self, operation, args, operation_id, authorized):
        selected = canonical_arguments(operation, args)
        path = selected["project_path"]
        deadline = self._monotonic() + MAX_SECONDS
        grant, _ = self._checkpoint(selected, authorized, deadline)
        identifier = admitted_projects(grant.projects)[path]
        created_before, token_before = self._token(selected, grant, authorized, deadline)
        raw, project_before = self._get("project", selected, grant, authorized, deadline)
        project, _ = _project_response(raw, grant, path, identifier)
        result = {
            "project": _projection(project),
            "project_before_response": project_before,
            "issues_retrieved": False,
        }
        if operation == ISSUES_LIST:
            limit = selected["max_results"]
            raw, proof = self._get("issues", selected, grant, authorized, deadline, limit=limit)
            same, page = _project_response(raw, grant, path, identifier, limit=limit)
            if same != project:
                raise ProviderError("gitlab-project-changed")
            result |= page | {"issues_retrieved": True, "max_results": limit, "issues_response": proof}
        raw, project_after = self._get("project", selected, grant, authorized, deadline)
        same, _ = _project_response(raw, grant, path, identifier)
        if same != project:
            raise ProviderError("gitlab-project-changed")
        created_after, token_after = self._token(selected, grant, authorized, deadline)
        if created_before != created_after:
            raise ProviderError("gitlab-token-changed")
        self._checkpoint(selected, authorized, deadline, grant)
        result |= {
            "account_id": self.account_id,
            "gitlab_subject": self.subject,
            "client_id": self.client_id,
            "project_id": identifier,
            "project_path": path,
            "grant_namespace": NAMESPACE,
            "connection_revision": self.revision,
            "admission_epoch": self.account_epoch,
            "account_epoch": self.account_epoch,
            "source": SOURCE,
            "untrusted_content": True,
            "metadata_retention": RETENTION,
            "token_before": token_before,
            "token_after": token_after,
            "project_after_response": project_after,
            "membership_verified": True,
            "minimum_access_level": "REPORTER",
            "body_retrieved": False,
            "comments_retrieved": False,
            "links_retrieved": False,
            "repository_retrieved": False,
            "confidential_retrieved": False,
            "recipient_authorized": False,
            "auto_import": False,
        }
        return Evidence(PROVIDER, operation, identifier, _utc(self._clock()), result)


def _proof(value):
    try:
        common._check_source(value)
    except (ProviderError, ValueError, KeyError, TypeError, AttributeError, OverflowError):
        raise ValueError() from None


def _check_label(value):
    if type(value) is not dict or set(value) != {"text", "characters", "truncated"}:
        raise ValueError()
    length = value["characters"]
    if (
        type(length) is not int
        or not 0 <= length <= MAX_NAME
        or type(value["truncated"]) is not bool
        or value["truncated"] != (length > PREVIEW)
        or type(value["text"]) is not str
        or len(value["text"]) != min(length, PREVIEW)
    ):
        raise ValueError()
    _text(value["text"], PREVIEW, empty=True)


def _check_project(value, path, identifier):
    if (
        type(value) is not dict
        or set(value) != {"project_id", "project_path", "name", "archived", "last_activity_at"}
        or value["project_id"] != identifier
        or value["project_path"] != path
        or value["archived"] is not False
    ):
        raise ValueError()
    _check_label(value["name"])
    if value["last_activity_at"] is not None:
        _timestamp(value["last_activity_at"])


def _check_issue(value, project):
    if (
        type(value) is not dict
        or set(value)
        != {
            "issue_id",
            "iid",
            "project_id",
            "title",
            "state",
            "issue_type",
            "confidential",
            "hidden",
            "moved",
            "due_at",
            "updated_at",
        }
        or value["project_id"] != project
        or value["issue_type"] != "ISSUE"
        or any(value[key] is not False for key in ("confidential", "hidden", "moved"))
        or value["state"] not in ("opened", "closed", "locked")
    ):
        raise ValueError()
    gid(value["issue_id"], "Issue")
    _numeric(value["iid"])
    _check_label(value["title"])
    _due(value["due_at"])
    _timestamp(value["updated_at"])


def _receipt_counts(operation, args, data):
    selected = canonical_arguments(operation, args)
    path = selected["project_path"]
    expected = {
        "account_id",
        "gitlab_subject",
        "client_id",
        "project_id",
        "project_path",
        "project",
        "project_before_response",
        "project_after_response",
        "issues_retrieved",
        "token_before",
        "token_after",
        "grant_namespace",
        "connection_revision",
        "admission_epoch",
        "account_epoch",
        "source",
        "untrusted_content",
        "metadata_retention",
        "membership_verified",
        "minimum_access_level",
        "body_retrieved",
        "comments_retrieved",
        "links_retrieved",
        "repository_retrieved",
        "confidential_retrieved",
        "recipient_authorized",
        "auto_import",
    }
    if operation == ISSUES_LIST:
        expected |= {
            "issues",
            "issue_count",
            "coverage",
            "complete",
            "partial_reason",
            "max_results",
            "issues_response",
        }
    if type(data) is not dict or set(data) - {"task_epoch"} != expected:
        raise ValueError()
    if "task_epoch" in data and (type(data["task_epoch"]) is not int or data["task_epoch"] < 0):
        raise ValueError()
    identifier = project_gid(data["project_id"])
    if (
        data["project_path"] != path
        or type(data["account_id"]) is not str
        or not _ACCOUNT.fullmatch(data["account_id"])
        or subject_gid(data["gitlab_subject"]) != data["gitlab_subject"]
        or client_uid(data["client_id"]) != data["client_id"]
        or data["grant_namespace"] != NAMESPACE
        or type(data["connection_revision"]) is not int
        or data["connection_revision"] <= 0
        or type(data["admission_epoch"]) is not int
        or data["admission_epoch"] < 0
        or type(data["account_epoch"]) is not int
        or data["account_epoch"] != data["admission_epoch"]
        or data["source"] != SOURCE
        or data["metadata_retention"] != RETENTION
        or data["untrusted_content"] is not True
        or data["membership_verified"] is not True
        or data["minimum_access_level"] != "REPORTER"
        or data["issues_retrieved"] is not (operation == ISSUES_LIST)
        or any(
            data[key] is not False
            for key in (
                "body_retrieved",
                "comments_retrieved",
                "links_retrieved",
                "repository_retrieved",
                "confidential_retrieved",
                "recipient_authorized",
                "auto_import",
            )
        )
    ):
        raise ValueError()
    _check_project(data["project"], path, identifier)
    for key in ("token_before", "token_after", "project_before_response", "project_after_response"):
        _proof(data[key])
    if operation != ISSUES_LIST:
        return None, False
    _proof(data["issues_response"])
    rows, coverage = data["issues"], data["coverage"]
    if (
        type(data["max_results"]) is not int
        or data["max_results"] != selected["max_results"]
        or type(rows) is not list
        or len(rows) > selected["max_results"]
        or type(data["issue_count"]) is not int
        or data["issue_count"] != len(rows)
        or data["complete"] is not False
        or type(coverage) is not dict
        or type(coverage.get("continuation_reported")) is not bool
        or coverage != _coverage(coverage["continuation_reported"])
        or type(coverage.get("pages")) is not int
        or any(
            coverage.get(key) is not False
            for key in (
                "total_verified",
                "atomic_snapshot",
                "includes_body",
                "includes_comments",
                "includes_links",
                "includes_confidential",
            )
        )
        or data["partial_reason"]
        != ("additional-page-reported" if coverage["continuation_reported"] else "bounded-first-page-only")
    ):
        raise ValueError()
    ids, iids = set(), set()
    for row in rows:
        _check_issue(row, identifier)
        if row["issue_id"] in ids or row["iid"] in iids:
            raise ValueError()
        ids.add(row["issue_id"])
        iids.add(row["iid"])
    return len(rows), coverage["continuation_reported"]


def _validated_evidence(operation, args, evidence):
    if type(evidence) is dict:
        if set(evidence) != {"provider", "operation", "external_id", "retrieved_at", "data", "verified"}:
            raise ValueError()
        evidence = Evidence(**evidence)
    if (
        type(evidence) is not Evidence
        or evidence.provider != PROVIDER
        or evidence.operation != operation
        or evidence.verified is not True
    ):
        raise ValueError()
    _timestamp(evidence.retrieved_at)
    count, more = _receipt_counts(operation, args, evidence.data)
    if evidence.external_id != evidence.data["project_id"]:
        raise ValueError()
    return evidence, count, more


def transient_display(operation, args, evidence):
    try:
        checked, _, _ = _validated_evidence(operation, args, evidence)
        data = checked.data
        display = {
            "metadata_retention": RETENTION,
            "project": {key: data["project"][key] for key in ("name", "archived", "last_activity_at")},
            "issues_retrieved": data["issues_retrieved"],
        }
        if operation == ISSUES_LIST:
            display |= {
                key: data[key]
                for key in ("issue_count", "max_results", "coverage", "complete", "partial_reason")
            }
            display["issues"] = [
                {key: row[key] for key in ("title", "state", "due_at", "updated_at")}
                for row in data["issues"]
            ]
        return json.loads(json.dumps(display, ensure_ascii=True))
    except (ProviderError, ValueError, KeyError, TypeError, AttributeError, OverflowError):
        return None


def durable_audit_receipt(operation, args, evidence):
    try:
        checked, _, _ = _validated_evidence(operation, args, evidence)
        return {
            "provider": PROVIDER,
            "operation": operation,
            "verified": True,
            "retrieved_at": checked.retrieved_at,
            "provider_metadata_persisted": False,
        }
    except (ProviderError, ValueError, KeyError, TypeError, AttributeError, OverflowError):
        return None


def render_gitlab_receipt(operation, args, evidence, *, profile="friend"):
    """Transient-only wording; never persist fetched metadata/counts."""
    try:
        _, count, more = _validated_evidence(operation, args, evidence)
        if operation == PROJECT_GET:
            return "I checked that GitLab project’s metadata."
        lead = "Retrieved" if profile == "robotic" else "I retrieved"
        return (
            f"{lead} metadata for {count} ordinary nonconfidential GitLab issue"
            + ("" if count == 1 else "s")
            + " in the bounded first page. "
            + ("GitLab reported further results." if more else "This is not a complete inventory.")
            + " No issue contents were read."
        )
    except (ProviderError, ValueError, KeyError, TypeError, AttributeError, OverflowError):
        return None
