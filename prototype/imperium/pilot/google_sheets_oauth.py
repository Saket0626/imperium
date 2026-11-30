"""Closed owner-local desktop PKCE consent for fixed Google read and separate Tasks create profiles.

The default and existing public constants remain Sheets. No caller-supplied
scope lists, redirect URLs, token endpoints or arbitrary OAuth profiles.
"""

from base64 import urlsafe_b64encode
from collections.abc import Callable
from dataclasses import dataclass, field
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, HTTPServer
import hmac
import json
import math
import os
from pathlib import Path
import re
import secrets
import socket
from threading import Lock
from _thread import LockType
import time
from types import MappingProxyType
from urllib.parse import parse_qsl, urlencode, urlsplit
import webbrowser

import requests

from .contracts import ProviderError
from .google import TOKEN_URL, _EMAIL, _unique_json_object, _reject_json_constant
from .google_sheets_provider import SCOPES, _TOKEN
from .google_contacts_provider import SCOPES as CONTACTS_SCOPES
from .google_tasks_provider import SCOPES as TASKS_SCOPES
from .google_tasks_create_provider import SCOPES as TASKS_CREATE_SCOPES
from .google_slides_provider import SCOPES as SLIDES_SCOPES
from .google_classroom_provider import SCOPES as CLASSROOM_SCOPES
from .google_forms_provider import SCOPES as FORMS_SCOPES
from .google_chat_provider import SCOPES as CHAT_SCOPES


AUTHORIZE_URL = "https://accounts.google.com/o/oauth2/v2/auth"
CALLBACK = "/sheets/oauth/callback"
COMPLETE = "/sheets/oauth/complete"
SESSION_SECONDS = 180.0
MAX_RESPONSE = 65536
_CLIENT_ID = re.compile(r"[A-Za-z0-9_-]{1,200}\.apps\.googleusercontent\.com\Z")
_CLIENT_SECRET = re.compile(r"[A-Za-z0-9._~-]{8,512}\Z")
_CODE = re.compile(r"[A-Za-z0-9._~+/-]{1,2048}={0,2}\Z")


@dataclass(frozen=True)
class _Profile:
    name: str
    scopes: frozenset[str]
    callback: str
    complete: str
    completion: bytes


_PROFILES = MappingProxyType(
    {
        "sheets": _Profile(
            "sheets",
            SCOPES,
            CALLBACK,
            COMPLETE,
            b"Google Sheets consent returned. Return to VANCE to review the exact file admission. Nothing has been saved yet.",
        ),
        "contacts": _Profile(
            "contacts",
            CONTACTS_SCOPES,
            "/contacts/oauth/callback",
            "/contacts/oauth/complete",
            b"Google Contacts consent returned. Return to VANCE to review the exact contact admission. Nothing has been saved yet.",
        ),
        "tasks": _Profile(
            "tasks",
            TASKS_SCOPES,
            "/tasks/oauth/callback",
            "/tasks/oauth/complete",
            b"Google Tasks consent returned. Return to VANCE to review the exact task list admission. Nothing has been saved yet.",
        ),
        "tasks-create": _Profile(
            "tasks-create",
            TASKS_CREATE_SCOPES,
            "/tasks-create/oauth/callback",
            "/tasks-create/oauth/complete",
            b"Google Tasks create consent returned. Review the exact owner and selected lists in VANCE. Google granted broader task access; VANCE admits only reviewed creation. Nothing has been saved or created yet.",
        ),
        "tasks-reschedule": _Profile(
            "tasks-reschedule",
            TASKS_CREATE_SCOPES,
            "/tasks-reschedule/oauth/callback",
            "/tasks-reschedule/oauth/complete",
            b"Google Tasks reschedule consent returned. Review the exact owner and selected lists in VANCE. Google granted broader task access; VANCE admits only separately reviewed date corrections. No task has changed.",
        ),
        "tasks-completion": _Profile(
            "tasks-completion",
            TASKS_CREATE_SCOPES,
            "/tasks-completion/oauth/callback",
            "/tasks-completion/oauth/complete",
            b"Google Tasks completion consent returned. Review the exact owner and selected lists in VANCE. Google granted broader task access; VANCE admits only separately reviewed completions. No task has changed.",
        ),
        "slides": _Profile(
            "slides",
            SLIDES_SCOPES,
            "/slides/oauth/callback",
            "/slides/oauth/complete",
            b"Google Slides consent returned. Return to VANCE to review the exact presentation and page admission. Nothing has been saved yet.",
        ),
        "classroom": _Profile(
            "classroom",
            CLASSROOM_SCOPES,
            "/classroom/oauth/callback",
            "/classroom/oauth/complete",
            b"Google Classroom consent returned. Return to VANCE for private exact student course review. Nothing has been saved yet.",
        ),
        "chat": _Profile(
            "chat",
            CHAT_SCOPES,
            "/chat/oauth/callback",
            "/chat/oauth/complete",
            b"Google Chat consent returned. Return to VANCE for private exact named-space metadata review. Nothing has been saved yet.",
        ),
        "forms": _Profile(
            "forms",
            FORMS_SCOPES,
            "/forms/oauth/callback",
            "/forms/oauth/complete",
            b"Google Forms consent returned. Return to VANCE for private exact form metadata review. Nothing has been saved yet.",
        ),
    }
)


