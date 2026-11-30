"""Private owner-local Todoist pre-registered public-client PKCE test setup.

Todoist documents localhost redirects for testing only. This is not a
production hosted OAuth callback. No registration, automatic consent, PAT,
refresh, discovery, browser token entry or public ingress.
"""

from dataclasses import asdict, dataclass, field
from hashlib import sha256
import hmac
from http.server import BaseHTTPRequestHandler
import json
import math
from pathlib import Path
import re
import secrets
import threading
import time
from typing import Any
from urllib.parse import parse_qs, urlencode, urlsplit

import requests

from . import todoist_provider as p
from .todoist_connection import TodoistConnectionStore
from .contracts import ProviderError
from .dropbox_setup import _LoopbackServer, _b64, _digest, _serialized
from .google import _unique_json_object, _reject_json_constant


AUTHORIZE = "https://app.todoist.com/oauth/authorize"
TOKEN_URL = "https://api.todoist.com/oauth/access_token"
CALLBACK_PATH = "/vance-todoist"
DEFAULT_CALLBACK_PORT = 8796
SCOPE = "data:read"
AUTH_SECONDS = 300
SETUP_SECONDS = 900
REVIEW_SECONDS = 180
MAX_SETUP_TARGETS = 3
_CLIENT = re.compile(r"tdd_[A-Za-z0-9_-]{6,128}\Z", re.ASCII)
_HASH = re.compile(r"[a-f0-9]{64}\Z", re.ASCII)
_CODE = re.compile(r"[\x21-\x7e]{1,8192}\Z", re.ASCII)
_KEY_REF = re.compile(r"VANCE_TODOIST_[A-Z0-9_]*ENCRYPTION_KEY\Z", re.ASCII)


def _fault(code):
    return ProviderError("todoist-setup-" + code)


def _now(clock):
    value = clock()
    if type(value) not in (int, float) or not math.isfinite(value) or not 0 <= value <= 253402300799:
        raise _fault("clock-unavailable")
    return value


@dataclass(frozen=True)
class PublicClient:
    client_id: str
    callback_port: int = DEFAULT_CALLBACK_PORT

    def __post_init__(self):
        if (
            type(self.client_id) is not str
            or not _CLIENT.fullmatch(self.client_id)
            or type(self.callback_port) is not int
            or not 1024 <= self.callback_port <= 65535
        ):
            raise _fault("client-configuration")

    @property
    def host(self):
        return f"localhost:{self.callback_port}"

    @property
    def redirect_uri(self):
        return f"http://{self.host}{CALLBACK_PATH}"


@dataclass(frozen=True, repr=False)
class _CodeProof:
    code: str
    verifier: str
    client: PublicClient
    binding: str
    deadline: float
    _lock: threading.Lock = field(default_factory=threading.Lock, compare=False)

    def consume(self, client, binding, monotonic):
        with self._lock:
            if (
                not self.code
                or not self.verifier
                or type(client) is not PublicClient
                or self.client != client
                or type(binding) is not str
                or not _HASH.fullmatch(binding)
                or not hmac.compare_digest(binding, self.binding)
                or _now(monotonic) >= self.deadline
            ):
                raise _fault("code-binding-invalid")
            pair = (self.code, self.verifier)
            object.__setattr__(self, "code", "")
            object.__setattr__(self, "verifier", "")
            return pair


