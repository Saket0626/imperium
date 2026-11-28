"""Exact Dropbox user-linked metadata RPCs. No content, sharing, traversal or writes."""

from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from hashlib import sha256
import json
import math
import re
import threading
import time
from typing import Any
import unicodedata

import requests

from .contracts import Evidence, ProviderError
from .google import _schema, _string, _validate, _unique_json_object, _reject_json_constant

PROVIDER = "dropbox"
NAMESPACE = "dropbox-read"
API = "https://api.dropboxapi.com/2"
ACCOUNT_PATH = "/users/get_current_account"
METADATA_PATH = "/files/get_metadata"
LIST_PATH = "/files/list_folder"
METADATA_GET = "dropbox.metadata.get"
FOLDER_LIST = "dropbox.folder.list"
ACCOUNT_READ = "account_info.read"
FILES_READ = "files.metadata.read"
SCOPES = frozenset({ACCOUNT_READ, FILES_READ})
MAX_ITEMS = 20
MAX_RESULTS = 20
DEFAULT_RESULTS = 10
MAX_PROVIDER_ROWS = 40
MAX_RESPONSE = 524288
MAX_SECONDS = 45.0
MAX_TOKEN = 8192
_ID = re.compile(r"id:[A-Za-z0-9_-]{6,256}\Z", re.ASCII)
_ACCOUNT = re.compile(r"[A-Za-z0-9_-]{1,128}\Z", re.ASCII)
_SUBJECT = re.compile(r"dbid:[A-Za-z0-9_-]{6,256}\Z", re.ASCII)
_TEAM = re.compile(r"dbtid:[A-Za-z0-9_-]{6,256}\Z", re.ASCII)
_MEMBER = re.compile(r"dbmid:[A-Za-z0-9_-]{6,256}\Z", re.ASCII)
_NS = re.compile(r"[1-9][0-9]{0,19}\Z", re.ASCII)
_TOKEN = re.compile(r"[\x21-\x7e]{8,8192}\Z", re.ASCII)
_REV = re.compile(r"[A-Za-z0-9_-]{1,128}\Z", re.ASCII)
_HASH = re.compile(r"[a-f0-9]{64}\Z", re.ASCII)
_REQUEST_ID = re.compile(r"[A-Za-z0-9_-]{1,128}\Z", re.ASCII)
_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,9})?Z\Z", re.ASCII)
_ID_ARG = _string(259, pattern=r"^id:[A-Za-z0-9_-]{6,256}$")
_LIMIT_ARG = {"type": "integer", "minimum": 1, "maximum": MAX_RESULTS}
CAPABILITIES = {
    METADATA_GET: {
        "description": "Read metadata of one exact admitted Dropbox file or folder ID. No file contents.",
        "mutation": False,
        "scopes": sorted(SCOPES),
        "parameters": _schema({"item_id": _ID_ARG}, ["item_id"]),
    },
    FOLDER_LIST: {
        "description": "Read one bounded nonrecursive Dropbox metadata page for an exact admitted folder ID; no content, mounted traversal or pagination.",
        "mutation": False,
        "scopes": sorted(SCOPES),
        "parameters": _schema({"folder_id": _ID_ARG, "max_results": _LIMIT_ARG}, ["folder_id"]),
    },
}


def _match(value, pattern):
    return type(value) is str and pattern.fullmatch(value) is not None


def item_id(value, *, argument=False):
    if not _match(value, _ID):
        raise ProviderError("invalid-arguments" if argument else "dropbox-response-invalid")
    return value


def _namespace(value):
    if not _match(value, _NS) or int(value) >= 2**64:
        raise ProviderError("dropbox-root-invalid")
    return value


@dataclass(frozen=True)
class DropboxRootBinding:
    kind: str
    root_namespace_id: str
    home_namespace_id: str
    team_id: str | None
    team_member_id: str | None


