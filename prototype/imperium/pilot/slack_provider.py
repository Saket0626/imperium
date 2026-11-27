"""Narrow exact Slack public-channel metadata and one-page recent text read.

Only a host-admitted workspace-scoped bot grant with exact channel IDs and
wire-verified read scopes can use these fixed read methods. No discovery,
private/DM/shared channels, joins, threads, attachments, search or writes.
"""

from dataclasses import dataclass, field
from datetime import datetime, timezone
from hashlib import sha256
import json
import math
import re
import time
import threading
import unicodedata

import requests

from .contracts import Evidence, ProviderError
from .google import _schema, _string, _validate, _unique_json_object, _reject_json_constant


PROVIDER = "slack"
NAMESPACE = "slack-read"
API = "https://slack.com/api"
AUTH_PATH = "/auth.test"
INFO_PATH = "/conversations.info"
HISTORY_PATH = "/conversations.history"
CHANNEL_GET = "slack.channel.get"
MESSAGES_RECENT = "slack.messages.recent"
CHANNELS_READ = "channels:read"
CHANNELS_HISTORY = "channels:history"
SCOPES = frozenset({CHANNELS_READ, CHANNELS_HISTORY})
MAX_CHANNELS = 20
DEFAULT_RESULTS = 10
MAX_RESULTS = 15
MAX_RESPONSE = 524288
MAX_TEXT = 2000
MAX_CURSOR = 2048
MAX_SECONDS = 45.0
_ACCOUNT = re.compile(r"[A-Za-z0-9_-]{1,128}\Z")
_CHANNEL = re.compile(r"C[A-Z0-9]{5,31}\Z", re.ASCII)
_SUBJECT = re.compile(r"[UW][A-Z0-9]{5,31}\Z", re.ASCII)
_TEAM = re.compile(r"T[A-Z0-9]{5,31}\Z", re.ASCII)
_BOT = re.compile(r"B[A-Z0-9]{5,31}\Z", re.ASCII)
_TOKEN = re.compile(r"(?:xoxb-|xoxe\.xoxb-)[A-Za-z0-9_-]{8,1024}\Z", re.ASCII)
_TS = re.compile(r"[1-9][0-9]{0,11}\.[0-9]{6}\Z", re.ASCII)
_HASH = re.compile(r"[a-f0-9]{64}\Z")
_REQUEST_ID = re.compile(r"[a-fA-F0-9]{16,64}\Z")

_CHANNEL_ARG = _string(32, pattern=r"^C[A-Z0-9]{5,31}$")
_LIMIT_ARG = {"type": "integer", "minimum": 1, "maximum": MAX_RESULTS}
CAPABILITIES = {
    CHANNEL_GET: {
        "description": "Read metadata for one exact previously admitted same-workspace Slack public channel, not any messages.",
        "mutation": False,
        "scopes": [CHANNELS_READ],
        "parameters": _schema({"channel_id": _CHANNEL_ARG}, ["channel_id"]),
    },
    MESSAGES_RECENT: {
        "description": "Read one bounded recent message page for an exact admitted same-workspace Slack public channel; no search, threads, pagination or attachments.",
        "mutation": False,
        "scopes": [CHANNELS_READ, CHANNELS_HISTORY],
        "parameters": _schema({"channel_id": _CHANNEL_ARG, "max_results": _LIMIT_ARG}, ["channel_id"]),
    },
}


def _matches(value, pattern):
    return type(value) is str and bool(pattern.fullmatch(value))


def channel_id(value, *, argument=False):
    if not _matches(value, _CHANNEL):
        raise ProviderError("invalid-arguments" if argument else "slack-response-invalid")
    return value


def _channels(value):
    if (
        type(value) is not tuple
        or not 1 <= len(value) <= MAX_CHANNELS
        or not all(_matches(item, _CHANNEL) for item in value)
        or len(set(value)) != len(value)
    ):
        raise ProviderError("slack-channels-invalid")
    return frozenset(value)


def _limit(value):
    if type(value) is not int or not 1 <= value <= MAX_RESULTS:
        raise ProviderError("invalid-arguments")
    return value


