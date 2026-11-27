"""Host-only Notion OAuth code flow with a single-use local callback.

No provider work is performed; the only POST is the official token exchange.
The browser owns the provider consent and page picker. Tokens and callback
codes are transient and never rendered or logged.
"""

from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, HTTPServer
import hmac
import json
import math
import os
import re
import secrets
import socket
import time
from urllib.parse import parse_qsl, urlencode, urlsplit
import webbrowser

import requests

from .contracts import ProviderError
from .google import _unique_json_object, _reject_json_constant
from .notion_provider import API, API_VERSION, _TOKEN, page_id

AUTHORIZE_URL = API + "/oauth/authorize"
TOKEN_URL = API + "/oauth/token"
CALLBACK = "/notion/oauth/callback"
COMPLETE = "/notion/oauth/complete"
SESSION_SECONDS = 180.0
MAX_RESPONSE = 65536
_MAX_QUERY = 4096
_CODE = re.compile(r"[A-Za-z0-9._~+/-]{1,2048}={0,2}\Z", re.ASCII)
_SECRET = re.compile(r"[\x21-\x7e]{8,1024}\Z", re.ASCII)
_REDIRECT = re.compile(r"http://127\.0\.0\.1:([1-9][0-9]{3,4})/notion/oauth/callback\Z")


def redirect_port(value):
    match = _REDIRECT.fullmatch(value) if type(value) is str else None
    if match is None or not 1024 <= int(match[1]) <= 65535:
        raise ProviderError("notion-oauth-redirect-invalid")
    return int(match[1])


@dataclass(frozen=True)
class OAuthClient:
    client_id: str
    redirect_uri: str
    client_secret: str = field(repr=False)

    def __post_init__(self):
        try:
            if page_id(self.client_id) != self.client_id:
                raise ValueError()
        except (ProviderError, ValueError):
            raise ProviderError("notion-oauth-client-invalid") from None
        redirect_port(self.redirect_uri)
        if (
            type(self.client_secret) is not str
            or not _SECRET.fullmatch(self.client_secret)
            or ":" in self.client_secret
        ):
            raise ProviderError("notion-oauth-client-invalid")


@dataclass(frozen=True)
class TokenCandidate:
    bot_id: str
    workspace_id: str
    oauth_owner_id: str
    access_token: str = field(repr=False)
    provider_expiry: float | None = None


class ConsentSession:
    """Exact registered loopback recipient and state, one valid result only."""

    def __init__(self, client, *, monotonic=time.monotonic, seconds=SESSION_SECONDS):
        if (
            type(client) is not OAuthClient
            or type(seconds) not in (int, float)
            or not 0 < seconds <= SESSION_SECONDS
        ):
            raise ProviderError("notion-oauth-session-invalid")
        self.client = client
        self._monotonic = monotonic
        self.deadline = monotonic() + seconds
        self._state = secrets.token_urlsafe(32)
        self._outcome = None
        self._code = None

    @property
    def url(self):
        return (
            AUTHORIZE_URL
            + "?"
            + urlencode(
                {
                    "client_id": self.client.client_id,
                    "owner": "user",
                    "response_type": "code",
                    "redirect_uri": self.client.redirect_uri,
                    "state": self._state,
                }
            )
        )

    @property
    def remaining(self):
        return max(0.0, self.deadline - self._monotonic())

    @property
    def host(self):
        return f"127.0.0.1:{redirect_port(self.client.redirect_uri)}"

    @property
    def outcome(self):
        return self._outcome

    def accept(self, target, host):
        if self._outcome is not None or self.remaining <= 0 or host != self.host:
            return False
        if type(target) is not str or len(target) > _MAX_QUERY or not target.startswith(CALLBACK + "?"):
            return False
        try:
            parsed = urlsplit(target)
            if parsed.scheme or parsed.netloc or parsed.fragment or parsed.path != CALLBACK:
                return False
            pairs = parse_qsl(parsed.query, keep_blank_values=True, strict_parsing=True, max_num_fields=6)
            query = dict(pairs)
            if len(query) != len(pairs) or not query.get("state") or not query["state"].isascii():
                return False
            if not hmac.compare_digest(self._state, query["state"]):
                return False
        except (ValueError, UnicodeError):
            return False
        if set(query) == {"state", "code"} and _CODE.fullmatch(query["code"]):
            self._code = query["code"]
            self._outcome = "approved"
        elif (
            "error" in query
            and "code" not in query
            and set(query) <= {"state", "error", "error_description", "error_uri"}
        ):
            # Provider error detail/body is untrusted and never stored or shown.
            self._outcome = "denied"
        else:
            return False
        self._state = ""
        return True

    def take_code(self):
        code, self._code = self._code, None
        if self._outcome != "approved" or not code or self.remaining <= 0:
            raise ProviderError(
                "notion-oauth-consent-denied" if self._outcome == "denied" else "notion-oauth-session-expired"
            )
        return code


class _LoopbackServer(HTTPServer):
    allow_reuse_address = False
    allow_reuse_port = False

    def server_bind(self):
        if os.name == "nt" and hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()

    def handle_error(self, request, client_address):
        # A malformed browser request must not expose a path/state/code.
        pass


