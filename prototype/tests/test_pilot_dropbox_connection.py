"""Encrypted independent Dropbox metadata grant, expiry and peer lifecycle."""

from dataclasses import asdict
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from cryptography.fernet import Fernet
from imperium.pilot import dropbox_provider as p, microsoft_todo_provider as todo
from imperium.pilot.contracts import ProviderError
from imperium.pilot.dropbox_connection import DropboxConnectionStore
from imperium.pilot.microsoft_todo_connection import MicrosoftTodoConnectionStore
from test_pilot_dropbox_provider import (
    ACCOUNT,
    SUBJECT,
    TEAM,
    MEMBER,
    HOME,
    TEAM_ROOT,
    TEAM_SPACE,
    PERSONAL,
    FOLDER,
    FILE,
    TOKEN,
    NOW,
)
from test_pilot_microsoft_todo_provider import SUBJECT as TODO_SUBJECT, TENANT as TODO_TENANT


class DropboxConnectionTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.now = NOW
        self.key = Fernet.generate_key()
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
        return DropboxConnectionStore(
            self.root / "dropbox", self.key if key is None else key, **self.hooks(p.NAMESPACE)
        )

    def credentials(self, **changes):
        return {
            "subject": SUBJECT,
            "root": asdict(TEAM_SPACE),
            "scopes": sorted(p.SCOPES),
            "items": [{"item_id": FOLDER, "kind": "folder"}, {"item_id": FILE, "kind": "file"}],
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

    def test_protected_roundtrip_root_scope_exact_and_peer_revoke(self):
        self.peer.publish(
            ACCOUNT,
            expected_revision=0,
            expected_epoch=0,
            credentials={
                "subject": TODO_SUBJECT,
                "tenant_id": TODO_TENANT,
                "scopes": sorted(todo.SCOPES),
                "lists": [{"id": "AAMkPeer=", "display_name": "Peer"}],
                "access_token": "synthetic-peer-todo-token",
                "expires_at": NOW + 600,
            },
        )
        prior = self.peer.load(ACCOUNT)
        self.assertEqual(self.publish(), 1)
        grant = self.open_manager().load(ACCOUNT)
        self.assertEqual(
            (
                grant.subject,
                grant.root,
                grant.revision,
                grant.account_epoch,
                grant.scopes,
                p.admitted_items(grant.items),
            ),
            (SUBJECT, TEAM_SPACE, 1, 1, p.SCOPES, {FOLDER: "folder", FILE: "file"}),
        )
        self.assertNotIn(TOKEN, repr(grant))
        for private in (SUBJECT, TEAM, MEMBER, HOME, TEAM_ROOT, FOLDER, FILE, TOKEN):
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
        self.assertEqual(self.publish(root=asdict(PERSONAL)), 3)
        self.assertEqual(self.manager.load(ACCOUNT).root, PERSONAL)

    def test_broad_scopes_malformed_root_item_and_token_refused(self):
        for changes in (
            {"scopes": sorted(p.SCOPES | {"files.content.read"})},
            {"scopes": sorted(p.SCOPES | {"sharing.read"})},
            {"scopes": sorted(p.SCOPES | {"team_data.member"})},
            {"scopes": ["files.metadata.read"]},
            {"subject": "email@example.test"},
            {"root": asdict(TEAM_SPACE) | {"root_namespace_id": HOME}},
            {"root": asdict(TEAM_SPACE) | {"team_id": None}},
            {"root": asdict(PERSONAL) | {"team_member_id": MEMBER}},
            {"root": asdict(PERSONAL) | {"root_namespace_id": "001"}},
            {"root": asdict(PERSONAL) | {"home_path": "/Private"}},
            {"items": []},
            {"items": [{"item_id": "/work", "kind": "folder"}]},
            {"items": [{"item_id": "ns:123/Work", "kind": "folder"}]},
            {"items": [{"item_id": FILE, "kind": "file"}, {"item_id": FILE, "kind": "folder"}]},
            {"items": [{"item_id": FILE, "kind": "deleted"}]},
            {"access_token": "invalid token\nvalue"},
            {"expires_at": NOW},
            {"expires_at": float("inf")},
            {"refresh_token": "synthetic-should-not-be-retained"},
        ):
            with self.subTest(changes=changes.keys()), self.assertRaises(ProviderError):
                self.publish(**changes)
            self.assertEqual(self.manager.revision(ACCOUNT), 0)
            self.assertIsNone(self.manager.load(ACCOUNT))

    def test_expiry_and_epoch_change_cannot_rebind(self):
        self.publish()
        self.now = NOW + 600
        self.assertIsNone(self.manager.load(ACCOUNT))
        self.assertEqual(self.manager.revision(ACCOUNT), 1)
        self.assertFalse(self.manager.status(ACCOUNT)["connected"])
        self.epochs[p.NAMESPACE] += 1
        self.assertIsNone(self.manager.load(ACCOUNT))