@dataclass(frozen=True)
class SlackGrant:
    namespace: str
    account_id: str
    subject: str  # Bot's workspace user ID (U/W).
    revision: int
    account_epoch: int
    scopes: frozenset[str]
    team_id: str
    bot_id: str
    channel_ids: tuple[str, ...]
    access_token: str = field(repr=False)
    expires_at: float


def _text(value, limit, *, empty=False, body=False):
    if type(value) is not str or len(value) > limit or (not empty and not value.strip()):
        raise ProviderError("slack-response-invalid")
    try:
        value.encode("utf-8")
    except UnicodeError:
        raise ProviderError("slack-response-invalid") from None
    # Preserve normal multilingual shaping and joined emoji. Other controls
    # (including bidirectional overrides) are outside this inert projection.
    if any(
        unicodedata.category(char).startswith("C")
        and char not in "\u200c\u200d"
        and not (body and char in "\n\r\t")
        for char in value
    ):
        raise ProviderError("slack-response-invalid")
    return value


def _timestamp(value):
    value = _text(value, 80)
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is None or parsed.utcoffset() is None:
            raise ValueError()
    except (ValueError, OverflowError):
        raise ProviderError("slack-response-invalid") from None
    return value


def _utc(now):
    try:
        return datetime.fromtimestamp(now, timezone.utc).isoformat()
    except (ValueError, OverflowError, TypeError, OSError):
        raise ProviderError("slack-clock-unavailable") from None


def _boolean(value):
    if type(value) is not bool:
        raise ProviderError("slack-response-invalid")
    return value


def _positive_int(value):
    if type(value) is not int or not 1 <= value <= 2**63 - 1:
        raise ProviderError("slack-response-invalid")
    return value


def _metadata(value, selected, team_id):
    row = value.get("channel")
    if type(row) is not dict or channel_id(row.get("id")) != selected:
        raise ProviderError("slack-result-mismatch")
    if row.get("context_team_id") != team_id:
        raise ProviderError("slack-identity-mismatch")
    # IDs alone do not imply conversation type. A public channel may be
    # converted or shared after admission, so require all documented flags
    # and a same-team membership on every dispatched read.
    if (
        row.get("is_channel") is not True
        or row.get("is_member") is not True
        or any(
            row.get(flag) is not False
            for flag in (
                "is_private",
                "is_group",
                "is_im",
                "is_mpim",
                "is_shared",
                "is_ext_shared",
                "is_org_shared",
                "is_pending_ext_shared",
                "is_frozen",
            )
        )
        or row.get("shared_team_ids") != [team_id]
        or row.get("parent_conversation") is not None
        or row.get("conversation_host_id") not in (None, team_id)
        or row.get("enterprise_id") is not None
        or "internal_team_ids" in row
        and row["internal_team_ids"] not in ([], [team_id])
        or any(
            flag in row and row[flag] is not False
            for flag in (
                "is_ext_ws_shared",
                "is_org_default",
                "is_org_mandatory",
                "is_file",
            )
        )
        or any(
            name in row and row[name] != []
            for name in (
                "pending_shared",
                "pending_connected_team_ids",
                "connected_team_ids",
            )
        )
    ):
        raise ProviderError("slack-channel-not-permitted")
    return {
        "channel_id": selected,
        "team_id": team_id,
        "name": _text(row.get("name"), 512),
        "created": _positive_int(row.get("created")),
        "archived": _boolean(row.get("is_archived")),
        "general": _boolean(row.get("is_general")),
        "member": True,
        "public_same_workspace": True,
        "updated": None if "updated" not in row else _positive_int(row["updated"]),
    }


def _scopes(value, expected):
    if type(value) is not str or len(value) > 512:
        raise ProviderError("slack-scope-unverified")
    scopes = tuple(part.strip() for part in value.split(","))
    if not scopes or len(set(scopes)) != len(scopes) or frozenset(scopes) != expected:
        raise ProviderError("slack-scope-unverified")


def _ts(value):
    if not _matches(value, _TS):
        raise ProviderError("slack-response-invalid")
    return value


def _ts_key(value):
    left, right = value.split(".")
    return int(left), int(right)


