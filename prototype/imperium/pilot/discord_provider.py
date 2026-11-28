"""Exact Discord server-bot public-to-members channel reads. No gateway or sends."""

from dataclasses import dataclass, field
from datetime import datetime, timezone
from hashlib import sha256
import json
import math
import re
import threading
import time
import unicodedata

import requests

from .contracts import Evidence, ProviderError
from .google import _schema, _string, _validate, _unique_json_object, _reject_json_constant

PROVIDER = "discord"
NAMESPACE = "discord-read"
API = "https://discord.com/api/v10"
CHANNEL_GET = "discord.channel.get"
MESSAGES_LIST = "discord.messages.list"
VIEW_CHANNEL = "VIEW_CHANNEL"
READ_MESSAGE_HISTORY = "READ_MESSAGE_HISTORY"
MESSAGE_CONTENT = "MESSAGE_CONTENT"
SCOPES = frozenset({VIEW_CHANNEL, READ_MESSAGE_HISTORY, MESSAGE_CONTENT})
METADATA_SCOPES = frozenset({VIEW_CHANNEL})
MAX_CHANNELS = 20
MAX_RESULTS = 10
DEFAULT_RESULTS = 5
MAX_RESPONSE = 524288
MAX_SECONDS = 60.0
MAX_TEXT = 4000
PREVIEW = 1000
# These labels are local reviewed capabilities, not OAuth user scopes.
_VIEW, _HISTORY = 1 << 10, 1 << 16
_CHANNEL_READ_BITS = _VIEW | _HISTORY
# Only familiar ordinary guild-level member flags can coexist with a
# selected channel's exact read-only override. No admin/moderator grants.
_GUILD_ORDINARY = sum(
    1 << bit
    for bit in (
        0,
        6,
        9,
        10,
        11,
        12,
        14,
        15,
        16,
        18,
        20,
        21,
        25,
        26,
        31,
        32,
        35,
        36,
        37,
        38,
        39,
        42,
        45,
        46,
        49,
        50,
    )
)
_CONTENT_FLAGS = (1 << 18) | (1 << 19)
_SNOW = re.compile(r"[1-9][0-9]{16,19}\Z", re.ASCII)
_TOKEN = re.compile(r"[A-Za-z0-9_.-]{24,512}\Z", re.ASCII)
_ACCOUNT = re.compile(r"[A-Za-z0-9_-]{1,128}\Z", re.ASCII)
_BITS = re.compile(r"(?:0|[1-9][0-9]{0,19})\Z", re.ASCII)
_HASH = re.compile(r"[a-f0-9]{64}\Z", re.ASCII)
_CHANNEL_ARG = _string(20, pattern=r"^[1-9][0-9]{16,19}$")
_LIMIT = {"type": "integer", "minimum": 1, "maximum": MAX_RESULTS}
CAPABILITIES = {
    CHANNEL_GET: {
        "description": "Read metadata for one exact admitted Discord server text channel visible to all guild members.",
        "mutation": False,
        "scopes": sorted(METADATA_SCOPES),
        "parameters": _schema({"channel_id": _CHANNEL_ARG}, ["channel_id"]),
    },
    MESSAGES_LIST: {
        "description": "Read one bounded recent message page for an exact admitted public-to-members guild channel, only with provider-proven message-content entitlement.",
        "mutation": False,
        "scopes": sorted(SCOPES),
        "parameters": _schema({"channel_id": _CHANNEL_ARG, "max_results": _LIMIT}, ["channel_id"]),
    },
}


def snowflake(value, *, argument=False):
    if type(value) is not str or not _SNOW.fullmatch(value) or int(value) >= 2**64:
        raise ProviderError("invalid-arguments" if argument else "discord-response-invalid")
    return value


def admitted_channels(values):
    if type(values) is not tuple or not 1 <= len(values) <= MAX_CHANNELS:
        raise ProviderError("discord-admission-invalid")
    selected = frozenset(snowflake(value) for value in values)
    if len(selected) != len(values):
        raise ProviderError("discord-admission-invalid")
    return selected


