"""Bounded delegated Microsoft Graph To Do reads for independently admitted lists.

An expiring host-verified Graph access token is opaque to VANCE. The separate
admission binds the exact Microsoft tenant and user object ID, and only owned
list IDs selected by the owner. No token acquisition, refresh, write, arbitrary
Graph endpoint, task body, checklist, attachment, or linked-resource access.
"""

from dataclasses import dataclass, field
from datetime import datetime, timezone
from hashlib import sha256
import json
import math
import re
import time
import unicodedata
from urllib.parse import parse_qsl, quote, unquote, urlsplit

import requests

from .contracts import Evidence, ProviderError
from .google import _schema, _string, _validate, _unique_json_object, _reject_json_constant


PROVIDER = "microsoft-todo"
NAMESPACE = "microsoft-todo-read"
API = "https://graph.microsoft.com/v1.0"
LISTS_LIST = "microsoft.todo.lists.list"
TASKS_LIST = "microsoft.todo.tasks.list"
USER_READ = "User.Read"
TASKS_READ = "Tasks.Read"
SCOPES = frozenset({USER_READ, TASKS_READ})
PERSONAL_TENANT = "9188040d-6c67-4c5b-b112-36a304b66dad"
MAX_LISTS = 8
MAX_RESULTS = 30
PAGE_SIZE = 10
MAX_PAGES = 3
MAX_PAGE_ROWS = 100
MAX_RESPONSE = 262144
MAX_SECONDS = 45.0
MAX_ID = 512
MAX_NAME = 256
MAX_TITLE = 512
MAX_TOKEN = 8192
_ACCOUNT = re.compile(r"[A-Za-z0-9_-]{1,128}\Z")
_GUID = re.compile(r"[0-9A-Fa-f]{8}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{12}\Z")
_ID = re.compile(r"[A-Za-z0-9_+/-]{1,510}={0,2}\Z")
_TOKEN = re.compile(r"[A-Za-z0-9._~+/-]+={0,2}\Z")
_HASH = re.compile(r"[a-f0-9]{64}\Z")
_LOCAL_DATE = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,7})?(?:Z|[+-]\d{2}:\d{2})?\Z")
_LIST_FIELDS = "id,displayName,isOwner,isShared,wellknownListName"
_TASK_FIELDS = "id,title,status,importance,dueDateTime,completedDateTime,lastModifiedDateTime"
_LIST_KINDS = {"none", "defaultList", "flaggedEmails", "unknownFutureValue"}
_TASK_STATUS = {"notStarted", "inProgress", "completed", "waitingOnOthers", "deferred"}
_IMPORTANCE = {"low", "normal", "high"}
_PARTIAL_REASONS = {"result-limit", "page-limit", "continuation-unverified", "page-unavailable"}

CAPABILITIES = {
    LISTS_LIST: {
        "description": "Get current metadata of the explicitly admitted owned Microsoft To Do lists, not all lists in the mailbox.",
        "mutation": False,
        "scopes": [USER_READ, TASKS_READ],
        "parameters": _schema({}, []),
    },
    TASKS_LIST: {
        "description": "List a bounded number of tasks from exactly one admitted Microsoft To Do list by literal ID or exact name. Includes status and due date; not body, checklist, attachments, or task modification.",
        "mutation": False,
        "scopes": [USER_READ, TASKS_READ],
        "parameters": _schema(
            {
                "selector_type": {"type": "string", "enum": ["id", "name"], "minLength": 2, "maxLength": 4},
                "selector": _string(MAX_ID),
                "max_results": {"type": "integer", "minimum": 1, "maximum": MAX_RESULTS},
            },
            ["selector_type", "selector"],
        ),
    },
}


def principal_id(value):
    """Canonical nonzero Entra object/tenant GUID, not an email or mutable UPN."""
    if type(value) is not str or not _GUID.fullmatch(value) or value.replace("-", "") == "0" * 32:
        raise ProviderError("microsoft-todo-identity-invalid")
    return value.lower()


def list_id(value, *, argument=False):
    # Graph IDs are opaque. Admit the bounded supported ASCII ID alphabet;
    # slash/equal/plus are always encoded as one exact URL path segment.
    if type(value) is not str or not _ID.fullmatch(value) or not any(char.isalnum() for char in value):
        raise ProviderError("invalid-arguments" if argument else "microsoft-todo-response-invalid")
    return value


