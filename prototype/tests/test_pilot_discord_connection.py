"""Independent encrypted Discord grant lifecycle with synthetic peer state."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from cryptography.fernet import Fernet

from imperium.pilot import discord_provider as p, microsoft_todo_provider as todo
from imperium.pilot.contracts import ProviderError
from imperium.pilot.discord_connection import DiscordConnectionStore
from imperium.pilot.microsoft_todo_connection import MicrosoftTodoConnectionStore
from test_pilot_discord_provider import ACCOUNT, BOT, APP, GUILD, OWNER, CHANNEL, OTHER, TOKEN, NOW
from test_pilot_microsoft_todo_provider import SUBJECT as TODO_SUBJECT, TENANT as TODO_TENANT


class DiscordConnectionTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.key = Fernet.generate_key()
        self.now = NOW
        self.epochs = {p.NAMESPACE: 0, todo.NAMESPACE: 0}
        self.manager = self.open_manager()
        self.peer = MicrosoftTodoConnectionStore(
            self.root / "todo", Fernet.generate_key(), **self.hooks(todo.NAMESPACE)
        )

    def hooks(self, namespace):
        def epoch(account):
            return self.epochs[namespace] if account == ACCOUNT else None

        def change(actual, account, prior, revision, event):
            if actual != namespace or account != ACCOUNT or prior != self.epochs[namespace]:
                return None
            self.epochs[namespace] += 1
            return self.epochs[namespace]

        return {"current_epoch": epoch, "on_change": change, "clock": lambda: self.now}

    def open_manager(self, key=None):
        return DiscordConnectionStore(
            self.root / "discord", self.key if key is None else key, **self.hooks(p.NAMESPACE)
        )

    def credentials(self, **changes):
        return {
            "subject": BOT,
            "guild_id": GUILD,
            "application_id": APP,
            "owner_user_id": OWNER,
            "scopes": sorted(p.SCOPES),
            "channel_ids": [CHANNEL],
            "access_token": TOKEN,
            "expires_at": NOW + 600,
        } | changes

    def publish(self, **changes):
        return self.manager.publish(
            ACCOUNT,
            expected_revision=self.manager.revision(ACCOUNT),
            expected_epoch=self.epochs[p.NAMESPACE],
            credentials=self.credentials(**changes),
        )

    def test_protected_metadata_or_content_admission_and_peer_revoke(self):
        self.peer.publish(
            ACCOUNT,
            expected_revision=0,
            expected_epoch=0,
            credentials={
                "subject": TODO_SUBJECT,
                "tenant_id": TODO_TENANT,
                "scopes": sorted(todo.SCOPES),
                "lists": [{"id": "AAMkPeerList=", "display_name": "Peer"}],
                "access_token": "synthetic-peer-todo-token",
                "expires_at": NOW + 600,
            },
        )
        prior = self.peer.load(ACCOUNT)
        self.assertEqual(self.publish(channel_ids=[OTHER, CHANNEL]), 1)
        grant = self.open_manager().load(ACCOUNT)
        self.assertEqual(
            (
                grant.subject,
                grant.guild_id,
                grant.application_id,
                grant.owner_user_id,
                grant.revision,
                grant.account_epoch,
                grant.channel_ids,
            ),
            (BOT, GUILD, APP, OWNER, 1, 1, tuple(sorted([OTHER, CHANNEL]))),
        )
        self.assertNotIn(TOKEN, repr(grant))
        for private in (BOT, GUILD, APP, OWNER, CHANNEL, OTHER, TOKEN):
            self.assertNotIn(private, repr(self.manager.status(ACCOUNT)))
            self.assertNotIn(private.encode(), self.manager.path.read_bytes())
        self.assertFalse(self.open_manager(Fernet.generate_key()).status(ACCOUNT)["connected"])
        self.assertEqual(self.peer.load(ACCOUNT), prior)
        self.assertEqual(self.manager.revoke(ACCOUNT, expected_revision=1, expected_epoch=1), 2)
        self.assertIsNone(self.manager.load(ACCOUNT))
        self.assertEqual(self.peer.load(ACCOUNT), prior)
        with self.assertRaises(ProviderError):
            self.manager.publish(
                ACCOUNT, expected_revision=1, expected_epoch=1, credentials=self.credentials()
            )
        self.assertEqual(self.publish(scopes=sorted(p.METADATA_SCOPES)), 3)
        self.assertEqual(self.manager.load(ACCOUNT).scopes, p.METADATA_SCOPES)

    def test_invalid_scope_actor_target_or_expiry_never_publishes(self):
        for changes in (
            {"scopes": sorted(p.SCOPES | {"ADMINISTRATOR"})},
            {"scopes": sorted(p.SCOPES - {"MESSAGE_CONTENT"})},
            {"scopes": ["applications.commands"]},
            {"owner_user_id": BOT},
            {"owner_user_id": GUILD},
            {"owner_user_id": "displayname"},
            {"guild_id": APP},
            {"channel_ids": [CHANNEL, CHANNEL]},
            {"channel_ids": []},
            {"channel_ids": [GUILD]},
            {"channel_ids": ["https://example.invalid"]},
            {"access_token": "Bot " + TOKEN},
            {"access_token": "invalid\nheader"},
            {"expires_at": float("inf")},
            {"expires_at": NOW},
            {"refresh_token": "synthetic"},
        ):
            with self.subTest(changes=changes.keys()), self.assertRaises(ProviderError):
                self.publish(**changes)
            self.assertEqual(self.manager.revision(ACCOUNT), 0)
            self.assertIsNone(self.manager.load(ACCOUNT))

    def test_expired_local_admission_cannot_revive(self):
        self.publish()
        self.now = NOW + 600
        self.assertIsNone(self.manager.load(ACCOUNT))
        self.assertEqual(self.manager.revision(ACCOUNT), 1)
        self.assertFalse(self.manager.status(ACCOUNT)["connected"])
        self.epochs[p.NAMESPACE] += 1
        self.assertIsNone(self.manager.load(ACCOUNT))