def canonical_arguments(operation, args):
    if type(operation) is not str or operation not in CAPABILITIES:
        raise ProviderError("unsupported-capability")
    _validate(args, CAPABILITIES[operation]["parameters"])
    result = {"channel_id": snowflake(args["channel_id"], argument=True)}
    if operation == MESSAGES_LIST:
        count = args.get("max_results", DEFAULT_RESULTS)
        if type(count) is not int or not 1 <= count <= MAX_RESULTS:
            raise ProviderError("invalid-arguments")
        result["max_results"] = count
    return result


@dataclass(frozen=True)
class DiscordGrant:
    namespace: str
    account_id: str
    subject: str  # Bot user ID, not human identity.
    guild_id: str
    application_id: str
    owner_user_id: str
    revision: int
    account_epoch: int
    scopes: frozenset[str]
    channel_ids: tuple[str, ...]
    access_token: str = field(repr=False)
    expires_at: float = 0.0


def _text(value, limit, *, empty=False, multiline=False):
    if (
        type(value) is not str
        or len(value) > limit
        or not empty
        and not value.strip()
        or any(
            unicodedata.category(char).startswith("C")
            and char not in "\u200c\u200d"
            and not (multiline and char in "\n\r\t")
            for char in value
        )
    ):
        raise ProviderError("discord-response-invalid")
    return value


def _timestamp(value):
    value = _text(value, 64)
    try:
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if result.utcoffset() is None or "T" not in value:
            raise ValueError()
    except (ValueError, OverflowError):
        raise ProviderError("discord-response-invalid") from None
    return result


def _utc(value):
    try:
        if type(value) not in (int, float) or not math.isfinite(value):
            raise ValueError()
        return datetime.fromtimestamp(value, timezone.utc).isoformat()
    except (ValueError, OverflowError, OSError, TypeError):
        raise ProviderError("discord-clock-unavailable") from None


def _bits(value):
    if type(value) is not str or not _BITS.fullmatch(value) or int(value) >= 2**64:
        raise ProviderError("discord-permission-unverified")
    return int(value)


def _permissions(value):
    if type(value) is not dict or set(value) != {"permissions"}:
        raise ProviderError("discord-permission-unverified")
    return _bits(value["permissions"])


def _channel(value, selected, guild, messages):
    if (
        type(value) is not dict
        or snowflake(value.get("id")) != selected
        or snowflake(value.get("guild_id")) != guild
        or type(value.get("type")) is not int
        or value["type"] != 0
        or value.get("nsfw") is not False
        or "recipients" in value
        or "thread_metadata" in value
        or type(value.get("permission_overwrites")) is not list
        or len(value["permission_overwrites"]) > 200
    ):
        raise ProviderError("discord-channel-not-permitted")
    # @everyone proof is separate. Any role/member view-deny means this is
    # not universally readable within the guild under our conservative rule.
    seen = set()
    mask = _VIEW | (_HISTORY if messages else 0)
    for row in value["permission_overwrites"]:
        if type(row) is not dict or set(row) != {"id", "type", "allow", "deny"}:
            raise ProviderError("discord-permission-unverified")
        identifier = snowflake(row["id"])
        if identifier in seen or type(row["type"]) is not int or row["type"] not in (0, 1):
            raise ProviderError("discord-permission-unverified")
        seen.add(identifier)
        allow, deny = _bits(row["allow"]), _bits(row["deny"])
        if allow & deny or deny & mask:
            raise ProviderError("discord-channel-not-permitted")
    parent = value.get("parent_id")
    if parent is not None:
        parent = snowflake(parent)
        if parent == selected:
            raise ProviderError("discord-channel-not-permitted")
    name = _text(value.get("name"), 100)
    topic = value.get("topic")
    if topic is not None:
        topic = _text(topic, 1024, empty=True, multiline=True)
    return {
        "channel_id": selected,
        "guild_id": guild,
        "name": name,
        "topic": topic,
        "parent_id": parent,
        "type": "guild-text",
        "nsfw": False,
        "public_to_guild_members": True,
    }, tuple(
        sorted((row["id"], row["type"], row["allow"], row["deny"]) for row in value["permission_overwrites"])
    )


