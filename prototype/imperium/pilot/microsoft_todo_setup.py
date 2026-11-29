"""Owner-only Microsoft To Do provisioning: public-client PKCE and exact local review.

No account connection, browser launch, setup discovery, or token exchange occurs
on import. This module is not an assistant capability and must be called by the
local owner setup host while its normal worker exclusion lock is held. Never
supply an access token or ID token through a chat or command-line argument.
"""

from dataclasses import dataclass, field
from functools import wraps
from hashlib import sha256
import base64
import hmac
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import math
import os
import re
import secrets
import threading
import time
from types import MappingProxyType
from urllib.parse import parse_qs, urlencode, urlsplit
import webbrowser

import jwt
import requests
from cryptography.hazmat.primitives.asymmetric.rsa import RSAPublicKey

from .contracts import ProviderError
from .external_read_connection import ExternalReadGrantStore
from . import microsoft_todo_provider as todo
from . import microsoft_todo_create_provider as todo_create
from . import outlook_mail_provider as outlook
from . import outlook_calendar_provider as calendar
from . import outlook_contacts_provider as outlook_contacts
from . import onedrive_provider as onedrive
from . import microsoft_onenote_provider as onenote
from . import microsoft_teams_provider as teams
from .microsoft_todo_connection import MicrosoftTodoConnectionStore

LOGIN = "https://login.microsoftonline.com"
ISSUER_TEMPLATE = LOGIN + "/{tenantid}/v2.0"
JWKS = LOGIN + "/common/discovery/v2.0/keys"
CALLBACK_PATH = "/vance-microsoft-todo"
REDIRECT_REGISTRATION = "http://localhost" + CALLBACK_PATH
READ_SCOPES = tuple(sorted(todo.SCOPES))
REQUEST_SCOPES = ("openid", "profile", *("https://graph.microsoft.com/" + scope for scope in READ_SCOPES))
SCOPE_TEXT = " ".join(REQUEST_SCOPES)
DISCOVERY_LIMIT = 25
MAX_AUTH_SECONDS = 300
MAX_REVIEW_SECONDS = 300
MAX_SETUP_SECONDS = 900
MAX_ID_TOKEN = 16384
MAX_JWKS = 262144
_MAX_ACCESS_SECONDS = 48 * 3600
_OPAQUE = re.compile(r"[\x21-\x7e]{1,8192}\Z")
_KID = re.compile(r"[A-Za-z0-9_-]{1,128}\Z")

# Closed profiles only. Keep the existing To Do constants/default and Mail
# semantics; never accept custom OAuth scopes, callback route or authority.
_PROFILES = MappingProxyType(
    {
        "todo": ("microsoft-todo", "microsoft_todo", CALLBACK_PATH, READ_SCOPES),
        "todo-create": (
            "microsoft-todo-create",
            "microsoft_todo_create",
            "/vance-microsoft-todo-create",
            tuple(sorted(todo_create.SCOPES)),
        ),
        "outlook-mail": (
            "outlook-mail",
            "outlook_mail",
            "/vance-outlook-mail",
            tuple(sorted(outlook.SCOPES)),
        ),
        "outlook-calendar": (
            "outlook-calendar",
            "outlook_calendar",
            "/vance-outlook-calendar",
            tuple(sorted(calendar.SCOPES)),
        ),
        "outlook-contacts": (
            "outlook-contacts",
            "outlook_contacts",
            "/vance-outlook-contacts",
            tuple(sorted(outlook_contacts.SCOPES)),
        ),
        "onedrive": (
            "onedrive",
            "onedrive",
            "/vance-onedrive",
            tuple(sorted(onedrive.SCOPES)),
        ),
        "microsoft-teams": (
            "microsoft-teams",
            "microsoft_teams",
            "/vance-microsoft-teams",
            tuple(sorted(teams.SCOPES)),
        ),
        "onenote": (
            "microsoft-onenote",
            "microsoft_onenote",
            "/vance-microsoft-onenote",
            tuple(sorted(onenote.SCOPES)),
        ),
    }
)


def _fault(code, profile="todo"):
    prefix = _PROFILES[profile][0] if type(profile) is str and profile in _PROFILES else "microsoft-todo"
    return ProviderError(prefix + "-setup-" + code)


def _b64(value):
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode("ascii")


def _clock_value(clock):
    value = clock()
    if type(value) not in (int, float) or not math.isfinite(value):
        raise _fault("clock")
    return value


def _digest(value):
    return sha256(
        json.dumps(value, sort_keys=True, ensure_ascii=True, separators=(",", ":")).encode()
    ).hexdigest()