def root_binding(value):
    if type(value) is dict:
        if set(value) != {"kind", "root_namespace_id", "home_namespace_id", "team_id", "team_member_id"}:
            raise ProviderError("dropbox-root-invalid")
        value = DropboxRootBinding(**value)
    if type(value) is not DropboxRootBinding or value.kind not in ("user", "team"):
        raise ProviderError("dropbox-root-invalid")
    root, home = _namespace(value.root_namespace_id), _namespace(value.home_namespace_id)
    if (
        (root == home) != (value.kind == "user")
        or (value.team_id is None) != (value.team_member_id is None)
        or value.kind == "team"
        and value.team_id is None
        or value.team_id is not None
        and not _match(value.team_id, _TEAM)
        or value.team_member_id is not None
        and not _match(value.team_member_id, _MEMBER)
    ):
        raise ProviderError("dropbox-root-invalid")
    return value


@dataclass(frozen=True)
class DropboxItemBinding:
    item_id: str
    kind: str


def admitted_items(values):
    if type(values) is not tuple or not 1 <= len(values) <= MAX_ITEMS:
        raise ProviderError("dropbox-admission-invalid")
    result = {}
    for row in values:
        if type(row) is not DropboxItemBinding or row.kind not in ("file", "folder"):
            raise ProviderError("dropbox-admission-invalid")
        identifier = item_id(row.item_id)
        if identifier in result:
            raise ProviderError("dropbox-admission-invalid")
        result[identifier] = row.kind
    return result


@dataclass(frozen=True)
class DropboxGrant:
    namespace: str
    account_id: str
    subject: str
    root: DropboxRootBinding
    revision: int
    account_epoch: int
    scopes: frozenset[str]
    items: tuple[DropboxItemBinding, ...]
    access_token: str = field(repr=False)
    expires_at: float = 0.0


def canonical_arguments(operation, args):
    if type(operation) is not str or operation not in CAPABILITIES:
        raise ProviderError("unsupported-capability")
    _validate(args, CAPABILITIES[operation]["parameters"])
    if operation == METADATA_GET:
        return {"item_id": item_id(args["item_id"], argument=True)}
    count = args.get("max_results", DEFAULT_RESULTS)
    if type(count) is not int or not 1 <= count <= MAX_RESULTS:
        raise ProviderError("invalid-arguments")
    return {"folder_id": item_id(args["folder_id"], argument=True), "max_results": count}


def _text(value, limit, *, empty=False):
    if (
        type(value) is not str
        or len(value) > limit
        or not empty
        and not value.strip()
        or any(unicodedata.category(char).startswith("C") and char not in "\u200c\u200d" for char in value)
    ):
        raise ProviderError("dropbox-response-invalid")
    return value


def _path(value):
    value = _text(value, 2048)
    if (
        not value.startswith("/")
        or "\\" in value
        or any(part in ("", ".", "..") for part in value[1:].split("/"))
    ):
        raise ProviderError("dropbox-path-unverified")
    return value


def _date(value):
    if not _match(value, _DATE):
        raise ProviderError("dropbox-response-invalid")
    try:
        datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (ValueError, OverflowError):
        raise ProviderError("dropbox-response-invalid") from None
    return value


def _utc(now):
    try:
        if type(now) not in (int, float) or not math.isfinite(now):
            raise ValueError()
        return datetime.fromtimestamp(now, timezone.utc).isoformat().replace("+00:00", "Z")
    except (ValueError, OverflowError, OSError, TypeError):
        raise ProviderError("dropbox-clock-unavailable") from None


def _identity(value, subject, root):
    if (
        type(value) is not dict
        or not _match(value.get("account_id"), _SUBJECT)
        or value["account_id"] != subject
        or value.get("disabled") is not False
    ):
        raise ProviderError("dropbox-account-identity-mismatch")
    info = value.get("root_info")
    if type(info) is not dict or info.get(".tag") not in ("user", "team"):
        raise ProviderError("dropbox-root-invalid")
    kind = info[".tag"]
    if kind == "team":
        _path(info.get("home_path"))
    elif "home_path" in info:
        raise ProviderError("dropbox-root-invalid")
    team = value.get("team")
    member = value.get("team_member_id")
    if team is not None and (type(team) is not dict or not _match(team.get("id"), _TEAM)):
        raise ProviderError("dropbox-team-identity-mismatch")
    observed = root_binding(
        {
            "kind": kind,
            "root_namespace_id": info.get("root_namespace_id"),
            "home_namespace_id": info.get("home_namespace_id"),
            "team_id": team["id"] if team is not None else None,
            "team_member_id": member,
        }
    )
    if observed != root:
        raise ProviderError("dropbox-root-or-team-changed")
    return observed


