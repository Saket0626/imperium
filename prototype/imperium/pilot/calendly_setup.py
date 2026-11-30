"""Private owner-local Calendly registered confidential Sandbox PKCE setup.

Official Sandbox localhost callback; separate protected client secret and finite
exact scope grant. No real registration, automatic consent, refresh, discovery,
PAT, browser token entry or public ingress.
"""

from dataclasses import asdict, dataclass, field
from base64 import b64encode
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

from . import calendly_provider as p
from .calendly_connection import CalendlyConnectionStore
from .contracts import ProviderError
from .dropbox_setup import _LoopbackServer, _b64, _digest, _serialized
from .google import _unique_json_object, _reject_json_constant


AUTHORIZE = "https://auth.calendly.com/oauth/authorize"
TOKEN_URL = "https://auth.calendly.com/oauth/token"
CALLBACK_PATH = "/vance-calendly"
DEFAULT_CALLBACK_PORT = 8797
SCOPES = sorted(p.SCOPES)
SCOPE = " ".join(SCOPES)
AUTH_SECONDS = 300
SETUP_SECONDS = 900
REVIEW_SECONDS = 180
MAX_SETUP_TARGETS = 3
_CLIENT = p._CLIENT
_SECRET_REF = re.compile(r"VANCE_CALENDLY_[A-Z0-9_]*CLIENT_SECRET\Z", re.ASCII)
_HASH = re.compile(r"[a-f0-9]{64}\Z", re.ASCII)
_CODE = re.compile(r"[\x21-\x7e]{1,8192}\Z", re.ASCII)
_KEY_REF = re.compile(r"VANCE_CALENDLY_[A-Z0-9_]*ENCRYPTION_KEY\Z", re.ASCII)


def _fault(code):
    return ProviderError("calendly-setup-" + code)


def _now(clock):
    value = clock()
    if type(value) not in (int, float) or not math.isfinite(value) or not 0 <= value <= 253402300799:
        raise _fault("clock-unavailable")
    return value