def _capture_code(client, binding, *, launch, check, monotonic):
    verifier = secrets.token_urlsafe(48)
    challenge = _b64(sha256(verifier.encode("ascii")).digest())
    nonce = secrets.token_urlsafe(32)
    state = (
        nonce
        + "."
        + _b64(
            hmac.digest(
                secrets.token_bytes(32),
                json.dumps(
                    ["todoist-desktop-read-v1", asdict(client), binding, nonce],
                    sort_keys=True,
                    separators=(",", ":"),
                ).encode(),
                "sha256",
            )
        )
    )
    deadline = _now(monotonic) + AUTH_SECONDS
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
                params = parse_qs(parsed.query, keep_blank_values=True, strict_parsing=True, max_num_fields=5)
                if any(len(values) != 1 for values in params.values()):
                    raise ValueError()
                supplied = params.get("state", [""])[0]
                if not supplied.isascii() or not hmac.compare_digest(supplied, state):
                    raise ValueError()
                if "error" in params:
                    if set(params) - {"error", "error_description", "state"} or "code" in params:
                        raise ValueError()
                    received.append(None)
                else:
                    code = params.get("code", [""])[0]
                    if set(params) != {"code", "state"} or not _CODE.fullmatch(code):
                        raise ValueError()
                    received.append(code)
            except (ValueError, TypeError, UnicodeError):
                self._page(400, "The local Todoist callback was not accepted.")
                return
            self._page(200, "Sign-in response received. Return to the private VANCE setup terminal.")

        def do_POST(self):
            self._page(405, "This setup callback accepts GET only.")

    check()
    try:
        listener = _LoopbackServer(("127.0.0.1", client.callback_port), Callback)
    except OSError:
        raise _fault("callback-unavailable") from None
    with listener:
        listener.timeout = 0.25
        url = (
            AUTHORIZE
            + "?"
            + urlencode(
                {
                    "client_id": client.client_id,
                    "redirect_uri": client.redirect_uri,
                    "response_type": "code",
                    "scope": SCOPE,
                    "access_level": "read_only",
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
            if attempts >= 12 or _now(monotonic) >= deadline:
                raise _fault("sign-in-timeout")
            listener.handle_request()
        check()
        if _now(monotonic) >= deadline:
            raise _fault("sign-in-timeout")
        if received[0] is None:
            raise _fault("sign-in-denied")
        return _CodeProof(received[0], verifier, client, binding, deadline)


@dataclass(frozen=True, repr=False)
class _Candidate:
    token: str
    expiry: float


def _parse_token(raw, started, now):
    # Only newly issued finite tokens are admitted. A legacy 10-year
    # compatibility expiry is never treated as a short-lived OAuth credential.
    if type(raw) is not dict or set(raw) != {
        "access_token", "refresh_token", "token_type", "scope", "expires_in",
    }:
        raise _fault("token-invalid")
    access, refresh = raw["access_token"], raw["refresh_token"]
    if (
        type(access) is not str or len(access) > p.MAX_TOKEN or not p._TOKEN.fullmatch(access)
        or type(refresh) is not str or len(refresh) > 8192 or not _CODE.fullmatch(refresh)
        or access == refresh or raw["token_type"] != "Bearer"
        or raw["scope"] != SCOPE or type(raw["expires_in"]) is not int
        or not 2 <= raw["expires_in"] <= 3600
    ):
        raise _fault("token-invalid")
    expiry = started + raw["expires_in"]
    if not now + 1 < expiry <= now + 3600:
        raise _fault("token-expired")
    return _Candidate(access, expiry)  # refresh discarded; never log, persist or exchange


def validate_runtime_profile(config, client):
    """Exact non-secret operator configuration; actual live consent separate."""
    try:
        profile = config["todoist"]
        if (
            type(client) is not PublicClient
            or type(profile) is not dict
            or profile.get("enabled") is not True
            or profile.get("oauth_local_test") is not True
            or profile.get("metadata_retention") != p.RETENTION
            or profile.get("operations") != [p.TASKS_LIST]
            or profile.get("client_id") != client.client_id
            or type(profile.get("callback_port")) is not int
            or profile.get("callback_port") != client.callback_port
            or any(
                v in profile
                for v in (
                    "token",
                    "access_token",
                    "refresh_token",
                    "client_secret",
                    "encryption_key",
                    "client_secret_env",
                    "personal_access_token",
                )
            )
        ):
            raise ValueError()
        key = profile.get("encryption_key_env")
        if type(key) is not str or len(key) > 102 or not _KEY_REF.fullmatch(key):
            raise ValueError()
        for name, peer in config.items():
            if (
                name != "todoist"
                and type(peer) is dict
                and (
                    peer.get("client_id") == client.client_id
                    or any(type(v) is str and v.upper() == key for k, v in peer.items() if k.endswith("_env"))
                )
            ):
                raise ValueError()
        subject = profile.get("expected_subject")
        p.todoist_id(subject)
        return {"key_ref": key, "expected_subject": subject}
    except (ValueError, KeyError, TypeError, AttributeError, ProviderError):
        raise _fault("configuration-unavailable") from None


class TodoistSetup:
    """One finite consent, exact identity and target selection, protected CAS.

    Caller must hold the existing owner runtime lock and independently verify
    the configured registered client/DPAPI key. No implicit browser launch.
    """

    def __init__(
        self,
        store,
        manager,
        account,
        client,
        *,
        launch_browser,
        expected_subject=None,
        replace_existing=False,
        session=None,
        clock=time.time,
        monotonic=time.monotonic,
    ):
        if (
            type(client) is not PublicClient
            or not isinstance(manager, TodoistConnectionStore)
            or not callable(launch_browser)
            or type(replace_existing) is not bool
            or p.todoist_id(expected_subject) != expected_subject
        ):
            raise _fault("client-configuration")
        self._store, self._manager, self._account, self._client = store, manager, account, client
        self._clock, self._mono, self._launch = clock, monotonic, launch_browser
        self._session = requests.Session() if session is None else session
        self._owns_session = session is None
        if isinstance(self._session, requests.Session):
            self._session.trust_env = False
            self._session.auth = None
            self._session.cert = None
            self._session.verify = True
            self._session.proxies.clear()
        self._lock = threading.RLock()
        self._state = "new"
        self._deadline = _now(monotonic) + SETUP_SECONDS
        self._candidate: _Candidate | None = None
        self._subject = None
        self._review = None
        self._confirm_until = None
        self._expected = expected_subject
        try:
            self._owner_epoch, self._admission, self._revision = self._snapshot()
            if self._revision > 0 and not replace_existing:
                raise _fault("explicit-replacement-required")
            prior = manager.load(account)
            if prior is not None:
                if expected_subject is not None and prior.subject != expected_subject:
                    raise _fault("prior-identity-mismatch")
                self._expected = prior.subject
            self._check()
        except BaseException:
            self.close()
            raise

    def _snapshot(self):
        try:
            owner = self._store.account(self._account)
            admission = self._store.read_admission_epoch(p.NAMESPACE, self._account)
            rev = self._manager.revision(self._account)
            if (
                not owner["enabled"]
                or not owner["provisioned"]
                or owner.get("sms_provider") in (None, "local")
                or any(type(v) is not int or v < 0 for v in (owner["epoch"], admission, rev))
            ):
                raise ValueError()
            return owner["epoch"], admission, rev
        except Exception:
            raise _fault("owner-unavailable") from None

    def _check(self):
        if self._state in ("closed", "published"):
            raise _fault("closed")
        now = _now(self._mono)
        if now >= self._deadline or self._confirm_until is not None and now >= self._confirm_until:
            raise _fault("expired")
        if self._snapshot() != (self._owner_epoch, self._admission, self._revision):
            raise _fault("owner-or-grant-changed")
        if self._candidate is not None and _now(self._clock) + 1 >= self._candidate.expiry:
            raise _fault("expired")

    @_serialized
    def close(self):
        self._state = "closed"
        self._candidate = self._subject = self._review = self._confirm_until = None
        if self._owns_session:
            self._session.close()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def _request(self, kind, *, code_pair=None, args=None):
        self._check()
        headers = {"Accept": "application/json", "Accept-Encoding": "identity"}
        options: dict[str, Any] = {}
        if (
            kind == "token"
            and self._state == "sign-in"
            and self._candidate is None
            and type(code_pair) is tuple
            and len(code_pair) == 2
        ):
            method, url = "POST", TOKEN_URL
            headers["Content-Type"] = "application/x-www-form-urlencoded"
            options["data"] = {
                "grant_type": "authorization_code",
                "code": code_pair[0],
                "code_verifier": code_pair[1],
                "client_id": self._client.client_id,
                "redirect_uri": self._client.redirect_uri,
            }
        elif code_pair is None and self._candidate is not None:
            method = "GET"
            headers["Authorization"] = "Bearer " + self._candidate.token
            if kind == "identity" and args is None:
                url = p.API + "/user"
            elif kind in ("project", "page") and self._state == "confirming":
                selected = p.canonical_arguments(p.TASKS_LIST, args)
                if selected["max_results"] != 1:
                    raise _fault("selection-invalid")
                if kind == "project":
                    url = p.API + "/projects/" + selected["project_id"]
                else:
                    url = p.API + "/tasks"
                    options["params"] = {"project_id": selected["project_id"], "limit": 1}
            else:
                raise _fault("request-invalid")
        else:
            raise _fault("request-invalid")
        response = None
        try:
            if isinstance(self._session, requests.Session):
                self._session.cookies.clear()
            response = self._session.request(
                method, url, headers=headers, timeout=(5, 10), allow_redirects=False, stream=True, **options
            )
            if response.status_code == 429:
                raise _fault("rate-limited")
            if response.status_code != 200:
                raise _fault("provider-rejected")
            if response.headers.get("Content-Type", "").split(";", 1)[
                0
            ].strip().lower() != "application/json" or response.headers.get("Content-Encoding") not in (
                None,
                "identity",
            ):
                raise _fault("response-invalid")
            length = response.headers.get("Content-Length")
            limit = 16384 if kind == "token" else p.MAX_RESPONSE
            if length is not None and (not re.fullmatch(r"[0-9]{1,9}", length) or int(length) > limit):
                raise _fault("response-limit")
            raw = bytearray()
            for chunk in response.iter_content(16384):
                self._check()
                if type(chunk) is not bytes or len(raw) + len(chunk) > limit:
                    raise _fault("response-limit")
                raw.extend(chunk)
            if length is not None and len(raw) != int(length):
                raise _fault("response-invalid")
            value = json.loads(
                raw.decode("utf-8"),
                object_pairs_hook=_unique_json_object,
                parse_constant=_reject_json_constant,
            )
            if type(value) is not dict or "error" in value:
                raise _fault("response-invalid")
            self._check()
            return value
        except requests.RequestException:
            raise _fault("network-error") from None
        except (ValueError, UnicodeError, RecursionError, TypeError, AttributeError, OverflowError):
            raise _fault("response-invalid") from None
        finally:
            if response is not None:
                response.close()

    def _identity(self):
        raw = self._request("identity")
        subject = p.todoist_id(raw.get("id"))
        if (self._expected is not None and subject != self._expected) or (
            self._subject is not None and subject != self._subject
        ):
            raise _fault("identity-mismatch")
        return subject

    def _new_review(self, payload):
        digest = _digest(payload)
        self._review = (payload, digest, _now(self._mono) + REVIEW_SECONDS)
        return json.loads(json.dumps(payload)) | {"digest": digest}

    def _consume_review(self, digest):
        if self._review is None:
            raise _fault("review-unavailable")
        payload, expected, expiry = self._review
        self._review = None
        if (
            type(digest) is not str
            or not _HASH.fullmatch(digest)
            or not hmac.compare_digest(digest, expected)
            or _now(self._mono) >= expiry
        ):
            raise _fault("review-changed-or-expired")
        self._confirm_until = expiry
        return payload

    @_serialized
    def start(self, *, owner_authorized):
        if self._state != "new" or owner_authorized is not True:
            raise _fault("explicit-consent-required")
        try:
            self._check()
            self._state = "sign-in"
            binding = _digest(
                [
                    "todoist",
                    self._account,
                    self._owner_epoch,
                    self._admission,
                    self._revision,
                    asdict(self._client),
                ]
            )
            proof = _capture_code(
                self._client, binding, launch=self._launch, check=self._check, monotonic=self._mono
            )
            pair = proof.consume(self._client, binding, self._mono)
            started = _now(self._clock)
            raw = self._request("token", code_pair=pair)
            self._candidate = _parse_token(raw, started, _now(self._clock))
            del raw, pair
            self._subject = self._identity()
            self._state = "account-review"
            return self._new_review(
                {
                    "provider": p.PROVIDER,
                    "account_id": self._account,
                    "subject": self._subject,
                    "client_id": self._client.client_id,
                    "scopes": [SCOPE],
                    "expires_at": self._candidate.expiry,
                    "replaces_revision": self._revision,
                    "review_id": secrets.token_hex(16),
                    "no_refresh": True,
                    "provider_scope_broader_than_host_projects": True,
                }
            )
        except BaseException:
            self.close()
            raise

    @_serialized
    def confirm_account(self, digest):
        if self._state != "account-review":
            raise _fault("review-unavailable")
        try:
            self._check()
            self._consume_review(digest)
            self._state = "account-confirmed"
            self._confirm_until = None
        except BaseException:
            self.close()
            raise

    @_serialized
    def prepare(self, targets):
        if self._state != "account-confirmed" or self._candidate is None:
            raise _fault("review-unavailable")
        try:
            self._check()
            if type(targets) is not list or not 1 <= len(targets) <= MAX_SETUP_TARGETS:
                raise _fault("selection-invalid")
            p.admitted_targets(tuple(targets))
            self._state = "target-review"
            return self._new_review(
                {
                    "provider": p.PROVIDER,
                    "account_id": self._account,
                    "subject": self._subject,
                    "client_id": self._client.client_id,
                    "scopes": [SCOPE],
                    "targets": json.loads(json.dumps(targets)),
                    "expires_at": self._candidate.expiry,
                    "replaces_revision": self._revision,
                    "review_id": secrets.token_hex(16),
                    "proof_tasks_per_project": 1,
                    "proof_task_metadata_retained": False,
                    "private_root_projects_only": True,
                }
            )
        except BaseException:
            self.close()
            raise

    @_serialized
    def confirm(self, digest):
        if self._state != "target-review" or self._candidate is None:
            raise _fault("review-unavailable")
        try:
            self._check()
            payload = self._consume_review(digest)
            self._state = "confirming"
            if self._identity() != self._subject:
                raise _fault("identity-mismatch")
            for target in payload["targets"]:
                args = p.canonical_arguments(p.TASKS_LIST, {"project_id": target, "max_results": 1})
                before = p._project(self._request("project", args=args), target, self._subject)
                p._task_page(self._request("page", args=args), args, self._subject)
                after = p._project(self._request("project", args=args), target, self._subject)
                if before != after:
                    raise _fault("project-changed")
            if self._identity() != self._subject:
                raise _fault("identity-mismatch")
            self._check()
            candidate = self._candidate
            revision = self._manager.publish(
                self._account,
                expected_revision=self._revision,
                expected_epoch=self._admission,
                credentials={
                    "subject": self._subject,
                    "scopes": [SCOPE],
                    "targets": payload["targets"],
                    "access_token": candidate.token,
                    "expires_at": candidate.expiry,
                },
            )
            current = self._manager.load(self._account)
            expected = p.admitted_targets(tuple(payload["targets"]))
            try:
                post_snapshot = self._snapshot()
            except ProviderError:
                post_snapshot = None
            if (
                current is None
                or current.revision != revision
                or current.subject != self._subject
                or current.scopes != p.SCOPES
                or p.admitted_targets(current.targets) != expected
                or current.expires_at != candidate.expiry
                or current.access_token != candidate.token
                or not self._store.read_connection_current(
                    p.NAMESPACE, self._account, revision, current.account_epoch
                )
                or post_snapshot != (self._owner_epoch + 1, self._admission + 1, self._revision + 1)
            ):
                # Central publication advances owner context exactly once. If
                # the postcondition changed, fence only this exact new grant;
                # never remove another concurrent revision or retry publication.
                if current is not None and current.revision == revision and current.account_epoch == self._admission + 1:
                    try:
                        self._manager.revoke(self._account, expected_revision=revision, expected_epoch=current.account_epoch)
                    except ProviderError:
                        pass  # owner/context is unavailable; do not claim verification
                raise _fault("publication-unverified")
            self._state = "published"
            return {
                "connected": True,
                "revision": revision,
                "admitted_targets": len(expected),
                "proof_task_metadata_retained": False,
            }
        finally:
            self.close()


def _read_targets(read):
    """Private terminal literals only; no discovery or pasting tokens."""
    count = read("How many exact private root projects (1-3; blank cancels)? ")
    if count == "":
        return None
    if count not in ("1", "2", "3"):
        raise _fault("selection-invalid")
    targets = []
    for index in range(int(count)):
        project = read(f"Project {index + 1} exact known ID (blank cancels): ")
        if not project:
            return None
        targets.append(p.todoist_id(project, argument=True))
    p.admitted_targets(tuple(targets))
    return targets


def interactive_setup(
    config_path, account, client, *, replace_existing, read, write, tty, launch_browser=None
):
    """Explicit operator CLI: lock current existing owner before any sign-in."""
    from .config import build_read_services, read_config
    from .read_providers import TODOIST
    from .microsoft_todo_setup import _existing_owner
    from .store import Store
    from .supervision import RuntimeLock
    import webbrowser

    if tty is not True or type(replace_existing) is not bool:
        raise _fault("private-terminal-required")
    config = read_config(config_path)
    profile = validate_runtime_profile(config, client)
    state = Path(config["state_directory"]).resolve()
    database = state / "pilot.sqlite3"
    _existing_owner(database, account)
    guard = RuntimeLock(state / "runtime/worker.lock")
    cancelled = {"connected": False, "cancelled": True}
    try:
        if not guard.claim():
            raise _fault("owner-worker-active")
        _existing_owner(database, account)
        store = Store(database)
        manager, _, capabilities = build_read_services(config, store, TODOIST)
        if type(manager) is not TodoistConnectionStore or set(capabilities) != {p.TASKS_LIST}:
            raise _fault("configuration-unavailable")
        targets = _read_targets(read)
        if targets is None:
            return cancelled
        write(
            "Independent Todoist read-only OAuth. The provider scope can read application data across your account; VANCE restricts the saved grant to the exact selected private top-level projects. Localhost redirects are documented for testing only. Use an existing eligible test client; no registration, writes, refresh, model import or project discovery."
        )
        write(
            "Final local project review requests exact project metadata and up to one active task per selected project, discards the metadata, and saves only exact access pins and the short-lived protected token. This is not a full project inventory."
        )
        if (
            read("Type READ ONLY to start the separate Todoist sign-in, or anything else to cancel: ")
            != "READ ONLY"
        ):
            return cancelled
        with TodoistSetup(
            store,
            manager,
            account,
            client,
            expected_subject=profile["expected_subject"],
            replace_existing=replace_existing,
            launch_browser=webbrowser.open if launch_browser is None else launch_browser,
        ) as pending:
            review = pending.start(owner_authorized=True)
            write(json.dumps(review, ensure_ascii=True, sort_keys=True, indent=2))
            phrase = "USE ACCOUNT " + review["digest"][:12]
            if read(f"Type {phrase} to confirm the exact account, or anything else to cancel: ") != phrase:
                return cancelled
            pending.confirm_account(review["digest"])
            review = pending.prepare(targets)
            write(json.dumps(review, ensure_ascii=True, sort_keys=True, indent=2))
            phrase = "ADMIT " + review["digest"][:12]
            if (
                read(
                    f"Type {phrase} to request the exact, discarded task proofs and publish the grant, or anything else to cancel: "
                )
                != phrase
            ):
                return cancelled
            return pending.confirm(review["digest"])
    finally:
        guard.close()


def main(argv=None):
    import argparse
    import sys

    parser = argparse.ArgumentParser(description="Explicit owner-local Todoist private root project read test setup.")
    parser.add_argument("--owner-config", required=True)
    parser.add_argument("--owner-account", required=True)
    parser.add_argument("--client-id", required=True)
    parser.add_argument("--callback-port", required=True, type=int)
    parser.add_argument("--replace-existing", action="store_true")
    parser.add_argument("--exact-projects", action="store_true", required=True)
    args = parser.parse_args(argv)
    try:
        result = interactive_setup(
            args.owner_config,
            args.owner_account,
            PublicClient(args.client_id, args.callback_port),
            replace_existing=args.replace_existing,
            read=input,
            write=print,
            tty=sys.stdin.isatty() and sys.stdout.isatty(),
        )
        print(json.dumps(result, sort_keys=True))
        return 0
    except (KeyboardInterrupt, EOFError, Exception):
        print(
            "Todoist setup not verified. Check independent saved authorization/provider setup before another sign-in.",
            file=sys.stderr,
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