def _page(value, selected, guild, limit):
    if type(value) is not list or len(value) > limit:
        raise ProviderError("discord-response-invalid")
    rows, seen, previous, previous_time = [], set(), None, None
    skipped = empty = truncated = 0
    for row in value:
        if type(row) is not dict or snowflake(row.get("channel_id")) != selected:
            raise ProviderError("discord-message-channel-mismatch")
        if "guild_id" in row and snowflake(row["guild_id"]) != guild:
            raise ProviderError("discord-message-channel-mismatch")
        identifier = snowflake(row.get("id"))
        order = int(identifier)
        if identifier in seen or previous is not None and order >= previous:
            raise ProviderError("discord-response-invalid")
        previous = order
        seen.add(identifier)
        timestamp = _timestamp(row.get("timestamp"))
        if previous_time is not None and timestamp > previous_time:
            raise ProviderError("discord-response-invalid")
        previous_time = timestamp
        kind = row.get("type")
        if type(kind) is not int or not 0 <= kind <= 255:
            raise ProviderError("discord-response-invalid")
        # Drop system/action events, webhooks, forwarded snapshots, bots;
        # never traverse nested references, mentions, attachment URLs.
        author = row.get("author")
        if type(author) is not dict:
            raise ProviderError("discord-response-invalid")
        snowflake(author.get("id"))
        if any(key in author and type(author[key]) is not bool for key in ("bot", "system")):
            raise ProviderError("discord-response-invalid")
        if (
            kind not in (0, 19)
            or author.get("bot") is True
            or author.get("system") is True
            or "webhook_id" in row
            or "message_snapshots" in row
        ):
            skipped += 1
            continue
        content = _text(row.get("content"), MAX_TEXT, empty=True, multiline=True)
        # Empty might be redacted or genuinely empty, never claim no message content existed.
        empty += int(not content)
        truncated += int(len(content) > PREVIEW)
        rows.append(
            {
                "message_id": identifier,
                "channel_id": selected,
                "timestamp": timestamp.isoformat(),
                "content": {
                    "text": content[:PREVIEW],
                    "characters": len(content),
                    "truncated": len(content) > PREVIEW,
                    "empty_or_unavailable": not content,
                },
            }
        )
    return rows, {
        "scope": "one-recent-page",
        "returned_events": len(value),
        "projected_messages": len(rows),
        "skipped_events": skipped,
        "empty_or_unavailable": empty,
        "truncated_texts": truncated,
        "full_history_claim": False,
        "content_complete_claim": False,
        "pagination_followed": False,
    }


class DiscordRateGate:
    """Process-local observed provider cooldown, never sleep/retry or bypass."""

    def __init__(self):
        self._lock = threading.Lock()
        self._until = {}
        self._fallback = 0.0

    def check(self, key, now):
        with self._lock:
            self._until = {item: expiry for item, expiry in self._until.items() if expiry > now}
            if max(self._fallback, self._until.get(key, 0.0)) > now:
                raise ProviderError("discord-rate-limited")

    def defer(self, key, header, now):
        seconds = math.inf
        if type(header) is str and re.fullmatch(r"[0-9]{1,12}(?:\.[0-9]{1,6})?", header.strip(), re.ASCII):
            seconds = max(0.001, float(header.strip()))
        with self._lock:
            if key not in self._until and len(self._until) >= 256:
                self._fallback = max(self._fallback, now + seconds)
            else:
                self._until[key] = max(self._until.get(key, 0.0), now + seconds)


_RATE_GATE = DiscordRateGate()


