"""Independent encrypted exact Teams pair grant with Microsoft To Do peer CAS."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from cryptography.fernet import Fernet
from imperium.pilot import microsoft_teams_provider as p, microsoft_todo_provider as todo
from imperium.pilot.microsoft_teams_connection import MicrosoftTeamsConnectionStore
from imperium.pilot.microsoft_todo_connection import MicrosoftTodoConnectionStore
from imperium.pilot.contracts import ProviderError
from test_pilot_microsoft_teams_provider import (
    ACCOUNT,
    SUBJECT,
    TENANT,
    TOKEN,
    TEAM,
    OTHER_TEAM,
    CHANNEL,
    NOW,
)


class TeamsConnectionTests(unittest.TestCase):
    def setUp(self):
        td = TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.root = Path(td.name)
        self.key = Fernet.generate_key()
        self.now = NOW
        self.epochs = {p.NAMESPACE: 0, todo.NAMESPACE: 0}
        self.manager = self.open()
        self.peer = MicrosoftTodoConnectionStore(
            self.root / "todo", Fernet.generate_key(), **self.hooks(todo.NAMESPACE)
        )

    def hooks(self, namespace):
        def epoch(owner):
            return self.epochs[namespace] if owner == ACCOUNT else None

        def change(actual, owner, prior, revision, event):
            if actual != namespace or owner != ACCOUNT or prior != self.epochs[namespace]:
                return None
            self.epochs[namespace] += 1
            return self.epochs[namespace]

        return {"current_epoch": epoch, "on_change": change, "clock": lambda: self.now}

    def open(self, key=None):
        return MicrosoftTeamsConnectionStore(
            self.root / "teams", self.key if key is None else key, **self.hooks(p.NAMESPACE)
        )

    def credentials(self, **changes):
        return {
            "subject": SUBJECT,
            "tenant_id": TENANT,
            "scopes": sorted(p.SCOPES),
            "channels": [{"team_id": TEAM, "channel_id": CHANNEL}],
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

    def test_encrypted_pair_roundtrip_revoke_and_peer(self):
        self.peer.publish(
            ACCOUNT,
            expected_revision=0,
            expected_epoch=0,
            credentials={
                "subject": SUBJECT,
                "tenant_id": TENANT,
                "scopes": sorted(todo.SCOPES),
                "lists": [{"id": "AAMkPeerList=", "display_name": "Peer list"}],
                "access_token": "synthetic-todo-peer-token",
                "expires_at": NOW + 3600,
            },
        )
        prior = self.peer.load(ACCOUNT)
        self.assertEqual(self.publish(), 1)
        grant = self.open().load(ACCOUNT)
        self.assertEqual(grant.channels, (p.ChannelBinding(TEAM, CHANNEL),))
        self.assertNotIn(TOKEN, repr(grant))
        self.assertNotIn(TOKEN.encode(), self.manager.path.read_bytes())
        self.assertNotIn(CHANNEL.encode(), self.manager.path.read_bytes())
        with self.assertRaises(ProviderError):
            self.open(Fernet.generate_key()).load(ACCOUNT)
        self.assertEqual(
            self.manager.revoke(ACCOUNT, expected_revision=1, expected_epoch=self.epochs[p.NAMESPACE]), 2
        )
        self.assertIsNone(self.manager.load(ACCOUNT))
        self.assertEqual(self.peer.load(ACCOUNT), prior)
        with self.assertRaises(ProviderError):
            self.manager.publish(
                ACCOUNT, expected_revision=1, expected_epoch=1, credentials=self.credentials()
            )

    def test_exact_scope_pair_tenant_and_finite_expiry(self):
        pairs = [{"team_id": TEAM, "channel_id": CHANNEL}]
        for change in (
            {"tenant_id": p.PERSONAL_TENANT},
            {"subject": "not-id"},
            {"scopes": sorted(p.SCOPES | {"Channel.ReadWrite.All"})},
            {"channels": []},
            {"channels": pairs * 2},
            {"channels": pairs + [{"team_id": OTHER_TEAM, "channel_id": CHANNEL}]},
            {"channels": [{"team_id": TEAM, "channel_id": "../x"}]},
            {"channels": [{"team_id": TEAM, "channel_id": CHANNEL, "other": "bad"}]},
            {"expires_at": True},
            {"access_token": "bad\nsecret"},
            {"refresh_token": "unapproved"},
        ):
            with self.subTest(change=change), self.assertRaises(ProviderError):
                self.publish(**change)
        self.assertEqual(self.manager.revision(ACCOUNT), 0)

    def test_expired_owner_admission_never_rebind(self):
        self.publish()
        self.now = NOW + 601
        self.assertIsNone(self.manager.load(ACCOUNT))
        self.now = NOW
        self.epochs[p.NAMESPACE] += 1
        self.assertIsNone(self.manager.load(ACCOUNT))


if __name__ == "__main__":
    unittest.main()