@dataclass(frozen=True)
class PublicClient:
    client_id: str
    tenant_id: str
    profile: str = "todo"

    @property
    def callback_path(self):
        return _PROFILES[self.profile][2]

    @property
    def read_scopes(self):
        return _PROFILES[self.profile][3]

    @property
    def scope_text(self):
        return " ".join(
            ("openid", "profile", *("https://graph.microsoft.com/" + scope for scope in self.read_scopes))
        )

    def __post_init__(self):
        if type(self.profile) is not str or self.profile not in _PROFILES:
            raise _fault("client-configuration")
        try:
            object.__setattr__(self, "client_id", todo.principal_id(self.client_id))
            object.__setattr__(self, "tenant_id", todo.principal_id(self.tenant_id))
            if self.profile == "microsoft-teams" and self.tenant_id == todo.PERSONAL_TENANT:
                raise _fault("client-configuration", self.profile)
        except ProviderError:
            raise _fault("client-configuration", self.profile) from None

    @property
    def authority(self):
        return LOGIN + "/" + ("consumers" if self.tenant_id == todo.PERSONAL_TENANT else self.tenant_id)

    @property
    def issuer(self):
        return LOGIN + "/" + self.tenant_id + "/v2.0"


def _independent_setup_config(config, client, profile, *, require_own=True):
    """Verify configured client identities and key references without opening peer grants.

    To Do's legacy own-client omission remains supported; all enabled Microsoft
    peer profiles must now name a distinct registered application. A peer key
    is not loaded or fetched: only collision with the same process key is refused.
    """
    try:
        if type(config) is not dict or type(client) is not PublicClient or client.profile != profile:
            raise ValueError()
        own_name = _PROFILES[profile][1]
        own = config.get(own_name, {})
        if type(own) is not dict:
            raise ValueError()
        own_id = own.get("client_id")
        if (require_own and own_id is None) or (
            own_id is not None and todo.principal_id(own_id) != client.client_id
        ):
            raise ValueError()
        for _, peer_name, _, _ in _PROFILES.values():
            if peer_name == own_name:
                continue
            peer = config.get(peer_name, {})
            if type(peer) is not dict:
                raise ValueError()
            peer_id = peer.get("client_id")
            if (peer.get("enabled") and peer_id is None) or (
                peer_id is not None and todo.principal_id(peer_id) == client.client_id
            ):
                raise ValueError()
    except (ProviderError, ValueError, TypeError, KeyError, AttributeError):
        raise _fault("client-configuration", profile) from None
    own_ref = own.get("encryption_key_env")
    if own_ref is None:
        return
    if type(own_ref) is not str or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,127}", own_ref):
        raise _fault("key-configuration", profile)
    own_value = os.environ.get(own_ref)
    for name, other in config.items():
        if name == own_name or type(other) is not dict:
            continue
        ref = other.get("encryption_key_env")
        if (
            type(ref) is str
            and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,127}", ref)
            and (ref.casefold() == own_ref.casefold() or (own_value and os.environ.get(ref) == own_value))
        ):
            raise _fault("key-configuration", profile)


@dataclass(frozen=True, repr=False)
class _Code:
    code: str
    verifier: str
    nonce: str
    redirect_uri: str
    started: float
    profile: str = "todo"
    client_id: str | None = None
    tenant_id: str | None = None
    _lock: threading.Lock = field(default_factory=threading.Lock, compare=False)

    def consume(self, client):
        with self._lock:
            parsed = urlsplit(self.redirect_uri)
            if (
                (self.profile, self.client_id, self.tenant_id)
                != (client.profile, client.client_id, client.tenant_id)
                or not self.code
                or not self.verifier
                or parsed.scheme != "http"
                or parsed.hostname != "localhost"
                or parsed.path != client.callback_path
                or not parsed.port
                or parsed.username
                or parsed.password
                or parsed.query
                or parsed.fragment
            ):
                raise _fault("code-binding-invalid", client.profile)
            result = self.code, self.verifier
            object.__setattr__(self, "code", "")
            object.__setattr__(self, "verifier", "")
            return result


@dataclass(frozen=True, repr=False)
class _Credential:
    subject: str
    tenant: str
    access_token: str
    expires_at: float
    identity_expires_at: float


class _LoopbackServer(HTTPServer):
    # Do not accidentally publish a setup port on a non-loopback adapter.
    allow_reuse_address = False

    def get_request(self):
        connection, address = super().get_request()
        connection.settimeout(2.0)
        return connection, address

    def handle_error(self, request, client_address):
        # Python's default prints request-processing errors, which could include
        # the callback URL. A malformed callback is just a bounded refusal.
        return


