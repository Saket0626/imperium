"""Real signature and disposable HTTP, exact setup metadata only, no public ingress."""

from contextlib import contextmanager
from dataclasses import replace
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from urllib.parse import urlsplit

import requests
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from imperium.pilot import discord_provider as p, discord_setup as setup
from imperium.pilot import read_providers, store as store_module, microsoft_todo_provider as todo
from imperium.pilot.contracts import ProviderError
from imperium.pilot.discord_connection import DiscordConnectionStore
from imperium.pilot.microsoft_todo_connection import MicrosoftTodoConnectionStore
from imperium.pilot.store import Store
from test_pilot_microsoft_todo_provider import (
    FixtureServer,
    response,
    SUBJECT as TODO_SUBJECT,
    TENANT as TODO_TENANT,
)
from test_pilot_discord_provider import (
    ACCOUNT,
    BOT,
    APP,
    GUILD,
    OWNER,
    CHANNEL,
    OTHER,
    TOKEN,
    NOW,
    USER_PATH,
    APP_PATH,
    MEMBER_PATH,
    GUILD_PERM,
    PUBLIC_PERM,
    BOT_PERM,
    CHANNEL_PATH,
    proof_rows,
    channel,
)

COMMAND = "999456789012345678"
INTERACTION = "999456789012345679"
TOKEN_REF = "VANCE_DISCORD_SETUP_FIXTURE_BOT_TOKEN"
KEY_REF = "VANCE_DISCORD_SETUP_FIXTURE_ENCRYPTION_KEY"
OWNER_PERM = f"/api/v10/guilds/{GUILD}/permissions/member/{OWNER}"
ADMIN = str(1 << 5)
KEY = Ed25519PrivateKey.generate()
WRONG_KEY = Ed25519PrivateKey.generate()
PUBLIC_KEY = KEY.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw).hex()
PROFILE = setup.DiscordSetupProfile(APP, BOT, GUILD, OWNER, COMMAND, CHANNEL, PUBLIC_KEY, TOKEN_REF, KEY_REF)
# While the parent integrates the registry separately, this exact fixture
# namespace spec makes the real disposable Store lifecycle reachable. It is
# not a production registration or capability advertisement.
SPEC = read_providers.ReadProvider(
    p.NAMESPACE,
    p.PROVIDER,
    "discord",
    "discord",
    "discord_provider",
    "DiscordReadConnector",
    "discord_connection",
    "DiscordConnectionStore",
    frozenset(p.CAPABILITIES),
    (("discord", "Discord"),),
    "Connected Discord server",
    ("discord server",),
    "discord",
    "discord_subject",
    ("discord",),
    ("discord:%",),
    "discord_plan",
    ("subject", "guild_id", "application_id", "owner_user_id"),
)


def setup_rows(*, verify_key=PUBLIC_KEY, admin=ADMIN, **kwargs):
    rows = proof_rows(**kwargs)
    rows[1][1]["verify_key"] = verify_key
    rows.insert(3, response(OWNER_PERM, {"permissions": admin}, params={}))
    return rows


class SetupLocalSession(requests.Session):
    def __init__(self, fixture):
        super().__init__()
        self.fixture = fixture

    def request(self, method, url, **kwargs):
        parsed = urlsplit(url)
        if (
            method != "GET"
            or parsed.scheme != "https"
            or parsed.netloc != "discord.com"
            or parsed.path
            not in {
                USER_PATH,
                APP_PATH,
                MEMBER_PATH,
                OWNER_PERM,
                GUILD_PERM,
                PUBLIC_PERM,
                BOT_PERM,
                CHANNEL_PATH,
            }
            or parsed.query
            or parsed.fragment
            or kwargs.get("allow_redirects") is not False
            or kwargs.get("stream") is not True
            or not self.verify
            or self.trust_env
            or any(key in kwargs for key in ("data", "json", "files"))
        ):
            self.fixture.unexpected = True
            raise AssertionError("setup may not read messages or leave the fixture")
        return super().request(
            method, f"http://127.0.0.1:{self.fixture.server.server_port}" + parsed.path, **kwargs
        )