class DiscordReadConnector:
    """Exact fresh bot, app, public guild channel and read-entitlement checks."""

    def __init__(
        self,
        account_id,
        subject,
        guild_id,
        application_id,
        owner_user_id,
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
            or type(revision) is not int
            or revision <= 0
            or type(account_epoch) is not int
            or account_epoch < 0
            or not all(callable(item) for item in (load_grant, clock, monotonic))
        ):
            raise ProviderError("discord-connection-invalid")
        self.account_id, self.subject, self.guild_id, self.application_id, self.owner_user_id = (
            account_id,
            snowflake(subject),
            snowflake(guild_id),
            snowflake(application_id),
            snowflake(owner_user_id),
        )
        if self.owner_user_id in (self.subject, self.guild_id, self.application_id) or self.guild_id in (
            self.subject,
            self.application_id,
        ):
            raise ProviderError("discord-connection-invalid")
        self.revision, self.account_epoch = revision, account_epoch
        self._load_grant, self._clock, self._monotonic = load_grant, clock, monotonic
        self._rate_gate = _RATE_GATE if rate_gate is None else rate_gate
        if type(self._rate_gate) is not DiscordRateGate:
            raise ProviderError("discord-connection-invalid")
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
            raise ProviderError("discord-read-deadline")
        return remaining

    def _checkpoint(self, selected, scopes, authorized, deadline, expected=None):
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
            raise ProviderError("discord-connection-unavailable") from None
        if (
            type(grant) is not DiscordGrant
            or grant.namespace != NAMESPACE
            or (grant.account_id, grant.subject, grant.guild_id, grant.application_id, grant.owner_user_id)
            != (self.account_id, self.subject, self.guild_id, self.application_id, self.owner_user_id)
            or type(grant.revision) is not int
            or grant.revision != self.revision
            or type(grant.account_epoch) is not int
            or grant.account_epoch != self.account_epoch
            or expected is not None
            and grant != expected
            or type(grant.scopes) is not frozenset
            or grant.scopes not in (METADATA_SCOPES, SCOPES)
            or not scopes <= grant.scopes
        ):
            raise ProviderError("discord-connection-changed")
        if selected in (
            self.subject,
            self.guild_id,
            self.application_id,
            self.owner_user_id,
        ) or selected not in admitted_channels(grant.channel_ids):
            raise ProviderError("discord-channel-not-admitted")
        now = self._clock()
        if (
            type(grant.access_token) is not str
            or not _TOKEN.fullmatch(grant.access_token)
            or type(now) not in (int, float)
            or not math.isfinite(now)
            or type(grant.expires_at) not in (int, float)
            or not math.isfinite(grant.expires_at)
            or not now < grant.expires_at <= 253402300799
        ):
            raise ProviderError("discord-reconnect-required")
        if not allowed():
            raise ProviderError("permission-revoked")
        return grant, self._remaining(deadline)

    def _get(self, kind, selected, grant, scopes, authorized, deadline, *, limit=None, _setup_only=False):
        _, remaining = self._checkpoint(selected, scopes, authorized, deadline, grant)
        prefix = "/channels/" + snowflake(selected)
        params = None
        paths = {
            "user": "/users/@me",
            "app": "/applications/@me",
            "owner-membership": "/guilds/" + self.guild_id + "/members/" + self.owner_user_id,
            "owner-guild-permission": "/guilds/"
            + self.guild_id
            + "/permissions/member/"
            + self.owner_user_id,
            "guild-permission": "/guilds/" + self.guild_id + "/permissions/member/" + self.subject,
            "public-permission": prefix + "/permissions/role/" + self.guild_id,
            "bot-permission": prefix + "/permissions/member/" + self.subject,
            "channel": prefix,
            "messages": prefix + "/messages",
        }
        if (
            kind not in paths
            or (kind == "messages") != (limit is not None)
            or kind == "owner-guild-permission"
            and _setup_only is not True
        ):
            raise ProviderError("discord-request-invalid")
        if kind == "messages":
            if scopes != SCOPES or type(limit) is not int or not 1 <= limit <= MAX_RESULTS:
                raise ProviderError("discord-request-invalid")
            params = {"limit": str(limit)}
        if kind in ("public-permission", "bot-permission"):
            params = {"implicit": "false"}
        key = (self.application_id, self.subject)
        self._rate_gate.check(key, self._monotonic())
        response = None
        try:
            if isinstance(self._session, requests.Session):
                self._session.cookies.clear()
            response = self._session.request(
                "GET",
                API + paths[kind],
                params=params,
                headers={
                    "Authorization": "Bot " + grant.access_token,
                    "Accept": "application/json",
                    "Accept-Encoding": "identity",
                    "User-Agent": "DiscordBot (https://github.com/Saket0626/imperium, 0.1)",
                },
                timeout=(min(5.0, remaining), min(12.0, remaining)),
                allow_redirects=False,
                stream=True,
            )
            status = response.status_code
            if status == 429:
                self._rate_gate.defer(key, response.headers.get("Retry-After"), self._monotonic())
                raise ProviderError("discord-rate-limited")
            if response.headers.get("X-RateLimit-Remaining") == "0":
                self._rate_gate.defer(key, response.headers.get("X-RateLimit-Reset-After"), self._monotonic())
            if type(status) is not int or status != 200:
                raise ProviderError(
                    {
                        401: "discord-reconnect-required",
                        403: "discord-access-denied",
                        404: "discord-resource-unavailable",
                    }.get(status, "discord-http-error")
                )
            if response.headers.get("Content-Type", "").split(";", 1)[
                0
            ].strip().lower() != "application/json" or response.headers.get("Content-Encoding") not in (
                None,
                "identity",
            ):
                raise ProviderError("discord-response-invalid")
            chunks, size = [], 0
            for chunk in response.iter_content(16384):
                self._remaining(deadline)
                if type(chunk) is not bytes:
                    raise ProviderError("discord-response-invalid")
                size += len(chunk)
                if size > MAX_RESPONSE:
                    raise ProviderError("discord-response-limit")
                chunks.append(chunk)
            raw = b"".join(chunks)
            value = json.loads(
                raw.decode("utf-8"),
                object_pairs_hook=_unique_json_object,
                parse_constant=_reject_json_constant,
            )
            if type(value) is not (list if kind == "messages" else dict):
                raise ProviderError("discord-response-invalid")
            proof = {"sha256": sha256(raw).hexdigest(), "retrieved_at": _utc(self._clock())}
        except requests.RequestException:
            raise ProviderError("discord-network-error") from None
        except (ValueError, TypeError, AttributeError, UnicodeError, RecursionError, OverflowError):
            raise ProviderError("discord-response-invalid") from None
        finally:
            if response is not None:
                try:
                    response.close()
                except Exception:
                    pass
        self._checkpoint(selected, scopes, authorized, deadline, grant)
        return value, proof

    def _verify(self, selected, grant, scopes, authorized, deadline, *, _setup_public_key=None):
        proofs = {}
        messages = scopes == SCOPES
        setup = _setup_public_key is not None

        def read(kind):
            value, proofs[kind] = self._get(
                kind, selected, grant, scopes, authorized, deadline, _setup_only=setup
            )
            return value

        user = read("user")
        if snowflake(user.get("id")) != self.subject or user.get("bot") is not True:
            raise ProviderError("discord-bot-identity-mismatch")
        app = read("app")
        flags = app.get("flags")
        if (
            snowflake(app.get("id")) != self.application_id
            or type(flags) is not int
            or not 0 <= flags < 2**64
        ):
            raise ProviderError("discord-application-identity-mismatch")
        if "bot" in app and (
            type(app["bot"]) is not dict
            or snowflake(app["bot"].get("id")) != self.subject
            or app["bot"].get("bot") is not True
        ):
            raise ProviderError("discord-bot-identity-mismatch")
        if setup and (
            type(_setup_public_key) is not str
            or not re.fullmatch(r"[a-f0-9]{64}", _setup_public_key)
            or app.get("verify_key") != _setup_public_key
        ):
            raise ProviderError("discord-setup-app-key-mismatch")
        content_flags = flags & _CONTENT_FLAGS
        if messages and not content_flags:
            raise ProviderError("discord-message-content-unverified")
        member = read("owner-membership")
        human = member.get("user")
        if (
            type(human) is not dict
            or snowflake(human.get("id")) != self.owner_user_id
            or human.get("bot", False) is not False
            or member.get("pending", False) is not False
        ):
            raise ProviderError("discord-owner-membership-unverified")
        owner_bits = None
        if setup:
            owner_bits = _permissions(read("owner-guild-permission"))
            if not owner_bits & ((1 << 5) | (1 << 3)):
                raise ProviderError("discord-setup-guild-admin-unverified")
        guild_bits = _permissions(read("guild-permission"))
        if guild_bits & ~_GUILD_ORDINARY:
            raise ProviderError("discord-elevated-permission-refused")
        required = _VIEW | (_HISTORY if messages else 0)
        everyone_bits = _permissions(read("public-permission"))
        if everyone_bits & required != required or everyone_bits & (1 << 3):
            raise ProviderError("discord-channel-not-permitted")
        bot_bits = _permissions(read("bot-permission"))
        if bot_bits & required != required or bot_bits & ~_CHANNEL_READ_BITS:
            raise ProviderError("discord-channel-not-read-only")
        metadata, overwrites = _channel(read("channel"), selected, self.guild_id, messages)
        signal = {
            "guild_permissions": str(guild_bits),
            "everyone_permissions": str(everyone_bits),
            "bot_channel_permissions": str(bot_bits),
            "message_content_flags": content_flags,
        }
        if setup:
            signal["owner_guild_permissions"] = str(owner_bits)
        return metadata, overwrites, signal, proofs

    def execute(self, operation, args, operation_id, authorized=lambda: True):
        selected_args = canonical_arguments(operation, args)
        selected = selected_args["channel_id"]
        scopes = SCOPES if operation == MESSAGES_LIST else METADATA_SCOPES
        deadline = self._monotonic() + MAX_SECONDS
        grant, _ = self._checkpoint(selected, scopes, authorized, deadline)
        metadata, overwrites, signal, before = self._verify(selected, grant, scopes, authorized, deadline)
        result = {
            "channel": metadata,
            "channel_id": selected,
            "permission_observation": signal,
            "proof_before": before,
        }
        if operation == MESSAGES_LIST:
            limit = selected_args["max_results"]
            value, proof = self._get("messages", selected, grant, scopes, authorized, deadline, limit=limit)
            rows, coverage = _page(value, selected, self.guild_id, limit)
            result.update(messages=rows, coverage=coverage, max_results=limit, proof_page=proof)
        after_metadata, after_overwrites, after_signal, after = self._verify(
            selected, grant, scopes, authorized, deadline
        )
        if (metadata, overwrites, signal) != (after_metadata, after_overwrites, after_signal):
            raise ProviderError("discord-channel-or-permissions-changed")
        self._checkpoint(selected, scopes, authorized, deadline, grant)
        return Evidence(
            PROVIDER,
            operation,
            selected,
            _utc(self._clock()),
            result
            | {
                "account_id": self.account_id,
                "discord_subject": self.subject,
                "guild_id": self.guild_id,
                "application_id": self.application_id,
                "owner_user_id": self.owner_user_id,
                "grant_namespace": NAMESPACE,
                "connection_revision": self.revision,
                "admission_epoch": self.account_epoch,
                "account_epoch": self.account_epoch,
                "proof_after": after,
                "untrusted_content": True,
                "source": "Discord fixed authenticated bot REST reads; exact local guild/channel admission",
            },
        )


