"""Independent Linear user OAuth read-only project metadata and bounded issue page."""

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

NAMESPACE = "linear-read"
PROVIDER = "linear"
API = "https://api.linear.app/graphql"
PROJECT_GET = "linear.project.get"
ISSUES_LIST = "linear.issues.list"
SCOPES = frozenset({"read"})
SOURCE = "authenticated Linear GraphQL fixed read queries; independently admitted exact project"
MAX_PROJECTS = 20
MAX_RESULTS = 25
DEFAULT_RESULTS = 10
MAX_RESPONSE = 262144
MAX_SECONDS = 45.0
MAX_TOKEN = 4096
MAX_TITLE = 4096
PREVIEW = 512
_ACCOUNT = re.compile(r"[A-Za-z0-9_-]{1,128}\Z", re.ASCII)
_UUID_PATTERN = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
_GUID = re.compile(_UUID_PATTERN + r"\Z", re.ASCII)
_TOKEN = re.compile(r"[A-Za-z0-9._~+/-]{8,4096}={0,2}\Z", re.ASCII)
_TIME = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,9})?(?:Z|\+00:00)\Z", re.ASCII
)
_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}\Z", re.ASCII)
_PROJECT_TYPES = frozenset({"backlog", "canceled", "completed", "paused", "planned", "started"})
_ISSUE_TYPES = frozenset({"triage", "backlog", "unstarted", "started", "completed", "canceled", "duplicate"})
_ID_SCHEMA = _string(36, pattern="^" + _UUID_PATTERN + "$")
# Fixed named query documents and exact host-only variables. No interpolation of owner/model text.
IDENTITY_QUERY = "query VanceLinearIdentity { viewer { id active app isMe archivedAt organization { id } } organization { id } }"
PROJECT_QUERY = "query VanceLinearProject($projectId: String!) { project(id: $projectId) { id name archivedAt trashed updatedAt status { id name type } } }"
ISSUES_QUERY = "query VanceLinearIssues($projectId: String!, $first: Int!) { project(id: $projectId) { id name archivedAt trashed updatedAt status { id name type } issues(first: $first, includeArchived: false) { nodes { id identifier title archivedAt trashed updatedAt priority dueDate state { id name type } project { id } } pageInfo { hasNextPage } } } }"
CAPABILITIES = {
    PROJECT_GET: {
        "description": "Read metadata of one exact admitted active Linear project UUID. No bodies, linked resources or writes.",
        "mutation": False,
        "scopes": sorted(SCOPES),
        "parameters": _schema({"project_id": _ID_SCHEMA}, ["project_id"]),
    },
    ISSUES_LIST: {
        "description": "Read a bounded first page of nonarchived issue metadata within one exact admitted Linear project UUID. No issue descriptions, comments, assignees, links, arbitrary filters or writes.",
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


def uuid_id(value, *, argument=False):
    if type(value) is not str or not _GUID.fullmatch(value) or value.replace("-", "") == "0" * 32:
        raise ProviderError("invalid-arguments" if argument else "linear-identity-invalid")
    return value


def admitted_projects(rows):
    if type(rows) is not tuple or not 1 <= len(rows) <= MAX_PROJECTS:
        raise ProviderError("linear-admission-invalid")
    selected = {uuid_id(value) for value in rows}
    if len(selected) != len(rows):
        raise ProviderError("linear-admission-invalid")
    return frozenset(selected)


@dataclass(frozen=True)
class LinearGrant:
    namespace: str
    account_id: str
    subject: str
    organization_id: str
    revision: int
    account_epoch: int
    scopes: frozenset[str]
    project_ids: tuple[str, ...]
    actor: str
    access_token: str = field(repr=False)
    expires_at: float = 0.0


def canonical_arguments(operation, args):
    if type(operation) is not str or operation not in CAPABILITIES:
        raise ProviderError("unsupported-capability")
    _validate(args, CAPABILITIES[operation]["parameters"])
    result = {"project_id": uuid_id(args["project_id"], argument=True)}
    if operation == ISSUES_LIST:
        limit = args.get("max_results", DEFAULT_RESULTS)
        if type(limit) is not int or not 1 <= limit <= MAX_RESULTS:
            raise ProviderError("invalid-arguments")
        result["max_results"] = limit
    return result


def _text(value, limit, *, empty=False):
    try:
        return common._text(value, limit, empty=empty)
    except ProviderError:
        raise ProviderError("linear-response-invalid") from None


def _timestamp(value):
    if type(value) is not str or not _TIME.fullmatch(value):
        raise ProviderError("linear-response-invalid")
    try:
        datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (ValueError, OverflowError):
        raise ProviderError("linear-response-invalid") from None
    return value


def _utc(now):
    if type(now) not in (int, float) or not math.isfinite(now):
        raise ProviderError("linear-clock-unavailable")
    try:
        return common._utc(now)
    except ProviderError:
        raise ProviderError("linear-clock-unavailable") from None


def _date(value):
    if value is None:
        return None
    if type(value) is not str or not _DATE.fullmatch(value):
        raise ProviderError("linear-response-invalid")
    try:
        date.fromisoformat(value)
    except ValueError:
        raise ProviderError("linear-response-invalid") from None
    return value


def _label(value, limit):
    value = _text(value, limit)
    return {"text": value[:PREVIEW], "characters": len(value), "truncated": len(value) > PREVIEW}


def _status(value, types):
    if (
        type(value) is not dict
        or set(value) != {"id", "name", "type"}
        or type(value["type"]) is not str
        or value["type"] not in types
    ):
        raise ProviderError("linear-status-invalid")
    return {"status_id": uuid_id(value["id"]), "name": _text(value["name"], 256), "type": value["type"]}


def _single_id(value):
    if type(value) is not dict or set(value) != {"id"}:
        raise ProviderError("linear-identity-invalid")
    return uuid_id(value["id"])


def _verified_identity(data, subject, organization_id):
    if type(data) is not dict or set(data) != {"viewer", "organization"}:
        raise ProviderError("linear-identity-mismatch")
    user = data["viewer"]
    if (
        type(user) is not dict
        or set(user) != {"id", "active", "app", "isMe", "archivedAt", "organization"}
        or uuid_id(user["id"]) != subject
        or user["active"] is not True
        or user["app"] is not False
        or user["isMe"] is not True
        or user["archivedAt"] is not None
        or _single_id(user["organization"]) != organization_id
        or _single_id(data["organization"]) != organization_id
    ):
        raise ProviderError("linear-identity-mismatch")


def _project(value, selected):
    if (
        type(value) is not dict
        or set(value) != {"id", "name", "archivedAt", "trashed", "updatedAt", "status"}
        or uuid_id(value["id"]) != selected
        or value["archivedAt"] is not None
        or (value["trashed"] is not False and value["trashed"] is not None)
    ):
        raise ProviderError("linear-project-mismatch")
    # Keep the full bounded title transiently so a clipped tail cannot hide a change.
    return {
        "project_id": selected,
        "name": _text(value["name"], MAX_TITLE),
        "archived_at": None,
        "trashed": False,
        "updated_at": _timestamp(value["updatedAt"]),
        "status": _status(value["status"], _PROJECT_TYPES),
    }


def _project_projection(value):
    return value | {"name": _label(value["name"], MAX_TITLE)}


def _priority(value):
    if type(value) not in (int, float) or not math.isfinite(value) or value not in (0, 1, 2, 3, 4):
        raise ProviderError("linear-issue-mismatch")
    # Linear schema uses Float, but the documented priority categories are integers.
    return int(value)


def _issue(value, selected):
    if (
        type(value) is not dict
        or set(value)
        != {
            "id",
            "identifier",
            "title",
            "archivedAt",
            "trashed",
            "updatedAt",
            "priority",
            "dueDate",
            "state",
            "project",
        }
        or value["archivedAt"] is not None
        or (value["trashed"] is not False and value["trashed"] is not None)
        or _single_id(value["project"]) != selected
    ):
        raise ProviderError("linear-issue-membership-mismatch")
    return {
        "issue_id": uuid_id(value["id"]),
        "identifier": _text(value["identifier"], 128),
        "title": _label(value["title"], MAX_TITLE),
        "project_id": selected,
        "archived_at": None,
        "trashed": False,
        "updated_at": _timestamp(value["updatedAt"]),
        "priority": _priority(value["priority"]),
        "due_date": _date(value["dueDate"]),
        "status": _status(value["state"], _ISSUE_TYPES),
    }


def _coverage(continuation):
    return {
        "scope": "nonarchived-visible-issue-metadata-in-exact-project",
        "pages": 1,
        "order": "provider-returned",
        "continuation_reported": continuation,
        "atomic_snapshot": False,
        "includes_archived": False,
        "includes_descriptions": False,
        "includes_comments": False,
        "includes_assignees": False,
        "includes_links": False,
        "total_project_issues_verified": False,
    }


def _page(value, selected, limit):
    if type(value) is not dict or set(value) != {"nodes", "pageInfo"}:
        raise ProviderError("linear-page-mismatch")
    pagination, rows = value["pageInfo"], value["nodes"]
    if (
        type(pagination) is not dict
        or set(pagination) != {"hasNextPage"}
        or type(pagination["hasNextPage"]) is not bool
    ):
        raise ProviderError("linear-page-mismatch")
    if type(rows) is not list or len(rows) > limit:
        raise ProviderError("linear-response-limit")
    issues = [_issue(row, selected) for row in rows]
    if len({row["issue_id"] for row in issues}) != len(issues) or len(
        {row["identifier"] for row in issues}
    ) != len(issues):
        raise ProviderError("linear-page-mismatch")
    continuation = pagination["hasNextPage"]
    return {
        "issues": issues,
        "issue_count": len(issues),
        "coverage": _coverage(continuation),
        "complete": False,
        "partial_reason": "additional-page-reported" if continuation else "bounded-metadata-only",
    }


class LinearReadConnector:
    """Fixed Linear user OAuth query-only reads and exact project admission."""

    def __init__(
        self,
        account_id,
        subject,
        organization_id,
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
            or uuid_id(subject) != subject
            or uuid_id(organization_id) != organization_id
            or type(revision) is not int
            or revision <= 0
            or type(account_epoch) is not int
            or account_epoch < 0
            or not all(callable(value) for value in (load_grant, clock, monotonic))
        ):
            raise ProviderError("linear-connection-invalid")
        self.account_id, self.subject, self.organization_id = account_id, subject, organization_id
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
            raise ProviderError("linear-read-deadline")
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
            raise ProviderError("linear-connection-unavailable") from None
        if (
            type(grant) is not LinearGrant
            or grant.namespace != NAMESPACE
            or grant.account_id != self.account_id
            or grant.subject != self.subject
            or grant.organization_id != self.organization_id
            or grant.actor != "user"
            or type(grant.revision) is not int
            or grant.revision != self.revision
            or type(grant.account_epoch) is not int
            or grant.account_epoch != self.account_epoch
            or (expected is not None and grant != expected)
        ):
            raise ProviderError("linear-connection-changed")
        if type(grant.scopes) is not frozenset or grant.scopes != SCOPES:
            raise ProviderError("linear-scope-missing-or-unapproved")
        if selected not in admitted_projects(grant.project_ids):
            raise ProviderError("linear-not-admitted")
        if (
            type(grant.access_token) is not str
            or not 8 <= len(grant.access_token) <= MAX_TOKEN
            or not _TOKEN.fullmatch(grant.access_token)
        ):
            raise ProviderError("linear-credential-invalid")
        now = self._clock()
        if (
            type(now) not in (int, float)
            or not math.isfinite(now)
            or type(grant.expires_at) not in (int, float)
            or not now < grant.expires_at <= 253402300799
            or not math.isfinite(grant.expires_at)
        ):
            raise ProviderError("linear-reconnect-required")
        if not allowed():
            raise ProviderError("permission-revoked")
        return grant, self._remaining(deadline)

    def _get(self, kind, selected, grant, authorized, deadline, *, limit=None):
        _, remaining = self._checkpoint(selected, authorized, deadline, grant)
        if kind == "identity" and limit is None:
            query, variables = IDENTITY_QUERY, {}
        elif kind == "project" and limit is None:
            query, variables = PROJECT_QUERY, {"projectId": uuid_id(selected, argument=True)}
        elif kind == "issues" and type(limit) is int and 1 <= limit <= MAX_RESULTS:
            query, variables = ISSUES_QUERY, {"projectId": uuid_id(selected, argument=True), "first": limit}
        else:
            raise ProviderError("linear-unsupported-read")
        headers = {
            "Authorization": "Bearer " + grant.access_token,
            "Accept": "application/json",
            "Accept-Encoding": "identity",
            "Content-Type": "application/json",
        }
        response = None
        try:
            if isinstance(self._session, requests.Session):
                self._session.cookies.clear()
            response = self._session.request(
                "POST",
                API,
                json={"query": query, "variables": variables},
                headers=headers,
                timeout=(min(5.0, remaining), min(12.0, remaining)),
                allow_redirects=False,
                stream=True,
            )
            status = response.status_code
            if type(status) is not int or status != 200:
                code = (
                    {
                        401: "linear-reconnect-required",
                        403: "linear-access-denied",
                        404: "linear-resource-unavailable",
                        410: "linear-resource-unavailable",
                        429: "linear-rate-limited",
                    }.get(status, "linear-http-error")
                    if type(status) is int
                    else "linear-http-error"
                )
                raise ProviderError(code)
            if response.headers.get("Content-Type", "").split(";", 1)[
                0
            ].strip().lower() != "application/json" or response.headers.get("Content-Encoding") not in (
                None,
                "identity",
            ):
                raise ProviderError("linear-response-invalid")
            chunks, size = [], 0
            for chunk in response.iter_content(16384):
                self._checkpoint(selected, authorized, deadline, grant)
                if type(chunk) is not bytes:
                    raise ProviderError("linear-response-invalid")
                size += len(chunk)
                if size > MAX_RESPONSE:
                    raise ProviderError("linear-response-limit")
                chunks.append(chunk)
            raw = b"".join(chunks)
            value = json.loads(
                raw.decode("utf-8"),
                object_pairs_hook=_unique_json_object,
                parse_constant=_reject_json_constant,
            )
            if type(value) is not dict:
                raise ProviderError("linear-response-invalid")
            # GraphQL may return partial data with an HTTP 200. Never release it.
            if "errors" in value:
                raise ProviderError("linear-query-error")
            if set(value) != {"data"} or type(value["data"]) is not dict:
                raise ProviderError("linear-response-invalid")
            value = value["data"]
            proof = {"sha256": sha256(raw).hexdigest(), "retrieved_at": _utc(self._clock())}
            request_id = response.headers.get("x-request-id")
            if (
                type(request_id) is str
                and _GUID.fullmatch(request_id)
                and request_id.replace("-", "") != "0" * 32
            ):
                proof["request_id"] = request_id.lower()
        except requests.RequestException:
            raise ProviderError("linear-network-error") from None
        except (ValueError, TypeError, AttributeError, UnicodeError, RecursionError, OverflowError):
            raise ProviderError("linear-response-invalid") from None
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
        _verified_identity(value, grant.subject, grant.organization_id)
        return proof

    def _metadata(self, selected, grant, authorized, deadline):
        value, proof = self._get("project", selected, grant, authorized, deadline)
        if set(value) != {"project"}:
            raise ProviderError("linear-project-mismatch")
        return _project(value["project"], selected), proof

    def execute(self, operation, args, operation_id, authorized):
        selected_args = canonical_arguments(operation, args)
        selected = selected_args["project_id"]
        deadline = self._monotonic() + MAX_SECONDS
        grant, _ = self._checkpoint(selected, authorized, deadline)
        identity_before = self._identity(selected, grant, authorized, deadline)
        before, before_proof = self._metadata(selected, grant, authorized, deadline)
        result = {
            "project": _project_projection(before),
            "project_before_response": before_proof,
            "issue_metadata_retrieved": False,
        }
        if operation == ISSUES_LIST:
            limit = selected_args["max_results"]
            value, page_proof = self._get("issues", selected, grant, authorized, deadline, limit=limit)
            if (
                set(value) != {"project"}
                or type(value["project"]) is not dict
                or "issues" not in value["project"]
            ):
                raise ProviderError("linear-project-mismatch")
            raw = value["project"]
            page_project = _project({key: item for key, item in raw.items() if key != "issues"}, selected)
            if page_project != before:
                raise ProviderError("linear-project-changed")
            page = _page(raw["issues"], selected, limit)
            after, after_proof = self._metadata(selected, grant, authorized, deadline)
            if after != before:
                raise ProviderError("linear-project-changed")
            result |= page | {
                "max_results": limit,
                "project_in_page": _project_projection(page_project),
                "project_after": _project_projection(after),
                "page_response": page_proof,
                "project_after_response": after_proof,
                "issue_metadata_retrieved": True,
            }
        identity_after = self._identity(selected, grant, authorized, deadline)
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
                "linear_subject": self.subject,
                "linear_organization_id": self.organization_id,
                "grant_namespace": NAMESPACE,
                "connection_revision": self.revision,
                "admission_epoch": self.account_epoch,
                "account_epoch": self.account_epoch,
                "source": SOURCE,
                "untrusted_content": True,
                "actor": "user",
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


def _check_status(value, types):
    if (
        type(value) is not dict
        or set(value) != {"status_id", "name", "type"}
        or type(value["type"]) is not str
        or value["type"] not in types
    ):
        raise ValueError()
    uuid_id(value["status_id"])
    _text(value["name"], 256)


def _check_project(value, selected):
    if (
        type(value) is not dict
        or set(value) != {"project_id", "name", "archived_at", "trashed", "updated_at", "status"}
        or value["project_id"] != selected
        or value["archived_at"] is not None
        or value["trashed"] is not False
    ):
        raise ValueError()
    _check_label(value["name"])
    _timestamp(value["updated_at"])
    _check_status(value["status"], _PROJECT_TYPES)


def _check_issue(value, selected):
    if (
        type(value) is not dict
        or set(value)
        != {
            "issue_id",
            "identifier",
            "title",
            "project_id",
            "archived_at",
            "trashed",
            "updated_at",
            "priority",
            "due_date",
            "status",
        }
        or value["project_id"] != selected
        or value["archived_at"] is not None
        or value["trashed"] is not False
        or type(value["priority"]) is not int
    ):
        raise ValueError()
    uuid_id(value["issue_id"])
    _text(value["identifier"], 128)
    _check_label(value["title"])
    _timestamp(value["updated_at"])
    _priority(value["priority"])
    _date(value["due_date"])
    _check_status(value["status"], _ISSUE_TYPES)


def _receipt_counts(operation, args, data):
    selected = canonical_arguments(operation, args)
    required = {
        "project_id",
        "account_id",
        "linear_subject",
        "linear_organization_id",
        "grant_namespace",
        "connection_revision",
        "admission_epoch",
        "account_epoch",
        "source",
        "untrusted_content",
        "actor",
        "identity_before",
        "identity_after",
        "project",
        "project_before_response",
        "issue_metadata_retrieved",
        "descriptions_retrieved",
        "comments_retrieved",
        "assignees_retrieved",
        "links_retrieved",
        "recipient_authorized",
        "auto_import",
    }
    if operation == ISSUES_LIST:
        required |= {
            "issues",
            "issue_count",
            "coverage",
            "complete",
            "partial_reason",
            "max_results",
            "project_in_page",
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
        or uuid_id(data["linear_subject"]) != data["linear_subject"]
        or uuid_id(data["linear_organization_id"]) != data["linear_organization_id"]
        or data["grant_namespace"] != NAMESPACE
        or data["actor"] != "user"
        or type(data["connection_revision"]) is not int
        or data["connection_revision"] <= 0
        or type(data["admission_epoch"]) is not int
        or data["admission_epoch"] < 0
        or type(data["account_epoch"]) is not int
        or data["account_epoch"] != data["admission_epoch"]
        or data["source"] != SOURCE
        or data["untrusted_content"] is not True
        or data["issue_metadata_retrieved"] is not (operation == ISSUES_LIST)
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
    _proof(data["identity_before"])
    _proof(data["identity_after"])
    _proof(data["project_before_response"])
    _check_project(data["project"], selected["project_id"])
    if operation == PROJECT_GET:
        return 0, False
    _proof(data["page_response"])
    _proof(data["project_after_response"])
    for key in ("project_in_page", "project_after"):
        _check_project(data[key], selected["project_id"])
        if data[key] != data["project"]:
            raise ValueError()
    coverage, rows = data["coverage"], data["issues"]
    if (
        type(data["max_results"]) is not int
        or data["max_results"] != selected["max_results"]
        or type(rows) is not list
        or len(rows) > selected["max_results"]
        or type(data["issue_count"]) is not int
        or data["issue_count"] != len(rows)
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
        _check_issue(row, selected["project_id"])
    if len({row["issue_id"] for row in rows}) != len(rows) or len({row["identifier"] for row in rows}) != len(
        rows
    ):
        raise ValueError()
    return len(rows), coverage["continuation_reported"]


def render_linear_receipt(operation, args, evidence, *, profile="friend"):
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
            return "I checked that Linear project's metadata. Details are in activity."
        lead = "Retrieved" if profile == "robotic" else "I retrieved"
        reply = (
            f"{lead} metadata for {count} Linear issue"
            + ("" if count == 1 else "s")
            + " from the bounded first page."
        )
        reply += (
            " Linear reported another page; this is a partial result."
            if continuation
            else " Linear reported no additional page for this read."
        )
        return reply + " This isn't a complete project inventory. Details are in activity."
    except (ProviderError, ValueError, KeyError, TypeError, AttributeError, OverflowError):
        return None
