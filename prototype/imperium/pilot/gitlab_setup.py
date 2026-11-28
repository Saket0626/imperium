"""GitLab fixture-only public desktop OAuth PKCE admission.

Actual GitLab.com registration and policy are unverified. All HTTP is restricted
to disposable loopback, with a sentinel client and synthetic code/tokens.
"""

import base64
from dataclasses import dataclass, asdict, field
from functools import wraps
from hashlib import sha256
import hmac
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import math
from pathlib import Path
import re
import secrets
import socket
import sys
import threading
from tempfile import gettempdir
import time
from typing import Any
from urllib.parse import parse_qs, urlencode, urlsplit
import requests

from . import gitlab_provider as gitlab
from .gitlab_connection import GitLabConnectionStore
from .contracts import ProviderError
from .google import _unique_json_object, _reject_json_constant
from .store import Store
from .supervision import RuntimeLock

AUTHORIZE = "https://gitlab-authorization.invalid/oauth/authorize"
TOKEN_INFO_PATH = "/oauth/token/info"
GRAPH_PATH = "/api/graphql"
IDENTITY_QUERY = "query VanceGitLabSetupIdentity { currentUser { id bot human state } }"
TOKEN_FIXTURE_PATH = "/fixture/gitlab/token"
CALLBACK_PATH = "/vance-gitlab-fixture/callback"
READ_SCOPES = tuple(sorted(gitlab.SCOPES))
SCOPE_TEXT = " ".join(READ_SCOPES)
MAX_SETUP_SECONDS = 900
AUTH_SECONDS = 300
REVIEW_SECONDS = 180
_CODE = re.compile(r"synthetic-gitlab-code-[A-Za-z0-9_-]{8,128}\Z", re.ASCII)
_CLIENT = "a" * 64
_ACCESS = re.compile(r"synthetic-gitlab-token-[A-Za-z0-9_-]{8,128}\Z", re.ASCII)
_REFRESH = re.compile(r"synthetic-gitlab-refresh-[A-Za-z0-9_-]{8,128}\Z", re.ASCII)
_HASH = re.compile(r"[a-f0-9]{64}\Z", re.ASCII)


def _fault(code):
    return ProviderError("gitlab-setup-" + code)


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


def _ready(check):
    try:
        return callable(check) and check() is True
    except Exception:
        return False


@dataclass(frozen=True)
class FixtureClient:
    client_id: str
    callback_port: int

    def __post_init__(self):
        if (
            type(self.client_id) is not str
            or self.client_id != _CLIENT
            or type(self.callback_port) is not int
            or not 1024 <= self.callback_port <= 65535
        ):
            raise _fault("fixture-client-invalid")

    @property
    def redirect_uri(self):
        return f"http://127.0.0.1:{self.callback_port}{CALLBACK_PATH}"

    @property
    def host(self):
        return f"127.0.0.1:{self.callback_port}"


def _client_config(config, client):
    try:
        profile = config["gitlab"]
        if (
            type(config) is not dict
            or type(profile) is not dict
            or profile.get("enabled") is not True
            or profile.get("metadata_retention") != "transient-only"
            or profile.get("client_kind") != "user-owned-public-pkce"
            or profile.get("client_id") != client.client_id
            or any(
                key in profile
                for key in (
                    "token",
                    "access_token",
                    "refresh_token",
                    "client_secret",
                    "client_secret_env",
                    "encryption_key",
                )
            )
        ):
            raise ValueError()
        subject = gitlab.subject_gid(profile.get("expected_subject"))
        key_ref = profile.get("encryption_key_env")
        if key_ref != "VANCE_GITLAB_FIXTURE_ENCRYPTION_KEY":
            raise ValueError()
        operations = profile.get("operations")
        if (
            type(operations) is not list
            or not operations
            or any(type(op) is not str or op not in gitlab.CAPABILITIES for op in operations)
            or len(operations) != len(set(operations))
        ):
            raise ValueError()
        for name, peer in config.items():
            if name == "gitlab" or type(peer) is not dict:
                continue
            if peer.get("client_id") == client.client_id:
                raise ValueError()
            for ref in (peer.get("encryption_key_env"), peer.get("client_secret_env")):
                if type(ref) is str and ref.casefold() == key_ref.casefold():
                    raise ValueError()
        return subject, tuple(sorted(operations))
    except (ProviderError, ValueError, TypeError, KeyError, AttributeError):
        raise _fault("fixture-profile-invalid") from None


