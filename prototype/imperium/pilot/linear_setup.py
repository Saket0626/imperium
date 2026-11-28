"""Explicit owner-local Linear user-actor read-only PKCE project admission."""

import base64
from dataclasses import dataclass, asdict, field
from functools import wraps
from hashlib import sha256
import hmac
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import math
import os
from pathlib import Path
import re
import secrets
import socket
import threading
import time
from typing import Any
from urllib.parse import parse_qs, urlencode, urlsplit
import webbrowser

import requests

from . import linear_provider as linear
from .contracts import ProviderError
from .linear_connection import LinearConnectionStore
from .google import _unique_json_object, _reject_json_constant

AUTHORIZE = "https://linear.app/oauth/authorize"
TOKEN_URL = "https://api.linear.app/oauth/token"
CALLBACK_PATH = "/vance-linear"
DEFAULT_CALLBACK_PORT = 8798
READ_SCOPES = ("read",)
SCOPE_TEXT = "read"
MAX_SETUP_SECONDS = 900
AUTH_SECONDS = 300
REVIEW_SECONDS = 180
PICKER_LIMIT = 20
MAX_ACCESS_SECONDS = 86400
_CLIENT = re.compile(r"[A-Za-z0-9_-]{6,128}\Z", re.ASCII)
_KEY_REF = re.compile(r"VANCE_LINEAR_[A-Z0-9_]*ENCRYPTION_KEY\Z", re.ASCII)
_CODE = re.compile(r"[\x21-\x7e]{1,8192}\Z", re.ASCII)
_HASH = re.compile(r"[a-f0-9]{64}\Z", re.ASCII)
PICKER_QUERY = "query VanceLinearSetupProjects($first: Int!) { projects(first: $first, includeArchived: false) { nodes { id name archivedAt trashed updatedAt status { id name type } } pageInfo { hasNextPage } } }"


def _fault(code):
    return ProviderError("linear-setup-" + code)


def _clock(clock):
    value = clock()
    if type(value) not in (int, float) or not math.isfinite(value):
        raise _fault("clock-unavailable")
    return value


def _digest(value):
    return sha256(
        json.dumps(value, sort_keys=True, ensure_ascii=True, separators=(",", ":")).encode()
    ).hexdigest()


def _b64(value):
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode("ascii")


@dataclass(frozen=True)
class PublicClient:
    client_id: str
    callback_port: int

    def __post_init__(self):
        if (
            type(self.client_id) is not str
            or not _CLIENT.fullmatch(self.client_id)
            or type(self.callback_port) is not int
            or not 1024 <= self.callback_port <= 65535
        ):
            raise _fault("client-configuration")

    @property
    def redirect_uri(self):
        return f"http://localhost:{self.callback_port}{CALLBACK_PATH}"

    @property
    def host(self):
        return f"localhost:{self.callback_port}"


@dataclass(frozen=True, repr=False)
class _CodeProof:
    code: str
    verifier: str
    client: PublicClient
    binding: str
    deadline: float
    _lock: threading.Lock = field(default_factory=threading.Lock, compare=False)

    def consume(self, client, binding, now):
        with self._lock:
            if (
                not self.code
                or not self.verifier
                or type(client) is not PublicClient
                or self.client != client
                or type(binding) is not str
                or not _HASH.fullmatch(binding)
                or not hmac.compare_digest(self.binding, binding)
                or type(now) not in (int, float)
                or not math.isfinite(now)
                or now >= self.deadline
            ):
                raise _fault("code-binding-invalid")
            pair = self.code, self.verifier
            object.__setattr__(self, "code", "")
            object.__setattr__(self, "verifier", "")
            return pair


class _LoopbackServer(HTTPServer):
    allow_reuse_address = False

    def server_bind(self):
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()

    def get_request(self):
        connection, address = super().get_request()
        connection.settimeout(2.0)
        return connection, address

    def handle_error(self, request, client_address):
        return


