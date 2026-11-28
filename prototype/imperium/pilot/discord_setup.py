"""Trusted host-only Discord read admission, pending an approved signed relay.

This deliberately has no live CLI/receiver, setup-server registration, OAuth,
credential paste, browser launch or public ingress. A future authenticated
owner host may pass exact provider-signed bytes into the in-memory attempt.
"""

from contextlib import contextmanager
from dataclasses import dataclass
from hashlib import sha256
import hmac
import json
import math
import os
from pathlib import Path
import re
import secrets
import threading
import time

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from ..discord_install import verified_user_installation
from . import discord_provider as discord
from .contracts import ProviderError
from .discord_connection import DiscordConnectionStore
from .google import _unique_json_object, _reject_json_constant

MAX_SETUP_SECONDS = 600
MAX_CHALLENGE_SECONDS = 300
MAX_REVIEW_SECONDS = 180
MAX_SETUP_CHANNELS = 3
MAX_ATTEMPTS = 8
MAX_ADMISSION_SECONDS = 7 * 86400
_TOKEN_REF = re.compile(r"VANCE_DISCORD_[A-Z0-9_]*BOT_TOKEN\Z", re.ASCII)
_KEY_REF = re.compile(r"VANCE_DISCORD_[A-Z0-9_]*ENCRYPTION_KEY\Z", re.ASCII)
_PUBLIC_KEY = re.compile(r"[a-f0-9]{64}\Z", re.ASCII)
_HASH = re.compile(r"[a-f0-9]{64}\Z", re.ASCII)
_ADMIN = (1 << 3) | (1 << 5)


def _fault(code):
    return ProviderError("discord-setup-" + code)


def _clock_value(clock):
    value = clock()
    if type(value) not in (int, float) or not math.isfinite(value):
        raise _fault("clock-unavailable")
    return value