def await_consent(client, *, opener=webbrowser.open, monotonic=time.monotonic, seconds=SESSION_SECONDS):
    """Bind only the registered local HTTP recipient; browser launch is explicit."""
    state = ConsentSession(client, monotonic=monotonic, seconds=seconds)
    clean_seen = False
    clean_deadline = None

    class Handler(BaseHTTPRequestHandler):
        def setup(self):
            super().setup()
            self.connection.settimeout(1.0)

        def log_message(self, *_):
            pass

        def _headers(self, status, content=b"", location=None):
            self.send_response(status)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Pragma", "no-cache")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Content-Length", str(len(content)))
            if location:
                self.send_header("Location", location)
            self.end_headers()
            self.wfile.write(content)

        def do_GET(self):
            nonlocal clean_seen, clean_deadline
            hosts = self.headers.get_all("Host", [])
            if len(hosts) != 1 or hosts[0] != state.host:
                self._headers(400, b"Invalid local callback.")
                return
            if self.path == COMPLETE and state.outcome is not None:
                clean_seen = True
                self._headers(
                    200,
                    b"Notion sign-in returned. Return to the VANCE setup window. The connection is not yet saved.",
                )
                return
            if state.accept(self.path, hosts[0]):
                clean_deadline = monotonic() + 2.0
                self._headers(303, location=COMPLETE)
            else:
                self._headers(400, b"Invalid or expired local callback.")

        def do_POST(self):
            self._headers(405, b"Unsupported local callback method.")

        def send_error(self, code, message=None, explain=None):
            self._headers(400, b"Invalid local callback.")

    try:
        with _LoopbackServer(("127.0.0.1", redirect_port(client.redirect_uri)), Handler) as server:
            try:
                opened = opener(state.url)
            except Exception:
                raise ProviderError("notion-oauth-browser-unavailable") from None
            if not opened:
                raise ProviderError("notion-oauth-browser-unavailable")
            while state.remaining > 0:
                if state.outcome is not None and (
                    clean_seen or clean_deadline is not None and monotonic() >= clean_deadline
                ):
                    break
                server.timeout = min(0.2, state.remaining)
                server.handle_request()
            return state.take_code()
    except OSError:
        raise ProviderError("notion-oauth-loopback-unavailable") from None


def _token_payload(value, now):
    if (
        type(value) is not dict
        or value.get("token_type") != "bearer"
        or type(value.get("access_token")) is not str
        or not _TOKEN.fullmatch(value["access_token"])
        or "duplicated_template_id" not in value
    ):
        raise ProviderError("notion-oauth-token-invalid")
    if value["duplicated_template_id"] is not None:
        raise ProviderError("notion-oauth-template-duplicated")
    owner = value.get("owner")
    if type(owner) is not dict or owner.get("type") != "user" or type(owner.get("user")) is not dict:
        raise ProviderError("notion-oauth-identity-invalid")
    person = owner["user"]
    if person.get("object") != "user" or person.get("type") not in (None, "person"):
        raise ProviderError("notion-oauth-identity-invalid")
    try:
        bot, workspace, oauth_owner = (
            page_id(item) for item in (value.get("bot_id"), value.get("workspace_id"), person.get("id"))
        )
    except ProviderError:
        raise ProviderError("notion-oauth-identity-invalid") from None
    # Notion does not currently require an expires_in response. If supplied
    # honor a valid provider limit; VANCE also enforces its own shorter lease.
    expiry = None
    if "expires_in" in value:
        ttl = value["expires_in"]
        if type(ttl) not in (int, float) or not math.isfinite(ttl) or ttl <= 0:
            raise ProviderError("notion-oauth-token-invalid")
        expiry = now + ttl
        if not math.isfinite(expiry):
            raise ProviderError("notion-oauth-token-invalid")
    return TokenCandidate(bot, workspace, oauth_owner, value["access_token"], expiry)


def exchange(client, code, *, session=None, clock=time.time):
    """Only the fixed OAuth token endpoint, no redirects or automatic retry."""
    if type(client) is not OAuthClient or type(code) is not str or not _CODE.fullmatch(code):
        raise ProviderError("notion-oauth-code-invalid")
    http = requests.Session() if session is None else session
    response = None
    if isinstance(http, requests.Session):
        http.trust_env = False
        http.auth = None
        http.verify = True
        http.cert = None
        http.proxies.clear()
        http.cookies.clear()
    try:
        response = http.request(
            "POST",
            TOKEN_URL,
            auth=(client.client_id, client.client_secret),
            headers={
                "Accept": "application/json",
                "Notion-Version": API_VERSION,
                "Accept-Encoding": "identity",
            },
            json={"grant_type": "authorization_code", "code": code, "redirect_uri": client.redirect_uri},
            timeout=(5.0, 12.0),
            allow_redirects=False,
            stream=True,
        )
        if response.status_code != 200:
            # A timeout/5xx may have consumed the code. Never retry this POST.
            raise ProviderError("notion-oauth-exchange-unverified")
        if response.headers.get("Content-Type", "").split(";", 1)[
            0
        ].strip().lower() != "application/json" or response.headers.get("Content-Encoding") not in (
            None,
            "identity",
        ):
            raise ProviderError("notion-oauth-token-invalid")
        chunks, size = [], 0
        deadline = time.monotonic() + 15.0
        for chunk in response.iter_content(8192):
            if type(chunk) is not bytes or time.monotonic() > deadline:
                raise ProviderError("notion-oauth-exchange-unverified")
            size += len(chunk)
            if size > MAX_RESPONSE:
                raise ProviderError("notion-oauth-token-invalid")
            chunks.append(chunk)
        value = json.loads(
            b"".join(chunks).decode(),
            object_pairs_hook=_unique_json_object,
            parse_constant=_reject_json_constant,
        )
        now = clock()
        if type(now) not in (int, float) or not math.isfinite(now):
            raise ProviderError("notion-oauth-clock-invalid")
        return _token_payload(value, now)
    except requests.RequestException:
        raise ProviderError("notion-oauth-exchange-unverified") from None
    except (ValueError, TypeError, AttributeError, UnicodeError, RecursionError, OverflowError):
        raise ProviderError("notion-oauth-token-invalid") from None
    finally:
        if response is not None:
            response.close()
        if session is None:
            http.close()