def _message(row, selected, team_id):
    if type(row) is not dict:
        raise ProviderError("slack-response-invalid")
    stamp = _ts(row.get("ts"))
    kind = row.get("type")
    if type(kind) is not str or not kind:
        raise ProviderError("slack-response-invalid")
    # A returned message may omit channel metadata for this exact endpoint.
    # If any explicit channel/team field is present, it must not contradict it.
    if (
        "channel" in row
        and row["channel"] != selected
        or any(key in row and row[key] != team_id for key in ("team", "source_team", "user_team"))
    ):
        raise ProviderError("slack-result-mismatch")
    subtype = row.get("subtype")
    if subtype is not None and type(subtype) is not str:
        raise ProviderError("slack-response-invalid")
    if kind != "message" or subtype not in (None, "bot_message") or row.get("hidden") is True:
        return stamp, None
    if "hidden" in row and row["hidden"] is not False:
        raise ProviderError("slack-response-invalid")
    # No thread children in this projection, including broadcast copies.
    if "thread_ts" in row and _ts(row["thread_ts"]) != stamp:
        return stamp, None
    if "bot_id" in row:
        if not _matches(row["bot_id"], _BOT):
            raise ProviderError("slack-response-invalid")
        sender = row["bot_id"]
    elif _matches(row.get("user"), _SUBJECT):
        sender = row["user"]
    else:
        raise ProviderError("slack-response-invalid")
    text = _text(row.get("text"), MAX_RESPONSE, empty=True, body=True)
    return stamp, {
        "ts": stamp,
        "sender_id": sender,
        "text": {"text": text[:MAX_TEXT], "characters": len(text), "truncated": len(text) > MAX_TEXT},
    }


def _history(value, selected, team_id, limit):
    events = value.get("messages")
    more = _boolean(value.get("has_more"))
    limited = _boolean(value["is_limited"]) if "is_limited" in value else False
    metadata = value.get("response_metadata", {})
    if type(events) is not list or len(events) > limit or type(metadata) is not dict:
        raise ProviderError("slack-response-invalid")
    cursor = metadata.get("next_cursor", "")
    if type(cursor) is not str or len(cursor) > MAX_CURSOR or any(not char.isprintable() for char in cursor):
        raise ProviderError("slack-response-invalid")
    ids, messages = set(), []
    for event in events:
        stamp, message = _message(event, selected, team_id)
        if stamp in ids:
            raise ProviderError("slack-result-mismatch")
        ids.add(stamp)
        if message is not None:
            messages.append(message)
    messages.sort(key=lambda row: _ts_key(row["ts"]), reverse=True)
    coverage = {
        "single_page": True,
        "full_history_claim": False,
        "returned_events": len(events),
        "projected_messages": len(messages),
        "skipped_events": len(events) - len(messages),
        "truncated_texts": sum(row["text"]["truncated"] for row in messages),
        "has_more": more,
        "cursor_available": bool(cursor),
        "retention_limited": limited,
    }
    return messages, coverage


class SlackRateGate:
    """Process-local observed Retry-After fence, shared across connector instances.

    This is not a claim of production quota scheduling. It prevents a routine
    manual or automatic re-issue from ignoring an observed provider cooldown
    while the current runtime is alive. Process restart loses this memory.
    """

    def __init__(self):
        self._lock = threading.Lock()
        self._until = {}
        self._fallback_until = 0.0

    def check(self, key, now):
        with self._lock:
            self._until = {item: deadline for item, deadline in self._until.items() if deadline > now}
            if self._fallback_until > now or self._until.get(key, 0.0) > now:
                raise ProviderError("slack-rate-limited")

    def defer(self, key, header, now):
        seconds = 60
        if type(header) is str and len(header) <= 256 and re.fullmatch(r"[0-9]+", header.strip(), re.ASCII):
            seconds = max(1, int(header.strip()))
        deadline = now + seconds
        with self._lock:
            if key not in self._until and len(self._until) >= 256:
                # Never evict an active cooldown to make a new one fit.
                self._fallback_until = max(self._fallback_until, deadline)
            else:
                self._until[key] = max(self._until.get(key, 0.0), deadline)


_RATE_GATE = SlackRateGate()