def _capture_code(client, *, launch, check, clock, monotonic):
    state, nonce, verifier = (secrets.token_urlsafe(32) for _ in range(3))
    challenge = _b64(sha256(verifier.encode("ascii")).digest())
    started, deadline = _clock_value(clock), _clock_value(monotonic) + MAX_AUTH_SECONDS
    received: list[str | None] = []
    attempts = 0

    class Callback(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def _page(self, status, message):
            data = message.encode("ascii")
            self.send_response(status)
            self.send_header("Content-Type", "text/plain; charset=us-ascii")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Pragma", "no-cache")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Security-Policy", "default-src 'none'")
            self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            nonlocal attempts
            attempts += 1
            try:
                if (
                    attempts > 12
                    or len(self.path) > 16384
                    or self.headers.get_all("Host") != [host]
                    or received
                ):
                    raise ValueError()
                parsed = urlsplit(self.path)
                if parsed.scheme or parsed.netloc or parsed.fragment or parsed.path != client.callback_path:
                    raise ValueError()
                params = parse_qs(parsed.query, keep_blank_values=True, strict_parsing=True, max_num_fields=6)
                if any(len(values) != 1 for values in params.values()):
                    raise ValueError()
                supplied = params.get("state", [""])[0]
                if not supplied.isascii() or not hmac.compare_digest(supplied, state):
                    raise ValueError()
                if "error" in params:
                    if "code" in params or set(params) - {
                        "state",
                        "error",
                        "error_description",
                        "error_uri",
                        "session_state",
                    }:
                        raise ValueError()
                    received.append(None)
                else:
                    code = params.get("code", [""])[0]
                    if set(params) - {"state", "code", "session_state"} or not _OPAQUE.fullmatch(code):
                        raise ValueError()
                    received.append(code)
            except (ValueError, TypeError, UnicodeError):
                self._page(400, "The local sign-in callback was not accepted.")
                return
            self._page(
                200,
                "Sign-in response received. Return to the VANCE setup terminal to review the selected account and resources.",
            )

        def do_POST(self):
            self._page(405, "This setup callback accepts GET only.")

    with _LoopbackServer(("127.0.0.1", 0), Callback) as listener:
        listener.timeout = 0.2
        host = f"localhost:{listener.server_port}"
        redirect = "http://" + host + client.callback_path
        url = (
            client.authority
            + "/oauth2/v2.0/authorize?"
            + urlencode(
                {
                    "client_id": client.client_id,
                    "response_type": "code",
                    "redirect_uri": redirect,
                    "response_mode": "query",
                    "scope": client.scope_text,
                    "state": state,
                    "nonce": nonce,
                    "code_challenge": challenge,
                    "code_challenge_method": "S256",
                    "prompt": "select_account",
                }
            )
        )
        check()
        try:
            launched = launch(url)
        except Exception:
            raise _fault("browser-unavailable", client.profile) from None
        if launched is not True:
            raise _fault("browser-unavailable", client.profile)
        while not received:
            check()
            if _clock_value(monotonic) >= deadline or attempts > 12:
                raise _fault("sign-in-timeout", client.profile)
            listener.handle_request()
        check()
        if _clock_value(monotonic) >= deadline:
            raise _fault("sign-in-timeout", client.profile)
        if received[0] is None:
            raise _fault("sign-in-denied", client.profile)
        return _Code(
            received[0],
            verifier,
            nonce,
            redirect,
            started,
            client.profile,
            client.client_id,
            client.tenant_id,
        )