@dataclass(frozen=True)
class SandboxClient:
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
    client: SandboxClient
    binding: str
    deadline: float
    _lock: threading.Lock = field(default_factory=threading.Lock, compare=False)

    def consume(self, client, binding, monotonic):
        with self._lock:
            if (
                not self.code
                or not self.verifier
                or type(client) is not SandboxClient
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
                    ["calendly-desktop-read-v1", asdict(client), binding, nonce],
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
                self._page(400, "The local Calendly callback was not accepted.")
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


def _parse_token(raw, started, now, subject, organization):
    if type(raw) is not dict or set(raw) != {
        "access_token", "refresh_token", "token_type", "scope", "expires_in",
        "created_at", "owner", "organization",
    }:
        raise _fault("token-invalid")
    access, refresh = raw["access_token"], raw["refresh_token"]
    if (
        type(access) is not str or len(access) > p.MAX_TOKEN or not p._TOKEN.fullmatch(access)
        or type(refresh) is not str or len(refresh) > 8192 or not _CODE.fullmatch(refresh)
        or access == refresh or raw["token_type"] != "Bearer"
        or type(raw["scope"]) is not str or sorted(raw["scope"].split()) != SCOPES
        or raw["owner"] != p.API + "/users/" + subject
        or raw["organization"] != p.API + "/organizations/" + organization
        or type(raw["created_at"]) not in (int, float) or not math.isfinite(raw["created_at"])
        or not started - 60 <= raw["created_at"] <= now + 1
        or type(raw["expires_in"]) not in (int, float) or not math.isfinite(raw["expires_in"])
        or raw["expires_in"] != int(raw["expires_in"]) or not 2 <= raw["expires_in"] <= p.MAX_ACCESS_SECONDS
    ):
        raise _fault("token-invalid")
    expiry = min(started, raw["created_at"]) + raw["expires_in"]
    if not now + 1 < expiry <= now + p.MAX_ACCESS_SECONDS:
        raise _fault("token-expired")
    return _Candidate(access, expiry)  # refresh discarded, never retained or exchanged


def validate_runtime_profile(config, client):
    """Exact non-secret operator configuration; actual live consent separate."""
    try:
        profile = config["calendly"]
        if (
            type(client) is not SandboxClient
            or type(profile) is not dict
            or profile.get("enabled") is not True
            or profile.get("oauth_local_test") is not True
            or profile.get("metadata_retention") != p.RETENTION
            or profile.get("account_context") != "scoped-oauth"
            or profile.get("oauth_environment") != "sandbox"
            or profile.get("registered_redirect_uri") != client.redirect_uri
            or profile.get("operations") != [p.EVENT_TYPE_GET]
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
        secret = profile.get("oauth_client_secret_env")
        if type(secret) is not str or len(secret) > 102 or not _SECRET_REF.fullmatch(secret):
            raise ValueError()
        for name, peer in config.items():
            if (
                name != "calendly"
                and type(peer) is dict
                and (
                    peer.get("client_id") == client.client_id
                    or peer.get("public_client_id") == client.client_id
                    or any(type(v) is str and v.upper() in {key, secret} for k, v in peer.items() if k.endswith("_env"))
                )
            ):
                raise ValueError()
        subject = profile.get("expected_subject")
        organization = profile.get("expected_organization_id")
        p.subject_id(subject)
        p.subject_id(organization)
        return {"key_ref": key, "secret_ref": secret, "expected_subject": subject,
                "expected_organization_id": organization}
    except (ValueError, KeyError, TypeError, AttributeError, ProviderError):
        raise _fault("configuration-unavailable") from None


class CalendlySetup:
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
        client_secret,
        expected_subject,
        expected_organization_id,
        replace_existing=False,
        session=None,
        clock=time.time,
        monotonic=time.monotonic,
    ):
        if (
            type(client) is not SandboxClient
            or not isinstance(manager, CalendlyConnectionStore)
            or not callable(launch_browser)
            or type(replace_existing) is not bool
            or p.subject_id(expected_subject) != expected_subject
            or p.subject_id(expected_organization_id) != expected_organization_id
            or type(client_secret) is not str or not p._TOKEN.fullmatch(client_secret)
            or client_secret == client.client_id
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
        self._org = expected_organization_id
        self._secret = client_secret
        try:
            self._owner_epoch, self._admission, self._revision = self._snapshot()
            if self._revision > 0 and not replace_existing:
                raise _fault("explicit-replacement-required")
            prior = manager.load(account)
            if prior is not None:
                if (prior.subject != expected_subject or prior.organization_id != expected_organization_id
                    or prior.client_id != client.client_id):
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
        self._candidate = self._subject = self._review = self._confirm_until = self._secret = None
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
            headers["Authorization"] = "Basic " + b64encode((self._client.client_id + ":" + self._secret).encode("ascii")).decode("ascii")
            options["data"] = {
                "grant_type": "authorization_code",
                "code": code_pair[0],
                "code_verifier": code_pair[1],
                "client_id": self._client.client_id,
                "redirect_uri": self._client.redirect_uri,
            }
        elif code_pair is None and self._candidate is not None:
            if kind == "introspect" and args is None:
                method, url = "POST", p.OAUTH_API
                headers["Content-Type"] = "application/x-www-form-urlencoded"
                options["data"] = {"client_id": self._client.client_id,
                                   "client_secret": self._secret, "token": self._candidate.token}
            elif kind == "identity" and args is None:
                method, url = "GET", p.API + "/users/me"
                headers["Authorization"] = "Bearer " + self._candidate.token
            elif kind == "event" and self._state == "confirming":
                selected = p.canonical_arguments(p.EVENT_TYPE_GET, args)
                if selected["event_type_id"] not in self._approved_targets:
                    raise _fault("selection-invalid")
                method, url = "GET", p.API + "/event_types/" + selected["event_type_id"]
                headers["Authorization"] = "Bearer " + self._candidate.token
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
        # Only temporary in-memory grant to reuse the provider's exact pin
        # checks. No credentials published until every target proof succeeds.
        candidate = self._candidate
        grant = p.CalendlyGrant(p.NAMESPACE, self._account, self._expected,
            self._org, self._client.client_id, self._revision, self._admission,
            p.SCOPES, (), candidate.token, self._secret, candidate.expiry)
        p._identity_check(self._request("introspect"), grant, _now(self._clock))
        p._user_check(self._request("identity"), grant)
        return self._expected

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
                    "calendly",
                    self._account,
                    self._owner_epoch,
                    self._admission,
                    self._revision,
                    self._expected,
                    self._org,
                    asdict(self._client),
                ]
            )
            proof = _capture_code(
                self._client, binding, launch=self._launch, check=self._check, monotonic=self._mono
            )
            pair = proof.consume(self._client, binding, self._mono)
            started = _now(self._clock)
            raw = self._request("token", code_pair=pair)
            self._candidate = _parse_token(raw, started, _now(self._clock), self._expected, self._org)
            del raw, pair
            self._subject = self._identity()
            self._state = "account-review"
            return self._new_review(
                {
                    "provider": p.PROVIDER,
                    "account_id": self._account,
                    "subject": self._subject,
                    "organization_id": self._org,
                    "client_id": self._client.client_id,
                    "scopes": SCOPES,
                    "expires_at": self._candidate.expiry,
                    "replaces_revision": self._revision,
                    "review_id": secrets.token_hex(16),
                    "no_refresh": True,
                    "provider_scope_broader_than_host_event_types": True,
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
                    "organization_id": self._org,
                    "client_id": self._client.client_id,
                    "scopes": SCOPES,
                    "targets": json.loads(json.dumps(targets)),
                    "expires_at": self._candidate.expiry,
                    "replaces_revision": self._revision,
                    "review_id": secrets.token_hex(16),
                    "proof_gets_per_event_type": 1,
                    "proof_event_metadata_retained": False,
                    "own_standard_solo_event_types_only": True,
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
            self._approved_targets = tuple(payload["targets"])
            for target in self._approved_targets:
                args = p.canonical_arguments(p.EVENT_TYPE_GET, {"event_type_id": target})
                p._event_metadata(self._request("event", args=args), target, self._subject)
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
                    "organization_id": self._org,
                    "client_id": self._client.client_id,
                    "client_secret": self._secret,
                    "scopes": SCOPES,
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
                or current.organization_id != self._org
                or current.client_id != self._client.client_id
                or current.client_secret != self._secret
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
                "proof_event_metadata_retained": False,
            }
        finally:
            self.close()


def _read_targets(read):
    """Private terminal literals only; no discovery or pasting tokens."""
    count = read("How many exact owned standard solo event types (1-3; blank cancels)? ")
    if count == "":
        return None
    if count not in ("1", "2", "3"):
        raise _fault("selection-invalid")
    targets = []
    for index in range(int(count)):
        event = read(f"Event type {index + 1} exact known ID (blank cancels): ")
        if not event:
            return None
        targets.append(p.calendly_id(event, argument=True))
    p.admitted_targets(tuple(targets))
    return targets


def interactive_setup(
    config_path, account, client, *, replace_existing, read, write, tty, launch_browser=None
):
    """Explicit operator CLI: lock current existing owner before any sign-in."""
    from .config import build_read_services, read_config
    from .read_providers import CALENDLY
    from .microsoft_todo_setup import _existing_owner
    from .store import Store
    from .supervision import RuntimeLock
    import webbrowser
    import os

    if tty is not True or type(replace_existing) is not bool:
        raise _fault("private-terminal-required")
    config = read_config(config_path)
    profile = validate_runtime_profile(config, client)
    # Protected child-only secret; remove its environment reference before opening browser.
    app_secret = os.environ.pop(profile["secret_ref"], None)
    if type(app_secret) is not str or not p._TOKEN.fullmatch(app_secret) or app_secret == client.client_id:
        raise _fault("protected-secret-unavailable")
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
        try:
            manager, _, capabilities = build_read_services(config, store, CALENDLY)
        finally:
            # Browser subprocesses must not inherit either protected value.
            os.environ.pop(profile["key_ref"], None)
        if type(manager) is not CalendlyConnectionStore or set(capabilities) != {p.EVENT_TYPE_GET}:
            raise _fault("configuration-unavailable")
        targets = _read_targets(read)
        if targets is None:
            return cancelled
        write(
            "Independent Calendly confidential Sandbox OAuth. Use an existing scoped Sandbox app and exact registered localhost callback. The two approved read scopes are broader than one event type, while VANCE independently restricts exact known owned standard solo event types. No registration, PAT, refresh, writes, model import or discovery."
        )
        write(
            "Final local target review requests one exact event type per selected ID, verifies owner and current token identities before and after, discards all proof metadata and saves only independently encrypted credentials and exact access pins. This is not scheduling or availability."
        )
        if (
            read("Type READ ONLY to start the separate Calendly sign-in, or anything else to cancel: ")
            != "READ ONLY"
        ):
            return cancelled
        with CalendlySetup(
            store,
            manager,
            account,
            client,
            client_secret=app_secret,
            expected_subject=profile["expected_subject"],
            expected_organization_id=profile["expected_organization_id"],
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
                    f"Type {phrase} to request the exact, discarded event type proofs and publish the grant, or anything else to cancel: "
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

    parser = argparse.ArgumentParser(description="Explicit owner-local Calendly own standard solo event type read Sandbox setup.")
    parser.add_argument("--owner-config", required=True)
    parser.add_argument("--owner-account", required=True)
    parser.add_argument("--client-id", required=True)
    parser.add_argument("--callback-port", required=True, type=int)
    parser.add_argument("--replace-existing", action="store_true")
    parser.add_argument("--exact-event-types", action="store_true", required=True)
    args = parser.parse_args(argv)
    try:
        result = interactive_setup(
            args.owner_config,
            args.owner_account,
            SandboxClient(args.client_id, args.callback_port),
            replace_existing=args.replace_existing,
            read=input,
            write=print,
            tty=sys.stdin.isatty() and sys.stdout.isatty(),
        )
        print(json.dumps(result, sort_keys=True))
        return 0
    except (KeyboardInterrupt, EOFError, Exception):
        print(
            "Calendly setup not verified. Check independent saved authorization/provider setup before another sign-in.",
            file=sys.stderr,
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