def assert_classroom_peer_config(config, own_name, *, own_client_id=None):
    """Prevent independent Classroom/Forms/Chat/Tasks-create credential aliasing without peer files."""
    if type(config) is not dict or own_name not in (
        "google_sheets",
        "google_contacts",
        "google_tasks",
        "google_slides",
    ):
        raise ProviderError("google-oauth-profile-invalid")
    _assert_peer_config(config, own_name, "google_classroom", own_client_id)
    _assert_peer_config(config, own_name, "google_forms", own_client_id)
    _assert_peer_config(config, own_name, "google_chat", own_client_id)
    _assert_peer_config(config, own_name, "google_tasks_create", own_client_id)


def _assert_peer_config(config, own_name, peer_name, own_client_id):
    peer = config.get(peer_name)
    if peer is None:
        return
    own = config.get(own_name)
    if type(peer) is not dict or type(own) is not dict:
        raise ProviderError(peer_name.replace("_", "-") + "-peer-invalid")
    own_ref, peer_ref = own.get("encryption_key_env"), peer.get("encryption_key_env")
    safe_ref = r"[A-Za-z_][A-Za-z0-9_]{0,127}"
    if (
        type(own_ref) is str
        and type(peer_ref) is str
        and (
            own_ref.casefold() == peer_ref.casefold()
            or re.fullmatch(safe_ref, own_ref)
            and re.fullmatch(safe_ref, peer_ref)
            and os.environ.get(own_ref)
            and os.environ.get(own_ref) == os.environ.get(peer_ref)
        )
    ):
        raise ProviderError(peer_name.replace("_", "-") + "-peer-key-collision")
    peer_id = peer.get("client_id")
    candidate = own_client_id if own_client_id is not None else own.get("client_id")
    if peer_id is not None and (
        type(peer_id) is not str
        or not _CLIENT_ID.fullmatch(peer_id)
        or candidate is not None
        and candidate == peer_id
    ):
        raise ProviderError(peer_name.replace("_", "-") + "-peer-client-collision")


def _profile(name):
    if type(name) is not str or name not in _PROFILES:
        raise ProviderError("google-oauth-profile-invalid")
    return _PROFILES[name]


def _error(profile, code):
    return ProviderError(profile.name + "-oauth-" + code)


@dataclass(frozen=True)
class OAuthClient:
    client_id: str
    client_secret: str = field(repr=False)

    def __post_init__(self):
        if (
            type(self.client_id) is not str
            or not _CLIENT_ID.fullmatch(self.client_id)
            or type(self.client_secret) is not str
            or not _CLIENT_SECRET.fullmatch(self.client_secret)
        ):
            raise ProviderError("sheets-oauth-client-invalid")


