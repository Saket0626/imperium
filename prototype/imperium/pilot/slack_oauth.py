"""Confidential-client Slack bot OAuth boundary for a trusted HTTPS host.

No listener, browser automation, desktop redirect or token paste path lives
here. The calling owner host must already own the exact registered trusted
HTTPS callback and explicitly initiate consent. Slack's current PKCE rules
do not allow bot scopes on desktop redirects.
"""

from dataclasses import dataclass, field
import hmac
import json
import math
import re
import secrets
import time
import threading
from urllib.parse import parse_qsl, urlencode, urlsplit

import requests

from .contracts import ProviderError
from .google import _unique_json_object, _reject_json_constant
from .slack_provider import (
    API,
    AUTH_PATH,
    _BOT,
    _SUBJECT,
    _TEAM,
    _TOKEN,
    _matches,
    _scopes,
    SCOPES,
    CHANNELS_READ,
)

AUTHORIZE_URL = "https://slack.com/oauth/v2/authorize"
EXCHANGE_URL = API + "/oauth.v2.access"
CALLBACK_PATH = "/vance/slack/oauth/callback"
SESSION_SECONDS = 180.0
MAX_RESPONSE = 65536
_CLIENT = re.compile(r"[0-9]{1,32}\.[0-9]{1,32}\Z", re.ASCII)
_APP = re.compile(r"A[A-Z0-9]{5,31}\Z", re.ASCII)
_HOST = re.compile(r"[a-z0-9](?:[a-z0-9.-]{0,251}[a-z0-9])?\Z", re.ASCII)
_SECRET = re.compile(r"[!-~]{8,1024}\Z", re.ASCII)
_CODE = re.compile(r"[A-Za-z0-9._~-]{1,2048}\Z", re.ASCII)


def _redirect(value):
    if type(value) is not str or len(value) > 512 or not value.isascii():
        raise ProviderError("slack-oauth-redirect-invalid")
    try:
        parsed = urlsplit(value)
        if (
            parsed.scheme != "https"
            or parsed.path != CALLBACK_PATH
            or parsed.query
            or parsed.fragment
            or parsed.username is not None
            or parsed.password is not None
            or not _matches(parsed.hostname, _HOST)
            or parsed.port is not None
            and not 1 <= parsed.port <= 65535
            or value != "https://" + parsed.netloc + CALLBACK_PATH
            or any(char.isspace() for char in value)
        ):
            raise ValueError()
    except (ValueError, UnicodeError):
        raise ProviderError("slack-oauth-redirect-invalid") from None
    return parsed


@dataclass(frozen=True)
class SlackOAuthClient:
    client_id: str
    app_id: str
    team_id: str
    scopes: frozenset[str]
    redirect_uri: str
    client_secret: str = field(repr=False)

    def __post_init__(self):
        if (
            not _matches(self.client_id, _CLIENT)
            or not _matches(self.app_id, _APP)
            or not _matches(self.team_id, _TEAM)
            or not _matches(self.client_secret, _SECRET)
            or type(self.scopes) is not frozenset
            or CHANNELS_READ not in self.scopes
            or not self.scopes <= SCOPES
        ):
            raise ProviderError("slack-oauth-client-invalid")
        _redirect(self.redirect_uri)


@dataclass(frozen=True)
class SlackTokenCandidate:
    app_id: str
    team_id: str
    subject: str
    scopes: frozenset[str]
    access_token: str = field(repr=False)
    provider_expiry: float | None = None


class SlackConsentSession:
    """One exact host-received callback; the host separately authenticates owner."""

    def __init__(self, client, *, monotonic=time.monotonic, seconds=SESSION_SECONDS):
        if (
            type(client) is not SlackOAuthClient
            or type(seconds) not in (int, float)
            or not 0 < seconds <= SESSION_SECONDS
        ):
            raise ProviderError("slack-oauth-session-invalid")
        self.client = client
        self._monotonic = monotonic
        self._deadline = monotonic() + seconds
        self._lock = threading.Lock()
        self._state = secrets.token_urlsafe(32)
        self._code = None
        self._outcome = None

    @property
    def url(self):
        return (
            AUTHORIZE_URL
            + "?"
            + urlencode(
                {
                    "client_id": self.client.client_id,
                    "scope": ",".join(sorted(self.client.scopes)),
                    "team": self.client.team_id,
                    "redirect_uri": self.client.redirect_uri,
                    "state": self._state,
                }
            )
        )

    def accept(self, callback_url, *, method="GET"):
        with self._lock:
            return self._accept(callback_url, method)

    def _accept(self, callback_url, method):
        # Only invoke from the trusted endpoint's exact TLS request, not a
        # browser paste, an arbitrary URL fetch, or a forwarded Host header.
        if (
            method != "GET"
            or self._outcome is not None
            or self._monotonic() >= self._deadline
            or type(callback_url) is not str
            or len(callback_url) > 4096
            or not callback_url.startswith(self.client.redirect_uri + "?")
        ):
            return False
        try:
            parsed = urlsplit(callback_url)
            if parsed.fragment or parsed._replace(query="").geturl() != self.client.redirect_uri:
                return False
            pairs = parse_qsl(parsed.query, keep_blank_values=True, strict_parsing=True, max_num_fields=6)
            query = dict(pairs)
            if (
                len(query) != len(pairs)
                or type(query.get("state")) is not str
                or not query["state"].isascii()
                or not hmac.compare_digest(self._state, query["state"])
            ):
                return False
        except (ValueError, UnicodeError):
            return False
        if set(query) == {"state", "code"} and _matches(query["code"], _CODE):
            self._code = query["code"]
            self._outcome = "approved"
        elif (
            "error" in query and "code" not in query and set(query) <= {"state", "error", "error_description"}
        ):
            self._outcome = "denied"
        else:
            return False
        self._state = ""
        return True

    def take_code(self):
        with self._lock:
            code, self._code = self._code, None
            if self._outcome != "approved" or not code or self._monotonic() >= self._deadline:
                raise ProviderError(
                    "slack-oauth-consent-denied"
                    if self._outcome == "denied"
                    else "slack-oauth-session-expired"
                )
            return code


