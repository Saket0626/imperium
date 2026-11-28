"""Exact candidate refusal and receipt semantics against a disposable journal."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from probe_twilio_duplicate_read import CandidateStore
from probe_tenant_queue import rehearse, NOW
import probe_tenant_queue as probe


class DuplicateReadTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.store = CandidateStore(Path(folder.name) / "pilot.sqlite3", clock=lambda: NOW)
        self.store.register(
            "fixture-owner", "+15555550101", "+15555550102", "AC" + "4" * 32, "America/Chicago"
        )
        self.store.set_provisioned("fixture-owner", verified=True)
        with self.store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='fixture-owner'")

    def snapshot(self):
        with self.store.read_db() as db:
            return tuple(
                tuple(tuple(row) for row in db.execute(f"SELECT * FROM {name} ORDER BY rowid"))
                for name in ("receipts", "messages", "tasks", "accounts")
            )

    def test_committed_exact_duplicate_and_conflict_do_not_write(self):
        self.assertEqual(self.store.receive("fixture-owner", "event-1", "hello there"), "accepted")
        baseline = self.snapshot()
        with patch.object(
            self.store, "db", side_effect=AssertionError("duplicate should not take write lock")
        ):
            self.assertEqual(self.store.receive("fixture-owner", "event-1", "hello there"), "duplicate")
            self.assertEqual(self.store.receive("fixture-owner", "event-1", "another body"), "refused")
        self.assertEqual(self.snapshot(), baseline)

    def test_simultaneous_first_arrival_remains_existing_atomic_transaction(self):
        with ThreadPoolExecutor(max_workers=2) as executor:
            result = list(
                executor.map(
                    lambda text: self.store.receive("fixture-owner", "new-event", text),
                    ("first body", "second body"),
                )
            )
        self.assertEqual(sorted(result), ["accepted", "refused"])
        with self.store.read_db() as db:
            self.assertEqual(
                db.execute("SELECT COUNT(*) FROM receipts WHERE event_id='new-event'").fetchone()[0], 1
            )
            self.assertEqual(
                db.execute("SELECT COUNT(*) FROM messages WHERE event_id='new-event'").fetchone()[0], 1
            )

    def test_exact_old_receipt_does_not_bypass_changed_route_or_source_proof(self):
        self.assertEqual(self.store.receive("fixture-owner", "event-1", "hello"), "accepted")
        with self.store.db() as db:
            db.execute("UPDATE accounts SET sms_provider='local' WHERE id='fixture-owner'")
        self.assertEqual(self.store.receive("fixture-owner", "event-1", "hello"), "refused")
        with self.store.db() as db:
            db.execute("UPDATE accounts SET sms_provider='twilio' WHERE id='fixture-owner'")
        self.assertEqual(
            self.store.receive("fixture-owner", "event-1", "hello", source_owner="+15555559999"), "refused"
        )
        self.assertEqual(self.store.receive("fixture-owner", "event-1", "hello"), "duplicate")

    def test_actual_signed_small_exact_rehearsal(self):
        with patch.object(probe, "Store", CandidateStore):
            result = rehearse(3, 2, 2)
        self.assertEqual(result["accepted"], 6)
        self.assertEqual(result["deduplicated"], 6)
        self.assertEqual(result["synthetic_submitted"], 6)
        self.assertEqual(result["actual_provider_requests"], 0)


if __name__ == "__main__":
    unittest.main()