def load_client(path, *, profile="sheets"):
    """Read only from an explicitly supplied absolute desktop client file."""
    definition = _profile(profile)
    try:
        file = Path(path)
        if not file.is_absolute() or file.is_symlink() or not file.is_file():
            raise ValueError()
        with file.open("rb") as stream:
            raw = stream.read(MAX_RESPONSE + 1)
        if len(raw) > MAX_RESPONSE:
            raise ValueError()
        config = json.loads(
            raw.decode("utf-8-sig"),
            object_pairs_hook=_unique_json_object,
            parse_constant=_reject_json_constant,
        )
        if type(config) is not dict or set(config) != {"installed"}:
            raise ValueError()
        installed = config["installed"]
        if (
            type(installed) is not dict
            or installed.get("auth_uri") not in {AUTHORIZE_URL, "https://accounts.google.com/o/oauth2/auth"}
            or installed.get("token_uri") != TOKEN_URL
        ):
            raise ValueError()
        client_id, client_secret = installed.get("client_id"), installed.get("client_secret")
        if type(client_id) is not str or type(client_secret) is not str:
            raise ValueError()
        return OAuthClient(client_id, client_secret)
    except (ProviderError, OSError, ValueError, UnicodeError, TypeError, RecursionError):
        raise _error(definition, "client-invalid") from None


@dataclass(frozen=True)
class ExchangeProof:
    redirect_uri: str
    expires_at: float
    code: str | None = field(repr=False)
    verifier: str | None = field(repr=False)
    monotonic: Callable[[], float] = field(repr=False)
    profile: str = "sheets"
    _guard: LockType = field(default_factory=Lock, init=False, repr=False, compare=False)

    def take(self):
        definition = _profile(self.profile)
        with self._guard:
            code, verifier = self.code, self.verifier
            object.__setattr__(self, "code", None)
            object.__setattr__(self, "verifier", None)
            if not code or not verifier or self.monotonic() >= self.expires_at:
                raise _error(definition, "session-expired")
            return code, verifier


@dataclass(frozen=True)
class TokenCandidate:
    access_token: str = field(repr=False)
    scopes: frozenset[str]
    expires_at: float


class ConsentSession:
    """One valid exact local state callback; provider scope query is not proof."""

    def __init__(
        self,
        client,
        port,
        expected_email,
        *,
        monotonic=time.monotonic,
        seconds=SESSION_SECONDS,
        profile="sheets",
    ):
        self._definition = _profile(profile)
        if (
            type(client) is not OAuthClient
            or type(port) is not int
            or not 1024 <= port <= 65535
            or type(expected_email) is not str
            or len(expected_email) > 254
            or not _EMAIL.fullmatch(expected_email)
            or type(seconds) not in (int, float)
            or not 0 < seconds <= SESSION_SECONDS
        ):
            raise _error(self._definition, "session-invalid")
        self.client, self.host, self.email = client, f"127.0.0.1:{port}", expected_email
        self.redirect_uri = f"http://{self.host}{self._definition.callback}"
        self._monotonic = monotonic
        self.deadline = monotonic() + seconds
        self._state = secrets.token_urlsafe(32)
        self._verifier: str | None = secrets.token_urlsafe(64)
        self._outcome: str | None = None
        self._code: str | None = None

    @property
    def url(self):
        if self._verifier is None or self._outcome is not None or self.remaining <= 0:
            raise _error(self._definition, "session-expired")
        challenge = (
            urlsafe_b64encode(sha256(self._verifier.encode("ascii")).digest()).decode("ascii").rstrip("=")
        )
        return (
            AUTHORIZE_URL
            + "?"
            + urlencode(
                {
                    "client_id": self.client.client_id,
                    "response_type": "code",
                    "redirect_uri": self.redirect_uri,
                    "scope": " ".join(sorted(self._definition.scopes)),
                    "state": self._state,
                    "code_challenge": challenge,
                    "code_challenge_method": "S256",
                    "access_type": "online",
                    "prompt": "consent select_account",
                    "login_hint": self.email,
                }
            )
        )

    @property
    def remaining(self):
        return max(0.0, self.deadline - self._monotonic())

    @property
    def outcome(self):
        return self._outcome

    def accept(self, target, host):
        if (
            self._outcome is not None
            or self.remaining <= 0
            or host != self.host
            or type(target) is not str
            or len(target) > 8192
            or not target.startswith(self._definition.callback + "?")
        ):
            return False
        try:
            parsed = urlsplit(target)
            if parsed.scheme or parsed.netloc or parsed.fragment or parsed.path != self._definition.callback:
                return False
            pairs = parse_qsl(parsed.query, keep_blank_values=True, strict_parsing=True, max_num_fields=12)
            query = dict(pairs)
            if (
                len(query) != len(pairs)
                or not query.get("state")
                or not query["state"].isascii()
                or not hmac.compare_digest(self._state, query["state"])
            ):
                return False
        except (ValueError, UnicodeError):
            return False
        if "iss" in query and query["iss"] != "https://accounts.google.com":
            return False
        if (
            "code" in query
            and _CODE.fullmatch(query["code"])
            and set(query) <= {"state", "code", "scope", "authuser", "prompt", "hd", "iss"}
        ):
            self._code = query["code"]
            self._outcome = "approved"
        elif "error" in query and set(query) <= {
            "state",
            "error",
            "error_description",
            "error_uri",
            "iss",
            "authuser",
        }:
            self._outcome = "denied"
        else:
            return False
        self._state = ""
        return True

    def take(self):
        code, verifier = self._code, self._verifier
        self._code = self._verifier = None
        if self._outcome != "approved" or not code or not verifier or self.remaining <= 0:
            raise _error(
                self._definition, "consent-denied" if self._outcome == "denied" else "session-expired"
            )
        return ExchangeProof(
            self.redirect_uri, self.deadline, code, verifier, self._monotonic, self._definition.name
        )


