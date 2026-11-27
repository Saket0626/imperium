"""Protected local grant lifecycle, exact owner-literal plan, no external activity."""

from contextlib import closing
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from cryptography.fernet import Fernet

from imperium.pilot import notion_provider as n, notion_plan
from imperium.pilot.contracts import ProviderError
from imperium.pilot.notion_connection import NotionConnectionStore
from imperium.pilot.github_connection import GitHubConnectionStore
import test_pilot_notion_provider as f
import test_pilot_github_provider as g


class NotionConnectionTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)
        self.key = Fernet.generate_key()
        self.epochs = {n.NAMESPACE: 4, g.gh.NAMESPACE: 5}
        self.changes = []
        self.fault = False
        self.now = f.NOW
        self.creds = {
            "subject": f.SUBJECT,
            "workspace_id": f.WORKSPACE,
            "scopes": [n.CONTENT_READ],
            "page_ids": [f.PAGE.replace("-", "").upper(), f.OTHER],
            "access_token": f.TOKEN,
            "expires_at": self.now + 300,
        }
        self.manager = self.make(n.NAMESPACE)

    def make(self, namespace):
        cls = NotionConnectionStore if namespace == n.NAMESPACE else GitHubConnectionStore
        return cls(
            self.directory,
            self.key,
            current_epoch=lambda account: self.epochs[namespace] if account == f.ACCOUNT else None,
            on_change=self.change,
            clock=lambda: self.now,
        )

    def change(self, namespace, account, expected_epoch, revision, event):
        self.assertEqual(account, f.ACCOUNT)
        self.assertEqual(expected_epoch, self.epochs[namespace])
        if self.fault:
            raise RuntimeError("fixture publication interrupted")
        self.epochs[namespace] += 1
        self.changes.append((namespace, expected_epoch, revision, event))
        return self.epochs[namespace]

    def publish(self, creds=None):
        return self.manager.publish(
            f.ACCOUNT,
            expected_revision=0,
            expected_epoch=self.epochs[n.NAMESPACE],
            credentials=self.creds if creds is None else creds,
        )

    def test_encrypted_canonical_allowlist_and_secret_free_status(self):
        self.assertEqual(self.publish(), 1)
        grant = self.manager.load(f.ACCOUNT)
        self.assertEqual(grant.subject, f.SUBJECT)
        self.assertEqual(grant.workspace_id, f.WORKSPACE)
        self.assertEqual(grant.page_ids, (f.PAGE, f.OTHER))
        self.assertEqual(grant.account_epoch, self.epochs[n.NAMESPACE])
        self.assertEqual(grant, self.make(n.NAMESPACE).load(f.ACCOUNT))
        status = self.manager.status(f.ACCOUNT)
        self.assertTrue(status["connected"])
        for value in (f.TOKEN, f.SUBJECT, f.WORKSPACE, f.PAGE, f.OTHER):
            self.assertNotIn(value, repr(status))
            self.assertNotIn(value.encode(), self.manager.path.read_bytes())
        self.assertNotIn(f.TOKEN, repr(grant))
        with closing(sqlite3.connect(self.manager.path)) as db:
            row = db.execute("SELECT state,payload FROM read_grants WHERE account=?", (f.ACCOUNT,)).fetchone()
        self.assertEqual(row[0], "connected")
        self.assertIsInstance(row[1], bytes)

    def test_reject_broad_invalid_ambiguous_or_expired_grant(self):
        for changes in (
            {"scopes": ["content:write"]},
            {"scopes": ["content:read", "content:read"]},
            {"scopes": ["content:read", "users:read"]},
            {"scopes": []},
            {"workspace_id": "workspace name"},
            {"subject": "bot name"},
            {"page_ids": [f.PAGE, f.PAGE.replace("-", "")]},
            {"page_ids": []},
            {"page_ids": ["https://app.notion.com/p/" + f.PAGE]},
            {"page_ids": [None]},
            {"access_token": "not a token"},
            {"expires_at": float("inf")},
            {"expires_at": False},
            {"refresh_token": "not admitted"},
        ):
            with self.subTest(changes=changes), self.assertRaises(ProviderError):
                self.publish(self.creds | changes)
        with self.assertRaisesRegex(ProviderError, "read-grant-expired"):
            self.publish(self.creds | {"expires_at": self.now - 1})
        self.assertFalse(self.changes)
        self.assertIsNone(self.manager.load(f.ACCOUNT))

    def test_independent_peer_and_revoke_no_resurrection(self):
        peer = self.make(g.gh.NAMESPACE)
        peer.publish(
            f.ACCOUNT,
            expected_revision=0,
            expected_epoch=self.epochs[g.gh.NAMESPACE],
            credentials={
                "subject": g.SUBJECT,
                "scopes": [g.gh.METADATA_READ],
                "repositories": [{"full_name": g.REPO, "id": g.REPO_ID}],
                "access_token": g.TOKEN,
                "expires_at": self.now + 300,
            },
        )
        peer_before = peer.load(f.ACCOUNT)
        self.publish()
        self.assertEqual(peer_before, peer.load(f.ACCOUNT))
        previous = self.manager.load(f.ACCOUNT)
        self.manager.revoke(
            f.ACCOUNT, expected_revision=previous.revision, expected_epoch=previous.account_epoch
        )
        self.assertIsNone(self.manager.load(f.ACCOUNT))
        self.assertIsNone(self.make(n.NAMESPACE).load(f.ACCOUNT))
        self.assertEqual(peer_before, peer.load(f.ACCOUNT))
        with self.assertRaises(ProviderError):
            self.manager.publish(
                f.ACCOUNT,
                expected_revision=previous.revision,
                expected_epoch=previous.account_epoch,
                credentials=self.creds,
            )
        self.assertIsNone(self.manager.load(f.ACCOUNT))

    def test_pending_publication_unreadable_and_recover(self):
        self.fault = True
        with self.assertRaisesRegex(ProviderError, "read-grant-publication-pending"):
            self.publish()
        self.assertIsNone(self.manager.load(f.ACCOUNT))
        self.assertFalse(self.manager.status(f.ACCOUNT)["connected"])
        self.fault = False
        reopened = self.make(n.NAMESPACE)
        self.assertEqual(reopened.recover(f.ACCOUNT), 1)
        grant = reopened.load(f.ACCOUNT)
        self.assertEqual(grant.workspace_id, f.WORKSPACE)
        self.epochs[n.NAMESPACE] += 1
        self.assertIsNone(reopened.load(f.ACCOUNT))


class NotionPlanTests(unittest.TestCase):
    def test_owner_literal_canonical_and_multiple_ids_rejected(self):
        for text in (
            "Read Notion page ID " + f.PAGE,
            "Read Notion page " + f.PAGE + ".",
            "Read Notion Page ID: '" + f.PAGE.replace("-", "").upper() + "'",
        ):
            self.assertEqual(notion_plan.exact_arguments(text, n.PAGE_READ), {"page_id": f.PAGE})
        for text in (
            "Read the Notion project page",
            "Notion " + f.PAGE,
            "Read Notion page https://app.notion.com/p/" + f.PAGE,
            "Read Notion page ID " + f.PAGE + " or " + f.OTHER,
            "Read Notion page ID " + f.PAGE + "/children",
            "Read Notion page ID " + f.PAGE + ".test",
            "Read Notion page ID " + "0" * 32,
        ):
            self.assertIsNone(notion_plan.exact_arguments(text, n.PAGE_READ), text)
        self.assertIsNone(notion_plan.exact_arguments("Notion page " + f.PAGE, "notion.page.update"))