def _verified_identity(value, keyset, client, code, access_token, now):
    """Verify with PyJWT RS256 before interpreting any identity claim."""
    try:
        if type(value) is not str or not value.isascii() or not 1 <= len(value) <= MAX_ID_TOKEN:
            raise ValueError()
        header = jwt.get_unverified_header(value)
        kid = header.get("kid")
        if (
            header.get("alg") != "RS256"
            or type(kid) is not str
            or not _KID.fullmatch(kid)
            or set(header).intersection({"jku", "jwk", "x5u", "crit"})
            or header.get("typ", "JWT") != "JWT"
        ):
            raise ValueError()
        keys = keyset.get("keys")
        if type(keys) is not list or not 1 <= len(keys) <= 100:
            raise ValueError()
        matches = [key for key in keys if type(key) is dict and key.get("kid") == kid]
        if len(matches) != 1:
            raise ValueError()
        key = matches[0]
        if (
            key.get("kty") != "RSA"
            or key.get("use") != "sig"
            or key.get("alg", "RS256") != "RS256"
            or key.get("issuer") not in (client.issuer, ISSUER_TEMPLATE)
            or type(key.get("n")) is not str
            or not 1 <= len(key["n"]) <= 1400
            or type(key.get("e")) is not str
            or not 1 <= len(key["e"]) <= 16
        ):
            raise ValueError()
        public_key = jwt.algorithms.RSAAlgorithm.from_jwk(key)
        if not isinstance(public_key, RSAPublicKey) or not 2048 <= public_key.key_size <= 8192:
            raise ValueError()
        claims = jwt.decode(
            value,
            public_key,
            algorithms=["RS256"],
            audience=client.client_id,
            issuer=client.issuer,
            options={
                "require": ["iss", "aud", "exp", "nbf", "iat", "nonce", "tid", "oid", "sub", "ver"],
                "strict_aud": True,
                "verify_exp": False,
                "verify_nbf": False,
                "verify_iat": False,
            },
        )
        # PyJWT verified the signature, issuer and single exact audience; use
        # this setup's explicit bounded wall clock for deterministic lifetime.
        if (
            claims["ver"] != "2.0"
            or todo.principal_id(claims["tid"]) != client.tenant_id
            or claims["tid"] != client.tenant_id
            or type(claims["nonce"]) is not str
            or not claims["nonce"].isascii()
            or not hmac.compare_digest(claims["nonce"], code.nonce)
            or type(claims["sub"]) is not str
            or not 1 <= len(claims["sub"]) <= 256
            or any(type(claims[name]) is not int for name in ("exp", "nbf", "iat"))
            or not code.started - 60 <= claims["iat"] <= now + 60
            or not claims["nbf"] <= now + 60
            or not claims["iat"] < claims["exp"]
            or not now + 1 < claims["exp"] <= now + 86400
            or claims["nbf"] >= claims["exp"]
            or claims.get("azp", client.client_id) != client.client_id
        ):
            raise ValueError()
        if "at_hash" in claims and claims["at_hash"] != _b64(
            sha256(access_token.encode("ascii")).digest()[:16]
        ):
            raise ValueError()
        return todo.principal_id(claims["oid"]), float(claims["exp"])
    except (jwt.PyJWTError, ValueError, TypeError, KeyError, AttributeError, ProviderError, OverflowError):
        raise _fault("identity-token-invalid", client.profile) from None


def _validated_token(value, client, code, keyset, now, exchange_started):
    try:
        if code.profile != client.profile:
            raise ValueError()
        token, token_type, scope, expiry = (
            value[name] for name in ("access_token", "token_type", "scope", "expires_in")
        )
        if (
            type(token) is not str
            or not 8 <= len(token) <= todo.MAX_TOKEN
            or not todo._TOKEN.fullmatch(token)
            or type(token_type) is not str
            or token_type.casefold() != "bearer"
            or type(scope) is not str
            or len(scope) > 1024
            or not scope.isascii()
            or type(expiry) is not int
            or not 1 <= expiry <= _MAX_ACCESS_SECONDS
            or "refresh_token" in value
            or "error" in value
        ):
            raise ValueError()
        scopes = [
            item.removeprefix("https://graph.microsoft.com/")
            if item.startswith("https://graph.microsoft.com/")
            and item.removeprefix("https://graph.microsoft.com/") in client.read_scopes
            else item
            for item in scope.split()
        ]
        if (
            len(scopes) != len(set(scopes))
            or set(scopes) - {"openid", "profile", *client.read_scopes}
            or set(scopes).intersection(client.read_scopes) != set(client.read_scopes)
        ):
            raise ValueError()
        # Lifetime starts at exchange initiation, not receipt processing.
        expires = exchange_started + expiry
        if expires <= now + 1:
            raise ValueError()
    except (ValueError, TypeError, KeyError, AttributeError):
        raise _fault("token-response-invalid", client.profile) from None
    subject, id_expiry = _verified_identity(value.get("id_token"), keyset, client, code, token, now)
    return _Credential(subject, client.tenant_id, token, expires, id_expiry)


def _serialized(method):
    @wraps(method)
    def invoke(self, *args, **kwargs):
        with self._lock:
            return method(self, *args, **kwargs)

    return invoke