def _transport(method, url, headers, *, auth=None, form=None, session=None):
    """Only the fixed OAuth exchange or bot identity endpoint."""
    if (method, url) not in {
        ("POST", EXCHANGE_URL),
        ("POST", API + AUTH_PATH),
    }:
        raise ProviderError("slack-oauth-request-invalid")
    http = requests.Session() if session is None else session
    response = None
    if isinstance(http, requests.Session):
        http.trust_env = False
        http.auth = None
        http.cert = None
        http.verify = True
        http.proxies.clear()
        http.cookies.clear()
    try:
        response = http.request(
            method,
            url,
            headers={"Accept": "application/json", "Accept-Encoding": "identity", **headers},
            auth=auth,
            data=form,
            timeout=(5.0, 12.0),
            allow_redirects=False,
            stream=True,
        )
        if response.status_code != 200:
            # A failed code exchange may still consume the authorization
            # code; never automatically repeat it or ignore Retry-After.
            raise ProviderError(
                "slack-oauth-exchange-unverified"
                if url == EXCHANGE_URL
                else "slack-oauth-identity-unverified"
            )
        if response.headers.get("Content-Type", "").split(";", 1)[
            0
        ].strip().lower() != "application/json" or response.headers.get("Content-Encoding") not in (
            None,
            "identity",
        ):
            raise ProviderError("slack-oauth-response-invalid")
        chunks, size = [], 0
        deadline = time.monotonic() + 15.0
        for chunk in response.iter_content(8192):
            if type(chunk) is not bytes or time.monotonic() >= deadline:
                raise ProviderError("slack-oauth-response-invalid")
            size += len(chunk)
            if size > MAX_RESPONSE:
                raise ProviderError("slack-oauth-response-limit")
            chunks.append(chunk)
        value = json.loads(
            b"".join(chunks).decode(),
            object_pairs_hook=_unique_json_object,
            parse_constant=_reject_json_constant,
        )
        if type(value) is not dict or value.get("ok") is not True:
            raise ProviderError("slack-oauth-response-unverified")
        return value, response.headers.get("X-OAuth-Scopes")
    except requests.RequestException:
        raise ProviderError("slack-oauth-response-unverified") from None
    except (ValueError, TypeError, AttributeError, UnicodeError, RecursionError, OverflowError):
        raise ProviderError("slack-oauth-response-invalid") from None
    finally:
        if response is not None:
            response.close()
        if session is None:
            http.close()


def exchange(client, code, *, session=None, clock=time.time):
    if type(client) is not SlackOAuthClient or not _matches(code, _CODE):
        raise ProviderError("slack-oauth-code-invalid")
    value, _ = _transport(
        "POST",
        EXCHANGE_URL,
        {},
        auth=(client.client_id, client.client_secret),
        form={"grant_type": "authorization_code", "code": code, "redirect_uri": client.redirect_uri},
        session=session,
    )
    team, authed = value.get("team"), value.get("authed_user")
    token = value.get("access_token")
    if (
        value.get("token_type") != "bot"
        or not _matches(token, _TOKEN)
        or value.get("app_id") != client.app_id
        or not _matches(value.get("bot_user_id"), _SUBJECT)
        or type(team) is not dict
        or team.get("id") != client.team_id
        or value.get("enterprise") is not None
        or "is_enterprise_install" in value
        and value["is_enterprise_install"] is not False
        or authed is not None
        and (
            type(authed) is not dict
            or any(key in authed for key in ("access_token", "refresh_token", "scope", "token_type"))
        )
    ):
        raise ProviderError("slack-oauth-identity-invalid")
    _scopes(value.get("scope"), client.scopes)
    expiry = None
    if "expires_in" in value:
        ttl, now = value["expires_in"], clock()
        if (
            type(ttl) is not int
            or not 1 <= ttl <= 43200
            or type(now) not in (int, float)
            or not math.isfinite(now)
        ):
            raise ProviderError("slack-oauth-token-expiry-invalid")
        expiry = now + ttl
    elif token.startswith("xoxe."):
        raise ProviderError("slack-oauth-token-expiry-invalid")
    return SlackTokenCandidate(
        client.app_id, client.team_id, value["bot_user_id"], client.scopes, token, expiry
    )


def verify_identity(candidate, *, session=None):
    """Resolve immutable bot ID from auth.test before any candidate grant."""
    if type(candidate) is not SlackTokenCandidate or not _matches(candidate.access_token, _TOKEN):
        raise ProviderError("slack-oauth-token-invalid")
    value, header = _transport(
        "POST", API + AUTH_PATH, {"Authorization": "Bearer " + candidate.access_token}, session=session
    )
    _scopes(header, candidate.scopes)
    if (
        value.get("team_id") != candidate.team_id
        or value.get("user_id") != candidate.subject
        or not _matches(value.get("bot_id"), _BOT)
        or value.get("enterprise_id") is not None
        or "is_enterprise_install" in value
        and value["is_enterprise_install"] is not False
    ):
        raise ProviderError("slack-oauth-identity-mismatch")
    return value["bot_id"]
