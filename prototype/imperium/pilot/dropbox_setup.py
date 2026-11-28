"""Explicit private owner-local Dropbox online PKCE metadata admission."""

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
import threading
import time
from typing import Any
from urllib.parse import parse_qs, urlencode, urlsplit
import webbrowser

import requests

from . import dropbox_provider as dropbox
from .contracts import ProviderError
from .dropbox_connection import DropboxConnectionStore
from .google import _unique_json_object, _reject_json_constant

AUTHORIZE = "https://www.dropbox.com/oauth2/authorize"
TOKEN_URL = "https://api.dropboxapi.com/oauth2/token"
CALLBACK_PATH = "/vance-dropbox"
DEFAULT_CALLBACK_PORT = 8797
READ_SCOPES = tuple(sorted(dropbox.SCOPES))
SCOPE_TEXT = " ".join(READ_SCOPES)
MAX_SETUP_SECONDS = 900
AUTH_SECONDS = 300
REVIEW_SECONDS = 180
PICKER_LIMIT = 20
MAX_ACCESS_SECONDS = 48 * 3600
_CLIENT = re.compile(r"[A-Za-z0-9_-]{6,128}\Z", re.ASCII)
_KEY_REF = re.compile(r"VANCE_DROPBOX_[A-Z0-9_]*ENCRYPTION_KEY\Z", re.ASCII)
_CODE = re.compile(r"[\x21-\x7e]{1,8192}\Z", re.ASCII)
_HASH = re.compile(r"[a-f0-9]{64}\Z", re.ASCII)