class _MicrosoftReadSetup:
    """One local explicit setup attempt. Cancel/expiry/failed review cannot replay.

    The host is responsible for an authenticated owner session and worker lock.
    This class binds every operation to the existing enabled/provisioned local
    owner, current global task epoch, namespace admission epoch and protected
    connection revision. Only explicit digest confirmation publishes a grant.
    """

    _PROFILE = "todo"
    _NAMESPACE = todo.NAMESPACE
    _MANAGER: type[ExternalReadGrantStore] = MicrosoftTodoConnectionStore

    def _fault(self, code):
        return _fault(code, self._PROFILE)

    def __init__(
        self,
        store,
        manager,
        account_id,
        client,
        *,
        session=None,
        clock=time.time,
        monotonic=time.monotonic,
        launch_browser=webbrowser.open,
    ):
        if type(client) is not PublicClient or (
            client.profile != self._PROFILE or not isinstance(manager, self._MANAGER)
        ):
            raise self._fault("client-configuration")
        self._store, self._manager, self._account, self._client = store, manager, account_id, client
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
        self._credential = None
        self._review = None
        self._discovery = None
        self._state = "new"
        self._deadline = _clock_value(monotonic) + MAX_SETUP_SECONDS
        self._owner_epoch, self._admission, self._revision = self._snapshot()

    def _snapshot(self):
        try:
            account = self._store.account(self._account)
            epoch = self._store.read_admission_epoch(self._NAMESPACE, self._account)
            revision = self._manager.revision(self._account)
            if (
                not account["enabled"]
                or not account["provisioned"]
                or type(account["epoch"]) is not int
                or type(epoch) is not int
                or type(revision) is not int
                or min(account["epoch"], epoch, revision) < 0
            ):
                raise ValueError()
            return account["epoch"], epoch, revision
        except Exception:
            raise self._fault("owner-unavailable") from None

    def _check(self):
        if self._state in {"closed", "published"}:
            raise self._fault("closed")
        if _clock_value(self._monotonic) >= self._deadline:
            raise self._fault("expired")
        if self._snapshot() != (self._owner_epoch, self._admission, self._revision):
            raise self._fault("owner-or-grant-changed")
        if self._credential is not None and _clock_value(self._clock) + 1 >= min(
            self._credential.expires_at, self._credential.identity_expires_at
        ):
            raise self._fault("expired")

    @_serialized
    def close(self):
        self._credential = self._review = self._discovery = None
        self._state = "closed"
        if self._owns_session:
            self._session.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def _json(self, method, url, *, data=None, params=None, token=None, max_bytes=todo.MAX_RESPONSE):
        self._check()
        response = None
        try:
            headers = {"Accept": "application/json", "Accept-Encoding": "identity"}
            if token is not None:
                headers["Authorization"] = "Bearer " + token
            # Closed Outlook Contacts profile only: immutable IDs must be
            # requested on the exact admitted contact GET, never an identity
            # endpoint or OAuth token exchange. No caller-supplied headers.
            if (
                self._PROFILE == "outlook-contacts"
                and method == "GET"
                and token is not None
                and url.startswith(outlook_contacts.API + "/me/contacts/")
                and params == {"$select": outlook_contacts.CONTACT_FIELDS}
            ):
                headers["Prefer"] = outlook_contacts.IMMUTABLE_PREFERENCE
            if isinstance(self._session, requests.Session):
                self._session.cookies.clear()
            remaining = self._deadline - _clock_value(self._monotonic)
            if remaining <= 0:
                raise self._fault("expired")
            response = self._session.request(
                method,
                url,
                data=data,
                params=params,
                headers=headers,
                timeout=(min(5.0, remaining), min(12.0, remaining)),
                allow_redirects=False,
                stream=True,
            )
            if response.status_code != 200:
                raise self._fault("provider-refused")
            if response.headers.get("Content-Type", "").split(";", 1)[
                0
            ].strip().lower() != "application/json" or response.headers.get("Content-Encoding") not in (
                None,
                "identity",
            ):
                raise self._fault("response-invalid")
            chunks, size = [], 0
            for chunk in response.iter_content(16384):
                self._check()
                if type(chunk) is not bytes:
                    raise self._fault("response-invalid")
                size += len(chunk)
                if size > max_bytes:
                    raise self._fault("response-limit")
                chunks.append(chunk)
            value = json.loads(
                b"".join(chunks).decode("utf-8"),
                object_pairs_hook=todo._unique_json_object,
                parse_constant=todo._reject_json_constant,
            )
            if type(value) is not dict:
                raise self._fault("response-invalid")
        except requests.RequestException:
            raise self._fault("network-unavailable") from None
        except (ValueError, TypeError, AttributeError, UnicodeError, RecursionError, OverflowError):
            raise self._fault("response-invalid") from None
        finally:
            if response is not None:
                try:
                    response.close()
                except Exception:
                    raise self._fault("network-unavailable") from None
        self._check()
        return value

    @_serialized
    def start(self):
        if self._state != "new":
            raise self._fault("not-new")
        self._state = "sign-in"
        try:
            code = _capture_code(
                self._client,
                launch=self._launch,
                check=self._check,
                clock=self._clock,
                monotonic=self._monotonic,
            )
            authorization_code, verifier = code.consume(self._client)
            exchange_started = _clock_value(self._clock)
            tokens = self._json(
                "POST",
                self._client.authority + "/oauth2/v2.0/token",
                data={
                    "client_id": self._client.client_id,
                    "grant_type": "authorization_code",
                    "code": authorization_code,
                    "redirect_uri": code.redirect_uri,
                    "code_verifier": verifier,
                    "scope": self._client.scope_text,
                },
            )
            keys = self._json("GET", JWKS, max_bytes=MAX_JWKS)
            self._credential = _validated_token(
                tokens, self._client, code, keys, _clock_value(self._clock), exchange_started
            )
            self._check()
            self._identity()
            self._state = "signed-in"
            return {
                "tenant_id": self._credential.tenant,
                "subject": self._credential.subject,
                "scopes": list(self._client.read_scopes),
            }
        except BaseException:
            self.close()
            raise

    def _graph(self, path, params):
        assert self._credential is not None
        return self._json("GET", todo.API + path, params=params, token=self._credential.access_token)

    def _identity(self):
        assert self._credential is not None
        me = self._graph("/me", {"$select": "id"})
        if todo.principal_id(me.get("id")) != self._credential.subject:
            raise self._fault("principal-mismatch")
        if self._credential.tenant != todo.PERSONAL_TENANT:
            org = self._graph("/organization", {"$select": "id"})
            rows = org.get("value")
            if (
                type(rows) is not list
                or len(rows) != 1
                or type(rows[0]) is not dict
                or "@odata.nextLink" in org
                or todo.principal_id(rows[0].get("id")) != self._credential.tenant
            ):
                raise self._fault("tenant-mismatch")