def _metadata(value, selected=None, kind=None):
    if (
        type(value) is not dict
        or value.get(".tag") not in ("file", "folder")
        or selected is not None
        and item_id(value.get("id")) != selected
        or kind is not None
        and value[".tag"] != kind
        or any(name in value for name in ("content", "body", "bytes", "download_url", "temporary_link"))
    ):
        raise ProviderError("dropbox-item-mismatch")
    identifier = item_id(value.get("id"))
    tag = value[".tag"]
    name = _text(value.get("name"), 255)
    lower = _path(value.get("path_lower"))
    if (
        "/" in name
        or "\\" in name
        or lower != lower.lower()
        or lower.rsplit("/", 1)[-1].casefold() != name.casefold()
    ):
        raise ProviderError("dropbox-path-unverified")
    display = value.get("path_display")
    if display is not None:
        display = _path(display)
        if display.casefold() != lower.casefold():
            raise ProviderError("dropbox-path-unverified")
    result = {"item_id": identifier, "kind": tag, "name": name, "path_lower": lower, "path_display": display}
    if tag == "file":
        size, revision = value.get("size"), value.get("rev")
        downloadable = value.get("is_downloadable")
        if (
            type(size) is not int
            or not 0 <= size < 2**64
            or not _match(revision, _REV)
            or downloadable is not None
            and type(downloadable) is not bool
        ):
            raise ProviderError("dropbox-response-invalid")
        result.update(
            size_bytes=size,
            revision=revision,
            client_modified=_date(value.get("client_modified")),
            server_modified=_date(value.get("server_modified")),
            is_downloadable=downloadable,
        )
    elif any(key in value for key in ("size", "rev", "client_modified", "server_modified")):
        raise ProviderError("dropbox-item-mismatch")
    return result


def _direct_child(parent, child):
    parent_path = parent["path_lower"]
    path = child["path_lower"]
    # Dropbox path_lower is root-relative. Never turn a returned path into a
    # new provider request. Direct child relationship must be exact.
    return (
        child["item_id"] != parent["item_id"]
        and path.startswith(parent_path + "/")
        and "/" not in path[len(parent_path) + 1 :]
        and bool(path[len(parent_path) + 1 :])
    )


def _page(value, parent, limit):
    if (
        type(value) is not dict
        or set(value) != {"entries", "cursor", "has_more"}
        or type(value["entries"]) is not list
        or len(value["entries"]) > MAX_PROVIDER_ROWS
        or type(value["has_more"]) is not bool
        or not _text(value["cursor"], 8192)
    ):
        raise ProviderError("dropbox-page-invalid")
    # The cursor is deliberately not returned, interpreted or saved.
    rows = []
    ids, paths = set(), set()
    for raw in value["entries"]:
        row = _metadata(raw)
        path = row["path_lower"].casefold()
        if not _direct_child(parent, row) or row["item_id"] in ids or path in paths:
            raise ProviderError("dropbox-folder-child-unverified")
        ids.add(row["item_id"])
        paths.add(path)
        rows.append(row)
    returned = len(rows)
    # Dropbox explicitly documents this limit as approximate. Validate all
    # bounded rows, retain only the exact reviewed count and disclose omission.
    retained = rows[:limit]
    omitted = returned - len(retained)
    coverage = {
        "scope": "direct-children-excluding-mounted-traversal",
        "single_page": True,
        "recursive": False,
        "include_mounted_folders": False,
        "pagination_followed": False,
        "provider_returned": returned,
        "projected_entries": len(retained),
        "local_omitted": omitted,
        "provider_has_more": value["has_more"],
        "atomic_snapshot": False,
    }
    return retained, coverage


def _partial(coverage):
    more, omitted = coverage["provider_has_more"], coverage["local_omitted"] > 0
    return (
        "provider-continuation-and-local-limit"
        if more and omitted
        else "provider-continuation"
        if more
        else "local-limit"
        if omitted
        else None
    )