def _text(value, limit, *, empty=False, multiline=False):
    if type(value) is not str or len(value) > limit or (not empty and not value.strip()):
        raise ProviderError("microsoft-todo-response-invalid")
    try:
        value.encode("utf-8")
    except UnicodeError:
        raise ProviderError("microsoft-todo-response-invalid") from None
    if any(
        unicodedata.category(char).startswith("C")
        and char not in "\u200c\u200d"
        and not (multiline and char in "\n\r\t")
        for char in value
    ):
        raise ProviderError("microsoft-todo-response-invalid")
    return value


def list_name(value, *, argument=False):
    try:
        return _text(value, MAX_NAME)
    except ProviderError:
        raise ProviderError("invalid-arguments" if argument else "microsoft-todo-response-invalid") from None


def name_key(value, *, argument=False):
    return unicodedata.normalize("NFC", list_name(value, argument=argument)).casefold()


def _utc(now):
    try:
        return datetime.fromtimestamp(now, timezone.utc).isoformat()
    except (ValueError, OverflowError, TypeError, OSError):
        raise ProviderError("microsoft-todo-clock-unavailable") from None


def _timestamp(value):
    value = _text(value, 80)
    try:
        date = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if date.tzinfo is None or date.utcoffset() is None:
            raise ValueError()
    except (ValueError, OverflowError):
        raise ProviderError("microsoft-todo-response-invalid") from None
    return value


def _date_zone(value):
    if value is None:
        return None
    if type(value) is not dict:
        raise ProviderError("microsoft-todo-response-invalid")
    date, zone = value.get("dateTime"), value.get("timeZone")
    if type(date) is not str or not _LOCAL_DATE.fullmatch(date):
        raise ProviderError("microsoft-todo-response-invalid")
    try:
        datetime.fromisoformat(date.replace("Z", "+00:00"))
    except (ValueError, OverflowError):
        raise ProviderError("microsoft-todo-response-invalid") from None
    # A Windows or Graph time zone is retained exactly; no guessed IANA mapping
    # or inferred UTC date/overdue conclusion is made here.
    return {"date_time": date, "time_zone": _text(zone, 128)}


def _enum(value, choices):
    if type(value) is not str or value not in choices:
        raise ProviderError("microsoft-todo-response-invalid")
    return value


def _boolean(value):
    if type(value) is not bool:
        raise ProviderError("microsoft-todo-response-invalid")
    return value


def _title(value):
    text = _text(value, MAX_RESPONSE, empty=True, multiline=True)
    return {"text": text[:MAX_TITLE], "characters": len(text), "truncated": len(text) > MAX_TITLE}


@dataclass(frozen=True)
class TodoListBinding:
    list_id: str
    display_name: str


def _bindings(rows):
    if type(rows) is not tuple or not 1 <= len(rows) <= MAX_LISTS:
        raise ProviderError("microsoft-todo-lists-invalid")
    ids = set()
    for row in rows:
        if type(row) is not TodoListBinding or list_id(row.list_id) in ids:
            raise ProviderError("microsoft-todo-lists-invalid")
        list_name(row.display_name)
        ids.add(row.list_id)
    return rows


@dataclass(frozen=True)
class MicrosoftTodoGrant:
    namespace: str
    account_id: str
    subject: str
    tenant_id: str
    revision: int
    account_epoch: int  # Separate namespace admission epoch, not task epoch.
    scopes: frozenset[str]
    lists: tuple[TodoListBinding, ...]
    access_token: str = field(repr=False)
    expires_at: float


def resolve_list(grant, selector_type, selector):
    """Resolve exactly one admitted list; ambiguous names never pick a winner."""
    if type(grant) is not MicrosoftTodoGrant:
        raise ProviderError("microsoft-todo-connection-changed")
    if selector_type == "id":
        wanted = list_id(selector, argument=True)
        matches = [row for row in _bindings(grant.lists) if row.list_id == wanted]
    elif selector_type == "name":
        wanted = name_key(selector, argument=True)
        matches = [row for row in _bindings(grant.lists) if name_key(row.display_name) == wanted]
    else:
        raise ProviderError("invalid-arguments")
    if not matches:
        raise ProviderError("microsoft-todo-list-not-admitted")
    if len(matches) != 1:
        raise ProviderError("microsoft-todo-list-name-ambiguous")
    return matches[0]