class DiscordSetupTests(unittest.TestCase):
    def setUp(self):
        # No actual owner state. Exact isolated CAS journal and protected grant.
        if p.NAMESPACE not in read_providers.BY_NAMESPACE:
            self.enterContext(patch.dict(read_providers.BY_NAMESPACE, {p.NAMESPACE: SPEC}))
            self.enterContext(
                patch.dict(store_module._READ_PROVIDER_OPERATIONS, {p.NAMESPACE: SPEC.operations})
            )
            self.enterContext(patch.dict(store_module._READ_PROVIDER_NAMES, {p.NAMESPACE: p.PROVIDER}))
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.now = NOW
        self.monotonic = 10.0
        self.gate = p.DiscordRateGate()
        self.store = Store(self.root / "pilot.sqlite3", clock=lambda: self.now)
        self.store.register(ACCOUNT, "+15555550101", "+15555550202", "AC" + "a" * 32, "America/Chicago")
        self.store.set_provisioned(ACCOUNT, verified=True)
        with self.store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id=?", (ACCOUNT,))
        self.key = Fernet.generate_key()
        self.manager = DiscordConnectionStore(
            self.root / "discord",
            self.key,
            current_epoch=lambda owner: self.store.read_admission_epoch(p.NAMESPACE, owner),
            on_change=self.store.apply_external_read_connection_change,
            clock=lambda: self.now,
        )
        self.peer = MicrosoftTodoConnectionStore(
            self.root / "microsoft-todo",
            Fernet.generate_key(),
            current_epoch=lambda owner: self.store.read_admission_epoch(todo.NAMESPACE, owner),
            on_change=self.store.apply_external_read_connection_change,
            clock=lambda: self.now,
        )
        self.enterContext(patch.dict(os.environ, {TOKEN_REF: TOKEN, KEY_REF: self.key.decode()}))

    @contextmanager
    def fixture(self, responses):
        fixture = FixtureServer(responses)
        session = SetupLocalSession(fixture)
        try:
            yield fixture, session
        finally:
            session.close()
            fixture.close()
            self.assertFalse(fixture.unexpected)
            self.assertEqual(fixture.responses, [])
            self.assertTrue(
                all(
                    call["auth"] == "Bot " + TOKEN
                    and call["method"] == "GET"
                    and call["cookie"] is None
                    and not call["path"].endswith("/messages")
                    for call in fixture.calls
                )
            )

    def pending(self, session, **kwargs):
        return setup.DiscordAdmissionSession(
            self.store,
            self.manager,
            ACCOUNT,
            kwargs.pop("profile", PROFILE),
            kwargs.pop("channels", [CHANNEL]),
            session=session,
            clock=lambda: self.now,
            monotonic=lambda: self.monotonic,
            rate_gate=self.gate,
            **kwargs,
        )

    def signed(self, proof, *, changes=None, key=KEY, timestamp=None):
        code = proof["setup_code"]
        payload = {
            "id": INTERACTION,
            "type": 2,
            "application_id": APP,
            "guild_id": GUILD,
            "channel_id": CHANNEL,
            "context": 0,
            "authorizing_integration_owners": {"0": GUILD, "1": OWNER},
            "data": {"id": COMMAND, "type": 1, "options": [{"name": "setup_code", "type": 3, "value": code}]},
            "member": {"user": {"id": OWNER, "bot": False}, "permissions": ADMIN, "pending": False},
            "token": "PRIVATE INTERACTION TOKEN NOT RETAINED",
        } | (changes or {})
        raw = json.dumps(payload, ensure_ascii=True, separators=(",", ":")).encode()
        when = str(int(self.now)) if timestamp is None else timestamp
        return raw, {"timestamp": when, "signature": key.sign(when.encode("ascii") + raw).hex()}

    def authenticate(self, pending):
        proof = pending.begin()
        raw, headers = self.signed(proof)
        self.assertTrue(pending.accept_signed_interaction(raw, **headers))
        self.assertFalse(pending.accept_signed_interaction(raw, **headers))
        return proof, raw, headers

    def peer_grant(self):
        self.peer.publish(
            ACCOUNT,
            expected_revision=0,
            expected_epoch=self.store.read_admission_epoch(todo.NAMESPACE, ACCOUNT),
            credentials={
                "subject": TODO_SUBJECT,
                "tenant_id": TODO_TENANT,
                "scopes": sorted(todo.SCOPES),
                "lists": [{"id": "AAMkPeer=", "display_name": "Peer"}],
                "access_token": "synthetic-peer-todo-token",
                "expires_at": NOW + 600,
            },
        )
        return self.peer.load(ACCOUNT)

    def test_signed_exact_owner_review_metadata_only_and_peer(self):
        prior = self.peer_grant()
        with (
            self.fixture(setup_rows(flags=0) + setup_rows(flags=0)) as (fixture, session),
            self.pending(session) as pending,
        ):
            with self.assertRaisesRegex(ProviderError, "signed-owner-proof-required"):
                pending.prepare()
            proof, raw, headers = self.authenticate(pending)
            self.assertEqual(fixture.calls, [])
            review = pending.prepare()
            self.assertEqual(len(fixture.calls), 8)
            self.assertEqual(review["scopes"], sorted(p.METADATA_SCOPES))
            self.assertFalse(review["message_read_verified"])
            self.assertTrue(review["channels"][0]["channel"]["public_to_guild_members"])
            visible = json.dumps(review)
            for private in (
                TOKEN,
                proof["setup_code"],
                "PRIVATE INTERACTION TOKEN",
                headers["signature"],
                raw.decode(),
            ):
                self.assertNotIn(private, visible)
            self.assertIsNone(self.manager.load(ACCOUNT))
            review["channels"][0]["channel"]["name"] = "tampered copy"
            receipt = pending.confirm(review["digest"])
            self.assertEqual(
                receipt,
                {
                    "connected": True,
                    "revision": 1,
                    "admitted_channels": 1,
                    "content_admitted": False,
                    "provider_message_read_verified": False,
                },
            )
            self.assertEqual(len(fixture.calls), 16)
            grant = self.manager.load(ACCOUNT)
            self.assertEqual(grant.scopes, p.METADATA_SCOPES)
            self.assertEqual(grant.owner_user_id, OWNER)
            self.assertTrue(
                self.store.read_connection_current(p.NAMESPACE, ACCOUNT, grant.revision, grant.account_epoch)
            )
            self.assertEqual(self.peer.load(ACCOUNT), prior)
            with self.assertRaises(ProviderError):
                pending.confirm(review["digest"])

    def test_wrong_signature_site_actor_code_context_and_guild_never_read(self):
        attempts = (
            {"key": WRONG_KEY},
            {"changes": {"application_id": OTHER}},
            {"changes": {"guild_id": OTHER}},
            {"changes": {"channel_id": OTHER}},
            {"changes": {"context": 2}},
            {"changes": {"authorizing_integration_owners": {"1": OWNER}}},
            {"changes": {"authorizing_integration_owners": {"0": GUILD, "1": OTHER}}},
            {"changes": {"member": {"user": {"id": OTHER}, "permissions": ADMIN}}},
            {"changes": {"member": {"user": {"id": OWNER}, "permissions": "0"}}},
            {"changes": {"member": {"user": {"id": OWNER}, "permissions": ADMIN, "pending": True}}},
            {
                "changes": {
                    "data": {
                        "id": COMMAND,
                        "type": 1,
                        "options": [{"name": "setup_code", "type": 3, "value": "wrong"}],
                    }
                }
            },
            {"timestamp": str(int(NOW - 61))},
        )
        for kwargs in attempts:
            with (
                self.subTest(kwargs=list(kwargs)),
                self.fixture([]) as (fixture, session),
                self.pending(session) as pending,
            ):
                proof = pending.begin()
                raw, headers = self.signed(proof, **kwargs)
                self.assertFalse(pending.accept_signed_interaction(raw, **headers))
                with self.assertRaisesRegex(ProviderError, "signed-owner-proof-required"):
                    pending.prepare()
                self.assertEqual(fixture.calls, [])
                self.assertIsNone(self.manager.load(ACCOUNT))

    def test_signature_raw_bytes_tamper_expiry_and_attempt_budget(self):
        with self.fixture([]) as (_, session), self.pending(session) as pending:
            proof = pending.begin()
            raw, headers = self.signed(proof)
            self.assertFalse(pending.accept_signed_interaction(raw + b" ", **headers))
            self.monotonic += setup.MAX_CHALLENGE_SECONDS
            with self.assertRaisesRegex(ProviderError, "challenge-expired"):
                pending.accept_signed_interaction(raw, **headers)
        self.monotonic = 10.0
        with self.fixture([]) as (_, session), self.pending(session) as pending:
            proof = pending.begin()
            raw, headers = self.signed(proof, key=WRONG_KEY)
            for _ in range(setup.MAX_ATTEMPTS):
                self.assertFalse(pending.accept_signed_interaction(raw, **headers))
            with self.assertRaisesRegex(ProviderError, "challenge-expired"):
                pending.accept_signed_interaction(raw, **headers)

    def test_provider_key_and_current_admin_must_match_signed_context(self):
        for rows, code in (
            (setup_rows(verify_key="0" * 64)[:2], "app-key-mismatch"),
            (setup_rows(admin="0")[:4], "guild-admin-unverified"),
            (setup_rows(bot=False)[:1], "bot-identity-mismatch"),
        ):
            with (
                self.subTest(code=code),
                self.fixture(rows) as (_, session),
                self.pending(session) as pending,
            ):
                self.authenticate(pending)
                with self.assertRaisesRegex(ProviderError, code):
                    pending.prepare()
                self.assertIsNone(self.manager.load(ACCOUNT))

    def test_recheck_admin_or_metadata_before_final_admission(self):
        for after, code in (
            (setup_rows(admin="0")[:4], "guild-admin-unverified"),
            (setup_rows(metadata=channel(name="renamed")), "selected-channel-or-permission-changed"),
            (setup_rows(verify_key="0" * 64)[:2], "app-key-mismatch"),
        ):
            with (
                self.subTest(code=code),
                self.fixture(setup_rows() + after) as (_, session),
                self.pending(session) as pending,
            ):
                self.authenticate(pending)
                review = pending.prepare()
                with self.assertRaisesRegex(ProviderError, code):
                    pending.confirm(review["digest"])
                self.assertIsNone(self.manager.load(ACCOUNT))

    def test_content_needs_independent_exact_policy_gate_and_provider_flags(self):
        with self.fixture([]) as (_, session):
            with self.assertRaisesRegex(ProviderError, "content-policy-unverified"):
                self.pending(session, content=True)
        bound = []

        def approved(binding):
            bound.append(binding)
            return (
                binding.application_id == APP
                and binding.bot_user_id == BOT
                and binding.guild_id == GUILD
                and binding.owner_user_id == OWNER
                and binding.channel_ids == (CHANNEL,)
                and binding.requested_scopes == tuple(sorted(p.SCOPES))
            )

        with (
            self.fixture(setup_rows(flags=0)[:2]) as (_, session),
            self.pending(session, content=True, content_policy_verified=approved) as pending,
        ):
            self.authenticate(pending)
            with self.assertRaisesRegex(ProviderError, "message-content-unverified"):
                pending.prepare()
        with (
            self.fixture(setup_rows() + setup_rows()) as (fixture, session),
            self.pending(session, content=True, content_policy_verified=approved) as pending,
        ):
            self.authenticate(pending)
            review = pending.prepare()
            self.assertTrue(review["content_policy_verified"])
            self.assertEqual(review["scopes"], sorted(p.SCOPES))
            self.assertFalse(review["message_read_verified"])
            result = pending.confirm(review["digest"])
            self.assertTrue(result["content_admitted"])
            self.assertFalse(result["provider_message_read_verified"])
            self.assertEqual(len(fixture.calls), 16)
            self.assertTrue(bound)
            self.assertTrue(
                all(binding.channel_ids == (CHANNEL,) and binding.account_id == ACCOUNT for binding in bound)
            )

    def test_policy_withdrawal_and_token_change_after_review_are_fenced(self):
        active = [True]
        for mode in ("policy", "token"):
            with (
                self.subTest(mode=mode),
                self.fixture(setup_rows()) as (fixture, session),
                self.pending(session, content=True, content_policy_verified=lambda _: active[0]) as pending,
            ):
                self.authenticate(pending)
                review = pending.prepare()
                active[0] = mode != "policy"
                with patch.dict(
                    os.environ, {TOKEN_REF: TOKEN if mode == "policy" else "different-synthetic-bot-token"}
                ):
                    with self.assertRaises(ProviderError):
                        pending.confirm(review["digest"])
                active[0] = True
                self.assertEqual(len(fixture.calls), 8)
                self.assertIsNone(self.manager.load(ACCOUNT))

    def test_revoke_race_after_review_prevents_any_later_read(self):
        with self.fixture(setup_rows()) as (fixture, session), self.pending(session) as pending:
            self.authenticate(pending)
            review = pending.prepare()
            self.manager.revoke(
                ACCOUNT,
                expected_revision=0,
                expected_epoch=self.store.read_admission_epoch(p.NAMESPACE, ACCOUNT),
            )
            with self.assertRaisesRegex(ProviderError, "owner-or-grant-changed"):
                pending.confirm(review["digest"])
            self.assertEqual(len(fixture.calls), 8)
            self.assertIsNone(self.manager.load(ACCOUNT))

    def test_wrong_digest_and_expired_review_do_not_dispatch(self):
        for expire in (False, True):
            with self.fixture(setup_rows()) as (fixture, session), self.pending(session) as pending:
                self.authenticate(pending)
                review = pending.prepare()
                if expire:
                    self.monotonic += setup.MAX_REVIEW_SECONDS
                with self.assertRaisesRegex(ProviderError, "review-changed-or-expired"):
                    pending.confirm(review["digest"] if expire else "a" * 64)
                self.assertEqual(len(fixture.calls), 8)
                self.assertIsNone(self.manager.load(ACCOUNT))
                with self.assertRaises(ProviderError):
                    pending.confirm(review["digest"])

    def test_replace_current_exact_principal_and_no_raw_token_import(self):
        self.manager.publish(
            ACCOUNT,
            expected_revision=0,
            expected_epoch=self.store.read_admission_epoch(p.NAMESPACE, ACCOUNT),
            credentials={
                "subject": BOT,
                "guild_id": GUILD,
                "application_id": APP,
                "owner_user_id": OWNER,
                "scopes": sorted(p.METADATA_SCOPES),
                "channel_ids": [CHANNEL],
                "access_token": TOKEN,
                "expires_at": NOW + 600,
            },
        )
        with self.fixture([]) as (_, session):
            with self.assertRaisesRegex(ProviderError, "explicit-replacement-required"):
                self.pending(session)
            with self.assertRaisesRegex(ProviderError, "prior-identity-mismatch"):
                self.pending(session, replace_existing=True, profile=replace(PROFILE, owner_user_id=OTHER))
            with self.pending(session, replace_existing=True) as pending:
                self.authenticate(pending)
                with patch.dict(os.environ, {TOKEN_REF: ""}):
                    with self.assertRaisesRegex(ProviderError, "protected-bot-credential-unavailable"):
                        pending.prepare()
            self.assertEqual(self.manager.load(ACCOUNT).owner_user_id, OWNER)

    def test_config_exact_separate_refs_and_host_worker_lock(self):
        raw = {name: getattr(PROFILE, name) for name in PROFILE.__dataclass_fields__}
        profile = raw | {"enabled": True, "operations": [p.CHANNEL_GET]}
        self.assertEqual(setup.DiscordSetupProfile.from_config({"discord": profile}), PROFILE)
        for bad in (
            profile | {"bot_token": TOKEN},
            profile | {"bot_token_env": "VANCE_TODO_TOKEN"},
            profile | {"encryption_key_env": TOKEN_REF},
            profile | {"operations": [p.CHANNEL_GET, "discord.send"]},
        ):
            with self.assertRaises(ProviderError):
                setup.DiscordSetupProfile.from_config({"discord": bad})
        with self.assertRaises(ProviderError):
            setup.DiscordSetupProfile.from_config(
                {"discord": profile, "slack": {"auth_token_env": TOKEN_REF}}
            )
        path = self.root / "owner.json"
        path.write_text(
            json.dumps({"version": 1, "state_directory": str(self.root), "discord": profile}),
            encoding="utf-8",
        )
        with setup.open_owner_discord_admission(path, ACCOUNT, [CHANNEL]) as pending:
            proof = pending.begin()
            self.assertTrue(proof["trusted_signed_relay_required"])
            with self.assertRaisesRegex(ProviderError, "owner-worker-active"):
                with setup.open_owner_discord_admission(path, ACCOUNT, [CHANNEL]):
                    pass
        self.assertIsNone(self.manager.load(ACCOUNT))
        with self.assertRaises(ProviderError):
            with setup.open_owner_discord_admission(
                path, ACCOUNT, [CHANNEL], content=True, content_policy_verified=lambda _: True
            ):
                pass