class DropboxRateGate:
    """Observed process-local account cooldown; never retry or guess unknown delay."""

    def __init__(self):
        self._lock = threading.Lock()
        self._until = {}
        self._fallback = 0.0

    def check(self, key, now):
        with self._lock:
            self._until = {item: expires for item, expires in self._until.items() if expires > now}
            if max(self._fallback, self._until.get(key, 0.0)) > now:
                raise ProviderError("dropbox-rate-limited")

    def defer(self, key, header, now):
        seconds = math.inf
        if type(header) is str and re.fullmatch(r"[0-9]{1,12}", header.strip(), re.ASCII):
            seconds = max(1, int(header.strip()))
        with self._lock:
            if key not in self._until and len(self._until) >= 256:
                self._fallback = max(self._fallback, now + seconds)
            else:
                self._until[key] = max(self._until.get(key, 0.0), now + seconds)


_RATE_GATE = DropboxRateGate()


class DropboxReadConnector:
    """Exact user identity/root-bound metadata reads using documented read-only RPCs."""

    def __init__(
        self,
        account_id,
        subject,
        root,
        revision,
        account_epoch,
        load_grant,
        *,
        session=None,
        clock=time.time,
        monotonic=time.monotonic,
        rate_gate=None,
    ):
        if (
            not _match(account_id, _ACCOUNT)
            or not _match(subject, _SUBJECT)
            or type(revision) is not int
            or revision <= 0
            or type(account_epoch) is not int
            or account_epoch < 0
            or not all(callable(item) for item in (load_grant, clock, monotonic))
        ):
            raise ProviderError("dropbox-connection-invalid")
        self.account_id, self.subject, self.root = account_id, subject, root_binding(root)
        self.revision, self.account_epoch = revision, account_epoch
        self._load_grant, self._clock, self._monotonic = load_grant, clock, monotonic
        self._gate = _RATE_GATE if rate_gate is None else rate_gate
        if type(self._gate) is not DropboxRateGate:
            raise ProviderError("dropbox-connection-invalid")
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
            raise ProviderError("dropbox-read-deadline")
        return remaining

    def _checkpoint(self, selected, folder, authorized, deadline, expected=None):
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
            raise ProviderError("dropbox-connection-unavailable") from None
        if (
            type(grant) is not DropboxGrant
            or grant.namespace != NAMESPACE
            or (grant.account_id, grant.subject, grant.root) != (self.account_id, self.subject, self.root)
            or type(grant.revision) is not int
            or grant.revision != self.revision
            or type(grant.account_epoch) is not int
            or grant.account_epoch != self.account_epoch
            or type(grant.scopes) is not frozenset
            or grant.scopes != SCOPES
            or expected is not None
            and grant != expected
        ):
            raise ProviderError("dropbox-connection-changed")
        items = admitted_items(grant.items)
        if selected not in items or folder and items[selected] != "folder":
            raise ProviderError("dropbox-item-not-admitted")
        now = self._clock()
        if (
            not _match(grant.access_token, _TOKEN)
            or type(now) not in (int, float)
            or not math.isfinite(now)
            or type(grant.expires_at) not in (int, float)
            or not math.isfinite(grant.expires_at)
            or not now < grant.expires_at <= 253402300799
        ):
            raise ProviderError("dropbox-reconnect-required")
        if not allowed():
            raise ProviderError("permission-revoked")
        return grant, self._remaining(deadline)

    def _rpc(self, kind, selected, folder, grant, authorized, deadline, *, limit=None):
        _, remaining = self._checkpoint(selected, folder, authorized, deadline, grant)
        headers = {
            "Authorization": "Bearer " + grant.access_token,
            "Accept": "application/json",
            "Accept-Encoding": "identity",
            "User-Agent": "VANCE-readonly/0.1",
        }
        options: dict[str, Any] = {}
        if kind == "account" and limit is None:
            path = ACCOUNT_PATH
        elif kind == "metadata" and limit is None:
            path = METADATA_PATH
            options["json"] = {
                "path": item_id(selected, argument=True),
                "include_media_info": False,
                "include_deleted": False,
                "include_has_explicit_shared_members": False,
            }
        elif kind == "list" and folder and type(limit) is int and 1 <= limit <= MAX_RESULTS:
            path = LIST_PATH
            options["json"] = {
                "path": item_id(selected, argument=True),
                "recursive": False,
                "include_media_info": False,
                "include_deleted": False,
                "include_has_explicit_shared_members": False,
                "include_mounted_folders": False,
                "include_non_downloadable_files": True,
                "include_restorable_info": False,
                "limit": limit,
            }
        else:
            raise ProviderError("dropbox-request-invalid")
        if kind != "account":
            headers["Content-Type"] = "application/json"
            headers["Dropbox-API-Path-Root"] = json.dumps(
                {".tag": "root", "root": self.root.root_namespace_id}, separators=(",", ":")
            )
        self._gate.check(self.subject, self._monotonic())
        response = None
        try:
            if isinstance(self._session, requests.Session):
                self._session.cookies.clear()
            response = self._session.request(
                "POST",
                API + path,
                headers=headers,
                timeout=(min(5.0, remaining), min(12.0, remaining)),
                allow_redirects=False,
                stream=True,
                **options,
            )
            status = response.status_code
            if status == 429:
                self._gate.defer(self.subject, response.headers.get("Retry-After"), self._monotonic())
                raise ProviderError("dropbox-rate-limited")
            if type(status) is not int or status != 200:
                raise ProviderError(
                    {
                        401: "dropbox-reconnect-required",
                        403: "dropbox-access-denied",
                        404: "dropbox-resource-unavailable",
                        409: "dropbox-resource-unavailable",
                        422: "dropbox-root-or-team-changed",
                    }.get(status, "dropbox-http-error")
                )
            if response.headers.get("Content-Type", "").split(";", 1)[
                0
            ].strip().lower() != "application/json" or response.headers.get("Content-Encoding") not in (
                None,
                "identity",
            ):
                raise ProviderError("dropbox-response-invalid")
            chunks, size = [], 0
            for chunk in response.iter_content(16384):
                self._remaining(deadline)
                if type(chunk) is not bytes:
                    raise ProviderError("dropbox-response-invalid")
                size += len(chunk)
                if size > MAX_RESPONSE:
                    raise ProviderError("dropbox-response-limit")
                chunks.append(chunk)
            raw = b"".join(chunks)
            value = json.loads(
                raw.decode("utf-8"),
                object_pairs_hook=_unique_json_object,
                parse_constant=_reject_json_constant,
            )
            if type(value) is not dict:
                raise ProviderError("dropbox-response-invalid")
            proof = {"sha256": sha256(raw).hexdigest(), "retrieved_at": _utc(self._clock())}
            request_id = response.headers.get("X-Dropbox-Request-Id")
            if _match(request_id, _REQUEST_ID):
                proof["request_id"] = request_id
        except requests.RequestException:
            raise ProviderError("dropbox-network-error") from None
        except (ValueError, TypeError, AttributeError, UnicodeError, RecursionError, OverflowError):
            raise ProviderError("dropbox-response-invalid") from None
        finally:
            if response is not None:
                try:
                    response.close()
                except Exception:
                    pass
        self._checkpoint(selected, folder, authorized, deadline, grant)
        return value, proof

    def execute(self, operation, args, operation_id, authorized=lambda: True):
        canonical = canonical_arguments(operation, args)
        folder = operation == FOLDER_LIST
        selected = canonical["folder_id" if folder else "item_id"]
        deadline = self._monotonic() + MAX_SECONDS
        grant, _ = self._checkpoint(selected, folder, authorized, deadline)
        kind = admitted_items(grant.items)[selected]

        def account():
            value, proof = self._rpc("account", selected, folder, grant, authorized, deadline)
            _identity(value, self.subject, self.root)
            return proof

        def metadata():
            value, proof = self._rpc("metadata", selected, folder, grant, authorized, deadline)
            return _metadata(value, selected, kind), proof

        identity_before = account()
        item, meta_before = metadata()
        result = {
            "item_id": selected,
            "item": item,
            "identity_before": identity_before,
            "metadata_before": meta_before,
            "complete": True,
            "partial_reason": None,
        }
        if folder:
            limit = canonical["max_results"]
            value, proof = self._rpc("list", selected, folder, grant, authorized, deadline, limit=limit)
            rows, coverage = _page(value, item, limit)
            item_after, meta_after = metadata()
            if item_after != item:
                raise ProviderError("dropbox-folder-changed")
            reason = _partial(coverage)
            result.update(
                entries=rows,
                coverage=coverage,
                max_results=limit,
                page_response=proof,
                metadata_after=meta_after,
                complete=reason is None,
                partial_reason=reason,
            )
        result["identity_after"] = account()
        self._checkpoint(selected, folder, authorized, deadline, grant)
        return Evidence(
            PROVIDER,
            operation,
            selected,
            _utc(self._clock()),
            result
            | {
                "account_id": self.account_id,
                "dropbox_subject": self.subject,
                "root": asdict(self.root),
                "grant_namespace": NAMESPACE,
                "connection_revision": self.revision,
                "admission_epoch": self.account_epoch,
                "account_epoch": self.account_epoch,
                "untrusted_content": True,
                "source": "Dropbox fixed authenticated user metadata RPCs; exact independent account/root/item admission",
            },
        )


