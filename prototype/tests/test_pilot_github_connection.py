"""Independent protected GitHub grant fixtures and real revocation boundary."""

import copy
from contextlib import closing
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from cryptography.fernet import Fernet

from imperium.pilot import github_provider as gh
from imperium.pilot.contracts import ProviderError
from imperium.pilot.github_connection import GitHubConnectionStore
import test_pilot_github_provider as http_fixture


class GitHubConnectionTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)
        self.key = Fernet.generate_key()
        self.epoch = 4
        self.now = http_fixture.NOW
        self.changes = []
        self.pending = False
        self.account = http_fixture.ACCOUNT
        self.creds = {
            "subject": http_fixture.SUBJECT,
            "scopes": [gh.METADATA_READ, gh.ISSUES_READ, gh.PULL_REQUESTS_READ],
            "repositories": [
                {"full_name": "Example/Widget", "id": http_fixture.REPO_ID},
                {"full_name": "Example/Another", "id": 19},
            ],
            "access_token": http_fixture.TOKEN,
            "expires_at": self.now + 1000,
        }
        self.manager = self.make()

    def make(self):
        return GitHubConnectionStore(
            self.directory,
            self.key,
            current_epoch=lambda account: self.epoch if account == self.account else None,
            on_change=self.change,
            clock=lambda: self.now,
        )

    def change(self, namespace, account_id, expected_epoch, revision, event):
        self.assertEqual(namespace, gh.NAMESPACE)
        self.assertEqual(account_id, self.account)
        self.assertEqual(expected_epoch, self.epoch)
        if self.pending:
            raise ValueError("simulated-publication-fault")
        self.epoch += 1
        self.changes.append((namespace, account_id, expected_epoch, revision, event))
        return self.epoch

    def publish(self):
        return self.manager.publish(
            self.account, expected_revision=0, expected_epoch=self.epoch, credentials=self.creds
        )

    def test_encrypted_grant_canonical_repository_ids_and_no_status_secrets(self):
        self.assertEqual(self.publish(), 1)
        self.assertEqual(self.epoch, 5)
        grant = self.manager.load(self.account)
        self.assertEqual(grant.namespace, gh.NAMESPACE)
        self.assertEqual(grant.subject, http_fixture.SUBJECT)
        self.assertEqual(grant.account_epoch, self.epoch)
        self.assertEqual(grant.revision, 1)
        self.assertEqual(grant.access_token, self.creds["access_token"])
        self.assertEqual(
            grant.repositories,
            (
                gh.RepositoryBinding("example/another", 19),
                gh.RepositoryBinding(http_fixture.REPO, http_fixture.REPO_ID),
            ),
        )
        self.assertEqual(self.make().load(self.account), grant)
        self.assertNotIn(http_fixture.TOKEN, repr(grant))
        status = self.manager.status(self.account)
        self.assertTrue(status["connected"])
        for forbidden in (
            self.creds["access_token"],
            self.creds["subject"],
            "example/widget",
            "example/another",
        ):
            self.assertNotIn(forbidden, repr(status))
        raw = self.manager.path.read_bytes()
        self.assertNotIn(http_fixture.TOKEN.encode(), raw)
        self.assertNotIn(b"example/widget", raw)
        with closing(sqlite3.connect(self.manager.path)) as db:
            row = db.execute(
                "SELECT epoch,state,payload FROM read_grants WHERE account=?", (self.account,)
            ).fetchone()
        self.assertEqual(row[:2], (self.epoch, "connected"))
        self.assertIsInstance(row[2], bytes)

    def test_refuse_broad_permissions_classic_tokens_expiry_or_repository_ambiguity(self):
        cases = [
            {"scopes": [gh.ISSUES_READ]},
            {"scopes": [gh.METADATA_READ, "contents:read"]},
            {"scopes": [gh.METADATA_READ, gh.METADATA_READ]},
            {"subject": "username"},
            {"subject": "0"},
            {"access_token": "ghp_not_a_fine_grained_token"},
            {"expires_at": None},
            {"expires_at": 0},
            {"repositories": []},
            {"repositories": [{"full_name": "example/*", "id": 1}]},
            {"repositories": [{"full_name": "example/..", "id": 1}]},
            {"repositories": [{"full_name": "example/widget", "id": True}]},
            {
                "repositories": [
                    {"full_name": "Example/Widget", "id": 1},
                    {"full_name": "example/widget", "id": 2},
                ]
            },
            {
                "repositories": [
                    {"full_name": "Example/Widget", "id": 1},
                    {"full_name": "example/other", "id": 1},
                ]
            },
            {"repositories": [{"full_name": "example/widget", "id": 1, "permissions": ["write"]}]},
            {"origin": "https://enterprise.example.test"},
        ]
        for update in cases:
            with (
                self.subTest(update=repr(update)[:60]),
                self.assertRaisesRegex(ProviderError, "read-grant-credential-invalid"),
            ):
                self.manager.publish(
                    self.account,
                    expected_revision=0,
                    expected_epoch=self.epoch,
                    credentials=copy.deepcopy(self.creds) | update,
                )
        with self.assertRaisesRegex(ProviderError, "read-grant-expired"):
            self.manager.publish(
                self.account,
                expected_revision=0,
                expected_epoch=self.epoch,
                credentials=self.creds | {"expires_at": self.now - 1},
            )
        self.assertEqual(self.changes, [])
        self.assertIsNone(self.manager.load(self.account))

    def test_staged_connection_is_unreadable_then_recover_and_revoke(self):
        self.pending = True
        with self.assertRaisesRegex(ProviderError, "read-grant-publication-pending"):
            self.publish()
        self.assertIsNone(self.manager.load(self.account))
        self.assertEqual(self.manager.status(self.account)["reason"], "pending-connect")
        self.pending = False
        reopened = self.make()
        self.assertEqual(reopened.recover(self.account), 1)
        self.assertEqual(reopened.load(self.account).account_epoch, 5)
        self.assertEqual(reopened.revoke(self.account, expected_revision=1, expected_epoch=5), 2)
        self.assertIsNone(reopened.load(self.account))
        self.assertEqual(reopened.status(self.account)["reason"], "revoked")
        with closing(sqlite3.connect(self.manager.path)) as db:
            self.assertEqual(
                db.execute("SELECT state,payload FROM read_grants").fetchone(), ("revoked", None)
            )
        self.assertEqual([item[4] for item in self.changes], ["connected", "revoked"])
        with self.assertRaises(ProviderError):
            reopened.publish(self.account, expected_revision=1, expected_epoch=5, credentials=self.creds)

    def test_owner_epoch_and_expiration_fence_without_token_fallback(self):
        self.publish()
        self.assertIsNotNone(self.manager.load(self.account))
        self.now = self.creds["expires_at"]
        self.assertIsNone(self.manager.load(self.account))
        self.assertEqual(self.manager.status(self.account)["reason"], "expired")
        self.now = http_fixture.NOW
        self.epoch += 1
        self.assertIsNone(self.manager.load(self.account))
        self.assertEqual(self.manager.status(self.account)["reason"], "owner-epoch-changed")

    def test_actual_loopback_read_cannot_publish_after_protected_grant_revoked(self):
        self.publish()
        grant = self.manager.load(self.account)

        def revoke():
            self.manager.revoke(
                self.account, expected_revision=grant.revision, expected_epoch=grant.account_epoch
            )

        fixture = http_fixture.FixtureServer(
            [
                http_fixture.identity(),
                http_fixture.response(http_fixture.REPO_PATH, http_fixture.repository()),
                http_fixture.response(http_fixture.ISSUE_PATH, http_fixture.issue(), hook=revoke),
            ]
        )
        self.addCleanup(fixture.close)
        session = http_fixture.LocalOnlySession(fixture)
        self.addCleanup(session.close)
        connector = gh.GitHubReadConnector(
            self.account,
            grant.subject,
            grant.revision,
            grant.account_epoch,
            self.manager.load,
            session=session,
            clock=lambda: self.now,
        )
        self.addCleanup(connector.close)
        with self.assertRaisesRegex(ProviderError, "github-connection-changed"):
            connector.execute(gh.ISSUE_GET, http_fixture.ARGS, "fixture-operation", lambda: True)
        self.assertIsNone(self.manager.load(self.account))
        self.assertEqual(
            [item["path"] for item in fixture.calls],
            ["/user", http_fixture.REPO_PATH, http_fixture.ISSUE_PATH],
        )
        self.assertEqual(fixture.responses, [])
        self.assertFalse(fixture.unexpected)


if __name__ == "__main__":
    unittest.main()