def _list_metadata(value, expected):
    if type(value) is not dict or list_id(value.get("id")) != expected:
        raise ProviderError("microsoft-todo-result-mismatch")
    if _boolean(value.get("isOwner")) is not True:
        # Tasks.Read may include others' shared lists; this independent grant
        # is intentionally narrower than that provider capability.
        raise ProviderError("microsoft-todo-list-not-owned")
    return {
        "list_id": expected,
        "display_name": list_name(value.get("displayName")),
        "is_owner": True,
        "is_shared": _boolean(value.get("isShared")),
        "well_known": _enum(value.get("wellknownListName"), _LIST_KINDS),
    }


def _task(value):
    if type(value) is not dict:
        raise ProviderError("microsoft-todo-response-invalid")
    return {
        "task_id": list_id(value.get("id")),
        "title": _title(value.get("title")),
        "status": _enum(value.get("status"), _TASK_STATUS),
        "importance": _enum(value.get("importance"), _IMPORTANCE),
        "due": _date_zone(value.get("dueDateTime")),
        "completed": _date_zone(value.get("completedDateTime")),
        "updated_at": _timestamp(value.get("lastModifiedDateTime")),
    }


def _list_url(identifier):
    return API + "/me/todo/lists/" + quote(identifier, safe="")


def _next_url(value, identifier, page_size):
    """Constrain the opaque Graph nextLink to the same exact task collection."""
    if (
        type(value) is not str
        or not 1 <= len(value) <= 8192
        or not value.isascii()
        or any(char.isspace() for char in value)
    ):
        return None
    try:
        parsed = urlsplit(value)
        prefix, suffix = "/v1.0/me/todo/lists/", "/tasks"
        if (
            parsed.scheme != "https"
            or parsed.netloc != "graph.microsoft.com"
            or parsed.fragment
            or parsed.username
            or parsed.password
            or not parsed.path.startswith(prefix)
            or not parsed.path.endswith(suffix)
        ):
            return None
        segment = parsed.path[len(prefix) : -len(suffix)]
        if not segment or "/" in segment or unquote(segment, errors="strict") != identifier:
            return None
        pairs = parse_qsl(
            parsed.query, strict_parsing=True, keep_blank_values=True, max_num_fields=6, errors="strict"
        )
        params = {}
        for key, item in pairs:
            key = key.casefold()
            if key not in {"$skiptoken", "$skip", "$top", "$select"} or key in params or not item:
                return None
            params[key] = item
        if ("$skiptoken" in params) == ("$skip" in params):
            return None
        if "$skiptoken" in params and (
            len(params["$skiptoken"]) > 4096 or any(ord(char) < 32 for char in params["$skiptoken"])
        ):
            return None
        if "$skip" in params and (
            not re.fullmatch(r"[0-9]{1,9}", params["$skip"]) or int(params["$skip"]) <= 0
        ):
            return None
        if "$top" in params and (
            not re.fullmatch(r"[0-9]{1,3}", params["$top"]) or not 1 <= int(params["$top"]) <= page_size
        ):
            return None
        if "$select" in params and set(params["$select"].split(",")) != set(_TASK_FIELDS.split(",")):
            return None
        return value  # Never reconstruct/extract the continuation token.
    except (ValueError, UnicodeError):
        return None