def _proof(value):
    if (
        type(value) is not dict
        or set(value) not in ({"sha256", "retrieved_at"}, {"sha256", "retrieved_at", "request_id"})
        or not _match(value["sha256"], _HASH)
        or "request_id" in value
        and not _match(value["request_id"], _REQUEST_ID)
    ):
        raise ProviderError("dropbox-receipt-invalid")
    _date(value["retrieved_at"])


def _projected(value, selected=None, kind=None):
    if type(value) is not dict or value.get("kind") not in ("file", "folder"):
        raise ProviderError("dropbox-receipt-invalid")
    expected = {"item_id", "kind", "name", "path_lower", "path_display"}
    if value["kind"] == "file":
        expected |= {"size_bytes", "revision", "client_modified", "server_modified", "is_downloadable"}
    if set(value) != expected:
        raise ProviderError("dropbox-receipt-invalid")
    raw = {
        ".tag": value["kind"],
        "id": value["item_id"],
        "name": value["name"],
        "path_lower": value["path_lower"],
        "path_display": value["path_display"],
    }
    if value["kind"] == "file":
        raw.update(
            size=value["size_bytes"],
            rev=value["revision"],
            client_modified=value["client_modified"],
            server_modified=value["server_modified"],
            is_downloadable=value["is_downloadable"],
        )
    if _metadata(raw, selected, kind) != value:
        raise ProviderError("dropbox-receipt-invalid")
    return value