def _capture_code(client, binding, *, launch, check, monotonic):
    verifier = secrets.token_urlsafe(48)
    challenge = _b64(sha256(verifier.encode("ascii")).digest())
    nonce = secrets.token_urlsafe(32)
    # Opaque HMAC state binds the exact provider/client/registered redirect,
    # owner/admission/revision and fresh nonce without exposing owner data.
    key = secrets.token_bytes(32)
    state = (
        nonce
        + "."
        + _b64(
            hmac.digest(
                key,
                json.dumps(
                    ["linear-user-read-v1", asdict(client), binding, nonce],
                    separators=(",", ":"),
                    sort_keys=True,
                ).encode(),
                "sha256",
            )
        )
    )
    deadline = _clock(monotonic) + AUTH_SECONDS
    received: list[str | None] = []
    attempts = 0

    class Callback(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def _page(self, status, message):
            raw = message.encode("ascii")
            self.send_response(status)
            self.send_header("Content-Type", "text/plain; charset=us-ascii")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Pragma", "no-cache")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Security-Policy", "default-src 'none'")
            self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self):
            nonlocal attempts
            attempts += 1
            try:
                if (
                    attempts > 12
                    or len(self.path) > 16384
                    or self.headers.get_all("Host") != [client.host]
                    or received
                ):
                    raise ValueError()
                parsed = urlsplit(self.path)
                if parsed.scheme or parsed.netloc or parsed.fragment or parsed.path != CALLBACK_PATH:
                    raise ValueError()
                params = parse_qs(parsed.query, keep_blank_values=True, strict_parsing=True, max_num_fields=4)
                if any(len(values) != 1 for values in params.values()):
                    raise ValueError()
                supplied = params.get("state", [""])[0]
                if not supplied.isascii() or not hmac.compare_digest(supplied, state):
                    raise ValueError()
                if "error" in params:
                    if set(params) - {"state", "error", "error_description"} or "code" in params:
                        raise ValueError()
                    received.append(None)
                else:
                    code = params.get("code", [""])[0]
                    if set(params) != {"state", "code"} or not _CODE.fullmatch(code):
                        raise ValueError()
                    received.append(code)
            except (ValueError, TypeError, UnicodeError):
                self._page(400, "The local Linear callback was not accepted.")
                return
            self._page(200, "Sign-in response received. Return to the private VANCE setup terminal.")

        def do_POST(self):
            self._page(405, "This setup callback accepts GET only.")

    check()
    try:
        listener = _LoopbackServer(("127.0.0.1", client.callback_port), Callback)
    except OSError:
        raise _fault("registered-callback-unavailable") from None
    with listener:
        listener.timeout = 0.2
        url = (
            AUTHORIZE
            + "?"
            + urlencode(
                {
                    "client_id": client.client_id,
                    "response_type": "code",
                    "redirect_uri": client.redirect_uri,
                    "scope": SCOPE_TEXT,
                    "actor": "user",
                    "state": state,
                    "code_challenge": challenge,
                    "code_challenge_method": "S256",
                    "prompt": "consent",
                }
            )
        )
        check()
        try:
            launched = launch(url)
        except Exception:
            raise _fault("browser-unavailable") from None
        if launched is not True:
            raise _fault("browser-unavailable")
        while not received:
            check()
            if attempts >= 12 or _clock(monotonic) >= deadline:
                raise _fault("sign-in-timeout")
            listener.handle_request()
        check()
        if _clock(monotonic) >= deadline:
            raise _fault("sign-in-timeout")
        if received[0] is None:
            raise _fault("sign-in-denied")
        return _CodeProof(received[0], verifier, client, binding, deadline)


@dataclass(frozen=True, repr=False)
class _Candidate:
    access_token: str
    expires_at: float