class SlackReadConnector:
    """Fixed HTTPS destinations, exact read-grant admission and item validation."""

    def __init__(
        self,
        account_id,
        subject,
        team_id,
        bot_id,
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
            type(account_id) is not str
            or not _ACCOUNT.fullmatch(account_id)
            or not _matches(subject, _SUBJECT)
            or not _matches(team_id, _TEAM)
            or not _matches(bot_id, _BOT)
            or type(revision) is not int
            or revision <= 0
            or type(account_epoch) is not int
            or account_epoch < 0
            or not all(callable(item) for item in (load_grant, clock, monotonic))
        ):
            raise ProviderError("slack-connection-invalid")
        self.account_id, self.subject, self.revision, self.account_epoch = (
            account_id,
            subject,
            revision,
            account_epoch,
        )
        self.team_id, self.bot_id = team_id, bot_id
        self._rate_gate = _RATE_GATE if rate_gate is None else rate_gate
        if not isinstance(self._rate_gate, SlackRateGate):
            raise ProviderError("slack-connection-invalid")
        self._load_grant, self._clock, self._monotonic = load_grant, clock, monotonic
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
            raise ProviderError("slack-read-deadline")
        return remaining

    def _checkpoint(self, scopes, authorized, deadline, expected=None):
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
            raise ProviderError("slack-connection-unavailable") from None
        if (
            type(grant) is not SlackGrant
            or grant.namespace != NAMESPACE
            or grant.account_id != self.account_id
            or grant.subject != self.subject
            or grant.team_id != self.team_id
            or grant.bot_id != self.bot_id
            or type(grant.revision) is not int
            or grant.revision != self.revision
            or type(grant.account_epoch) is not int
            or grant.account_epoch != self.account_epoch
            or expected is not None
            and grant != expected
        ):
            raise ProviderError("slack-connection-changed")
        if (
            type(grant.scopes) is not frozenset
            or CHANNELS_READ not in grant.scopes
            or not grant.scopes <= SCOPES
            or not scopes <= grant.scopes
        ):
            raise ProviderError("slack-scope-missing-or-unapproved")
        _channels(grant.channel_ids)
        if type(grant.access_token) is not str or not _TOKEN.fullmatch(grant.access_token):
            raise ProviderError("slack-credential-invalid")
        now = self._clock()
        if (
            type(now) not in (int, float)
            or not math.isfinite(now)
            or type(grant.expires_at) not in (int, float)
            or not math.isfinite(grant.expires_at)
            or grant.expires_at <= now
        ):
            raise ProviderError("slack-reconnect-required")
        if not allowed():
            raise ProviderError("permission-revoked")
        return grant, self._remaining(deadline)

    def _rate_key(self, path):
        return self.team_id, self.bot_id, path

    def _rate_check(self, path):
        self._rate_gate.check(self._rate_key(path), self._monotonic())

    def _rate_defer(self, path, response):
        self._rate_gate.defer(self._rate_key(path), response.headers.get("Retry-After"), self._monotonic())

    def _request(self, path, grant, scopes, authorized, deadline, *, params=None):
        # Even the private setup helper must not turn fixed method names
        # into an arbitrary argument surface. The runtime exact argument
        # proof and grant checkpoint remain independent of this guard.
        if path == AUTH_PATH:
            if params is not None:
                raise ProviderError("slack-request-invalid")
        elif path in {INFO_PATH, HISTORY_PATH}:
            expected = {"channel"} if path == INFO_PATH else {"channel", "limit"}
            if type(params) is not dict or set(params) != expected:
                raise ProviderError("slack-request-invalid")
            selected = channel_id(params["channel"], argument=True)
            if selected not in _channels(grant.channel_ids):
                raise ProviderError("slack-channel-not-admitted")
            if path == HISTORY_PATH:
                _limit(params["limit"])
                if CHANNELS_HISTORY not in scopes:
                    raise ProviderError("slack-scope-missing-or-unapproved")
        else:
            raise ProviderError("slack-request-invalid")
        _, remaining = self._checkpoint(scopes, authorized, deadline, grant)
        self._rate_check(path)
        response = None
        try:
            if isinstance(self._session, requests.Session):
                self._session.cookies.clear()
            response = self._session.request(
                "POST" if path == AUTH_PATH else "GET",
                API + path,
                headers={
                    "Authorization": "Bearer " + grant.access_token,
                    "Accept": "application/json",
                    "User-Agent": "VANCE-readonly/0.1",
                    "Accept-Encoding": "identity",
                    **({"Content-Type": "application/x-www-form-urlencoded"} if path == AUTH_PATH else {}),
                },
                timeout=(min(5.0, remaining), min(12.0, remaining)),
                params=params,
                allow_redirects=False,
                stream=True,
            )
            status = response.status_code
            if type(status) is not int or status != 200:
                limited = status == 429
                if limited:
                    self._rate_defer(path, response)
                code = (
                    "slack-rate-limited"
                    if limited
                    else {
                        401: "slack-reconnect-required",
                        403: "slack-access-denied",
                        404: "slack-resource-unavailable",
                        410: "slack-resource-unavailable",
                    }.get(status, "slack-http-error")
                )
                raise ProviderError(code)  # Provider Retry-After is not bypassed by an automatic replay.
            if response.headers.get("Content-Type", "").split(";", 1)[0].strip().lower() not in {
                "application/json",
            } or response.headers.get("Content-Encoding") not in (None, "identity"):
                raise ProviderError("slack-response-invalid")
            chunks, size = [], 0
            for chunk in response.iter_content(16384):
                self._remaining(deadline)
                if type(chunk) is not bytes:
                    raise ProviderError("slack-response-invalid")
                size += len(chunk)
                if size > MAX_RESPONSE:
                    raise ProviderError("slack-response-limit")
                chunks.append(chunk)
            raw = b"".join(chunks)
            value = json.loads(
                raw.decode("utf-8"),
                object_pairs_hook=_unique_json_object,
                parse_constant=_reject_json_constant,
            )
            if type(value) is not dict:
                raise ProviderError("slack-response-invalid")
            if value.get("ok") is not True:
                if value.get("ok") is not False or type(value.get("error")) is not str:
                    raise ProviderError("slack-response-invalid")
                if value["error"] == "ratelimited":
                    self._rate_defer(path, response)
                safe_code = {
                    "invalid_auth": "slack-reconnect-required",
                    "not_authed": "slack-reconnect-required",
                    "token_revoked": "slack-reconnect-required",
                    "token_expired": "slack-reconnect-required",
                    "account_inactive": "slack-reconnect-required",
                    "missing_scope": "slack-scope-unverified",
                    "not_in_channel": "slack-access-denied",
                    "no_permission": "slack-access-denied",
                    "access_denied": "slack-access-denied",
                    "channel_not_found": "slack-resource-unavailable",
                    "ratelimited": "slack-rate-limited",
                }.get(value["error"], "slack-provider-error")
                raise ProviderError(safe_code)
            _scopes(response.headers.get("X-OAuth-Scopes"), grant.scopes)
            request_id = response.headers.get("X-Slack-Req-Id")
            provenance = {"sha256": sha256(raw).hexdigest(), "retrieved_at": _utc(self._clock())}
            if _matches(request_id, _REQUEST_ID):
                provenance["request_id"] = request_id
        except requests.RequestException:
            raise ProviderError("slack-network-error") from None
        except (ValueError, UnicodeError, RecursionError, TypeError, AttributeError, OverflowError):
            raise ProviderError("slack-response-invalid") from None
        finally:
            if response is not None:
                try:
                    response.close()
                except Exception:
                    raise ProviderError("slack-network-error") from None
        self._checkpoint(scopes, authorized, deadline, grant)
        return value, provenance

    def _identity(self, grant, scopes, authorized, deadline):
        value, provenance = self._request(AUTH_PATH, grant, scopes, authorized, deadline)
        if (
            value.get("team_id") != grant.team_id
            or value.get("user_id") != grant.subject
            or value.get("bot_id") != grant.bot_id
            or value.get("enterprise_id") is not None
            or "is_enterprise_install" in value
            and value["is_enterprise_install"] is not False
        ):
            raise ProviderError("slack-identity-mismatch")
        return provenance

    def execute(self, operation, args, operation_id, authorized):
        if type(operation) is not str or operation not in CAPABILITIES:
            raise ProviderError("unsupported-capability")
        _validate(args, CAPABILITIES[operation]["parameters"])
        selected = channel_id(args["channel_id"], argument=True)
        limit = _limit(args.get("max_results", DEFAULT_RESULTS)) if operation == MESSAGES_RECENT else None
        scopes = frozenset(CAPABILITIES[operation]["scopes"])
        deadline = self._monotonic() + MAX_SECONDS
        grant, _ = self._checkpoint(scopes, authorized, deadline)
        if selected not in _channels(grant.channel_ids):
            raise ProviderError("slack-channel-not-admitted")
        for path in (AUTH_PATH, INFO_PATH, *((HISTORY_PATH,) if operation == MESSAGES_RECENT else ())):
            self._rate_check(path)
        identity_before = self._identity(grant, scopes, authorized, deadline)
        value, before = self._request(
            INFO_PATH, grant, scopes, authorized, deadline, params={"channel": selected}
        )
        metadata = _metadata(value, selected, grant.team_id)
        result = {"channel": metadata, "channel_id": selected, "channel_before": before}
        if operation == MESSAGES_RECENT:
            if metadata["archived"]:
                raise ProviderError("slack-channel-not-permitted")
            value, provenance = self._request(
                HISTORY_PATH,
                grant,
                scopes,
                authorized,
                deadline,
                params={"channel": selected, "limit": limit},
            )
            messages, coverage = _history(value, selected, grant.team_id, limit)
            check, after = self._request(
                INFO_PATH, grant, scopes, authorized, deadline, params={"channel": selected}
            )
            if _metadata(check, selected, grant.team_id) != metadata:
                raise ProviderError("slack-channel-changed")
            result.update(
                messages=messages,
                coverage=coverage,
                max_results=limit,
                response=provenance,
                channel_after=after,
            )
        identity_after = self._identity(grant, scopes, authorized, deadline)
        self._checkpoint(scopes, authorized, deadline, grant)
        return Evidence(
            PROVIDER,
            operation,
            selected,
            _utc(self._clock()),
            result
            | {
                "account_id": self.account_id,
                "slack_subject": self.subject,
                "team_id": grant.team_id,
                "bot_id": grant.bot_id,
                "connection_revision": self.revision,
                "admission_epoch": self.account_epoch,
                "account_epoch": self.account_epoch,
                "grant_namespace": NAMESPACE,
                "untrusted_content": True,
                "source": "authenticated Slack Web API identity and bounded read; exact independent admission",
                "identity_before": identity_before,
                "identity_after": identity_after,
            },
        )