def _proof(value):
    if (
        type(value) is not dict
        or set(value) != {"sha256", "retrieved_at"}
        or type(value["sha256"]) is not str
        or not _HASH.fullmatch(value["sha256"])
    ):
        raise ProviderError("discord-receipt-invalid")
    _timestamp(value["retrieved_at"])


def receipt_counts(operation, args, data):
    """Validate exact projection rather than trusting model content or receipt claims."""
    selected = canonical_arguments(operation, args)
    channel = selected["channel_id"]
    guild = snowflake(data["guild_id"])
    subject, app, owner = (
        snowflake(data[name]) for name in ("discord_subject", "application_id", "owner_user_id")
    )
    if owner in (guild, subject, app) or guild in (subject, app) or channel in (owner, guild, subject, app):
        raise ProviderError("discord-receipt-invalid")
    expected = {
        "channel",
        "channel_id",
        "permission_observation",
        "proof_before",
        "account_id",
        "discord_subject",
        "guild_id",
        "application_id",
        "owner_user_id",
        "grant_namespace",
        "connection_revision",
        "admission_epoch",
        "account_epoch",
        "proof_after",
        "untrusted_content",
        "source",
    }
    if operation == MESSAGES_LIST:
        expected |= {"messages", "coverage", "max_results", "proof_page"}
    if "task_epoch" in data:
        if type(data["task_epoch"]) is not int or data["task_epoch"] < 0:
            raise ProviderError("discord-receipt-invalid")
        expected.add("task_epoch")
    if (
        set(data) != expected
        or data["source"] != "Discord fixed authenticated bot REST reads; exact local guild/channel admission"
    ):
        raise ProviderError("discord-receipt-invalid")
    if (
        data["channel_id"] != channel
        or data["grant_namespace"] != NAMESPACE
        or data["untrusted_content"] is not True
        or type(data["account_id"]) is not str
        or not _ACCOUNT.fullmatch(data["account_id"])
        or type(data["connection_revision"]) is not int
        or data["connection_revision"] <= 0
        or type(data["admission_epoch"]) is not int
        or data["admission_epoch"] < 0
        or type(data["account_epoch"]) is not int
        or data["account_epoch"] != data["admission_epoch"]
    ):
        raise ProviderError("discord-receipt-invalid")
    meta = data["channel"]
    if (
        type(meta) is not dict
        or set(meta)
        != {"channel_id", "guild_id", "name", "topic", "parent_id", "type", "nsfw", "public_to_guild_members"}
        or meta["channel_id"] != channel
        or meta["guild_id"] != guild
        or meta["type"] != "guild-text"
        or meta["nsfw"] is not False
        or meta["public_to_guild_members"] is not True
    ):
        raise ProviderError("discord-receipt-invalid")
    _text(meta["name"], 100)
    if meta["topic"] is not None:
        _text(meta["topic"], 1024, empty=True, multiline=True)
    if meta["parent_id"] is not None:
        if snowflake(meta["parent_id"]) == channel:
            raise ProviderError("discord-receipt-invalid")
    signal = data["permission_observation"]
    if type(signal) is not dict or set(signal) != {
        "guild_permissions",
        "everyone_permissions",
        "bot_channel_permissions",
        "message_content_flags",
    }:
        raise ProviderError("discord-receipt-invalid")
    required = _VIEW | (_HISTORY if operation == MESSAGES_LIST else 0)
    everyone, bot, guild_bits, flags = (
        _bits(signal["everyone_permissions"]),
        _bits(signal["bot_channel_permissions"]),
        _bits(signal["guild_permissions"]),
        signal["message_content_flags"],
    )
    if (
        guild_bits & ~_GUILD_ORDINARY
        or everyone & required != required
        or everyone & (1 << 3)
        or bot & required != required
        or bot & ~_CHANNEL_READ_BITS
        or type(flags) is not int
        or flags & ~_CONTENT_FLAGS
        or operation == MESSAGES_LIST
        and not flags
    ):
        raise ProviderError("discord-receipt-invalid")
    for name in ("proof_before", "proof_after"):
        proofs = data[name]
        if type(proofs) is not dict or set(proofs) != {
            "user",
            "app",
            "owner-membership",
            "guild-permission",
            "public-permission",
            "bot-permission",
            "channel",
        }:
            raise ProviderError("discord-receipt-invalid")
        for proof in proofs.values():
            _proof(proof)
    if operation == CHANNEL_GET:
        if any(name in data for name in ("messages", "coverage", "max_results", "proof_page")):
            raise ProviderError("discord-receipt-invalid")
        return 0, 0, 0
    _proof(data["proof_page"])
    limit = selected["max_results"]
    if type(data["max_results"]) is not int or data["max_results"] != limit:
        raise ProviderError("discord-receipt-invalid")
    rows, cov = data["messages"], data["coverage"]
    if type(rows) is not list or len(rows) > limit or type(cov) is not dict:
        raise ProviderError("discord-receipt-invalid")
    empty = truncated = 0
    previous = None
    previous_time = None
    for row in rows:
        if (
            type(row) is not dict
            or set(row) != {"message_id", "channel_id", "timestamp", "content"}
            or row["channel_id"] != channel
        ):
            raise ProviderError("discord-receipt-invalid")
        order = int(snowflake(row["message_id"]))
        if previous is not None and order >= previous:
            raise ProviderError("discord-receipt-invalid")
        previous = order
        timestamp = _timestamp(row["timestamp"])
        if previous_time is not None and timestamp > previous_time:
            raise ProviderError("discord-receipt-invalid")
        previous_time = timestamp
        part = row["content"]
        if type(part) is not dict or set(part) != {"text", "characters", "truncated", "empty_or_unavailable"}:
            raise ProviderError("discord-receipt-invalid")
        text = _text(part["text"], PREVIEW, empty=True, multiline=True)
        count = part["characters"]
        if (
            type(count) is not int
            or not 0 <= count <= MAX_TEXT
            or len(text) != min(count, PREVIEW)
            or part["truncated"] is not (count > PREVIEW)
            or part["empty_or_unavailable"] is not (count == 0)
        ):
            raise ProviderError("discord-receipt-invalid")
        empty += int(count == 0)
        truncated += int(count > PREVIEW)
    if (
        set(cov)
        != {
            "scope",
            "returned_events",
            "projected_messages",
            "skipped_events",
            "empty_or_unavailable",
            "truncated_texts",
            "full_history_claim",
            "content_complete_claim",
            "pagination_followed",
        }
        or cov["scope"] != "one-recent-page"
        or any(
            type(cov[name]) is not int
            for name in (
                "returned_events",
                "projected_messages",
                "skipped_events",
                "empty_or_unavailable",
                "truncated_texts",
            )
        )
        or cov["projected_messages"] != len(rows)
        or not len(rows) <= cov["returned_events"] <= limit
        or cov["skipped_events"] != cov["returned_events"] - len(rows)
        or cov["empty_or_unavailable"] != empty
        or cov["truncated_texts"] != truncated
        or any(
            cov[name] is not False
            for name in ("full_history_claim", "content_complete_claim", "pagination_followed")
        )
    ):
        raise ProviderError("discord-receipt-invalid")
    return len(rows), empty, cov["skipped_events"]


