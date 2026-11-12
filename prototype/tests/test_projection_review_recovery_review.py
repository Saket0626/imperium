"""Recovery of one projection context. Disposable store only; not an admission.

A repeated confirm must not report a current review while the stored context
is unreadable, and a missing context must not surface as a raw constraint error.
"""
import sqlite3
import unittest

from imperium.broker import Rejected, database
from imperium.reviewed_obligations import ReviewedObligations
from tests import test_projection_review_store as store_tests


class ProjectionRecoveryReviewTests(unittest.TestCase):
    def setUp(self):
        self.base = store_tests.ProjectionStoreTests("test_current_read_planning_and_cross_window_dedup")
        self.base.setUp()
        self.addCleanup(self.base.doCleanups)

    def test_corrupt_context_replay_does_not_claim_a_current_review(self):
        _, rows, human, ctx = self.base.inputs()
        store = ReviewedObligations(self.base.broker)
        saved = self.base.admit(store, rows[0], human, ctx)
        with database(self.base.broker.task_path) as db:
            db.execute("UPDATE reviewed_projection_context SET context=?", ("{bad",))
        try:
            self.base.admit(store, rows[0], human, ctx)
            self.fail("corrupt context replay returned instead of projection review context corrupt")
        except Rejected as exc:
            self.assertEqual(str(exc), "projection review context corrupt")
        read = store.read([saved["id"]])
        self.assertEqual(read["rows"], [])
        self.assertEqual(read["omitted"][0]["reason"], "source-or-grant-stale")

    def test_missing_context_readmit_stays_one_row_without_integrity_error(self):
        _, rows, human, ctx = self.base.inputs()
        store = ReviewedObligations(self.base.broker)
        saved = self.base.admit(store, rows[0], human, ctx)
        with database(self.base.broker.task_path) as db:
            db.execute("DELETE FROM reviewed_projection_context WHERE review_id=?", (saved["id"],))
        try:
            self.base.admit(store, rows[0], human, ctx)
            self.fail("missing context readmit returned instead of projection review evidence missing")
        except Rejected as exc:
            self.assertEqual(str(exc), "projection review evidence missing")
        except sqlite3.IntegrityError:
            self.fail("missing context readmit raised IntegrityError on reviewed_obligations.projection_key")
        self.assertEqual([item["id"] for item in store.inspect()["items"]], [saved["id"]])
        read = store.read([saved["id"]])
        self.assertEqual(read["rows"], [])
        self.assertEqual(read["omitted"][0]["reason"], "source-or-grant-stale")

    def test_corrupt_citation_read_is_omitted_without_a_parser_error(self):
        _, rows, human, ctx = self.base.inputs()
        store = ReviewedObligations(self.base.broker)
        saved = self.base.admit(store, rows[0], human, ctx)
        with database(self.base.broker.task_path) as db:
            db.execute("UPDATE reviewed_obligations SET citation=? WHERE id=?", ("{bad", saved["id"]))
        read = store.read([saved["id"]])
        self.assertEqual(read["rows"], [])
        self.assertEqual(read["omitted"], [{"id": saved["id"], "reason": "source-or-grant-stale"}])
        self.assertEqual([item["id"] for item in store.inspect()["items"]], [saved["id"]])
        self.assertEqual(self.base.broker.effects(), [])