class MicrosoftTodoConnector:
    """Only fixed Graph v1.0 delegated reads with current admission and scope."""

    def __init__(
        self,
        account_id,
        subject,
        tenant_id,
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
            or principal_id(subject) != subject
            or principal_id(tenant_id) != tenant_id
            or type(revision) is not int
            or revision <= 0
            or type(account_epoch) is not int
            or account_epoch < 0
            or not all(callable(item) for item in (load_grant, clock, monotonic))
        ):
            raise ProviderError("microsoft-todo-connection-invalid")
        self.account_id, self.subject, self.tenant_id = account_id, subject, tenant_id
        self.revision, self.account_epoch = revision, account_epoch
        self._load_grant, self._clock, self._monotonic = load_grant, clock, monotonic
        self._session = requests.Session() if session is None else session
        self._owns_session = session is None
        if isinstance(self._session, requests.Session):
            self._session.trust_env = False
            self._session.auth = None
            self._session.verify = True
            self._session.cert = None
            self._session.proxies.clear()
        self._closed = False

    def close(self):
        self._closed = True
        if self._owns_session:
            self._session.close()

    def _remaining(self, deadline):
        remaining = deadline - self._monotonic()
        if not math.isfinite(remaining) or remaining <= 0:
            raise ProviderError("microsoft-todo-read-deadline")
        return remaining

    def _checkpoint(self, authorized, deadline, expected=None):
        def allowed():
            try:
                return not self._closed and authorized() is True
            except Exception:
                return False

        self._remaining(deadline)
        if not allowed():
            raise ProviderError("permission-revoked")
        try:
            grant = self._load_grant(self.account_id)
        except Exception:
            raise ProviderError("microsoft-todo-connection-unavailable") from None
        if (
            type(grant) is not MicrosoftTodoGrant
            or grant.namespace != NAMESPACE
            or grant.account_id != self.account_id
            or grant.subject != self.subject
            or grant.tenant_id != self.tenant_id
            or type(grant.revision) is not int
            or grant.revision != self.revision
            or type(grant.account_epoch) is not int
            or grant.account_epoch != self.account_epoch
            or expected is not None
            and grant != expected
        ):
            raise ProviderError("microsoft-todo-connection-changed")
        if type(grant.scopes) is not frozenset or grant.scopes != SCOPES:
            raise ProviderError("microsoft-todo-scope-missing-or-unapproved")
        _bindings(grant.lists)
        if (
            type(grant.access_token) is not str
            or not 8 <= len(grant.access_token) <= MAX_TOKEN
            or not _TOKEN.fullmatch(grant.access_token)
        ):
            raise ProviderError("microsoft-todo-credential-invalid")
        now = self._clock()
        if (
            type(now) not in (int, float)
            or not math.isfinite(now)
            or type(grant.expires_at) not in (int, float)
            or not math.isfinite(grant.expires_at)
            or grant.expires_at <= now
        ):
            raise ProviderError("microsoft-todo-reconnect-required")
        if not allowed():
            raise ProviderError("permission-revoked")
        return grant, self._remaining(deadline)

    def _get(self, url, params, grant, authorized, deadline):
        _, remaining = self._checkpoint(authorized, deadline, grant)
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
                timeout=(min(5.0, remaining), min(12.0, remaining)),
                allow_redirects=False,
                stream=True,
            )
            status = response.status_code
            if type(status) is not int or status != 200:
                error = {
                    401: "microsoft-todo-reconnect-required",
                    403: "microsoft-todo-access-denied",
                    404: "microsoft-todo-resource-unavailable",
                    410: "microsoft-todo-resource-unavailable",
                    429: "microsoft-todo-rate-limited",
                }.get(status, "microsoft-todo-http-error")
                raise ProviderError(
                    error, retryable=type(status) is int and (status == 429 or 500 <= status <= 599)
                )
            if response.headers.get("Content-Type", "").split(";", 1)[
                0
            ].strip().lower() != "application/json" or response.headers.get("Content-Encoding") not in (
                None,
                "identity",
            ):
                raise ProviderError("microsoft-todo-response-invalid")
            chunks, size = [], 0
            for chunk in response.iter_content(16384):
                self._remaining(deadline)
                if type(chunk) is not bytes:
                    raise ProviderError("microsoft-todo-response-invalid")
                size += len(chunk)
                if size > MAX_RESPONSE:
                    raise ProviderError("microsoft-todo-response-limit")
                chunks.append(chunk)
            raw = b"".join(chunks)
            value = json.loads(
                raw.decode("utf-8"),
                object_pairs_hook=_unique_json_object,
                parse_constant=_reject_json_constant,
            )
            if type(value) is not dict:
                raise ProviderError("microsoft-todo-response-invalid")
            provenance = {"sha256": sha256(raw).hexdigest(), "retrieved_at": _utc(self._clock())}
            request_id = response.headers.get("request-id")
            if (
                type(request_id) is str
                and _GUID.fullmatch(request_id)
                and request_id.replace("-", "") != "0" * 32
            ):
                provenance["request_id"] = request_id.lower()
        except requests.RequestException:
            raise ProviderError("microsoft-todo-network-error", retryable=True) from None
        except (ValueError, TypeError, AttributeError, UnicodeError, RecursionError, OverflowError):
            raise ProviderError("microsoft-todo-response-invalid") from None
        finally:
            if response is not None:
                try:
                    response.close()
                except Exception:
                    raise ProviderError("microsoft-todo-network-error", retryable=True) from None
        self._checkpoint(authorized, deadline, grant)
        return value, provenance

    def _identity(self, grant, authorized, deadline):
        user, _ = self._get(API + "/me", {"$select": "id"}, grant, authorized, deadline)
        if principal_id(user.get("id")) != grant.subject:
            raise ProviderError("microsoft-todo-identity-mismatch")
        if grant.tenant_id != PERSONAL_TENANT:
            organization, _ = self._get(API + "/organization", {"$select": "id"}, grant, authorized, deadline)
            rows = organization.get("value")
            if (
                type(rows) is not list
                or len(rows) != 1
                or type(rows[0]) is not dict
                or "@odata.nextLink" in organization
                or principal_id(rows[0].get("id")) != grant.tenant_id
            ):
                raise ProviderError("microsoft-todo-tenant-mismatch")

    def _metadata(self, binding, grant, authorized, deadline):
        value, source = self._get(
            _list_url(binding.list_id), {"$select": _LIST_FIELDS}, grant, authorized, deadline
        )
        return _list_metadata(value, binding.list_id), source

    def _lists(self, grant, authorized, deadline):
        items, unavailable, responses = [], [], []
        for binding in _bindings(grant.lists):
            try:
                item, source = self._metadata(binding, grant, authorized, deadline)
            except ProviderError as error:
                if error.code not in {"microsoft-todo-resource-unavailable", "microsoft-todo-list-not-owned"}:
                    raise
                unavailable.append(binding.list_id)
                continue
            items.append(item)
            responses.append(source)
        return {
            "lists": items,
            "admitted_count": len(grant.lists),
            "unavailable_ids": unavailable,
            "responses": responses,
            "complete": not unavailable,
            "partial_reason": "admitted-list-unavailable" if unavailable else None,
            "coverage": "admitted-owned-list metadata only; not all mailbox lists",
        }

    def _tasks(self, binding, selector_type, selector, limit, grant, authorized, deadline):
        metadata, before = self._metadata(binding, grant, authorized, deadline)
        if selector_type == "name" and name_key(metadata["display_name"]) != name_key(
            selector, argument=True
        ):
            raise ProviderError("microsoft-todo-list-name-changed")
        page_size = min(PAGE_SIZE, limit)
        url = _list_url(binding.list_id) + "/tasks"
        params: dict[str, str] | None = {"$select": _TASK_FIELDS, "$top": str(page_size)}
        items: list[dict] = []
        pages: list[dict] = []
        ids, links = set(), set()
        partial = None
        for page in range(MAX_PAGES):
            try:
                value, source = self._get(url, params, grant, authorized, deadline)
            except ProviderError as error:
                if not pages or not error.retryable:
                    raise
                partial = "page-unavailable"
                break
            rows = value.get("value")
            if type(rows) is not list or len(rows) > MAX_PAGE_ROWS:
                raise ProviderError("microsoft-todo-response-invalid")
            pages.append(source)
            overflow = False
            for row in rows:
                task = _task(row)
                if task["task_id"] in ids:
                    raise ProviderError("microsoft-todo-result-inconsistent")
                ids.add(task["task_id"])
                if len(items) < limit:
                    items.append(task)
                else:
                    overflow = True
            more = "@odata.nextLink" in value
            if overflow or (more and len(items) >= limit):
                partial = "result-limit"
                break
            if not more:
                break
            if page == MAX_PAGES - 1:
                partial = "page-limit"
                break
            following = _next_url(value["@odata.nextLink"], binding.list_id, page_size)
            if following is None or following in links:
                partial = "continuation-unverified"
                break
            links.add(following)
            url, params = following, None
        check, after = self._metadata(binding, grant, authorized, deadline)
        if check != metadata:
            raise ProviderError("microsoft-todo-list-changed")
        return {
            "list": metadata,
            "list_id": binding.list_id,
            "selector_type": selector_type,
            "selector": selector,
            "max_results": limit,
            "tasks": items,
            "pages": pages,
            "list_before": before,
            "list_after": after,
            "complete": partial is None,
            "partial_reason": partial,
            "coverage": "one admitted owned list; bounded task metadata only, no body/checklist/attachments/links",
        }

    def execute(self, operation, args, operation_id, authorized):
        if type(operation) is not str or operation not in CAPABILITIES:
            raise ProviderError("unsupported-capability")
        _validate(args, CAPABILITIES[operation]["parameters"])
        deadline = self._monotonic() + MAX_SECONDS
        grant, _ = self._checkpoint(authorized, deadline)
        binding = None
        if operation == TASKS_LIST:
            binding = resolve_list(grant, args["selector_type"], args["selector"])
        self._identity(grant, authorized, deadline)
        if binding is None:
            result, external_id = self._lists(grant, authorized, deadline), None
        else:
            result = self._tasks(
                binding,
                args["selector_type"],
                args["selector"],
                args.get("max_results", PAGE_SIZE),
                grant,
                authorized,
                deadline,
            )
            external_id = binding.list_id
        self._identity(grant, authorized, deadline)
        self._checkpoint(authorized, deadline, grant)
        return Evidence(
            PROVIDER,
            operation,
            external_id,
            _utc(self._clock()),
            result
            | {
                "account_id": self.account_id,
                "microsoft_subject": self.subject,
                "microsoft_tenant_id": self.tenant_id,
                "tenant_verification": "personal-tenant-attestation-and-me"
                if self.tenant_id == PERSONAL_TENANT
                else "organization-id-bracketed",
                "connection_revision": self.revision,
                "admission_epoch": self.account_epoch,
                "account_epoch": self.account_epoch,
                "grant_namespace": NAMESPACE,
                "untrusted_content": True,
                "source": "authenticated Microsoft Graph v1.0 delegated GET; independently admitted read grant",
            },
        )