def render_discord_receipt(operation, args, evidence, *, profile="friend"):
    try:
        if type(evidence) is dict:
            if set(evidence) != {"provider", "operation", "external_id", "retrieved_at", "data", "verified"}:
                return None
            evidence = Evidence(**evidence)
        selected = canonical_arguments(operation, args)
        if not (
            type(evidence) is Evidence
            and evidence.verified is True
            and evidence.provider == PROVIDER
            and evidence.operation == operation
            and evidence.external_id == selected["channel_id"]
        ):
            return None
        _timestamp(evidence.retrieved_at)
        total, empty, skipped = receipt_counts(operation, selected, evidence.data)
        lead = "Retrieved" if profile == "robotic" else "I retrieved"
        if operation == CHANNEL_GET:
            return f"{lead} metadata for the exact Discord text channel. Details are in activity."
        return (
            f"{lead} {total} recent Discord text message{'s' if total != 1 else ''} from one page. "
            + (f"{empty} had empty or unavailable text. " if empty else "")
            + (f"{skipped} other events were omitted. " if skipped else "")
            + ("Some text was shortened. " if evidence.data["coverage"]["truncated_texts"] else "")
            + "This is not the full channel history. Details are in activity."
        )
    except (ProviderError, ValueError, TypeError, KeyError, AttributeError, OverflowError):
        return None