def _token_candidate(value, exchange_started, now):
    if type(value) is not dict or set(value) != {
        "access_token",
        "token_type",
        "expires_in",
        "scope",
        "refresh_token",
    }:
        raise _fault("token-response-invalid")
    token, expiry, kind, scope, refresh = (
        value[key] for key in ("access_token", "expires_in", "token_type", "scope", "refresh_token")
    )
    if (
        type(token) is not str
        or not 8 <= len(token) <= linear.MAX_TOKEN
        or not linear._TOKEN.fullmatch(token)
        or type(refresh) is not str
        or not 8 <= len(refresh) <= linear.MAX_TOKEN
        or not linear._TOKEN.fullmatch(refresh)
        or hmac.compare_digest(token, refresh)
        or type(expiry) is not int
        or not 1 <= expiry <= MAX_ACCESS_SECONDS
        or type(kind) is not str
        or kind.casefold() != "bearer"
        or not (
            type(scope) is str
            and scope == "read"
            or type(scope) is list
            and scope == ["read"]
            and type(scope[0]) is str
        )
        or exchange_started + expiry <= now + 1
    ):
        raise _fault("token-response-invalid")
    # Provider returns a refresh credential; never return, persist, retry or use it.
    return _Candidate(token, exchange_started + expiry)


def _project_ids(values):
    if type(values) not in (tuple, list):
        raise _fault("selection-invalid")
    try:
        return tuple(sorted(linear.admitted_projects(tuple(values))))
    except ProviderError:
        raise _fault("selection-invalid") from None


def _serialized(method):
    @wraps(method)
    def invoke(self, *args, **kwargs):
        with self._lock:
            return method(self, *args, **kwargs)

    return invoke