def _check_source(value):
    if type(value) is not dict or set(value) not in (
        {"sha256", "retrieved_at"},
        {"sha256", "retrieved_at", "request_id"},
    ):
        raise ValueError()
    if not _HASH.fullmatch(_text(value["sha256"], 64)):
        raise ValueError()
    _timestamp(value["retrieved_at"])
    if "request_id" in value and principal_id(value["request_id"]) != value["request_id"]:
        raise ValueError()


def _check_list(value):
    if (
        type(value) is not dict
        or set(value) != {"list_id", "display_name", "is_owner", "is_shared", "well_known"}
        or value["is_owner"] is not True
    ):
        raise ValueError()
    list_name(value["display_name"])
    _boolean(value["is_shared"])
    _enum(value["well_known"], _LIST_KINDS)
    return list_id(value["list_id"])


def _check_task(value):
    if type(value) is not dict or set(value) != {
        "task_id",
        "title",
        "status",
        "importance",
        "due",
        "completed",
        "updated_at",
    }:
        raise ValueError()
    title = value["title"]
    if type(title) is not dict or set(title) != {"text", "characters", "truncated"}:
        raise ValueError()
    text = _text(title["text"], MAX_TITLE, empty=True, multiline=True)
    chars, truncated = title["characters"], title["truncated"]
    if (
        type(chars) is not int
        or not 0 <= chars <= MAX_RESPONSE
        or len(text) != min(chars, MAX_TITLE)
        or type(truncated) is not bool
        or truncated != (chars > MAX_TITLE)
    ):
        raise ValueError()
    _enum(value["status"], _TASK_STATUS)
    _enum(value["importance"], _IMPORTANCE)
    for label in ("due", "completed"):
        pair = value[label]
        if pair is not None:
            if type(pair) is not dict or set(pair) != {"date_time", "time_zone"}:
                raise ValueError()
            _date_zone({"dateTime": pair["date_time"], "timeZone": pair["time_zone"]})
    _timestamp(value["updated_at"])
    return list_id(value["task_id"])