class MicrosoftTodoSetup(_MicrosoftReadSetup):
    """Explicit independent To Do read setup."""

    @_serialized
    def discover_owned_lists(self):
        """Explicit local setup-only metadata enumeration; no paging or grant."""
        if self._state != "signed-in" or self._discovery is not None:
            raise _fault("discovery-unavailable")
        try:
            self._identity()
            data = self._graph("/me/todo/lists", {"$select": todo._LIST_FIELDS, "$top": str(DISCOVERY_LIMIT)})
            rows = data.get("value")
            if type(rows) is not list or len(rows) > DISCOVERY_LIMIT:
                raise _fault("discovery-limit")
            seen, owned = set(), []
            for row in rows:
                if type(row) is not dict or type(row.get("isOwner")) is not bool:
                    raise _fault("discovery-invalid")
                identifier = todo.list_id(row.get("id"))
                if identifier in seen:
                    raise _fault("discovery-invalid")
                seen.add(identifier)
                if row["isOwner"]:
                    owned.append(todo._list_metadata(row, identifier))
            self._identity()
            self._discovery = frozenset(row["list_id"] for row in owned)
            # A nextLink merely signals partial coverage; never follow or expose it.
            return {"lists": owned, "complete": "@odata.nextLink" not in data}
        except BaseException:
            self.close()
            raise

    def _exact_metadata(self, ids):
        assert self._credential is not None
        # Reuse the same closed runtime adapter on an ephemeral *unpublished*
        # grant. There is no model capability, task, or durable grant here.
        temporary = todo.MicrosoftTodoGrant(
            todo.NAMESPACE,
            self._account,
            self._credential.subject,
            self._credential.tenant,
            self._revision + 1,
            self._admission,
            todo.SCOPES,
            tuple(todo.TodoListBinding(identifier, "Selected list") for identifier in ids),
            self._credential.access_token,
            self._credential.expires_at,
        )
        connector = todo.MicrosoftTodoConnector(
            self._account,
            temporary.subject,
            temporary.tenant_id,
            temporary.revision,
            temporary.account_epoch,
            lambda _: temporary,
            session=self._session,
            clock=self._clock,
            monotonic=self._monotonic,
        )

        def authorized():
            self._check()
            return True

        try:
            evidence = connector.execute(todo.LISTS_LIST, {}, "local-setup-only", authorized)
            data = evidence.data
            if (
                not evidence.verified
                or not data["complete"]
                or data["unavailable_ids"]
                or {row["list_id"] for row in data["lists"]} != set(ids)
            ):
                raise _fault("selected-list-unavailable")
            return sorted(data["lists"], key=lambda row: row["list_id"])
        finally:
            connector.close()

    @_serialized
    def prepare(self, selected_ids):
        if self._state != "signed-in" or self._credential is None:
            raise _fault("review-unavailable")
        try:
            self._check()
            if type(selected_ids) not in (tuple, list) or not 1 <= len(selected_ids) <= todo.MAX_LISTS:
                raise _fault("selection-invalid")
            ids = tuple(sorted(todo.list_id(value, argument=True) for value in selected_ids))
            if len(set(ids)) != len(ids) or self._discovery is not None and not set(ids) <= self._discovery:
                raise _fault("selection-invalid")
            rows = self._exact_metadata(ids)
            self._check()
            payload = {
                "account_id": self._account,
                "tenant_id": self._credential.tenant,
                "subject": self._credential.subject,
                "scopes": list(READ_SCOPES),
                "lists": rows,
                "expires_at": self._credential.expires_at,
                "replaces_revision": self._revision,
                "review_id": secrets.token_urlsafe(24),
            }
            digest = _digest(payload)
            self._review = (payload, digest, _clock_value(self._monotonic) + MAX_REVIEW_SECONDS, ids)
            self._state = "review"
            return json.loads(json.dumps(payload)) | {"digest": digest}
        except BaseException:
            self.close()
            raise

    @_serialized
    def confirm(self, digest):
        if self._state != "review" or self._review is None or self._credential is None:
            raise _fault("review-unavailable")
        try:
            self._check()
            payload, expected, deadline, ids = self._review
            if (
                type(digest) is not str
                or not digest.isascii()
                or not hmac.compare_digest(digest, expected)
                or _clock_value(self._monotonic) >= deadline
            ):
                raise _fault("review-changed-or-expired")
            # Consume this review before dispatch: even a transient failure or
            # a pending CAS is not retried automatically.
            self._state = "confirming"
            self._review = None
            if self._exact_metadata(ids) != payload["lists"]:
                raise _fault("selected-list-changed")
            self._check()
            if _clock_value(self._monotonic) >= deadline:
                raise _fault("review-changed-or-expired")
            credential = self._credential
            revision = self._manager.publish(
                self._account,
                expected_revision=self._revision,
                expected_epoch=self._admission,
                credentials={
                    "subject": credential.subject,
                    "tenant_id": credential.tenant,
                    "scopes": list(READ_SCOPES),
                    "lists": [
                        {"id": row["list_id"], "display_name": row["display_name"]}
                        for row in payload["lists"]
                    ],
                    "access_token": credential.access_token,
                    "expires_at": credential.expires_at,
                },
            )
            current = self._manager.load(self._account)
            if (
                current is None
                or current.revision != revision
                or current.subject != credential.subject
                or current.tenant_id != credential.tenant
                or current.scopes != todo.SCOPES
                or current.expires_at != credential.expires_at
                or tuple(item.list_id for item in current.lists) != ids
            ):
                raise _fault("publication-unverified")
            self._state = "published"
            return {
                "connected": True,
                "revision": revision,
                "admitted_lists": len(ids),
                "provider_task_read_verified": False,
            }
        finally:
            self.close()