def _fault(code):
    return ProviderError("dropbox-setup-" + code)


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
    account_role: str

    def __post_init__(self):
        if (
            type(self.client_id) is not str
            or not _CLIENT.fullmatch(self.client_id)
            or type(self.callback_port) is not int
            or not 1024 <= self.callback_port <= 65535
            or self.account_role not in ("personal", "work")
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
                    ["dropbox-online-metadata-v1", asdict(client), binding, nonce],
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
                self._page(400, "The local Dropbox callback was not accepted.")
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
                    "token_access_type": "online",
                    "state": state,
                    "code_challenge": challenge,
                    "code_challenge_method": "S256",
                    "require_role": client.account_role,
                    "force_reapprove": "true",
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
    subject: str
    access_token: str
    expires_at: float


def _token_candidate(value, exchange_started, now):
    if type(value) is not dict or set(value) - {
        "access_token",
        "expires_in",
        "token_type",
        "scope",
        "account_id",
        "uid",
    }:
        raise _fault("token-response-invalid")
    token, expiry, kind, scopes, subject = (
        value.get(key) for key in ("access_token", "expires_in", "token_type", "scope", "account_id")
    )
    if (
        not dropbox._match(token, dropbox._TOKEN)
        or not dropbox._match(subject, dropbox._SUBJECT)
        or type(expiry) is not int
        or not 1 <= expiry <= MAX_ACCESS_SECONDS
        or type(kind) is not str
        or kind.casefold() != "bearer"
        or type(scopes) is not str
        or not scopes.isascii()
        or len(scopes) > 1024
        or len(scopes.split(" ")) != len(READ_SCOPES)
        or frozenset(scopes.split(" ")) != dropbox.SCOPES
        or exchange_started + expiry <= now + 1
        or "uid" in value
        and (type(value["uid"]) is not str or not re.fullmatch(r"[0-9]{1,32}", value["uid"]))
    ):
        raise _fault("token-response-invalid")
    assert type(subject) is str and type(token) is str
    return _Candidate(subject, token, exchange_started + expiry)


def _root_from_account(value, subject, role):
    if type(value) is not dict or type(value.get("root_info")) is not dict:
        raise _fault("account-response-invalid")
    info = value["root_info"]
    team = value.get("team")
    if team is not None and type(team) is not dict:
        raise _fault("account-response-invalid")
    root = dropbox.root_binding(
        {
            "kind": info.get(".tag"),
            "root_namespace_id": info.get("root_namespace_id"),
            "home_namespace_id": info.get("home_namespace_id"),
            "team_id": team.get("id") if team is not None else None,
            "team_member_id": value.get("team_member_id"),
        }
    )
    dropbox._identity(value, subject, root)
    if (root.team_id is not None) != (role == "work"):
        raise _fault("account-role-mismatch")
    return root


def _account_hint(value):
    # Private terminal only; stable account ID is authority.
    email = value.get("email")
    if email is not None:
        email = dropbox._text(email, 254)
    verified = value.get("email_verified")
    if verified is not None and type(verified) is not bool:
        raise _fault("account-response-invalid")
    name = value.get("name")
    if name is not None and type(name) is not dict:
        raise _fault("account-response-invalid")
    display = name.get("display_name") if name is not None else None
    if display is not None:
        display = dropbox._text(display, 256)
    return {"email": email, "email_verified": verified, "display_name": display}


def _admission_item(value):
    return {key: value[key] for key in ("item_id", "kind", "name", "path_lower", "path_display")}


def _serialized(method):
    @wraps(method)
    def invoke(self, *args, **kwargs):
        with self._lock:
            return method(self, *args, **kwargs)

    return invoke


class DropboxSetup:
    """One isolated short-lived user consent and exact local metadata admission."""

    def __init__(
        self,
        store,
        manager,
        account,
        client,
        *,
        expected_account_id=None,
        replace_existing=False,
        session=None,
        clock=time.time,
        monotonic=time.monotonic,
        launch_browser=webbrowser.open,
    ):
        if (
            type(client) is not PublicClient
            or not isinstance(manager, DropboxConnectionStore)
            or type(replace_existing) is not bool
            or expected_account_id is not None
            and not dropbox._match(expected_account_id, dropbox._SUBJECT)
        ):
            raise _fault("client-configuration")
        self._store, self._manager, self._account, self._client = store, manager, account, client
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
        self._candidate = self._root = self._account_review = self._review = self._discovery = None
        self._confirm_deadline = None
        self._state = "new"
        self._deadline = _clock(monotonic) + MAX_SETUP_SECONDS
        self._expected = expected_account_id
        try:
            self._owner_epoch, self._admission, self._revision = self._snapshot()
            if self._revision > 0 and not replace_existing:
                raise _fault("explicit-replacement-required")
            previous = manager.load(account)
            self._prior = (previous.subject, previous.root) if previous is not None else None
            if (
                self._prior is not None
                and expected_account_id is not None
                and self._prior[0] != expected_account_id
            ):
                raise _fault("prior-identity-mismatch")
            self._check()
        except BaseException:
            self.close()
            raise

    def _snapshot(self):
        try:
            account = self._store.account(self._account)
            epoch = self._store.read_admission_epoch(dropbox.NAMESPACE, self._account)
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
        self._candidate = self._root = self._account_review = self._review = self._discovery = None
        self._confirm_deadline = None
        if self._owns_session:
            self._session.close()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def _request(self, kind, *, code_pair=None, selected=None):
        self._check()
        headers = {
            "Accept": "application/json",
            "Accept-Encoding": "identity",
            "User-Agent": "VANCE-readonly/0.1",
        }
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
            headers["Authorization"] = "Bearer " + self._candidate.access_token
            if kind == "account" and selected is None:
                url = dropbox.API + dropbox.ACCOUNT_PATH
            elif (
                kind in ("metadata", "root-picker")
                and self._root is not None
                and self._state in ("account-confirmed", "confirming")
            ):
                headers["Content-Type"] = "application/json"
                headers["Dropbox-API-Path-Root"] = json.dumps(
                    {".tag": "root", "root": self._root.root_namespace_id}, separators=(",", ":")
                )
                if kind == "metadata":
                    url = dropbox.API + dropbox.METADATA_PATH
                    options["json"] = {
                        "path": dropbox.item_id(selected, argument=True),
                        "include_media_info": False,
                        "include_deleted": False,
                        "include_has_explicit_shared_members": False,
                    }
                elif selected is None and self._state == "account-confirmed" and self._discovery is None:
                    url = dropbox.API + dropbox.LIST_PATH
                    options["json"] = {
                        "path": "",
                        "recursive": False,
                        "include_media_info": False,
                        "include_deleted": False,
                        "include_has_explicit_shared_members": False,
                        "include_mounted_folders": False,
                        "include_non_downloadable_files": True,
                        "include_restorable_info": False,
                        "limit": PICKER_LIMIT,
                    }
                else:
                    raise _fault("request-invalid")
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
                        409: "resource-unavailable",
                        422: "root-changed",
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
                if size > (65536 if kind == "token" else dropbox.MAX_RESPONSE):
                    raise _fault("response-limit")
                chunks.append(chunk)
            value = json.loads(
                b"".join(chunks).decode("utf-8"),
                object_pairs_hook=_unique_json_object,
                parse_constant=_reject_json_constant,
            )
            if type(value) is not dict:
                raise _fault("response-invalid")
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
        assert self._candidate is not None and self._root is not None
        value = self._request("account")
        dropbox._identity(value, self._candidate.subject, self._root)
        if (self._root.team_id is not None) != (self._client.account_role == "work"):
            raise _fault("account-role-mismatch")

    @_serialized
    def start(self):
        if self._state != "new":
            raise _fault("not-new")
        self._state = "sign-in"
        try:
            binding = _digest(
                [
                    "dropbox-online-v1",
                    self._account,
                    self._owner_epoch,
                    self._admission,
                    self._revision,
                    self._expected,
                    asdict(self._client),
                ]
            )
            proof = _capture_code(
                self._client, binding, launch=self._launch, check=self._check, monotonic=self._monotonic
            )
            code_pair = proof.consume(self._client, binding, _clock(self._monotonic))
            exchange_started = _clock(self._clock)
            value = self._request("token", code_pair=code_pair)
            self._candidate = _token_candidate(value, exchange_started, _clock(self._clock))
            if self._expected is not None and self._candidate.subject != self._expected:
                raise _fault("expected-account-mismatch")
            account = self._request("account")
            self._root = _root_from_account(account, self._candidate.subject, self._client.account_role)
            if self._prior is not None and self._prior != (self._candidate.subject, self._root):
                raise _fault("prior-identity-mismatch")
            payload = {
                "account_id": self._account,
                "subject": self._candidate.subject,
                "root": asdict(self._root),
                "account_role": self._client.account_role,
                "client_id": self._client.client_id,
                "scopes": list(READ_SCOPES),
                "expires_at": self._candidate.expires_at,
                "account_hint": _account_hint(account),
                "review_id": secrets.token_urlsafe(24),
            }
            digest = _digest(payload)
            self._account_review = (digest, _clock(self._monotonic) + REVIEW_SECONDS)
            self._state = "account-review"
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
            expected, deadline = self._account_review
            if (
                type(digest) is not str
                or not _HASH.fullmatch(digest)
                or not hmac.compare_digest(digest, expected)
                or _clock(self._monotonic) >= deadline
            ):
                raise _fault("account-review-changed-or-expired")
            self._account_review = None
            self._state = "account-confirmed"
        except BaseException:
            self.close()
            raise

    @_serialized
    def discover_root(self):
        """One explicit owner-local root page, no runtime discovery or continuation."""
        if self._state != "account-confirmed" or self._discovery is not None:
            raise _fault("picker-unavailable")
        try:
            self._identity()
            value = self._request("root-picker")
            rows, coverage = dropbox._page(value, {"item_id": None, "path_lower": ""}, PICKER_LIMIT)
            selected = {row["item_id"]: _admission_item(row) for row in rows}
            self._identity()
            self._check()
            self._discovery = selected
            return {
                "items": json.loads(json.dumps(list(selected.values()))),
                "coverage": coverage,
                "root_only": True,
            }
        except BaseException:
            self.close()
            raise

    def _exact_metadata(self, ids):
        self._identity()
        rows = []
        for identifier in ids:
            value = self._request("metadata", selected=identifier)
            rows.append(_admission_item(dropbox._metadata(value, identifier)))
        self._identity()
        self._check()
        return rows

    @_serialized
    def prepare(self, selected_ids):
        if self._state != "account-confirmed" or self._candidate is None or self._root is None:
            raise _fault("review-unavailable")
        try:
            self._check()
            if type(selected_ids) not in (list, tuple) or not 1 <= len(selected_ids) <= dropbox.MAX_ITEMS:
                raise _fault("selection-invalid")
            ids = tuple(sorted(dropbox.item_id(value, argument=True) for value in selected_ids))
            if (
                len(set(ids)) != len(ids)
                or self._discovery is not None
                and not set(ids) <= self._discovery.keys()
            ):
                raise _fault("selection-invalid")
            rows = self._exact_metadata(ids)
            if self._discovery is not None and any(self._discovery[row["item_id"]] != row for row in rows):
                raise _fault("selected-item-changed")
            payload = {
                "account_id": self._account,
                "subject": self._candidate.subject,
                "root": asdict(self._root),
                "account_role": self._client.account_role,
                "client_id": self._client.client_id,
                "scopes": list(READ_SCOPES),
                "items": rows,
                "expires_at": self._candidate.expires_at,
                "replaces_revision": self._revision,
                "review_id": secrets.token_urlsafe(24),
            }
            digest = _digest(payload)
            self._review = (payload, digest, _clock(self._monotonic) + REVIEW_SECONDS, ids)
            self._state = "review"
            return json.loads(json.dumps(payload)) | {"digest": digest}
        except BaseException:
            self.close()
            raise

    @_serialized
    def confirm(self, digest):
        if self._state != "review" or self._review is None or self._candidate is None or self._root is None:
            raise _fault("review-unavailable")
        try:
            self._check()
            payload, expected, until, ids = self._review
            if (
                type(digest) is not str
                or not _HASH.fullmatch(digest)
                or not hmac.compare_digest(digest, expected)
                or _clock(self._monotonic) >= until
            ):
                raise _fault("review-changed-or-expired")
            self._review = None
            self._state = "confirming"
            self._confirm_deadline = until
            if self._exact_metadata(ids) != payload["items"]:
                raise _fault("selected-item-changed")
            self._check()
            candidate = self._candidate
            revision = self._manager.publish(
                self._account,
                expected_revision=self._revision,
                expected_epoch=self._admission,
                credentials={
                    "subject": candidate.subject,
                    "root": asdict(self._root),
                    "scopes": list(READ_SCOPES),
                    "items": [{"item_id": row["item_id"], "kind": row["kind"]} for row in payload["items"]],
                    "access_token": candidate.access_token,
                    "expires_at": candidate.expires_at,
                },
            )
            current = self._manager.load(self._account)
            expected_items = {row["item_id"]: row["kind"] for row in payload["items"]}
            if (
                current is None
                or current.revision != revision
                or current.subject != candidate.subject
                or current.root != self._root
                or current.scopes != dropbox.SCOPES
                or dropbox.admitted_items(current.items) != expected_items
                or current.expires_at != candidate.expires_at
                or current.access_token != candidate.access_token
                or not self._store.read_connection_current(
                    dropbox.NAMESPACE, self._account, revision, current.account_epoch
                )
            ):
                raise _fault("publication-unverified")
            self._state = "published"
            return {
                "connected": True,
                "revision": revision,
                "admitted_items": len(ids),
                "provider_file_content_verified": False,
            }
        finally:
            self.close()


def _client_config(config, client):
    try:
        profile = config["dropbox"]
        if (
            type(profile) is not dict
            or profile.get("enabled") is not True
            or type(client) is not PublicClient
        ):
            raise ValueError()
        if (
            profile.get("client_id") != client.client_id
            or profile.get("callback_port") != client.callback_port
            or type(profile.get("callback_port")) is not int
            or profile.get("account_role") != client.account_role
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
            or not set(operations) <= set(dropbox.CAPABILITIES)
        ):
            raise ValueError()
        for name, peer in config.items():
            if (
                name != "dropbox"
                and type(peer) is dict
                and (
                    peer.get("client_id") == client.client_id
                    or any(value == key_ref for key, value in peer.items() if key.endswith("_env"))
                )
            ):
                raise ValueError()
        expected = profile.get("expected_account_id")
        if expected is not None and not dropbox._match(expected, dropbox._SUBJECT):
            raise ValueError()
        return expected
    except (ValueError, KeyError, TypeError, AttributeError):
        raise _fault("configuration-unavailable") from None


def interactive_setup(config_path, account, client, *, discover, replace_existing, read, write, tty):
    from .config import build_dropbox_services, read_config
    from .microsoft_todo_setup import _existing_owner
    from .store import Store
    from .supervision import RuntimeLock

    if tty is not True or type(discover) is not bool or type(replace_existing) is not bool:
        raise _fault("private-terminal-required")
    config = read_config(config_path)
    expected = _client_config(config, client)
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
        manager, _, capabilities = build_dropbox_services(config, store)
        if manager is None or not capabilities:
            raise _fault("configuration-unavailable")
        if not discover:
            ids = read("Enter exact Dropbox item IDs (id:...) separated by spaces (blank cancels): ").split()
            if not ids:
                return cancelled
            if not 1 <= len(ids) <= dropbox.MAX_ITEMS or len(set(ids)) != len(ids):
                raise _fault("selection-invalid")
            ids = [dropbox.item_id(value, argument=True) for value in ids]
        with DropboxSetup(
            store, manager, account, client, expected_account_id=expected, replace_existing=replace_existing
        ) as pending:
            write(
                "Independent online Dropbox metadata-only consent. No file content, sharing, write or automatic refresh."
            )
            if read("Type READ ONLY to start Dropbox sign-in: ") != "READ ONLY":
                return cancelled
            account_review = pending.start()
            write(
                "Review the exact signed-in Dropbox account and root/team binding before any item metadata is read."
            )
            write(json.dumps(account_review, ensure_ascii=True, sort_keys=True, indent=2))
            phrase = "USE ACCOUNT " + account_review["digest"][:12]
            if read(f"Type {phrase} to confirm this exact account, or anything else to cancel: ") != phrase:
                return cancelled
            pending.confirm_account(account_review["digest"])
            if discover:
                if read("Type LIST ROOT to read one bounded direct root metadata page: ") != "LIST ROOT":
                    return cancelled
                found = pending.discover_root()
                rows = found["items"]
                write(
                    "This is one filtered direct root page only; nested/mounted content and continuation are not explored."
                )
                write(json.dumps(found["coverage"], ensure_ascii=True, sort_keys=True))
                for index, row in enumerate(rows, 1):
                    write(f"{index}. " + json.dumps(row, ensure_ascii=True))
                if not rows:
                    return cancelled
                answer = read("Choose exact item numbers separated by spaces (blank cancels): ").split()
                if not answer:
                    return cancelled
                if (
                    len(answer) > dropbox.MAX_ITEMS
                    or len(set(answer)) != len(answer)
                    or any(not re.fullmatch(r"[1-9][0-9]?", item) or int(item) > len(rows) for item in answer)
                ):
                    raise _fault("selection-invalid")
                ids = [rows[int(item) - 1]["item_id"] for item in answer]
            review = pending.prepare(ids)
            write(
                "Review exact item IDs/types/names/paths, account and root/team, scopes, expiry and prior revision."
            )
            write(json.dumps(review, ensure_ascii=True, sort_keys=True, indent=2))
            phrase = "ADMIT " + review["digest"][:12]
            if read(f"Type {phrase} to save this exact local grant, or anything else to cancel: ") != phrase:
                return cancelled
            return pending.confirm(review["digest"])
    finally:
        guard.close()


def main(argv=None):
    import argparse
    import sys

    parser = argparse.ArgumentParser(
        description="Explicit private Dropbox metadata-only owner setup (no content or refresh)."
    )
    parser.add_argument("--owner-config", required=True)
    parser.add_argument("--owner-account", required=True)
    parser.add_argument("--client-id", required=True)
    parser.add_argument("--callback-port", required=True, type=int)
    parser.add_argument("--account-role", required=True, choices=("personal", "work"))
    parser.add_argument("--replace-existing", action="store_true")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--discover-root", action="store_true")
    mode.add_argument("--exact-item-ids", action="store_true")
    args = parser.parse_args(argv)
    try:
        client = PublicClient(args.client_id, args.callback_port, args.account_role)
        result = interactive_setup(
            args.owner_config,
            args.owner_account,
            client,
            discover=args.discover_root,
            replace_existing=args.replace_existing,
            read=input,
            write=print,
            tty=sys.stdin.isatty() and sys.stdout.isatty(),
        )
        print(json.dumps(result, sort_keys=True))
        return 0
    except (KeyboardInterrupt, EOFError, Exception):
        print(
            "Dropbox setup not verified. Check saved authorization before starting a new sign-in.",
            file=sys.stderr,
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