@dataclass(frozen=True, repr=False)
class _CodeProof:
    code: str
    verifier: str
    client: FixtureClient
    binding: str
    deadline: float
    _lock: threading.Lock = field(default_factory=threading.Lock, compare=False)

    def consume(self, client, binding, now):
        with self._lock:
            if (
                not self.code
                or not self.verifier
                or type(client) is not FixtureClient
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
                    ["gitlab-fixture-user-read-v1", asdict(client), binding, nonce],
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
                self._page(400, "The local GitLab fixture callback was not accepted.")
                return
            self._page(200, "Synthetic sign-in response received. No live GitLab authorization.")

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
                    "state": state,
                    "code_challenge": challenge,
                    "code_challenge_method": "S256",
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
    created_at: int


def _token_candidate(value, exchange_started, now):
    required = {"access_token", "token_type", "expires_in", "refresh_token", "created_at"}
    if type(value) is not dict or not required <= set(value) or set(value) - required - {"scope"}:
        raise _fault("token-invalid")
    token = value["access_token"]
    refresh = value.pop("refresh_token")
    if (
        type(token) is not str
        or not _ACCESS.fullmatch(token)
        or type(refresh) is not str
        or not _REFRESH.fullmatch(refresh)
        or value["token_type"] != "bearer"
    ):
        raise _fault("token-invalid")
    # Official PKCE example does not include scope. Token introspection is
    # mandatory regardless; never infer scope from the authorization request.
    if "scope" in value and value["scope"] != SCOPE_TEXT:
        raise _fault("scope-unverified")
    lifetime, created = value["expires_in"], value["created_at"]
    if (
        type(lifetime) is not int
        or not 2 <= lifetime <= gitlab.MAX_ACCESS_SECONDS
        or type(created) is not int
        or not 0 < created <= now + 5
        or created < exchange_started - 5
        or not exchange_started <= now < min(exchange_started, created) + lifetime
    ):
        raise _fault("token-expiry-invalid")
    return _Candidate(token, min(exchange_started, created) + lifetime, created)


def _serialized(method):
    @wraps(method)
    def invoke(self, *args, **kwargs):
        with self._lock:
            return method(self, *args, **kwargs)

    return invoke


class GitLabFixtureSetup:
    """Private fixture only. No actual browser opener, provider URL, or secret path."""

    def __init__(
        self,
        store,
        manager,
        account,
        client,
        *,
        config,
        projects,
        fixture_port,
        simulate_browser,
        fixture_only=False,
        transient_host_ready,
        policy_ready,
        replace_existing=False,
        clock=time.time,
        monotonic=time.monotonic,
    ):
        self._host_ready, self._policy_ready = transient_host_ready, policy_ready
        if fixture_only is not True or not _ready(self._host_ready) or not _ready(self._policy_ready):
            raise _fault("fixture-policy-required")
        if (
            type(client) is not FixtureClient
            or type(manager) is not GitLabConnectionStore
            or type(fixture_port) is not int
            or not 1024 <= fixture_port <= 65535
            or fixture_port == client.callback_port
            or not callable(simulate_browser)
            or type(replace_existing) is not bool
        ):
            raise _fault("fixture-client-invalid")
        self._expected_subject, self._operations = _client_config(config, client)
        selected = gitlab.admitted_projects(projects)
        self._projects = tuple(
            gitlab.ProjectBinding(path, identifier) for path, identifier in sorted(selected.items())
        )
        self._store, self._manager, self._account, self._client = store, manager, account, client
        self._origin = f"http://127.0.0.1:{fixture_port}"
        self._clock, self._monotonic, self._launch = clock, monotonic, simulate_browser
        self._lock = threading.RLock()
        self._state = "new"
        self._candidate = self._review = self._confirm_deadline = None
        self._deadline = _clock(monotonic) + MAX_SETUP_SECONDS
        state = Path(store.path).resolve().parent
        # This module is intentionally not an admission path for real owner state.
        # Only the disposable fixture journal under its dedicated temp directory.
        temp_root = Path(gettempdir()).resolve()
        if (
            isinstance(store, Store)
            or state.parent != temp_root
            or not state.name.startswith("vance-gitlab-setup-fixture-")
        ):
            raise _fault("fixture-store-required")
        if Path(
            store.path
        ).resolve() != state / "pilot.sqlite3" or manager.path.resolve() != state / "gitlab" / (
            gitlab.NAMESPACE + ".sqlite3"
        ):
            raise _fault("owner-store-mismatch")
        self._runtime_lock = RuntimeLock(state / "runtime/worker.lock")
        if not self._runtime_lock.claim():
            self._runtime_lock.close()
            raise _fault("owner-worker-active")
        self._session = requests.Session()
        self._session.trust_env = False
        self._session.auth = None
        self._session.proxies.clear()
        try:
            self._owner_epoch, self._admission, self._revision = self._snapshot()
            with store.read_db() as db:
                mirror = Store._read_connection(db, gitlab.NAMESPACE, account)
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
            prior = manager.load(account)
            if status.get("connected") is True and prior is None:
                raise _fault("connection-unavailable")
            if prior is not None and not store.read_connection_current(
                gitlab.NAMESPACE, account, prior.revision, prior.account_epoch
            ):
                raise _fault("connection-unavailable")
            if prior is not None and (
                prior.subject != self._expected_subject or prior.client_id != self._client.client_id
            ):
                raise _fault("prior-identity-mismatch")
            self._check()
        except BaseException:
            self.close()
            raise

    def _snapshot(self):
        try:
            account = self._store.account(self._account)
            epoch = self._store.read_admission_epoch(gitlab.NAMESPACE, self._account)
            revision = self._manager.revision(self._account)
            if (
                not account["enabled"]
                or not account["provisioned"]
                or account.get("sms_provider") in (None, "local")
                or any(type(v) is not int or v < 0 for v in (account["epoch"], epoch, revision))
            ):
                raise ValueError()
            return account["epoch"], epoch, revision
        except Exception:
            raise _fault("owner-unavailable") from None

    def _check(self):
        if not _ready(self._host_ready) or not _ready(self._policy_ready):
            raise _fault("fixture-policy-required")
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
        self._candidate = self._review = self._confirm_deadline = None
        try:
            self._session.close()
        finally:
            self._runtime_lock.close()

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
            method, url = "POST", self._origin + TOKEN_FIXTURE_PATH
            code, verifier = code_pair
            if not _CODE.fullmatch(code):
                raise _fault("request-invalid")
            options["data"] = {
                "grant_type": "authorization_code",
                "code": code,
                "code_verifier": verifier,
                "client_id": self._client.client_id,
                "redirect_uri": self._client.redirect_uri,
            }
        elif code_pair is None and self._candidate is not None:
            headers["Authorization"] = "Bearer " + self._candidate.access_token
            if kind == "token-info" and selected is None:
                method, url = "GET", self._origin + TOKEN_INFO_PATH
            elif kind == "identity" and selected is None:
                method, url = "POST", self._origin + GRAPH_PATH
                options["json"] = {"query": IDENTITY_QUERY, "variables": {}}
            elif (
                kind == "project"
                and self._state in ("signed-in", "confirming")
                and selected in {row.full_path for row in self._projects}
            ):
                method, url = "POST", self._origin + GRAPH_PATH
                options["json"] = {"query": gitlab.PROJECT_QUERY, "variables": {"path": selected}}
            else:
                raise _fault("request-invalid")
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
                if size > (65536 if kind == "token" else gitlab.MAX_RESPONSE):
                    raise _fault("response-limit")
                chunks.append(chunk)
            value = json.loads(
                b"".join(chunks).decode("utf-8"),
                object_pairs_hook=_unique_json_object,
                parse_constant=_reject_json_constant,
            )
            if type(value) is not dict:
                raise _fault("response-invalid")
            if "errors" in value:
                raise _fault("provider-error")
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

    def _grant(self):
        candidate = self._candidate
        if candidate is None:
            raise _fault("token-invalid")
        return gitlab.GitLabGrant(
            gitlab.NAMESPACE,
            self._account,
            self._expected_subject,
            self._client.client_id,
            self._revision,
            self._admission,
            gitlab.SCOPES,
            self._projects,
            candidate.access_token,
            candidate.expires_at,
        )

    def _token_info(self):
        grant = self._grant()
        created = gitlab._token_info(self._request("token-info"), grant, _clock(self._clock))
        candidate = self._candidate
        if candidate is None or created != candidate.created_at:
            raise _fault("token-creation-changed")

    def _identity(self):
        self._token_info()
        value = self._request("identity")
        if set(value) != {"data"} or type(value["data"]) is not dict or set(value["data"]) != {"currentUser"}:
            raise _fault("identity-mismatch")
        gitlab._verified_identity(value["data"]["currentUser"], self._expected_subject)
        self._token_info()
        return self._expected_subject

    def _new_review(self, payload, state, *extra):
        payload = payload | {"review_id": secrets.token_urlsafe(24)}
        digest = _digest(payload)
        self._review = (payload, digest, _clock(self._monotonic) + REVIEW_SECONDS, *extra)
        self._state = state
        return json.loads(json.dumps(payload)) | {"digest": digest}

    def _confirmed(self, digest, state):
        self._check()
        if self._state != state or self._review is None:
            raise _fault("review-unavailable")
        _, expected, deadline, *extra = self._review
        if (
            type(digest) is not str
            or not digest.isascii()
            or not hmac.compare_digest(digest, expected)
            or _clock(self._monotonic) >= deadline
        ):
            raise _fault("review-changed-or-expired")
        self._review = None
        return deadline, extra

    def _selection(self):
        return {"projects": [asdict(row) for row in self._projects]}

    @_serialized
    def initial(self):
        try:
            self._check()
            if self._state != "new":
                raise _fault("not-new")
            return self._new_review(
                {
                    "account_id": self._account,
                    "expected_subject": self._expected_subject,
                    "client_id": self._client.client_id,
                    "client_kind": "user-owned-public-pkce",
                    "scopes": list(READ_SCOPES),
                    "operations": list(self._operations),
                    **self._selection(),
                    "replaces_revision": self._revision,
                    "metadata_retention": "transient-only",
                    "scope_can_read_more_than_admitted_metadata": True,
                    "setup_reads_issue_or_repository_content": False,
                    "refresh_tokens_not_retained_or_used": True,
                    "fixture_only": True,
                },
                "initial-review",
            )
        except BaseException:
            self.close()
            raise

    @_serialized
    def start(self, digest):
        try:
            self._confirmed(digest, "initial-review")
            self._state = "sign-in"
            binding = _digest(
                {
                    "account": self._account,
                    "epoch": self._owner_epoch,
                    "admission": self._admission,
                    "revision": self._revision,
                    "subject": self._expected_subject,
                    "client_id": self._client.client_id,
                    "selection": self._selection(),
                    "initial_digest": digest,
                }
            )
            proof = _capture_code(
                self._client, binding, launch=self._launch, check=self._check, monotonic=self._monotonic
            )
            pair = proof.consume(self._client, binding, _clock(self._monotonic))
            exchange_started = _clock(self._clock)
            value = self._request("token", code_pair=pair)
            self._candidate = _token_candidate(value, exchange_started, _clock(self._clock))
            value.clear()
            subject = self._identity()
            self._check()
            return self._new_review(
                {
                    "account_id": self._account,
                    "subject": subject,
                    "client_id": self._client.client_id,
                    "scopes": list(READ_SCOPES),
                    "expires_at": self._candidate.expires_at,
                    "metadata_retention": "transient-only",
                    "fixture_only": True,
                },
                "account-review",
            )
        except BaseException:
            self.close()
            raise

    @_serialized
    def confirm_account(self, digest):
        try:
            deadline, _ = self._confirmed(digest, "account-review")
            self._confirm_deadline = deadline
            self._identity()
            self._check()
            self._confirm_deadline = None
            self._state = "signed-in"
            return {"account_confirmed": True}
        except BaseException:
            self.close()
            raise

    def _exact_metadata(self):
        self._identity()
        grant = self._grant()

        def read_project(binding):
            value, _ = gitlab._project_response(
                self._request("project", selected=binding.full_path),
                grant,
                binding.full_path,
                binding.project_id,
            )
            return value

        projects = [read_project(binding) for binding in self._projects]
        if [read_project(binding) for binding in self._projects] != projects:
            raise _fault("selected-metadata-changed")
        self._identity()
        self._check()
        return projects

    @_serialized
    def prepare(self):
        try:
            self._check()
            if self._state != "signed-in" or self._candidate is None:
                raise _fault("review-unavailable")
            projects = self._exact_metadata()
            return self._new_review(
                {
                    "account_id": self._account,
                    "subject": self._expected_subject,
                    "client_id": self._client.client_id,
                    "scopes": list(READ_SCOPES),
                    "operations": list(self._operations),
                    "projects": [gitlab._projection(row) for row in projects],
                    "metadata_retention": "transient-only",
                    "expires_at": self._candidate.expires_at,
                    "replaces_revision": self._revision,
                    "content_retrieved": False,
                    "fixture_only": True,
                },
                "review",
                projects,
            )
        except BaseException:
            self.close()
            raise

    @_serialized
    def confirm(self, digest):
        try:
            deadline, reviewed = self._confirmed(digest, "review")
            self._state = "confirming"
            self._confirm_deadline = deadline
            projects = self._exact_metadata()
            if [projects] != reviewed:
                raise _fault("selected-metadata-changed")
            self._check()
            candidate = self._candidate
            assert candidate is not None
            revision = self._manager.publish(
                self._account,
                expected_revision=self._revision,
                expected_epoch=self._admission,
                credentials={
                    "subject": self._expected_subject,
                    "client_id": self._client.client_id,
                    "scopes": list(READ_SCOPES),
                    **self._selection(),
                    "access_token": candidate.access_token,
                    "expires_at": candidate.expires_at,
                },
            )
            current = self._manager.load(self._account)
            if (
                type(current) is not gitlab.GitLabGrant
                or current.revision != revision
                or revision != self._revision + 1
                or current.subject != self._expected_subject
                or current.client_id != self._client.client_id
                or current.scopes != gitlab.SCOPES
                or current.projects != self._projects
                or current.expires_at != candidate.expires_at
                or not self._store.read_connection_current(
                    gitlab.NAMESPACE, self._account, revision, current.account_epoch
                )
            ):
                raise _fault("publication-unverified")
            self._state = "published"
            return {
                "fixture_only": True,
                "connected": True,
                "revision": revision,
                "owner_selected_projects": len(self._projects),
                "identity_app_and_membership_verified": True,
                "live_provider_verified": False,
                "provider_metadata_persisted": False,
            }
        finally:
            self.close()


def main(argv=None):
    print(
        "GitLab setup is not enabled: independently verified public desktop app registration, exact redirect, project membership and retention policy are required.",
        file=sys.stderr,
    )
    return 1


if __name__ == "__main__":
    sys.exit(main())
