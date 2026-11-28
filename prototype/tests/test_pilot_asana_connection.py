"""Independent encrypted Asana user read grants and peer namespace fencing."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from cryptography.fernet import Fernet

from imperium.pilot import asana_provider as p, microsoft_todo_provider as todo
from imperium.pilot.contracts import ProviderError
from imperium.pilot.asana_connection import AsanaConnectionStore
from imperium.pilot.microsoft_todo_connection import MicrosoftTodoConnectionStore
from test_pilot_microsoft_todo_provider import SUBJECT as TODO_SUBJECT, TENANT as TODO_TENANT
from test_pilot_asana_provider import ACCOUNT, SUBJECT, WORKSPACE, CLIENT, PROJECT, OTHER, TOKEN, NOW


class AsanaConnectionTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.now = NOW
        self.key = Fernet.generate_key()
        self.epochs = {p.NAMESPACE: 0, todo.NAMESPACE: 0}
        self.manager = self.open()
        self.peer = MicrosoftTodoConnectionStore(
            self.root / "microsoft-todo", Fernet.generate_key(), **self.hooks(todo.NAMESPACE)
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
        return AsanaConnectionStore(
            self.root / "asana", self.key if key is None else key, **self.hooks(p.NAMESPACE)
        )

    def credentials(self, **changes):
        return {
            "subject": SUBJECT,
            "workspace_id": WORKSPACE,
            "client_id": CLIENT,
            "scopes": sorted(p.SCOPES),
            "project_ids": [PROJECT],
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

    def test_roundtrip_encrypted_peer_independent_and_revoke_cas(self):
        self.peer.publish(
            ACCOUNT,
            expected_revision=0,
            expected_epoch=0,
            credentials={
                "subject": TODO_SUBJECT,
                "tenant_id": TODO_TENANT,
                "scopes": sorted(todo.SCOPES),
                "lists": [{"id": "SyntheticPeerList=", "display_name": "Peer list"}],
                "access_token": "synthetic-peer-token",
                "expires_at": NOW + 600,
            },
        )
        prior = self.peer.load(ACCOUNT)
        self.assertEqual(self.publish(project_ids=[OTHER, PROJECT]), 1)
        grant = self.open().load(ACCOUNT)
        self.assertEqual(
            (
                grant.namespace,
                grant.subject,
                grant.workspace_id,
                grant.revision,
                grant.account_epoch,
                grant.client_id,
            ),
            (p.NAMESPACE, SUBJECT, WORKSPACE, 1, 1, CLIENT),
        )
        self.assertEqual(grant.project_ids, tuple(sorted((PROJECT, OTHER))))
        self.assertEqual(grant.scopes, p.SCOPES)
        self.assertEqual(grant.access_token, TOKEN)
        self.assertNotIn(TOKEN, repr(grant))
        for private in (TOKEN, SUBJECT, WORKSPACE, PROJECT, OTHER):
            self.assertNotIn(private.encode(), self.manager.path.read_bytes())
            self.assertNotIn(private, repr(self.manager.status(ACCOUNT)))
        self.assertFalse(self.open(Fernet.generate_key()).status(ACCOUNT)["connected"])
        self.assertEqual(self.manager.revoke(ACCOUNT, expected_revision=1, expected_epoch=1), 2)
        self.assertIsNone(self.manager.load(ACCOUNT))
        self.assertEqual(self.peer.load(ACCOUNT), prior)
        with self.assertRaises(ProviderError):
            self.manager.publish(
                ACCOUNT, expected_revision=1, expected_epoch=1, credentials=self.credentials()
            )

    def test_exact_scope_client_project_identity_and_secret_fields(self):
        for changes in (
            {"scopes": ["read", "write"]},
            {"scopes": ["read", "issues:create"]},
            {"scopes": ["read", "read"]},
            {"scopes": []},
            {"client_id": "personal-token"},
            {"subject": "user@example.test"},
            {"workspace_id": "team-slug"},
            {"project_ids": []},
            {"project_ids": [PROJECT, PROJECT]},
            {"project_ids": ["0" + PROJECT]},
            {"project_ids": ["project-slug"]},
            {"project_ids": [str(1000 + i) for i in range(21)]},
            {"expires_at": True},
            {"expires_at": None},
            {"access_token": "bad\nsecret"},
            {"refresh_token": "unexpected"},
        ):
            with self.subTest(changes=changes), self.assertRaises(ProviderError):
                self.publish(**changes)
        self.assertEqual(self.manager.revision(ACCOUNT), 0)
        self.assertEqual(self.epochs[p.NAMESPACE], 0)

    def test_expiry_and_independent_epoch_never_rebind(self):
        self.publish()
        self.now = NOW + 601
        self.assertIsNone(self.manager.load(ACCOUNT))
        self.assertEqual(self.manager.status(ACCOUNT)["reason"], "expired")
        self.now = NOW
        self.epochs[p.NAMESPACE] += 1
        self.assertIsNone(self.manager.load(ACCOUNT))
        self.assertEqual(self.manager.status(ACCOUNT)["reason"], "owner-epoch-changed")


if __name__ == "__main__":
    unittest.main()