def render_microsoft_todo_receipt(operation, args, evidence, *, profile="friend"):
    """Plain deterministic coverage; never speak raw provider list/task titles."""
    try:
        if type(evidence) is dict:
            evidence = Evidence(**evidence)
        if (
            not isinstance(evidence, Evidence)
            or evidence.provider != PROVIDER
            or evidence.operation != operation
            or evidence.verified is not True
            or operation not in CAPABILITIES
            or type(evidence.data) is not dict
        ):
            return None
        _validate(args, CAPABILITIES[operation]["parameters"])
        data = evidence.data
        _timestamp(evidence.retrieved_at)
        tenant = principal_id(data["microsoft_tenant_id"])
        if (
            tenant != data["microsoft_tenant_id"]
            or principal_id(data["microsoft_subject"]) != data["microsoft_subject"]
            or data.get("tenant_verification")
            != (
                "personal-tenant-attestation-and-me"
                if tenant == PERSONAL_TENANT
                else "organization-id-bracketed"
            )
            or data.get("grant_namespace") != NAMESPACE
            or data.get("untrusted_content") is not True
            or not _ACCOUNT.fullmatch(data["account_id"])
            or type(data.get("connection_revision")) is not int
            or data["connection_revision"] <= 0
            or type(data.get("admission_epoch")) is not int
            or data["admission_epoch"] < 0
            or type(data.get("account_epoch")) is not int
            or data["account_epoch"] != data["admission_epoch"]
            or type(data.get("complete")) is not bool
        ):
            return None
        lead = "Retrieved" if profile == "robotic" else "I found"
        if operation == LISTS_LIST:
            if (
                evidence.external_id is not None
                or type(data.get("lists")) is not list
                or type(data.get("unavailable_ids")) is not list
                or type(data.get("responses")) is not list
                or type(data.get("admitted_count")) is not int
                or not 1 <= data["admitted_count"] <= MAX_LISTS
            ):
                return None
            present = [_check_list(item) for item in data["lists"]]
            unavailable = [list_id(item) for item in data["unavailable_ids"]]
            if (
                len(present) + len(unavailable) != data["admitted_count"]
                or len(set(present + unavailable)) != data["admitted_count"]
                or len(data["responses"]) != len(present)
                or data["complete"] != (not unavailable)
                or data.get("partial_reason") != ("admitted-list-unavailable" if unavailable else None)
            ):
                return None
            for source in data["responses"]:
                _check_source(source)
            if not present:
                return "I couldn't verify any admitted Microsoft To Do lists. They may be unavailable."
            unavailable_noun = "list" if len(unavailable) == 1 else "lists"
            suffix = (
                f" {len(unavailable)} admitted {unavailable_noun} could not be verified."
                if unavailable
                else ""
            )
            noun = "list" if data["admitted_count"] == 1 else "lists"
            return f"{lead} {len(present)} of {data['admitted_count']} admitted Microsoft To Do {noun}.{suffix} Details are in activity."
        identifier = _check_list(data["list"])
        selector_type, selector = args["selector_type"], args["selector"]
        limit = args.get("max_results", PAGE_SIZE)
        if (
            evidence.external_id != identifier
            or data.get("list_id") != identifier
            or data.get("selector_type") != selector_type
            or data.get("selector") != selector
            or type(data.get("max_results")) is not int
            or data["max_results"] != limit
            or (selector_type == "id" and list_id(selector, argument=True) != identifier)
            or (
                selector_type == "name"
                and name_key(selector, argument=True) != name_key(data["list"]["display_name"])
            )
            or type(data.get("tasks")) is not list
            or len(data["tasks"]) > limit
            or type(data.get("pages")) is not list
            or not 1 <= len(data["pages"]) <= MAX_PAGES
        ):
            return None
        ids = [_check_task(item) for item in data["tasks"]]
        if len(set(ids)) != len(ids):
            return None
        for source in [data["list_before"], *data["pages"], data["list_after"]]:
            _check_source(source)
        partial = data.get("partial_reason")
        if (
            data["complete"]
            and partial is not None
            or not data["complete"]
            and partial not in _PARTIAL_REASONS
        ):
            return None
        if (
            partial == "result-limit"
            and len(ids) != limit
            or partial == "page-limit"
            and len(data["pages"]) != MAX_PAGES
        ):
            return None
        detail = (
            " More tasks may remain; this is a partial read."
            if not data["complete"]
            else " The checked pages show no more results."
        )
        noun = "task" if len(ids) == 1 else "tasks"
        return (
            f"{lead} {len(ids)} {noun} in the selected Microsoft To Do list.{detail} Details are in activity."
        )
    except (
        ProviderError,
        KeyError,
        ValueError,
        TypeError,
        AttributeError,
        UnicodeError,
        RecursionError,
        OverflowError,
    ):
        return None