def receipt_counts(operation, args, data):
    canonical = canonical_arguments(operation, args)
    folder = operation == FOLDER_LIST
    selected = canonical["folder_id" if folder else "item_id"]
    expected = {
        "item_id",
        "item",
        "identity_before",
        "metadata_before",
        "complete",
        "partial_reason",
        "identity_after",
        "account_id",
        "dropbox_subject",
        "root",
        "grant_namespace",
        "connection_revision",
        "admission_epoch",
        "account_epoch",
        "untrusted_content",
        "source",
    }
    if folder:
        expected |= {"entries", "coverage", "max_results", "page_response", "metadata_after"}
    if "task_epoch" in data:
        if type(data["task_epoch"]) is not int or data["task_epoch"] < 0:
            raise ProviderError("dropbox-receipt-invalid")
        expected.add("task_epoch")
    if (
        type(data) is not dict
        or set(data) != expected
        or data["item_id"] != selected
        or not _match(data["account_id"], _ACCOUNT)
        or not _match(data["dropbox_subject"], _SUBJECT)
        or data["grant_namespace"] != NAMESPACE
        or data["untrusted_content"] is not True
        or type(data["connection_revision"]) is not int
        or data["connection_revision"] <= 0
        or type(data["admission_epoch"]) is not int
        or data["admission_epoch"] < 0
        or type(data["account_epoch"]) is not int
        or data["account_epoch"] != data["admission_epoch"]
        or type(data["root"]) is not dict
        or data["source"]
        != "Dropbox fixed authenticated user metadata RPCs; exact independent account/root/item admission"
    ):
        raise ProviderError("dropbox-receipt-invalid")
    root_binding(data["root"])
    parent = _projected(data["item"], selected, "folder" if folder else None)
    for name in ("identity_before", "identity_after", "metadata_before"):
        _proof(data[name])
    if not folder:
        if data["complete"] is not True or data["partial_reason"] is not None:
            raise ProviderError("dropbox-receipt-invalid")
        return 0, 0, False
    _proof(data["page_response"])
    _proof(data["metadata_after"])
    limit = canonical["max_results"]
    rows, cov = data["entries"], data["coverage"]
    if (
        type(data["max_results"]) is not int
        or data["max_results"] != limit
        or type(rows) is not list
        or len(rows) > limit
        or type(cov) is not dict
    ):
        raise ProviderError("dropbox-receipt-invalid")
    ids, paths = set(), set()
    for row in rows:
        child = _projected(row)
        path = child["path_lower"].casefold()
        if not _direct_child(parent, child) or child["item_id"] in ids or path in paths:
            raise ProviderError("dropbox-receipt-invalid")
        ids.add(child["item_id"])
        paths.add(path)
    if (
        set(cov)
        != {
            "scope",
            "single_page",
            "recursive",
            "include_mounted_folders",
            "pagination_followed",
            "provider_returned",
            "projected_entries",
            "local_omitted",
            "provider_has_more",
            "atomic_snapshot",
        }
        or cov["scope"] != "direct-children-excluding-mounted-traversal"
        or cov["single_page"] is not True
        or any(
            cov[name] is not False
            for name in ("recursive", "include_mounted_folders", "pagination_followed", "atomic_snapshot")
        )
        or type(cov["provider_has_more"]) is not bool
        or any(
            type(cov[name]) is not int for name in ("provider_returned", "projected_entries", "local_omitted")
        )
        or not len(rows) <= cov["provider_returned"] <= MAX_PROVIDER_ROWS
        or cov["projected_entries"] != len(rows)
        or len(rows) != min(limit, cov["provider_returned"])
        or cov["local_omitted"] != cov["provider_returned"] - len(rows)
    ):
        raise ProviderError("dropbox-receipt-invalid")
    reason = _partial(cov)
    if data["partial_reason"] != reason or data["complete"] is not (reason is None):
        raise ProviderError("dropbox-receipt-invalid")
    return len(rows), cov["local_omitted"], cov["provider_has_more"]