def _existing_owner(database, account):
    """Read-only route check before schema initialization or credential loading."""
    import sqlite3

    try:
        if not database.is_file():
            raise ValueError()
        connection = sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True)
        try:
            row = connection.execute(
                "SELECT sms_provider,enabled,provisioned FROM accounts WHERE id=?", (account,)
            ).fetchone()
        finally:
            connection.close()
        if row is None or row[0] == "local" or row[1:] != (1, 1):
            raise ValueError()
    except (OSError, ValueError, sqlite3.Error):
        raise _fault("owner-unavailable") from None


def interactive_setup(
    config_path, account, client, *, discover, read, write, tty, setup_factory=MicrosoftTodoSetup
):
    """Local terminal entry only: existing owner, explicit review and worker lock.

    `read`/`write` are the private terminal I/O boundary, never assistant chat,
    telemetry, subprocess command-line secrets or persisted output. A protected
    process environment key must already be supplied by the local owner host.
    """
    from pathlib import Path

    from .config import build_microsoft_todo_services, read_config
    from .store import Store
    from .supervision import RuntimeLock

    if tty is not True or type(discover) is not bool or type(client) is not PublicClient:
        raise _fault("private-terminal-required")
    try:
        config = read_config(config_path)
        state = Path(config["state_directory"]).resolve()
    except (OSError, ValueError, KeyError, TypeError):
        raise _fault("configuration-unavailable") from None
    _independent_setup_config(config, client, "todo", require_own=False)
    database = state / "pilot.sqlite3"
    _existing_owner(database, account)
    guard = RuntimeLock(state / "runtime/worker.lock")
    try:
        if not guard.claim():
            raise _fault("owner-worker-active")
        _existing_owner(database, account)
        try:
            store = Store(database)
            manager, _, capabilities = build_microsoft_todo_services(config, store)
            if manager is None or not capabilities:
                raise ValueError()
        except (OSError, ValueError, TypeError, KeyError, ProviderError):
            raise _fault("configuration-unavailable") from None
        write(
            "This will open Microsoft sign-in for delegated read-only To Do access. No task writes or automatic refresh."
        )
        if not discover:
            ids = read(
                "Type the exact owned list IDs, separated by spaces, or press Enter to cancel: "
            ).split()
            if not ids:
                return {"connected": False, "cancelled": True}
            # Refuse invalid caller input before opening the browser.
            ids = [todo.list_id(value, argument=True) for value in ids]
            if not 1 <= len(ids) <= todo.MAX_LISTS or len(set(ids)) != len(ids):
                raise _fault("selection-invalid")
        with setup_factory(store, manager, account, client) as pending:
            pending.start()
            if discover:
                found = pending.discover_owned_lists()
                rows = found["lists"]
                write("Choose from this bounded page of owned lists. This is not an account-wide inventory.")
                for index, row in enumerate(rows, 1):
                    # Escaped JSON prevents a provider label from becoming a
                    # terminal control sequence or forged review instruction.
                    write(f"{index}. " + json.dumps(row["display_name"], ensure_ascii=True))
                if not rows:
                    return {"connected": False, "cancelled": True}
                answer = read(
                    "Type the chosen list numbers separated by spaces, or press Enter to cancel: "
                ).split()
                if not answer:
                    return {"connected": False, "cancelled": True}
                if (
                    len(answer) > todo.MAX_LISTS
                    or any(not re.fullmatch(r"[1-9][0-9]?", item) for item in answer)
                    or len(set(answer)) != len(answer)
                    or any(int(item) > len(rows) for item in answer)
                ):
                    raise _fault("selection-invalid")
                ids = [rows[int(item) - 1]["list_id"] for item in answer]
            review = pending.prepare(ids)
            write(
                "Review this exact account, tenant, principal, list ID/name set, scopes, and expiry. A prior grant revision will be replaced if present."
            )
            write(json.dumps(review, ensure_ascii=True, sort_keys=True, indent=2))
            phrase = "ADMIT " + review["digest"][:12]
            if (
                read(f"Type {phrase} to save this exact local read grant, or anything else to cancel: ")
                != phrase
            ):
                return {"connected": False, "cancelled": True}
            return pending.confirm(review["digest"])
    finally:
        guard.close()