class _LoopbackServer(HTTPServer):
    allow_reuse_address = False
    allow_reuse_port = False

    def server_bind(self):
        if os.name == "nt" and hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()

    def handle_error(self, *_):
        pass


def await_consent(
    client,
    expected_email,
    *,
    opener=webbrowser.open,
    monotonic=time.monotonic,
    seconds=SESSION_SECONDS,
    profile="sheets",
):
    """Ephemeral loopback; never print the URL, state, verifier, or code."""
    definition = _profile(profile)
    state: ConsentSession | None = None
    clean_seen = False
    clean_deadline = None

    class Handler(BaseHTTPRequestHandler):
        def setup(self):
            super().setup()
            self.connection.settimeout(1.0)

        def log_message(self, *_):
            pass

        def respond(self, status, content=b"", location=None):
            self.send_response(status)
            for key, value in (
                ("Cache-Control", "no-store"),
                ("Pragma", "no-cache"),
                ("Referrer-Policy", "no-referrer"),
                ("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'"),
                ("X-Content-Type-Options", "nosniff"),
                ("Content-Type", "text/plain; charset=utf-8"),
                ("Content-Length", str(len(content))),
            ):
                self.send_header(key, value)
            if location:
                self.send_header("Location", location)
            self.end_headers()
            self.wfile.write(content)

        def do_GET(self):
            nonlocal clean_seen, clean_deadline
            hosts = self.headers.get_all("Host", [])
            current = state
            if current is None or hosts != [current.host]:
                self.respond(400, b"Invalid local callback.")
                return
            if self.path == definition.complete and current.outcome is not None:
                clean_seen = True
                self.respond(
                    200,
                    definition.completion,
                )
                return
            if current.accept(self.path, hosts[0]):
                clean_deadline = monotonic() + 2
                self.respond(303, location=definition.complete)
            else:
                self.respond(400, b"Invalid or expired local callback.")

        def do_POST(self):
            self.respond(405, b"Unsupported method.")

        def send_error(self, *_, **__):
            self.respond(400, b"Invalid local callback.")

    try:
        with _LoopbackServer(("127.0.0.1", 0), Handler) as server:
            state = ConsentSession(
                client,
                server.server_port,
                expected_email,
                monotonic=monotonic,
                seconds=seconds,
                profile=definition.name,
            )
            try:
                opened = opener(state.url)
            except Exception:
                raise _error(definition, "browser-unavailable") from None
            if opened is not True:
                raise _error(definition, "browser-unavailable")
            while state.remaining > 0:
                if state.outcome is not None and (
                    clean_seen or clean_deadline is not None and monotonic() >= clean_deadline
                ):
                    break
                server.timeout = min(0.2, state.remaining)
                server.handle_request()
            return state.take()
    except OSError:
        raise _error(definition, "loopback-unavailable") from None