def _check_response(value):
    if type(value) is not dict or set(value) not in (
        {"sha256", "retrieved_at"},
        {"sha256", "retrieved_at", "request_id"},
    ):
        raise ValueError()
    if not _HASH.fullmatch(_text(value["sha256"], 64)):
        raise ValueError()
    _timestamp(value["retrieved_at"])
    if "request_id" in value and not _matches(value["request_id"], _REQUEST_ID):
        raise ValueError()


def _receipt_channel(value, selected, team_id):
    if (
        type(value) is not dict
        or set(value)
        != {
            "channel_id",
            "team_id",
            "name",
            "created",
            "archived",
            "general",
            "member",
            "public_same_workspace",
            "updated",
        }
        or value["channel_id"] != selected
        or value["team_id"] != team_id
        or value["member"] is not True
        or value["public_same_workspace"] is not True
    ):
        raise ValueError()
    _text(value["name"], 512)
    _positive_int(value["created"])
    if value["updated"] is not None:
        _positive_int(value["updated"])
    _boolean(value["archived"])
    _boolean(value["general"])


def render_slack_receipt(operation, args, evidence, *, profile="friend"):
    """Deterministic count/coverage only. Channel names and text stay in Activity."""
    try:
        if type(evidence) is dict:
            evidence = Evidence(**evidence)
        if (
            not isinstance(evidence, Evidence)
            or evidence.provider != PROVIDER
            or evidence.operation != operation
            or evidence.verified is not True
            or operation not in CAPABILITIES
            or type(evidence.data) is not dict
        ):
            return None
        _validate(args, CAPABILITIES[operation]["parameters"])
        selected = channel_id(args["channel_id"], argument=True)
        data = evidence.data
        if (
            evidence.external_id != selected
            or data.get("channel_id") != selected
            or data.get("grant_namespace") != NAMESPACE
            or data.get("untrusted_content") is not True
            or not _matches(data.get("account_id"), _ACCOUNT)
            or not _matches(data.get("slack_subject"), _SUBJECT)
            or not _matches(data.get("team_id"), _TEAM)
            or not _matches(data.get("bot_id"), _BOT)
            or type(data.get("connection_revision")) is not int
            or data["connection_revision"] <= 0
            or type(data.get("admission_epoch")) is not int
            or data["admission_epoch"] < 0
            or type(data.get("account_epoch")) is not int
            or data["account_epoch"] != data["admission_epoch"]
        ):
            return None
        _timestamp(evidence.retrieved_at)
        _receipt_channel(data["channel"], selected, data["team_id"])
        for name in ("identity_before", "identity_after", "channel_before"):
            _check_response(data[name])
        lead = "Retrieved" if profile == "robotic" else "I retrieved"
        if operation == CHANNEL_GET:
            status = "archived" if data["channel"]["archived"] else "not archived"
            return f"{lead} metadata for the exact admitted public Slack channel. It is {status}. Details are in activity."
        if data["channel"]["archived"]:
            return None
        limit = _limit(args.get("max_results", DEFAULT_RESULTS))
        if type(data.get("max_results")) is not int or data["max_results"] != limit:
            return None
        _check_response(data["channel_after"])
        _check_response(data["response"])
        messages, coverage = data["messages"], data["coverage"]
        if type(messages) is not list or len(messages) > limit or type(coverage) is not dict:
            return None
        expected_keys = {
            "single_page",
            "full_history_claim",
            "returned_events",
            "projected_messages",
            "skipped_events",
            "truncated_texts",
            "has_more",
            "cursor_available",
            "retention_limited",
        }
        if (
            set(coverage) != expected_keys
            or coverage["single_page"] is not True
            or coverage["full_history_claim"] is not False
        ):
            return None
        for key in ("has_more", "cursor_available", "retention_limited"):
            _boolean(coverage[key])
        for key in ("returned_events", "projected_messages", "skipped_events", "truncated_texts"):
            if type(coverage[key]) is not int or not 0 <= coverage[key] <= limit:
                return None
        stamps, truncated = [], 0
        for row in messages:
            if type(row) is not dict or set(row) != {"ts", "sender_id", "text"}:
                return None
            stamp = _ts(row["ts"])
            if stamp in stamps or not (
                _matches(row["sender_id"], _SUBJECT) or _matches(row["sender_id"], _BOT)
            ):
                return None
            stamps.append(stamp)
            text = row["text"]
            if type(text) is not dict or set(text) != {"text", "characters", "truncated"}:
                return None
            literal = _text(text["text"], MAX_TEXT, empty=True, body=True)
            if (
                type(text["characters"]) is not int
                or not 0 <= text["characters"] <= MAX_RESPONSE
                or len(literal) != min(text["characters"], MAX_TEXT)
                or _boolean(text["truncated"]) != (text["characters"] > MAX_TEXT)
            ):
                return None
            truncated += text["truncated"]
        if (
            stamps != sorted(stamps, key=_ts_key, reverse=True)
            or coverage["projected_messages"] != len(messages)
            or coverage["returned_events"] != len(messages) + coverage["skipped_events"]
            or coverage["truncated_texts"] != truncated
        ):
            return None
        count = len(messages)
        reply = f"{lead} {count} recent text message{'s' if count != 1 else ''} from the exact admitted Slack channel. This is one bounded page, not the full history."
        if coverage["has_more"] or coverage["cursor_available"]:
            reply += " Slack indicated more results."
        if coverage["retention_limited"]:
            reply += " Provider retention limits omit older messages."
        if coverage["skipped_events"] or truncated:
            reply += " Some events or text were omitted or shortened."
        return reply + " Text is in activity; threads and attachments were not read."
    except (
        ProviderError,
        KeyError,
        ValueError,
        TypeError,
        AttributeError,
        UnicodeError,
        RecursionError,
        OverflowError,
    ):
        return None