def _digest(value):
    return sha256(
        json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


@dataclass(frozen=True)
class DiscordSetupProfile:
    application_id: str
    bot_user_id: str
    guild_id: str
    owner_user_id: str
    command_id: str
    setup_channel_id: str
    public_key: str
    bot_token_env: str
    encryption_key_env: str

    def __post_init__(self):
        for value in (
            self.application_id,
            self.bot_user_id,
            self.guild_id,
            self.owner_user_id,
            self.command_id,
            self.setup_channel_id,
        ):
            discord.snowflake(value)
        if (
            self.owner_user_id
            in (self.application_id, self.bot_user_id, self.guild_id, self.command_id, self.setup_channel_id)
            or self.guild_id
            in (self.application_id, self.bot_user_id, self.command_id, self.setup_channel_id)
            or self.setup_channel_id in (self.application_id, self.bot_user_id, self.command_id)
            or self.command_id in (self.application_id, self.bot_user_id)
            or type(self.public_key) is not str
            or not _PUBLIC_KEY.fullmatch(self.public_key)
            or type(self.bot_token_env) is not str
            or len(self.bot_token_env) > 102
            or not _TOKEN_REF.fullmatch(self.bot_token_env)
            or type(self.encryption_key_env) is not str
            or len(self.encryption_key_env) > 102
            or not _KEY_REF.fullmatch(self.encryption_key_env)
        ):
            raise _fault("profile-invalid")

    @classmethod
    def from_config(cls, config):
        try:
            raw = config["discord"]
            if (
                type(raw) is not dict
                or raw.get("enabled") is not True
                or any(
                    key in raw for key in ("token", "access_token", "bot_token", "secret", "encryption_key")
                )
            ):
                raise ValueError()
            own = cls(**{name: raw[name] for name in cls.__dataclass_fields__})
            # Public names only: do not inspect any peer credential value.
            for name, peer in config.items():
                if (
                    name != "discord"
                    and type(peer) is dict
                    and any(
                        value in (own.bot_token_env, own.encryption_key_env)
                        for key, value in peer.items()
                        if key.endswith("_env") and type(value) is str
                    )
                ):
                    raise ValueError()
            operations = raw.get("operations")
            if (
                type(operations) is not list
                or not operations
                or any(type(item) is not str for item in operations)
                or len(set(operations)) != len(operations)
                or not set(operations) <= set(discord.CAPABILITIES)
            ):
                raise ValueError()
            return own
        except (ValueError, TypeError, KeyError, ProviderError):
            raise _fault("configuration-unavailable") from None


@dataclass(frozen=True)
class ContentPolicyBinding:
    """Exact host-review target; no provider/platform policy proof is invented.

    A future independent policy authority must verify this complete binding
    against actual approved app functionality, consent and retention controls.
    There is intentionally no default or entry point that can assert success.
    """

    account_id: str
    application_id: str
    bot_user_id: str
    guild_id: str
    owner_user_id: str
    channel_ids: tuple[str, ...]
    requested_scopes: tuple[str, ...]
    expires_at: float


class DiscordAdmissionSession:
    """One bounded in-memory signed challenge and reviewed protected CAS."""

    def __init__(
        self,
        store,
        manager,
        account_id,
        profile,
        channel_ids,
        *,
        content=False,
        content_policy_verified=None,
        admission_seconds=86400,
        replace_existing=False,
        session=None,
        clock=time.time,
        monotonic=time.monotonic,
        rate_gate=None,
    ):
        if (
            type(profile) is not DiscordSetupProfile
            or not isinstance(manager, DiscordConnectionStore)
            or type(channel_ids) not in (list, tuple)
            or not 1 <= len(channel_ids) <= MAX_SETUP_CHANNELS
            or type(content) is not bool
            or type(replace_existing) is not bool
            or type(admission_seconds) is not int
            or not 300 <= admission_seconds <= MAX_ADMISSION_SECONDS
        ):
            raise _fault("selection-invalid")
        selected = tuple(sorted(discord.admitted_channels(tuple(channel_ids))))
        if profile.setup_channel_id not in selected or set(selected).intersection(
            {
                profile.application_id,
                profile.bot_user_id,
                profile.guild_id,
                profile.owner_user_id,
                profile.command_id,
            }
        ):
            raise _fault("selection-invalid")
        self._store, self._manager, self._account, self._profile = store, manager, account_id, profile
        self._selected, self._scopes = selected, discord.SCOPES if content else discord.METADATA_SCOPES
        self._clock, self._monotonic = clock, monotonic
        self._session, self._rate_gate = session, rate_gate
        self._lock = threading.RLock()
        self._state = "new"
        self._deadline = _clock_value(monotonic) + MAX_SETUP_SECONDS
        self._expires_at = _clock_value(clock) + admission_seconds
        self._policy = content_policy_verified
        self._binding = ContentPolicyBinding(
            account_id,
            profile.application_id,
            profile.bot_user_id,
            profile.guild_id,
            profile.owner_user_id,
            selected,
            tuple(sorted(self._scopes)),
            self._expires_at,
        )
        self._challenge = None
        self._proof_digest = None
        self._token = None
        self._review = None
        self._confirm_deadline = None
        self._attempts = 0
        self._owner_epoch, self._admission, self._revision = self._snapshot()
        if self._revision > 0 and not replace_existing:
            raise _fault("explicit-replacement-required")
        prior = manager.load(account_id)
        if prior is not None and (
            prior.subject,
            prior.guild_id,
            prior.application_id,
            prior.owner_user_id,
        ) != (profile.bot_user_id, profile.guild_id, profile.application_id, profile.owner_user_id):
            raise _fault("prior-identity-mismatch")
        self._check()

    def _snapshot(self):
        try:
            account = self._store.account(self._account)
            epoch = self._store.read_admission_epoch(discord.NAMESPACE, self._account)
            revision = self._manager.revision(self._account)
            if (
                not account["enabled"]
                or not account["provisioned"]
                or account.get("sms_provider") == "local"
                or any(type(value) is not int or value < 0 for value in (account["epoch"], epoch, revision))
            ):
                raise ValueError()
            return account["epoch"], epoch, revision
        except Exception:
            raise _fault("owner-unavailable") from None

    def _check(self):
        if self._state in ("closed", "published"):
            raise _fault("closed")
        if _clock_value(self._monotonic) >= self._deadline or _clock_value(self._clock) >= self._expires_at:
            raise _fault("expired")
        if self._confirm_deadline is not None and _clock_value(self._monotonic) >= self._confirm_deadline:
            raise _fault("review-changed-or-expired")
        if self._snapshot() != (self._owner_epoch, self._admission, self._revision):
            raise _fault("owner-or-grant-changed")
        if self._token is not None and os.environ.get(self._profile.bot_token_env) != self._token:
            raise _fault("bot-credential-changed")
        if self._scopes == discord.SCOPES:
            try:
                approved = callable(self._policy) and self._policy(self._binding) is True
            except Exception:
                approved = False
            if not approved:
                raise _fault("content-policy-unverified")

    def close(self):
        with self._lock:
            self._state = "closed"
            self._challenge = self._proof_digest = self._token = self._review = self._confirm_deadline = None

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def begin(self):
        with self._lock:
            if self._state != "new":
                raise _fault("not-new")
            try:
                self._check()
                code = secrets.token_urlsafe(32)
                issued = _clock_value(self._clock)
                self._challenge = (code, issued, _clock_value(self._monotonic) + MAX_CHALLENGE_SECONDS)
                self._state = "awaiting-signed-owner"
                return {
                    "setup_code": code,
                    "application_id": self._profile.application_id,
                    "command_id": self._profile.command_id,
                    "guild_id": self._profile.guild_id,
                    "channel_id": self._profile.setup_channel_id,
                    "owner_user_id": self._profile.owner_user_id,
                    "expires_in_seconds": MAX_CHALLENGE_SECONDS,
                    "trusted_signed_relay_required": True,
                }
            except BaseException:
                self.close()
                raise

    def accept_signed_interaction(self, body, *, timestamp, signature):
        """Only exact raw signed Discord bytes can satisfy this challenge.

        The historical user installation verifier proves the user-install
        owner/actor and exact command/code. Additional guild-side constraints
        establish current guild-admin action and guild installation; the bot
        REST app public key and current permissions are rechecked before grant.
        """
        with self._lock:
            if self._state != "awaiting-signed-owner" or self._challenge is None:
                return False
            try:
                self._check()
                code, issued, until = self._challenge
                now = _clock_value(self._clock)
                self._attempts += 1
                if self._attempts > MAX_ATTEMPTS or _clock_value(self._monotonic) >= until:
                    raise _fault("challenge-expired")
                if (
                    type(timestamp) is not str
                    or not re.fullmatch(r"[0-9]{1,12}", timestamp)
                    or not issued - 5 <= int(timestamp) <= now + 5
                ):
                    return False
                key = Ed25519PublicKey.from_public_bytes(bytes.fromhex(self._profile.public_key))

                def verify(message, sign):
                    try:
                        key.verify(sign, message)
                        return True
                    except (InvalidSignature, ValueError, TypeError):
                        return False

                if not verified_user_installation(
                    body,
                    timestamp=timestamp,
                    signature=signature,
                    application_id=self._profile.application_id,
                    expected_user_id=self._profile.owner_user_id,
                    command_id=self._profile.command_id,
                    verify_signature=verify,
                    now=now,
                    setup_code=code,
                ):
                    return False
                payload = json.loads(
                    body.decode("utf-8"),
                    object_pairs_hook=_unique_json_object,
                    parse_constant=_reject_json_constant,
                )
                if (
                    type(payload.get("context")) is not int
                    or payload["context"] != 0
                    or payload.get("guild_id") != self._profile.guild_id
                    or payload.get("channel_id") != self._profile.setup_channel_id
                    or payload.get("authorizing_integration_owners")
                    != {"0": self._profile.guild_id, "1": self._profile.owner_user_id}
                    or type(payload.get("data")) is not dict
                    or type(payload["data"].get("type")) is not int
                    or payload["data"]["type"] != 1
                    or (
                        "guild_id" in payload["data"]
                        and payload["data"]["guild_id"] != self._profile.guild_id
                    )
                ):
                    return False
                discord.snowflake(payload.get("id"))
                member = payload.get("member")
                if (
                    type(member) is not dict
                    or type(member.get("user")) is not dict
                    or member["user"].get("bot", False) is not False
                    or member.get("pending", False) is not False
                    or not discord._bits(member.get("permissions")) & _ADMIN
                ):
                    return False
                self._check()
                if _clock_value(self._monotonic) >= until:
                    raise _fault("challenge-expired")
                # The raw payload contains provider interaction token and
                # unrelated fields; never retain it. Bind only its digest.
                self._proof_digest = sha256(
                    timestamp.encode("ascii") + body + bytes.fromhex(signature)
                ).hexdigest()
                self._challenge = None
                self._state = "signed-owner-proven"
                return True
            except ProviderError as error:
                if error.code.startswith("discord-setup-"):
                    self.close()
                    raise
                return False
            except (ValueError, TypeError, KeyError, AttributeError, UnicodeError, RecursionError):
                return False

    def _authorized(self):
        self._check()
        return True

    def _metadata(self):
        assert self._token is not None and self._proof_digest is not None
        grant = discord.DiscordGrant(
            discord.NAMESPACE,
            self._account,
            self._profile.bot_user_id,
            self._profile.guild_id,
            self._profile.application_id,
            self._profile.owner_user_id,
            self._revision + 1,
            self._admission,
            self._scopes,
            self._selected,
            self._token,
            self._expires_at,
        )
        connector = discord.DiscordReadConnector(
            grant.account_id,
            grant.subject,
            grant.guild_id,
            grant.application_id,
            grant.owner_user_id,
            grant.revision,
            grant.account_epoch,
            lambda _: grant,
            session=self._session,
            clock=self._clock,
            monotonic=self._monotonic,
            rate_gate=self._rate_gate,
        )
        try:
            rows = []
            for identifier in self._selected:
                self._check()
                deadline = min(self._deadline, _clock_value(self._monotonic) + discord.MAX_SECONDS)
                meta, overwrites, signal, _ = connector._verify(
                    identifier,
                    grant,
                    self._scopes,
                    self._authorized,
                    deadline,
                    _setup_public_key=self._profile.public_key,
                )
                rows.append(
                    {
                        "channel": meta,
                        "permission_observation": signal,
                        "overwrite_sha256": _digest(overwrites),
                    }
                )
            self._check()
            return rows
        finally:
            connector.close()

    def prepare(self):
        with self._lock:
            if self._state != "signed-owner-proven" or self._proof_digest is None:
                raise _fault("signed-owner-proof-required")
            try:
                self._check()
                # The future host injects this exact protected DPAPI value
                # only into the private attempt's process environment.
                token = os.environ.get(self._profile.bot_token_env)
                if type(token) is not str or not discord._TOKEN.fullmatch(token):
                    raise _fault("protected-bot-credential-unavailable")
                self._token = token
                rows = self._metadata()
                payload = {
                    "account_id": self._account,
                    "application_id": self._profile.application_id,
                    "bot_user_id": self._profile.bot_user_id,
                    "guild_id": self._profile.guild_id,
                    "owner_user_id": self._profile.owner_user_id,
                    "setup_channel_id": self._profile.setup_channel_id,
                    "scopes": sorted(self._scopes),
                    "channels": rows,
                    "expires_at": self._expires_at,
                    "replaces_revision": self._revision,
                    "signed_interaction_sha256": self._proof_digest,
                    "review_id": secrets.token_urlsafe(24),
                    "content_policy_verified": self._scopes == discord.SCOPES,
                    "message_read_verified": False,
                }
                digest = _digest(payload)
                self._review = (payload, digest, _clock_value(self._monotonic) + MAX_REVIEW_SECONDS)
                self._state = "review"
                return json.loads(json.dumps(payload)) | {"digest": digest}
            except BaseException:
                self.close()
                raise

    def confirm(self, digest):
        with self._lock:
            if self._state != "review" or self._review is None or self._token is None:
                raise _fault("review-unavailable")
            try:
                self._check()
                payload, expected, until = self._review
                if (
                    type(digest) is not str
                    or not _HASH.fullmatch(digest)
                    or not hmac.compare_digest(digest, expected)
                    or _clock_value(self._monotonic) >= until
                ):
                    raise _fault("review-changed-or-expired")
                self._state = "confirming"
                self._confirm_deadline = until
                self._review = None
                if self._metadata() != payload["channels"]:
                    raise _fault("selected-channel-or-permission-changed")
                self._check()
                if _clock_value(self._monotonic) >= until:
                    raise _fault("review-changed-or-expired")
                token = self._token
                revision = self._manager.publish(
                    self._account,
                    expected_revision=self._revision,
                    expected_epoch=self._admission,
                    credentials={
                        "subject": self._profile.bot_user_id,
                        "guild_id": self._profile.guild_id,
                        "application_id": self._profile.application_id,
                        "owner_user_id": self._profile.owner_user_id,
                        "scopes": sorted(self._scopes),
                        "channel_ids": list(self._selected),
                        "access_token": token,
                        "expires_at": self._expires_at,
                    },
                )
                current = self._manager.load(self._account)
                if (
                    current is None
                    or current.revision != revision
                    or (current.subject, current.guild_id, current.application_id, current.owner_user_id)
                    != (
                        self._profile.bot_user_id,
                        self._profile.guild_id,
                        self._profile.application_id,
                        self._profile.owner_user_id,
                    )
                    or current.channel_ids != self._selected
                    or current.scopes != self._scopes
                    or current.access_token != token
                    or current.expires_at != self._expires_at
                    or not self._store.read_connection_current(
                        discord.NAMESPACE, self._account, revision, current.account_epoch
                    )
                ):
                    raise _fault("publication-unverified")
                self._state = "published"
                return {
                    "connected": True,
                    "revision": revision,
                    "admitted_channels": len(self._selected),
                    "content_admitted": self._scopes == discord.SCOPES,
                    "provider_message_read_verified": False,
                }
            finally:
                self.close()


@contextmanager
def open_owner_discord_admission(
    config_path,
    account,
    channel_ids,
    *,
    content=False,
    content_policy_verified=None,
    admission_seconds=86400,
    replace_existing=False,
):
    """Future trusted private owner host only; no live ingress or CLI.

    Caller must have authenticated the local owner, hold the actual approved
    signed relay, and inject only the separately protected provider key/token.
    This context claims worker exclusion before loading the protected store.
    """
    from .config import read_config
    from .microsoft_todo_setup import _existing_owner
    from .store import Store
    from .supervision import RuntimeLock

    config = read_config(config_path)
    profile = DiscordSetupProfile.from_config(config)
    if content and discord.MESSAGES_LIST not in config["discord"]["operations"]:
        raise _fault("content-not-configured")
    state = Path(config["state_directory"]).resolve()
    database = state / "pilot.sqlite3"
    _existing_owner(database, account)
    guard = RuntimeLock(state / "runtime/worker.lock")
    try:
        if not guard.claim():
            raise _fault("owner-worker-active")
        _existing_owner(database, account)
        store = Store(database)
        key = os.environ.get(profile.encryption_key_env)
        if type(key) is not str or not re.fullmatch(r"[A-Za-z0-9_-]{43}=", key):
            raise _fault("protected-encryption-key-unavailable")
        manager = DiscordConnectionStore(
            state / "discord",
            key,
            current_epoch=lambda owner: store.read_admission_epoch(discord.NAMESPACE, owner),
            on_change=store.apply_external_read_connection_change,
            clock=store.clock,
        )
        with DiscordAdmissionSession(
            store,
            manager,
            account,
            profile,
            channel_ids,
            content=content,
            content_policy_verified=content_policy_verified,
            admission_seconds=admission_seconds,
            replace_existing=replace_existing,
        ) as pending:
            yield pending
    finally:
        guard.close()