def _token_payload(value, now, *, profile="sheets"):
    definition = _profile(profile)
    if (
        type(value) is not dict
        or type(value.get("token_type")) is not str
        or value["token_type"].casefold() != "bearer"
        or type(value.get("access_token")) is not str
        or not 1 <= len(value["access_token"]) <= 4096
        or not _TOKEN.fullmatch(value["access_token"])
        or "refresh_token" in value
    ):
        raise _error(definition, "token-invalid")
    scope = value.get("scope")
    scopes = scope.split() if type(scope) is str else []
    if len(scopes) != len(definition.scopes) or frozenset(scopes) != definition.scopes:
        raise _error(definition, "scopes-unverified")
    ttl = value.get("expires_in")
    if (
        type(ttl) not in (int, float)
        or not isinstance(ttl, (int, float))
        or not 0 < ttl <= 86400
        or not math.isfinite(ttl)
        or type(now) not in (int, float)
        or not math.isfinite(now)
        or not math.isfinite(now + ttl)
    ):
        raise _error(definition, "expiry-invalid")
    return TokenCandidate(value["access_token"], definition.scopes, now + ttl)


def exchange(client, proof, *, session=None, clock=time.time, monotonic=time.monotonic, profile="sheets"):
    """Only one fixed token POST; no redirect, cookies, refresh or retry."""
    definition = _profile(profile)
    if (
        type(client) is not OAuthClient
        or type(proof) is not ExchangeProof
        or proof.profile != definition.name
        or not re.fullmatch(
            r"http://127\.0\.0\.1:[1-9][0-9]{3,4}" + re.escape(definition.callback), proof.redirect_uri
        )
    ):
        raise _error(definition, "code-invalid")
    code, verifier = proof.take()
    if not _CODE.fullmatch(code) or not re.fullmatch(r"[A-Za-z0-9._~-]{43,128}", verifier):
        raise _error(definition, "code-invalid")
    http = requests.Session() if session is None else session
    response = None
    if isinstance(http, requests.Session):
        http.trust_env = False
        http.auth = None
        http.verify = True
        http.cert = None
        http.proxies.clear()
        http.cookies.clear()
    deadline = monotonic() + 25
    try:
        response = http.request(
            "POST",
            TOKEN_URL,
            headers={"Accept": "application/json", "Accept-Encoding": "identity"},
            data={
                "grant_type": "authorization_code",
                "client_id": client.client_id,
                "client_secret": client.client_secret,
                "redirect_uri": proof.redirect_uri,
                "code": code,
                "code_verifier": verifier,
            },
            timeout=(5, 15),
            allow_redirects=False,
            stream=True,
        )
        if response.status_code != 200:
            raise _error(definition, "exchange-failed")
        if response.headers.get("Content-Type", "").split(";", 1)[
            0
        ].strip().lower() != "application/json" or response.headers.get("Content-Encoding") not in (
            None,
            "identity",
        ):
            raise _error(definition, "token-invalid")
        chunks = []
        size = 0
        for chunk in response.iter_content(16384):
            if monotonic() >= deadline or type(chunk) is not bytes:
                raise _error(definition, "exchange-failed")
            size += len(chunk)
            if size > MAX_RESPONSE:
                raise _error(definition, "token-invalid")
            chunks.append(chunk)
        if monotonic() >= deadline:
            raise _error(definition, "exchange-failed")
        value = json.loads(
            b"".join(chunks).decode(),
            object_pairs_hook=_unique_json_object,
            parse_constant=_reject_json_constant,
        )
        return _token_payload(value, clock(), profile=definition.name)
    except requests.RequestException:
        raise _error(definition, "exchange-failed") from None
    except (TypeError, ValueError, UnicodeError, RecursionError, AttributeError):
        raise _error(definition, "token-invalid") from None
    finally:
        if response is not None:
            response.close()
        if session is None:
            http.close()
