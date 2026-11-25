"""Disposable encrypted Canvas connection and publication lifecycle tests."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import threading
import unittest

from cryptography.fernet import Fernet

from imperium.pilot.canvas_connection import CanvasConnectionStore
from imperium.pilot.canvas_provider import ASSIGNMENTS_SCOPE, COURSES, COURSES_SCOPE, CanvasConnector
from imperium.pilot.contracts import ProviderError


ORIGIN = "https://campus.example.test"
PRINCIPAL = "888888888888888888"
ACCOUNT = "owner"
TOKEN = "synthetic-fixture-secret-not-real-0001"
ROTATED = "synthetic-rotated-fixture-secret-0002"
SCOPES = (COURSES_SCOPE, ASSIGNMENTS_SCOPE)


class SharedFence:
    """Model the shared-store revision fence; no real account or provider."""

    def __init__(self):
        self.lock = threading.Lock()
        self.epochs = {ACCOUNT: 0, "other": 0}
        self.applied = {}
        self.before = None
        self.after = None

    def current_epoch(self, account):
        with self.lock:
            return self.epochs.get(account)

    def change(self, account, expected_epoch, revision, event):
        if self.before:
            self.before(account, revision, event)
        with self.lock:
            previous = self.applied.get(account)
            if previous and previous[0] == revision:
                result = previous[3] if previous[1:3] == (expected_epoch, event) else None
            elif previous and previous[0] > revision or self.epochs.get(account) != expected_epoch:
                result = None
            else:
                result = expected_epoch + 1
                self.epochs[account] = result
                self.applied[account] = (revision, expected_epoch, event, result)
        if self.after:
            self.after(account, revision, event)
        return result

    def bump(self, account):
        with self.lock:
            self.epochs[account] += 1


class CanvasConnectionTests(unittest.TestCase):
    def setUp(self):
        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = Path(self.directory.name) / "protected"
        self.key = Fernet.generate_key()
        self.shared = SharedFence()
        self.now = 1000.0
        self.manager = self.open()

    def open(self, key=None):
        return CanvasConnectionStore(
            self.path,
            self.key if key is None else key,
            current_epoch=self.shared.current_epoch,
            on_change=self.shared.change,
            clock=lambda: self.now,
        )

    def publish(self, manager=None, account=ACCOUNT, **changes):
        manager = self.manager if manager is None else manager
        fields = {
            "expected_revision": manager.revision(account),
            "expected_epoch": self.shared.current_epoch(account),
            "origin": ORIGIN,
            "canvas_user_id": PRINCIPAL,
            "scopes": SCOPES,
            "access_token": TOKEN,
            "expires_at": None,
        }
        return manager.publish(account, **(fields | changes))

    def revoke(self, account=ACCOUNT, **changes):
        fields = {
            "expected_revision": self.manager.revision(account),
            "expected_epoch": self.shared.current_epoch(account),
        }
        return self.manager.revoke(account, **(fields | changes))

    def row(self, account=ACCOUNT):
        with closing(sqlite3.connect(self.path / "canvas.sqlite")) as db:
            return db.execute(
                "SELECT revision,epoch,state,payload FROM connections WHERE account=?", (account,)
            ).fetchone()

    def test_exact_encrypted_record_and_public_metadata(self):
        self.assertEqual(
            self.manager.status(ACCOUNT),
            {"connected": False, "reason": "not-connected", "revision": 0, "epoch": 0},
        )
        self.assertEqual(self.publish(expires_at=1200.0), 1)
        grant = self.open().load(ACCOUNT)
        self.assertEqual(
            (grant.account_id, grant.origin, grant.canvas_user_id, grant.revision, grant.epoch),
            (ACCOUNT, ORIGIN, PRINCIPAL, 1, 1),
        )
        self.assertEqual(grant.access_token, TOKEN)
        self.assertEqual(grant.scopes, frozenset(SCOPES))
        status = self.manager.status(ACCOUNT)
        self.assertTrue(status["connected"])
        self.assertEqual(status["scopes"], sorted(SCOPES))
        self.assertEqual(status["expires_at"], 1200.0)
        self.assertNotIn("access_token", status)
        self.assertNotIn(TOKEN, repr(grant))
        self.assertNotIn(TOKEN, json.dumps(status))
        stored = self.manager.path.read_bytes()
        for private in (TOKEN, ORIGIN, PRINCIPAL, COURSES_SCOPE):
            self.assertNotIn(private.encode(), stored)
        self.assertEqual(self.row()[:3], (1, 1, "connected"))
        self.assertEqual(self.manager.revision("other"), 0)
        self.assertIsNone(self.manager.load("other"))

    def test_rotation_revoke_and_explicit_reconnect_advance_revision(self):
        self.assertEqual(self.publish(), 1)
        old = self.manager.load(ACCOUNT)
        self.assertEqual(self.publish(access_token=ROTATED), 2)
        fresh = self.manager.load(ACCOUNT)
        self.assertNotEqual(fresh, old)
        self.assertEqual((fresh.revision, fresh.epoch, fresh.access_token), (2, 2, ROTATED))
        with self.assertRaisesRegex(ProviderError, "connection-changed"):
            self.publish(expected_revision=1, access_token=TOKEN)
        self.assertEqual(self.revoke(), 3)
        self.assertIsNone(self.manager.load(ACCOUNT))
        self.assertEqual(self.row(), (3, 3, "revoked", None))
        with self.assertRaises(ProviderError):
            self.publish(expected_revision=2, expected_epoch=2)
        self.assertEqual(self.publish(access_token=TOKEN), 4)
        self.assertEqual(self.manager.load(ACCOUNT).revision, 4)
        self.assertEqual(self.shared.current_epoch(ACCOUNT), 4)

    def test_compare_and_publish_race_only_one_winner(self):
        barrier = threading.Barrier(2)

        def competing(token):
            manager = self.open()
            barrier.wait(timeout=5)
            try:
                return self.publish(manager, expected_revision=0, expected_epoch=0, access_token=token)
            except ProviderError as error:
                return error.code

        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(competing, (TOKEN, ROTATED)))
        self.assertEqual(sum(result == 1 for result in results), 1)
        self.assertEqual(self.manager.revision(ACCOUNT), 1)
        self.assertEqual(self.shared.current_epoch(ACCOUNT), 1)
        self.assertIn(self.manager.load(ACCOUNT).access_token, (TOKEN, ROTATED))

    def test_torn_before_and_after_shared_fence_recover_exact_once(self):
        def crash(*_):
            raise RuntimeError(TOKEN)  # Fault never becomes observable error text.

        for before in (True, False):
            account = ACCOUNT if before else "other"
            if before:
                self.shared.before = crash
            else:
                self.shared.after = crash
            with self.assertRaisesRegex(ProviderError, "publication-pending") as error:
                self.publish(account=account)
            self.assertNotIn(TOKEN, str(error.exception))
            self.assertEqual(self.row(account)[2], "pending-connect")
            self.assertIsNone(self.manager.load(account))
            self.assertEqual(self.manager.status(account)["reason"], "pending-connect")
            self.shared.before = self.shared.after = None
            self.assertEqual(self.open().recover(account), 1)
            self.assertEqual(self.open().recover(account), 1)
            self.assertEqual(self.shared.current_epoch(account), 1)
            self.assertEqual(self.open().load(account).revision, 1)

    def test_revocation_tombstone_persists_even_if_shared_fence_fails(self):
        self.publish()
        self.shared.before = lambda *_: (_ for _ in ()).throw(RuntimeError(TOKEN))
        with self.assertRaisesRegex(ProviderError, "publication-pending"):
            self.revoke()
        self.assertIsNone(self.manager.load(ACCOUNT))
        self.assertEqual(self.row(), (2, 1, "pending-revoke", None))
        self.assertEqual(self.manager.revision(ACCOUNT), 2)
        self.shared.before = None
        self.assertEqual(self.open().recover(ACCOUNT), 2)
        self.assertEqual(self.row(), (2, 2, "revoked", None))
        self.assertIsNone(self.manager.load(ACCOUNT))

    def test_revoke_supersedes_pending_connect_and_old_finisher_cannot_resurrect(self):
        entered, release = threading.Event(), threading.Event()

        def block(_, revision, event):
            if revision == 1 and event == "connected":
                entered.set()
                if not release.wait(5):
                    raise RuntimeError("fixture release timed out")

        self.shared.before = block
        with ThreadPoolExecutor(max_workers=1) as executor:
            pending = executor.submit(self.publish)
            try:
                self.assertTrue(entered.wait(5))
                self.assertEqual(self.manager.revision(ACCOUNT), 1)
                self.assertIsNone(self.manager.load(ACCOUNT))
                with self.assertRaisesRegex(ProviderError, "publication-pending"):
                    self.publish()
                self.assertEqual(self.revoke(), 2)
            finally:
                release.set()
            with self.assertRaises(ProviderError):
                pending.result(timeout=5)
        self.assertEqual(self.row(), (2, 1, "revoked", None))
        self.assertEqual(self.shared.applied[ACCOUNT][2], "revoked")
        self.assertIsNone(self.manager.load(ACCOUNT))

    def test_epoch_change_independent_account_disabled_and_expiry_gate(self):
        self.publish(expires_at=1010)
        self.publish(account="other")
        self.now = 1011
        self.assertEqual(self.manager.status(ACCOUNT)["reason"], "expired")
        self.assertIsNone(self.manager.load(ACCOUNT))
        self.assertIsNotNone(self.manager.load("other"))
        self.now = 1000
        self.shared.bump(ACCOUNT)
        self.assertEqual(self.manager.status(ACCOUNT)["reason"], "owner-epoch-changed")
        with self.assertRaisesRegex(ProviderError, "epoch-changed"):
            self.publish(expected_epoch=1)
        self.assertEqual(self.publish(), 2)
        self.assertEqual(self.manager.load(ACCOUNT).epoch, 3)
        self.shared.epochs[ACCOUNT] = None
        self.assertIsNone(self.manager.load(ACCOUNT))
        self.assertIsNotNone(self.manager.load("other"))

    def test_wrong_key_and_cross_account_ciphertext_fail_closed(self):
        self.publish()
        self.publish(account="other", access_token=ROTATED)
        locked = self.open(Fernet.generate_key())
        self.assertFalse(locked.status(ACCOUNT)["connected"])
        with self.assertRaisesRegex(ProviderError, "store-locked"):
            locked.load(ACCOUNT)
        with closing(sqlite3.connect(self.manager.path)) as db, db:
            db.execute("UPDATE connections SET payload=? WHERE account=?", (self.row()[3], "other"))
        self.assertFalse(self.manager.status("other")["connected"])
        with self.assertRaisesRegex(ProviderError, "store-locked"):
            self.manager.load("other")
        self.assertIsNotNone(self.manager.load(ACCOUNT))
        # Revocation does not need to decrypt a corrupt grant.
        self.assertEqual(self.revoke("other"), 2)
        self.assertIsNone(self.manager.load("other"))

    def test_credential_schema_and_no_arbitrary_payload(self):
        for changes in (
            {"origin": "http://campus.example.test"},
            {"canvas_user_id": "0001"},
            {"scopes": (COURSES_SCOPE, "url:POST|/api/v1/courses")},
            {"scopes": (ASSIGNMENTS_SCOPE,)},
            {"scopes": (COURSES_SCOPE, COURSES_SCOPE)},
            {"access_token": "invalid\r\nreview"},
            {"access_token": "x" * 4097},
            {"expires_at": True},
            {"expires_at": 999},
            {"expected_revision": True},
            {"expected_epoch": -1},
        ):
            with self.subTest(changes=changes), self.assertRaises(ProviderError):
                self.publish(**changes)
        self.assertEqual(self.manager.revision(ACCOUNT), 0)
        self.assertEqual(self.publish(scopes=(COURSES_SCOPE,)), 1)
        self.assertEqual(self.manager.load(ACCOUNT).scopes, frozenset({COURSES_SCOPE}))

    def test_actual_connector_contract_discards_fixture_result_after_revoke(self):
        self.publish()
        calls = []

        def transport(origin, path, token, timeout):
            calls.append((origin, path, token == TOKEN))
            self.revoke()
            return 200, "application/json", None, b'[{"id":42,"name":"Physics"}]', None

        connector = CanvasConnector(ACCOUNT, ORIGIN, PRINCIPAL, self.manager.load, _transport=transport)
        with self.assertRaisesRegex(ProviderError, "disconnected"):
            connector.execute(COURSES, {}, "fixture-operation", lambda: True)
        self.assertEqual(calls, [(ORIGIN, "/api/v1/courses?enrollment_type=student&per_page=10", True)])
        self.assertIsNone(self.manager.load(ACCOUNT))


if __name__ == "__main__":
    unittest.main()