def main(argv=None):
    import argparse
    import sys

    parser = argparse.ArgumentParser(
        description="Explicit private-terminal Microsoft To Do owner setup. No runtime provider worker."
    )
    parser.add_argument("--owner-config", required=True)
    parser.add_argument("--owner-account", required=True)
    parser.add_argument(
        "--client-id", required=True, help="Microsoft Entra public-client application ID (not a secret)"
    )
    parser.add_argument(
        "--tenant-id",
        required=True,
        help="Exact organization tenant UUID, or 'consumer' for a personal Microsoft account",
    )
    choices = parser.add_mutually_exclusive_group(required=True)
    choices.add_argument(
        "--discover-owned-lists",
        action="store_true",
        help="Explicitly read one bounded page of list metadata during setup",
    )
    choices.add_argument(
        "--exact-list-ids",
        action="store_true",
        help="Enter exact list IDs in a private local terminal; do not enumerate lists",
    )
    args = parser.parse_args(argv)
    try:
        client = PublicClient(
            args.client_id, todo.PERSONAL_TENANT if args.tenant_id == "consumer" else args.tenant_id
        )
        result = interactive_setup(
            args.owner_config,
            args.owner_account,
            client,
            discover=args.discover_owned_lists,
            read=input,
            write=print,
            tty=sys.stdin.isatty() and sys.stdout.isatty(),
        )
        # The local review was private; this final receipt is sanitized.
        print(json.dumps(result, sort_keys=True))
        return 0
    except (KeyboardInterrupt, EOFError):
        print(
            "Microsoft To Do setup cancelled; check saved authorization before retrying if publication was in progress.",
            file=sys.stderr,
        )
        return 1
    except Exception:
        # No provider response, URL, access token, client ID, list names,
        # personal identifier, or traceback in a setup failure message.
        print(
            "Microsoft To Do setup not verified. Check the local grant status before starting a fresh sign-in.",
            file=sys.stderr,
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