class LinearSetup:
    """One owner-local consent, explicit account and exact project reviews."""

    def __init__(
        self,
        store,
        manager,
        account,
        client,
        *,
        expected_subject=None,
        expected_organization_id=None,
        replace_existing=False,
        operations=(linear.PROJECT_GET, linear.ISSUES_LIST),
        session=None,
        clock=time.time,
        monotonic=time.monotonic,
        launch_browser=webbrowser.open,
    ):
        if (
            type(client) is not PublicClient
            or type(manager) is not LinearConnectionStore
            or type(replace_existing) is not bool
            or type(operations) not in (tuple, list)
            or not operations
            or any(type(item) is not str or item not in linear.CAPABILITIES for item in operations)
            or len(set(operations)) != len(operations)
        ):
            raise _fault("client-configuration")
        if expected_subject is not None:
            linear.uuid_id(expected_subject)
        if expected_organization_id is not None:
            linear.uuid_id(expected_organization_id)
        self._store, self._manager, self._account, self._client = store, manager, account, client
        self._expected_subject, self._expected_org = expected_subject, expected_organization_id
        self._operations = tuple(sorted(operations))
        self._clock, self._monotonic, self._launch = clock, monotonic, launch_browser
        self._session = requests.Session() if session is None else session
        self._owns_session = session is None
        if isinstance(self._session, requests.Session):
            self._session.trust_env = False
            self._session.auth = None
            self._session.verify = True
            self._session.cert = None
            self._session.proxies.clear()
        self._lock = threading.RLock()
        self._candidate = self._identity_binding = self._account_review = self._review = self._discovery = (
            None
        )
        self._confirm_deadline = None
        self._state = "new"
        self._deadline = _clock(monotonic) + MAX_SETUP_SECONDS
        try:
            self._owner_epoch, self._admission, self._revision = self._snapshot()
            state = Path(store.path).resolve().parent
            if Path(
                store.path
            ).resolve() != state / "pilot.sqlite3" or manager.path.resolve() != state / "linear" / (
                linear.NAMESPACE + ".sqlite3"
            ):
                raise _fault("owner-store-mismatch")
            from .store import Store

            with store.read_db() as db:
                mirror = Store._read_connection(db, linear.NAMESPACE, account)
            status = manager.status(account)
            if (mirror["revision"] if mirror else 0) != self._revision or status.get("reason") not in {
                "not-connected",
                "connected",
                "revoked",
                "expired",
                "owner-epoch-changed",
            }:
                raise _fault("connection-unavailable")
            if self._revision > 0 and not replace_existing:
                raise _fault("explicit-replacement-required")
            previous = manager.load(account)
            if status.get("connected") is True and previous is None:
                raise _fault("connection-unavailable")
            if previous is not None and not store.read_connection_current(
                linear.NAMESPACE, account, previous.revision, previous.account_epoch
            ):
                raise _fault("connection-unavailable")
            self._prior = (previous.subject, previous.organization_id) if previous is not None else None
            if self._prior is not None and (
                (expected_subject is not None and expected_subject != self._prior[0])
                or (expected_organization_id is not None and expected_organization_id != self._prior[1])
            ):
                raise _fault("prior-identity-mismatch")
            self._check()
        except BaseException:
            self.close()
            raise

    def _snapshot(self):
        try:
            account = self._store.account(self._account)
            epoch = self._store.read_admission_epoch(linear.NAMESPACE, self._account)
            revision = self._manager.revision(self._account)
            if (
                not account["enabled"]
                or not account["provisioned"]
                or account.get("sms_provider") in (None, "local")
                or any(type(value) is not int or value < 0 for value in (account["epoch"], epoch, revision))
            ):
                raise ValueError()
            return account["epoch"], epoch, revision
        except Exception:
            raise _fault("owner-unavailable") from None

    def _check(self):
        if self._state in ("closed", "published"):
            raise _fault("closed")
        now = _clock(self._monotonic)
        if now >= self._deadline or self._confirm_deadline is not None and now >= self._confirm_deadline:
            raise _fault("expired")
        if self._snapshot() != (self._owner_epoch, self._admission, self._revision):
            raise _fault("owner-or-grant-changed")
        if self._candidate is not None and _clock(self._clock) + 1 >= self._candidate.expires_at:
            raise _fault("expired")

    @_serialized
    def close(self):
        self._state = "closed"
        self._candidate = self._identity_binding = self._account_review = self._review = self._discovery = (
            None
        )
        self._confirm_deadline = None
        if self._owns_session:
            self._session.close()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def _request(self, kind, *, code_pair=None, selected=None):
        self._check()
        headers = {"Accept": "application/json", "Accept-Encoding": "identity"}
        options: dict[str, Any] = {}
        if (
            kind == "token"
            and selected is None
            and type(code_pair) is tuple
            and len(code_pair) == 2
            and self._state == "sign-in"
            and self._candidate is None
        ):
            url = TOKEN_URL
            code, verifier = code_pair
            options["data"] = {
                "grant_type": "authorization_code",
                "code": code,
                "code_verifier": verifier,
                "client_id": self._client.client_id,
                "redirect_uri": self._client.redirect_uri,
            }
            headers["Content-Type"] = "application/x-www-form-urlencoded"
        elif code_pair is None and self._candidate is not None:
            url = linear.API
            headers["Authorization"] = "Bearer " + self._candidate.access_token
            headers["Content-Type"] = "application/json"
            if kind == "identity" and selected is None:
                query, variables = linear.IDENTITY_QUERY, {}
            elif (
                kind == "project"
                and self._identity_binding is not None
                and self._state in ("account-confirmed", "confirming")
            ):
                query, variables = (
                    linear.PROJECT_QUERY,
                    {"projectId": linear.uuid_id(selected, argument=True)},
                )
            elif (
                kind == "picker"
                and selected is None
                and self._identity_binding is not None
                and self._state == "account-confirmed"
                and self._discovery is None
            ):
                query, variables = PICKER_QUERY, {"first": PICKER_LIMIT}
            else:
                raise _fault("request-invalid")
            options["json"] = {"query": query, "variables": variables}
        else:
            raise _fault("request-invalid")
        response = None
        try:
            if isinstance(self._session, requests.Session):
                self._session.cookies.clear()
            deadlines = (
                (self._deadline,)
                if self._confirm_deadline is None
                else (self._deadline, self._confirm_deadline)
            )
            remaining = min(deadlines) - _clock(self._monotonic)
            if remaining <= 0:
                raise _fault("expired")
            response = self._session.request(
                "POST",
                url,
                headers=headers,
                timeout=(min(5.0, remaining), min(12.0, remaining)),
                allow_redirects=False,
                stream=True,
                **options,
            )
            status = response.status_code
            if type(status) is not int or status != 200:
                raise _fault(
                    {
                        401: "reconnect-required",
                        403: "access-denied",
                        404: "resource-unavailable",
                        429: "rate-limited",
                    }.get(status, "provider-refused")
                )
            if response.headers.get("Content-Type", "").split(";", 1)[
                0
            ].strip().lower() != "application/json" or response.headers.get("Content-Encoding") not in (
                None,
                "identity",
            ):
                raise _fault("response-invalid")
            size, chunks = 0, []
            for chunk in response.iter_content(16384):
                self._check()
                if type(chunk) is not bytes:
                    raise _fault("response-invalid")
                size += len(chunk)
                if size > (65536 if kind == "token" else linear.MAX_RESPONSE):
                    raise _fault("response-limit")
                chunks.append(chunk)
            value = json.loads(
                b"".join(chunks).decode("utf-8"),
                object_pairs_hook=_unique_json_object,
                parse_constant=_reject_json_constant,
            )
            if type(value) is not dict:
                raise _fault("response-invalid")
            if kind != "token":
                if "errors" in value:
                    raise _fault("query-error")
                if set(value) != {"data"} or type(value["data"]) is not dict:
                    raise _fault("response-invalid")
                value = value["data"]
        except requests.RequestException:
            raise _fault("network-unavailable") from None
        except (ValueError, TypeError, AttributeError, UnicodeError, RecursionError, OverflowError):
            raise _fault("response-invalid") from None
        finally:
            if response is not None:
                try:
                    response.close()
                except Exception:
                    pass
        self._check()
        return value

    def _identity(self):
        value = self._request("identity")
        try:
            subject = linear.uuid_id(value["viewer"]["id"])
            org = linear.uuid_id(value["organization"]["id"])
            linear._verified_identity(value, subject, org)
        except (KeyError, TypeError, ProviderError, AttributeError):
            raise _fault("identity-mismatch") from None
        if (
            (self._expected_subject is not None and subject != self._expected_subject)
            or (self._expected_org is not None and org != self._expected_org)
            or (self._prior is not None and (subject, org) != self._prior)
            or (self._identity_binding is not None and (subject, org) != self._identity_binding)
        ):
            raise _fault("identity-mismatch")
        return subject, org

    @_serialized
    def start(self):
        if self._state != "new":
            raise _fault("not-new")
        self._state = "sign-in"
        try:
            binding = _digest(
                {
                    "account_id": self._account,
                    "owner_epoch": self._owner_epoch,
                    "admission": self._admission,
                    "revision": self._revision,
                    "namespace": linear.NAMESPACE,
                    "client": asdict(self._client),
                    "actor": "user",
                    "scopes": list(READ_SCOPES),
                    "expected_subject": self._expected_subject,
                    "expected_organization_id": self._expected_org,
                    "operations": list(self._operations),
                }
            )
            proof = _capture_code(
                self._client, binding, launch=self._launch, check=self._check, monotonic=self._monotonic
            )
            pair = proof.consume(self._client, binding, _clock(self._monotonic))
            started = _clock(self._clock)
            tokens = self._request("token", code_pair=pair)
            self._candidate = _token_candidate(tokens, started, _clock(self._clock))
            # Do not carry the provider's refresh credential or raw token response forward.
            del tokens, pair
            self._identity_binding = self._identity()
            subject, org = self._identity_binding
            payload = {
                "account_id": self._account,
                "subject": subject,
                "organization_id": org,
                "client_id": self._client.client_id,
                "actor": "user",
                "scopes": list(READ_SCOPES),
                "operations": list(self._operations),
                "expires_at": self._candidate.expires_at,
                "replaces_revision": self._revision,
                "review_id": secrets.token_urlsafe(24),
            }
            digest = _digest(payload)
            self._account_review = (payload, digest)
            self._confirm_deadline = min(self._deadline, _clock(self._monotonic) + REVIEW_SECONDS)
            self._state = "account-review"
            self._check()
            return json.loads(json.dumps(payload)) | {"digest": digest}
        except BaseException:
            self.close()
            raise

    @_serialized
    def confirm_account(self, digest):
        if self._state != "account-review" or self._account_review is None:
            raise _fault("account-review-unavailable")
        try:
            self._check()
            _, expected = self._account_review
            if (
                type(digest) is not str
                or not _HASH.fullmatch(digest)
                or not hmac.compare_digest(digest, expected)
            ):
                raise _fault("review-changed-or-expired")
            self._identity()
            self._check()
            self._account_review = None
            self._confirm_deadline = None
            self._state = "account-confirmed"
            return {"account_confirmed": True}
        except BaseException:
            self.close()
            raise

    @_serialized
    def discover_projects(self):
        if self._state != "account-confirmed" or self._discovery is not None:
            raise _fault("discovery-unavailable")
        try:
            self._identity()
            data = self._request("picker")
            if (
                set(data) != {"projects"}
                or type(data["projects"]) is not dict
                or set(data["projects"]) != {"nodes", "pageInfo"}
            ):
                raise _fault("discovery-invalid")
            page = data["projects"]
            rows, info = page["nodes"], page["pageInfo"]
            if (
                type(rows) is not list
                or len(rows) > PICKER_LIMIT
                or type(info) is not dict
                or set(info) != {"hasNextPage"}
                or type(info["hasNextPage"]) is not bool
            ):
                raise _fault("discovery-invalid")
            selected = {}
            for row in rows:
                try:
                    identifier = linear.uuid_id(row["id"])
                    meta = linear._project(row, identifier)
                except (KeyError, TypeError, ProviderError, AttributeError):
                    raise _fault("discovery-invalid") from None
                if identifier in selected:
                    raise _fault("discovery-invalid")
                selected[identifier] = meta
            self._identity()
            self._check()
            self._discovery = selected
            result = {
                "projects": [linear._project_projection(row) for row in selected.values()],
                "single_metadata_page": True,
                "continuation_reported": info["hasNextPage"],
                "exhaustive": False,
            }
            return json.loads(json.dumps(result))
        except BaseException:
            self.close()
            raise

    def _exact_metadata(self, ids):
        self._identity()
        rows = []
        for identifier in ids:
            data = self._request("project", selected=identifier)
            if set(data) != {"project"}:
                raise _fault("project-mismatch")
            rows.append(linear._project(data["project"], identifier))
        self._identity()
        self._check()
        return rows

    @_serialized
    def prepare(self, selected_ids):
        if self._state != "account-confirmed" or self._candidate is None or self._identity_binding is None:
            raise _fault("review-unavailable")
        try:
            self._check()
            ids = _project_ids(selected_ids)
            if self._discovery is not None and not set(ids) <= self._discovery.keys():
                raise _fault("selection-invalid")
            rows = self._exact_metadata(ids)
            if self._discovery is not None and any(self._discovery[row["project_id"]] != row for row in rows):
                raise _fault("selected-project-changed")
            subject, org = self._identity_binding
            payload = {
                "account_id": self._account,
                "subject": subject,
                "organization_id": org,
                "client_id": self._client.client_id,
                "actor": "user",
                "scopes": list(READ_SCOPES),
                "operations": list(self._operations),
                "projects": [linear._project_projection(row) for row in rows],
                "expires_at": self._candidate.expires_at,
                "replaces_revision": self._revision,
                "review_id": secrets.token_urlsafe(24),
            }
            digest = _digest(payload)
            self._review = (payload, digest, ids, rows)
            self._confirm_deadline = min(self._deadline, _clock(self._monotonic) + REVIEW_SECONDS)
            self._state = "review"
            self._check()
            return json.loads(json.dumps(payload)) | {"digest": digest}
        except BaseException:
            self.close()
            raise

    @_serialized
    def confirm(self, digest):
        if (
            self._state != "review"
            or self._review is None
            or self._candidate is None
            or self._identity_binding is None
        ):
            raise _fault("review-unavailable")
        try:
            self._check()
            _, expected, ids, reviewed = self._review
            if (
                type(digest) is not str
                or not _HASH.fullmatch(digest)
                or not hmac.compare_digest(digest, expected)
            ):
                raise _fault("review-changed-or-expired")
            self._state = "confirming"
            self._review = None
            if self._exact_metadata(ids) != reviewed:
                raise _fault("selected-project-changed")
            self._check()
            subject, org = self._identity_binding
            expiry = self._candidate.expires_at
            revision = self._manager.publish(
                self._account,
                expected_revision=self._revision,
                expected_epoch=self._admission,
                credentials={
                    "subject": subject,
                    "organization_id": org,
                    "actor": "user",
                    "scopes": list(READ_SCOPES),
                    "project_ids": list(ids),
                    "access_token": self._candidate.access_token,
                    "expires_at": expiry,
                },
            )
            current = self._manager.load(self._account)
            if (
                type(current) is not linear.LinearGrant
                or current.revision != revision
                or revision != self._revision + 1
                or current.subject != subject
                or current.organization_id != org
                or current.actor != "user"
                or current.scopes != linear.SCOPES
                or current.expires_at != expiry
                or current.project_ids != ids
                or not self._store.read_connection_current(
                    linear.NAMESPACE, self._account, revision, current.account_epoch
                )
            ):
                raise _fault("publication-unverified")
            self._state = "published"
            return {
                "connected": True,
                "revision": revision,
                "admitted_projects": len(ids),
                "identity_and_project_metadata_verified": True,
                "provider_issue_page_read_verified": False,
            }
        finally:
            self.close()


