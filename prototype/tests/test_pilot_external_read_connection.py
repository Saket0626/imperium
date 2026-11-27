"""Protected generic read-grant lifecycle and Workspace specialization; disposable only."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import dataclass, field
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import threading
import unittest
from unittest.mock import patch

from cryptography.fernet import Fernet

from imperium.pilot import google_workspace_provider as ws
from imperium.pilot.contracts import ProviderError
from imperium.pilot.external_read_connection import ExternalReadGrantStore
from imperium.pilot.google_workspace_connection import WorkspaceConnectionStore
from imperium.pilot.google import EncryptedTokenStore, SCOPES as GOOGLE_SCOPES
from test_pilot_google_workspace_provider import (
    FixtureServer,
    LocalOnlySession,
    identity,
    provider,
    row,
    DRIVE_PATH,
    ACCOUNT,
    SUBJECT,
    TOKEN,
    NOW,
)


class SharedFence:
    """Fixture shared journal CAS, indexed by namespace plus owner."""

    def __init__(self):
        self.lock = threading.Lock()
        self.epochs = {ACCOUNT: 0, "other": 0, "future-owner": 0}
        self.events = {}
        self.calls = []
        self.before = None
        self.fail = False

    def epoch(self, account):
        with self.lock:
            return self.epochs.get(account)

    def change(self, namespace, account, expected_epoch, revision, event):
        if self.before:
            self.before(namespace, account, expected_epoch, revision, event)
        with self.lock:
            self.calls.append((namespace, account, expected_epoch, revision, event))
            if self.fail:
                return None
            key = (namespace, account)
            prior = self.events.get(key)
            if prior and prior[:3] == (revision, expected_epoch, event):
                return prior[3] if self.epochs[account] == prior[3] else None
            if (prior and prior[0] >= revision) or self.epochs.get(account) != expected_epoch:
                return None
            epoch = expected_epoch + 1
            self.epochs[account] = epoch
            self.events[key] = (revision, expected_epoch, event, epoch)
            return epoch


@dataclass(frozen=True)
class FutureGrant:
    account: str
    revision: int
    epoch: int
    credential: str = field(repr=False)


def future_validate(fields):
    if (
        set(fields) != {"credential", "scopes", "expires_at"}
        or type(fields["credential"]) is not str
        or fields["scopes"] != ["synthetic:read"]
    ):
        raise ValueError("private fixture credential error")
    return fields


class ReadGrantLifecycleTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name)
        self.key = Fernet.generate_key()
        self.fence = SharedFence()
        self.now = NOW
        self.manager = self.open()

    def open(self, key=None):
        return WorkspaceConnectionStore(
            self.path / "workspace",
            self.key if key is None else key,
            current_epoch=self.fence.epoch,
            on_change=self.fence.change,
            clock=lambda: self.now,
        )

    def publish(self, manager=None, account=ACCOUNT, **changes):
        manager = self.manager if manager is None else manager
        return manager.publish(
            account,
            **(
                {
                    "expected_revision": manager.revision(account),
                    "expected_epoch": self.fence.epoch(account),
                    "subject": SUBJECT,
                    "scopes": ws.SCOPES,
                    "access_token": TOKEN,
                    "expires_at": self.now + 3600,
                }
                | changes
            ),
        )

    def revoke(self, manager=None, account=ACCOUNT, **changes):
        manager = self.manager if manager is None else manager
        return manager.revoke(
            account,
            **(
                {"expected_revision": manager.revision(account), "expected_epoch": self.fence.epoch(account)}
                | changes
            ),
        )

    def future(self):
        return ExternalReadGrantStore(
            self.path / "future",
            self.key,
            namespace="future-read",
            validate_credentials=future_validate,
            materialize=lambda account, revision, epoch, fields: FutureGrant(
                account, revision, epoch, fields["credential"]
            ),
            current_epoch=self.fence.epoch,
            on_change=self.fence.change,
            clock=lambda: self.now,
        )

    def test_protected_round_trip_separate_namespace_and_existing_google_grant_unchanged(self):
        google = EncryptedTokenStore(self.path / "google", Fernet.generate_key())
        original = {
            "access_token": "old-fixture-google",
            "refresh_token": "old-fixture-refresh",
            "client_id": "old-fixture-client",
            "client_secret": "old-fixture-secret",
            "expires_at": NOW + 3600,
            "scopes": list(GOOGLE_SCOPES),
            "email": "owner@example.test",
            "subject": "separate-google-subject",
        }
        google.save(ACCOUNT, original)
        google_before = Path(google.path).read_bytes()
        self.assertEqual(self.manager.status(ACCOUNT)["reason"], "not-connected")
        self.assertEqual(self.publish(), 1)
        grant = self.open().load(ACCOUNT)
        self.assertIsInstance(grant, ws.WorkspaceGrant)
        self.assertEqual(
            (grant.namespace, grant.account_id, grant.subject, grant.revision, grant.account_epoch),
            (ws.NAMESPACE, ACCOUNT, SUBJECT, 1, 1),
        )
        self.assertEqual(grant.scopes, ws.SCOPES)
        self.assertEqual(grant.access_token, TOKEN)
        self.assertNotIn(TOKEN, repr(grant))
        status = self.manager.status(ACCOUNT)
        self.assertEqual(
            status,
            {
                "namespace": ws.NAMESPACE,
                "connected": True,
                "reason": "connected",
                "revision": 1,
                "epoch": 1,
                "scopes": sorted(ws.SCOPES),
                "expires_at": NOW + 3600,
            },
        )
        self.assertNotIn("subject", status)
        raw = self.manager.path.read_bytes()
        self.assertNotIn(TOKEN.encode(), raw)
        self.assertNotIn(SUBJECT.encode(), raw)
        self.assertEqual(Path(google.path).read_bytes(), google_before)
        self.assertEqual(google.load(ACCOUNT)["access_token"], original["access_token"])
        self.assertEqual(self.fence.calls, [(ws.NAMESPACE, ACCOUNT, 0, 1, "connected")])

    def test_strict_scope_and_subject_validation_no_stage_or_callback(self):
        invalid = (
            {"scopes": list(GOOGLE_SCOPES)},
            {"scopes": list(ws.SCOPES) + list(GOOGLE_SCOPES)},
            {"scopes": [ws.DRIVE_METADATA_SCOPE, ws.IDENTITY_SCOPE]},
            {"scopes": [ws.IDENTITY_SCOPE, ws.IDENTITY_EMAIL]},
            {"scopes": list(ws.SCOPES) + [ws.DRIVE_METADATA_SCOPE]},
            {"subject": "bad\nsubject"},
            {"access_token": "bad header"},
            {"expires_at": NOW},
            {"expires_at": float("inf")},
        )
        for change in invalid:
            with self.subTest(change=list(change)):
                with self.assertRaises(ProviderError):
                    self.publish(**change)
                self.assertEqual(self.manager.revision(ACCOUNT), 0)
                self.assertEqual(self.fence.calls, [])
        self.publish(scopes=(ws.IDENTITY_SCOPE, ws.IDENTITY_EMAIL, ws.DOCS_READ_SCOPE))
        self.assertNotIn(ws.DRIVE_METADATA_SCOPE, self.manager.load(ACCOUNT).scopes)
        self.assertEqual(
            self.manager.status(ACCOUNT)["scopes"],
            sorted((ws.IDENTITY_SCOPE, ws.IDENTITY_EMAIL, ws.DOCS_READ_SCOPE)),
        )
        with self.assertRaisesRegex(ProviderError, "read-grant-connection-changed"):
            self.publish(expected_revision=0)
        self.assertEqual(self.manager.revision(ACCOUNT), 1)

    def test_pending_and_failed_callback_recovery_is_exact_and_idempotent(self):
        self.fence.fail = True
        with self.assertRaisesRegex(ProviderError, "read-grant-publication-pending"):
            self.publish()
        self.assertEqual(self.manager.revision(ACCOUNT), 1)
        self.assertEqual(self.manager.status(ACCOUNT)["reason"], "pending-connect")
        self.assertIsNone(self.manager.load(ACCOUNT))
        with self.assertRaisesRegex(ProviderError, "read-grant-publication-pending"):
            self.publish()
        self.fence.fail = False
        self.assertEqual(self.open().recover(ACCOUNT), 1)
        self.assertEqual(self.manager.load(ACCOUNT).account_epoch, 1)
        self.assertEqual(self.manager.recover(ACCOUNT), 1)
        self.assertEqual(self.fence.calls, [(ws.NAMESPACE, ACCOUNT, 0, 1, "connected")] * 2)
        self.fence.fail = True
        with self.assertRaisesRegex(ProviderError, "read-grant-publication-pending"):
            self.revoke()
        self.assertEqual(self.manager.status(ACCOUNT)["reason"], "pending-revoke")
        self.assertIsNone(self.manager.load(ACCOUNT))
        with closing(sqlite3.connect(self.manager.path)) as db:
            self.assertIsNone(
                db.execute("SELECT payload FROM read_grants WHERE account=?", (ACCOUNT,)).fetchone()[0]
            )
        self.fence.fail = False
        self.assertEqual(self.open().recover(ACCOUNT), 2)
        self.assertEqual(self.manager.status(ACCOUNT)["reason"], "revoked")
        self.assertIsNone(self.manager.load(ACCOUNT))

    def test_crash_after_shared_fence_before_credential_publication_recovers(self):
        original = self.manager._encode
        calls = 0

        def encode(*args):
            nonlocal calls
            calls += 1
            if calls == 2:
                raise ProviderError("synthetic-crash-after-fence")
            return original(*args)

        with patch.object(self.manager, "_encode", side_effect=encode):
            with self.assertRaisesRegex(ProviderError, "synthetic-crash-after-fence"):
                self.publish()
        self.assertEqual(self.fence.epoch(ACCOUNT), 1)
        self.assertEqual(self.manager.status(ACCOUNT)["reason"], "pending-connect")
        self.assertIsNone(self.manager.load(ACCOUNT))
        self.assertEqual(self.open().recover(ACCOUNT), 1)
        self.assertEqual(self.manager.load(ACCOUNT).account_epoch, 1)
        self.assertEqual(self.fence.calls, [(ws.NAMESPACE, ACCOUNT, 0, 1, "connected")] * 2)

    def test_concurrent_publish_cas_and_superseded_pending_grant_cannot_return(self):
        barrier = threading.Barrier(2)

        def contender():
            barrier.wait(3)
            try:
                return self.publish(expected_revision=0, expected_epoch=0)
            except ProviderError as error:
                return error.code

        with ThreadPoolExecutor(max_workers=2) as workers:
            outcomes = list(workers.map(lambda _: contender(), range(2)))
        self.assertEqual(outcomes.count(1), 1)
        self.assertEqual(self.manager.revision(ACCOUNT), 1)
        self.assertEqual(self.fence.epoch(ACCOUNT), 1)
        self.revoke()
        entered, released = threading.Event(), threading.Event()

        def block(namespace, account, expected_epoch, revision, event):
            if revision == 3 and event == "connected":
                entered.set()
                self.assertTrue(released.wait(3))

        self.fence.before = block
        with ThreadPoolExecutor(max_workers=2) as workers:
            first = workers.submit(self.publish)
            self.assertTrue(entered.wait(3))
            try:
                self.assertIsNone(self.manager.load(ACCOUNT))
                self.assertEqual(self.revoke(), 4)
                self.assertEqual(self.manager.status(ACCOUNT)["reason"], "revoked")
            finally:
                released.set()
            with self.assertRaises(ProviderError):
                first.result(3)
        self.assertEqual(self.manager.revision(ACCOUNT), 4)
        self.assertIsNone(self.manager.load(ACCOUNT))

    def test_wrong_key_row_swap_revision_tamper_and_local_revoke(self):
        self.publish()
        self.publish(account="other", subject="other-subject", access_token="other-fixture-token")
        wrong = self.open(Fernet.generate_key())
        self.assertEqual(wrong.status(ACCOUNT)["reason"], "read-grant-store-locked")
        with self.assertRaisesRegex(ProviderError, "read-grant-store-locked"):
            wrong.load(ACCOUNT)
        with closing(sqlite3.connect(self.manager.path)) as db, db:
            own, other = [
                db.execute("SELECT payload FROM read_grants WHERE account=?", (name,)).fetchone()[0]
                for name in (ACCOUNT, "other")
            ]
            db.execute("UPDATE read_grants SET payload=? WHERE account=?", (other, ACCOUNT))
        self.assertEqual(self.manager.status(ACCOUNT)["reason"], "read-grant-store-locked")
        self.assertEqual(self.manager.load("other").subject, "other-subject")
        with closing(sqlite3.connect(self.manager.path)) as db, db:
            db.execute("UPDATE read_grants SET payload=?,revision=2 WHERE account=?", (own, ACCOUNT))
        self.assertEqual(self.manager.status(ACCOUNT)["reason"], "read-grant-store-locked")
        # Tombstoning requires the exact current local revision/epoch, not a decryptable key.
        self.assertEqual(self.revoke(wrong), 3)
        self.assertEqual(self.manager.status(ACCOUNT)["reason"], "revoked")
        self.assertIsNone(self.manager.load(ACCOUNT))
        self.assertEqual(self.manager.load("other").subject, "other-subject")

    def test_expired_or_changed_owner_epoch_cannot_load_and_reconnect_needs_fresh_revision(self):
        self.publish(expires_at=NOW + 10)
        self.now += 11
        self.assertEqual(self.manager.status(ACCOUNT)["reason"], "expired")
        self.assertIsNone(self.manager.load(ACCOUNT))
        self.assertEqual(self.publish(), 2)
        self.fence.epochs[ACCOUNT] += 1
        self.assertEqual(self.manager.status(ACCOUNT)["reason"], "owner-epoch-changed")
        self.assertIsNone(self.manager.load(ACCOUNT))
        self.assertEqual(self.revoke(), 3)
        self.assertEqual(self.manager.status(ACCOUNT)["reason"], "revoked")
        self.assertEqual(self.publish(), 4)
        self.assertEqual(self.manager.load(ACCOUNT).revision, 4)

    def test_generic_second_provider_cannot_import_workspace_ciphertext_even_same_key(self):
        self.publish()
        future = self.future()
        credentials = {
            "credential": "future-synthetic-secret",
            "scopes": ["synthetic:read"],
            "expires_at": None,
        }
        self.assertEqual(
            future.publish("future-owner", expected_revision=0, expected_epoch=0, credentials=credentials), 1
        )
        self.assertEqual(
            future.load("future-owner"), FutureGrant("future-owner", 1, 1, "future-synthetic-secret")
        )
        self.assertEqual(future.status("future-owner")["namespace"], "future-read")
        self.assertNotIn("future-synthetic-secret", str(future.status("future-owner")))
        self.assertEqual(self.fence.calls[-1], ("future-read", "future-owner", 0, 1, "connected"))
        with closing(sqlite3.connect(self.manager.path)) as db:
            blob = db.execute("SELECT payload FROM read_grants WHERE account=?", (ACCOUNT,)).fetchone()[0]
        # Same row/account/revision/epoch and same key, different namespace.
        with closing(sqlite3.connect(future.path)) as db, db:
            db.execute("INSERT INTO read_grants VALUES(?,?,?,?,?)", (ACCOUNT, 1, 1, "connected", blob))
        self.assertEqual(future.status(ACCOUNT)["reason"], "read-grant-store-locked")
        self.assertEqual(self.manager.load(ACCOUNT).subject, SUBJECT)

    def test_actual_workspace_connector_uses_managed_grant_and_inflight_revoke(self):
        self.publish()
        initial = self.manager.load(ACCOUNT)
        server = FixtureServer(
            [
                identity(),
                provider(DRIVE_PATH, {"files": [row()], "incompleteSearch": False}),
                identity(),
                identity(),
                provider(
                    DRIVE_PATH,
                    {"files": [row(name="Project private late result")], "incompleteSearch": False},
                    hook=self.revoke,
                ),
            ]
        )
        server.thread.start()
        session = LocalOnlySession(server.server)
        connector = ws.GoogleWorkspaceConnector(
            ACCOUNT,
            initial.subject,
            initial.revision,
            initial.account_epoch,
            self.manager.load,
            session=session,
            clock=lambda: self.now,
        )
        try:
            evidence = connector.execute(ws.DRIVE_SEARCH, {"name_prefix": "Project"}, "fixture", lambda: True)
            self.assertTrue(evidence.verified)
            self.assertEqual((evidence.data["account_epoch"], evidence.data["connection_revision"]), (1, 1))
            with self.assertRaisesRegex(ProviderError, "workspace-connection-changed"):
                connector.execute(ws.DRIVE_SEARCH, {"name_prefix": "Project"}, "fixture-late", lambda: True)
            self.assertEqual(self.manager.status(ACCOUNT)["reason"], "revoked")
            before = len(server.calls)
            with self.assertRaisesRegex(ProviderError, "workspace-connection-changed"):
                connector.execute(ws.DRIVE_SEARCH, {"name_prefix": "Project"}, "fixture-retry", lambda: True)
            self.assertEqual(len(server.calls), before)
            self.assertEqual(before, 5)
            self.assertFalse(server.responses)
            self.assertFalse(server.unexpected)
        finally:
            connector.close()
            session.close()
            server.close()


if __name__ == "__main__":
    unittest.main()
