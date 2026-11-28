"""Protected independent GitLab grant, exact notebook/section pins and CAS."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from cryptography.fernet import Fernet
from imperium.pilot import gitlab_provider as p, microsoft_todo_provider as todo
from imperium.pilot.gitlab_connection import GitLabConnectionStore
from imperium.pilot.microsoft_todo_connection import MicrosoftTodoConnectionStore
from imperium.pilot.contracts import ProviderError
from test_pilot_gitlab_provider import (
    ACCOUNT,
    SUBJECT,
    CLIENT,
    TOKEN,
    PATH,
    OTHER_PATH,
    PROJECT,
    OTHER_PROJECT,
    NOW,
)


class GitLabConnectionTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.key = Fernet.generate_key()
        self.now = NOW
        self.epochs = {p.NAMESPACE: 0, todo.NAMESPACE: 0}
        self.manager = self.open_manager()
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

    def open_manager(self, key=None):
        return GitLabConnectionStore(
            self.root / "gitlab", self.key if key is None else key, **self.hooks(p.NAMESPACE)
        )

    def credentials(self, **changes):
        return {
            "subject": SUBJECT,
            "client_id": CLIENT,
            "scopes": sorted(p.SCOPES),
            "projects": [{"full_path": PATH, "project_id": PROJECT}],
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

    def test_protected_scope_peer_revoke_and_stale_cas(self):
        from test_pilot_microsoft_todo_provider import SUBJECT as PEER_SUBJECT, TENANT as PEER_TENANT

        self.peer.publish(
            ACCOUNT,
            expected_revision=0,
            expected_epoch=0,
            credentials={
                "subject": PEER_SUBJECT,
                "tenant_id": PEER_TENANT,
                "scopes": sorted(todo.SCOPES),
                "lists": [{"id": "AAMkPeerList=", "display_name": "Peer list"}],
                "access_token": "synthetic-todo-peer-token",
                "expires_at": NOW + 3600,
            },
        )
        prior = self.peer.load(ACCOUNT)
        self.assertEqual(
            self.publish(
                projects=[
                    {"full_path": OTHER_PATH, "project_id": OTHER_PROJECT},
                    {"full_path": PATH, "project_id": PROJECT},
                ]
            ),
            1,
        )
        grant = self.open_manager().load(ACCOUNT)
        self.assertEqual(
            (grant.namespace, grant.subject, grant.client_id, grant.revision, grant.account_epoch),
            (p.NAMESPACE, SUBJECT, CLIENT, 1, 1),
        )
        self.assertEqual(
            grant.projects,
            tuple(
                p.ProjectBinding(path, identifier)
                for path, identifier in sorted(((PATH, PROJECT), (OTHER_PATH, OTHER_PROJECT)))
            ),
        )
        self.assertEqual(grant.scopes, p.SCOPES)
        self.assertEqual(grant.access_token, TOKEN)
        self.assertNotIn(TOKEN, repr(grant))
        for private in (TOKEN, SUBJECT, CLIENT, PATH, OTHER_PATH, PROJECT, OTHER_PROJECT):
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

    def test_reject_broad_scope_invalid_or_duplicate_pin_and_raw_metadata(self):
        for changes in (
            {"scopes": ["api"]},
            {"scopes": ["read_api", "read_repository"]},
            {"scopes": ["read_user"]},
            {"scopes": ["read_api", "read_api"]},
            {"subject": "1234"},
            {"client_id": "fake-app"},
            {"projects": []},
            {"projects": [{"full_path": PATH, "project_id": PROJECT}] * 2},
            {
                "projects": [
                    {"full_path": PATH, "project_id": PROJECT},
                    {"full_path": OTHER_PATH, "project_id": PROJECT},
                ]
            },
            {
                "projects": [
                    {"full_path": PATH, "project_id": PROJECT},
                    {"full_path": PATH.upper(), "project_id": OTHER_PROJECT},
                ]
            },
            {"projects": [{"full_path": "https://gitlab.com/x/y", "project_id": PROJECT}]},
            {"projects": [{"full_path": PATH, "project_id": "gid://gitlab/Project/2147483648"}]},
            {"projects": [{"full_path": PATH, "project_id": "gid://gitlab/Issue/1"}]},
            {"projects": [{"full_path": PATH, "project_id": PROJECT, "name": "private"}]},
            {
                "projects": [
                    {"full_path": "Group/P" + str(i), "project_id": "gid://gitlab/Project/" + str(i + 1)}
                    for i in range(21)
                ]
            },
            {"expires_at": True},
            {"expires_at": NOW + p.MAX_ACCESS_SECONDS + 1},
            {"access_token": "bad\\nsecret"},
            {"refresh_token": "not allowed"},
        ):
            with self.subTest(changes=changes), self.assertRaises(ProviderError):
                self.publish(**changes)
        self.assertEqual(self.manager.revision(ACCOUNT), 0)
        self.assertEqual(self.epochs[p.NAMESPACE], 0)

    def test_expiry_epoch_cannot_rebind(self):
        self.publish()
        self.now = NOW + 601
        self.assertIsNone(self.manager.load(ACCOUNT))
        self.assertEqual(self.manager.status(ACCOUNT)["reason"], "expired")
        self.now = NOW
        self.epochs[p.NAMESPACE] += 1
        self.assertIsNone(self.manager.load(ACCOUNT))
        self.assertEqual(self.manager.status(ACCOUNT)["reason"], "owner-epoch-changed")