def _client_config(config, client):
    try:
        profile = config["linear"]
        if (
            type(profile) is not dict
            or profile.get("enabled") is not True
            or type(client) is not PublicClient
            or profile.get("client_id") != client.client_id
            or type(profile.get("callback_port")) is not int
            or profile["callback_port"] != client.callback_port
            or any(
                key in profile
                for key in ("token", "access_token", "refresh_token", "client_secret", "encryption_key")
            )
        ):
            raise ValueError()
        key_ref = profile.get("encryption_key_env")
        if type(key_ref) is not str or len(key_ref) > 102 or not _KEY_REF.fullmatch(key_ref):
            raise ValueError()
        operations = profile.get("operations")
        if (
            type(operations) is not list
            or not operations
            or any(type(item) is not str for item in operations)
            or len(set(operations)) != len(operations)
            or not set(operations) <= set(linear.CAPABILITIES)
        ):
            raise ValueError()
        own_key = os.environ.get(key_ref)
        for name, peer in config.items():
            if name == "linear" or type(peer) is not dict:
                continue
            if peer.get("client_id") == client.client_id:
                raise ValueError()
            for field_name, ref in peer.items():
                if (
                    type(field_name) is str
                    and field_name.endswith("_env")
                    and type(ref) is str
                    and (
                        ref.casefold() == key_ref.casefold()
                        or (
                            own_key
                            and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,127}", ref)
                            and os.environ.get(ref) == own_key
                        )
                    )
                ):
                    raise ValueError()
        expected_subject = profile.get("expected_subject")
        expected_org = profile.get("expected_organization_id")
        for value in (expected_subject, expected_org):
            if value is not None:
                linear.uuid_id(value)
        return expected_subject, expected_org, tuple(sorted(operations))
    except (ValueError, KeyError, TypeError, AttributeError, ProviderError):
        raise _fault("configuration-unavailable") from None