def render_dropbox_receipt(operation, args, evidence, *, profile="friend"):
    try:
        if type(evidence) is dict:
            if set(evidence) != {"provider", "operation", "external_id", "retrieved_at", "data", "verified"}:
                return None
            evidence = Evidence(**evidence)
        canonical = canonical_arguments(operation, args)
        selected = canonical["folder_id" if operation == FOLDER_LIST else "item_id"]
        if not (
            type(evidence) is Evidence
            and evidence.provider == PROVIDER
            and evidence.operation == operation
            and evidence.external_id == selected
            and evidence.verified is True
        ):
            return None
        _date(evidence.retrieved_at)
        count, omitted, more = receipt_counts(operation, canonical, evidence.data)
        lead = "Retrieved" if profile == "robotic" else "I retrieved"
        if operation == METADATA_GET:
            return f"{lead} metadata for the exact Dropbox {evidence.data['item']['kind']}. No file contents were retrieved. Details are in activity."
        return (
            f"{lead} metadata for {count} direct item{'s' if count != 1 else ''} from one Dropbox folder page. "
            + (
                f"Dropbox returned {omitted} more {'item' if omitted == 1 else 'items'} than your limit; those were omitted. "
                if omitted
                else ""
            )
            + (
                "Dropbox reported another page, which I did not read. "
                if more
                else "Dropbox reported no additional page for this filtered listing. "
            )
            + "No recursive or mounted-folder traversal, or file contents. Details are in activity."
        )
    except (ProviderError, ValueError, TypeError, KeyError, AttributeError, OverflowError):
        return None