def interactive_setup(config_path, account, client, *, discover, replace_existing, read, write, tty):
    from . import config as host_config
    from .microsoft_todo_setup import _existing_owner
    from .store import Store
    from .supervision import RuntimeLock

    if tty is not True or type(discover) is not bool or type(replace_existing) is not bool:
        raise _fault("private-terminal-required")
    config = host_config.read_config(config_path)
    subject, org, operations = _client_config(config, client)
    build_services = getattr(host_config, "build_linear_services", None)
    if not callable(build_services):
        raise _fault("configuration-unavailable")
    state = Path(config["state_directory"]).resolve()
    database = state / "pilot.sqlite3"
    _existing_owner(database, account)
    lock = RuntimeLock(state / "runtime/worker.lock")
    cancelled = {"connected": False, "cancelled": True}
    try:
        if not lock.claim():
            raise _fault("owner-worker-active")
        _existing_owner(database, account)
        store = Store(database)
        manager, _, capabilities = build_services(config, store)
        if manager is None or set(capabilities) != set(operations):
            raise _fault("configuration-unavailable")
        if not discover:
            answer = read("Enter exact Linear project UUIDs separated by spaces (blank cancels): ").split()
            if not answer:
                return cancelled
            ids = _project_ids(answer)
        with LinearSetup(
            store,
            manager,
            account,
            client,
            expected_subject=subject,
            expected_organization_id=org,
            replace_existing=replace_existing,
            operations=operations,
        ) as pending:
            write(
                "Independent Linear user-actor read-only consent. No issue content, writes or automatic refresh. Configured read operations: "
                + ", ".join(operations)
            )
            if read("Type READ ONLY to start Linear sign-in: ") != "READ ONLY":
                return cancelled
            account_review = pending.start()
            write(
                "Review the exact authenticated active user/workspace from the account chosen in Linear's consent screen before any project metadata is read."
            )
            write(json.dumps(account_review, ensure_ascii=True, sort_keys=True, indent=2))
            phrase = "USE ACCOUNT " + account_review["digest"][:12]
            if read(f"Type {phrase} to confirm this exact account, or anything else to cancel: ") != phrase:
                return cancelled
            pending.confirm_account(account_review["digest"])
            if discover:
                if read("Type LIST PROJECTS to read one bounded project metadata page: ") != "LIST PROJECTS":
                    return cancelled
                found = pending.discover_projects()
                rows = found["projects"]
                write(
                    "This is one bounded page of visible nonarchived project metadata, not a complete workspace inventory. No issues were read."
                )
                if found["continuation_reported"]:
                    write("Linear reports another page. Only the displayed rows are selectable here.")
                for index, row in enumerate(rows, 1):
                    write(f"{index}. " + json.dumps(row, ensure_ascii=True))
                if not rows:
                    return cancelled
                answer = read("Choose exact project numbers separated by spaces (blank cancels): ").split()
                if not answer:
                    return cancelled
                if (
                    len(answer) > linear.MAX_PROJECTS
                    or len(set(answer)) != len(answer)
                    or any(not re.fullmatch(r"[1-9][0-9]?", item) or int(item) > len(rows) for item in answer)
                ):
                    raise _fault("selection-invalid")
                ids = tuple(rows[int(item) - 1]["project_id"] for item in answer)
            review = pending.prepare(ids)
            write(
                "Review exact user/workspace, app, selected project IDs and metadata, scopes, configured operations, expiry and prior revision."
            )
            write(json.dumps(review, ensure_ascii=True, sort_keys=True, indent=2))
            phrase = "ADMIT " + review["digest"][:12]
            if (
                read(f"Type {phrase} to save this exact local read grant, or anything else to cancel: ")
                != phrase
            ):
                return cancelled
            return pending.confirm(review["digest"])
    finally:
        lock.close()


def main(argv=None):
    import argparse
    import sys

    parser = argparse.ArgumentParser(
        description="Private owner-local Linear user read-only PKCE setup (no issue content or refresh)."
    )
    parser.add_argument("--owner-config", required=True)
    parser.add_argument("--owner-account", required=True)
    parser.add_argument("--client-id", required=True)
    parser.add_argument("--callback-port", required=True, type=int)
    parser.add_argument("--replace-existing", action="store_true")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--discover-projects", action="store_true")
    mode.add_argument("--exact-project-ids", action="store_true")
    args = parser.parse_args(argv)
    try:
        client = PublicClient(args.client_id, args.callback_port)
        result = interactive_setup(
            args.owner_config,
            args.owner_account,
            client,
            discover=args.discover_projects,
            replace_existing=args.replace_existing,
            read=input,
            write=print,
            tty=sys.stdin.isatty() and sys.stdout.isatty(),
        )
        print(json.dumps(result, sort_keys=True))
        return 0
    except (KeyboardInterrupt, EOFError, Exception):
        print(
            "Linear setup not verified. Check saved local and provider authorization before starting a new sign-in.",
            file=sys.stderr,
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
