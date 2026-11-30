"""Exact future local reminder atomic replacement, literal and no provider."""

from copy import deepcopy
from datetime import datetime
import json
import threading
import unittest
from unittest.mock import patch
from imperium.pilot import studio_reminder_replace as c, studio_reminders as r, local_review
from imperium.pilot.contracts import ProviderError
from imperium.pilot.local_voice import LocalVoiceSession
from test_pilot_local_review import LocalReviewTests

OLD = "2026-11-16T10:05:00-06:00"
NEW = "2026-11-16T10:10:00-06:00"
OLD_TEXT = "Pack the notebook."
NEW_TEXT = "Pack the blue notebook <literal>."


class ReminderReplacementTests(unittest.TestCase):
    def setUp(self):
        f = LocalReviewTests()
        f.setUp()
        self.addCleanup(f.doCleanups)
        self.f = f
        self.store = f.store
        f.session.close()
        f.session = LocalVoiceSession(f.pilot, "owner", browser_live=lambda: True, studio_origin=True)
        f.session.local_review_enabled = f.session.local_reminders_enabled = True
        self.addCleanup(f.session.close)
        f.pilot.local_reminders_enabled = True
        r.initialize(self.store)
        original = self.turn(
            f"Create local reminder at {OLD} in America/Chicago with exact text " + json.dumps(OLD_TEXT)
        )
        self.original = original["action_id"]
        review = local_review.prepare(f.session, self.original)
        self.assertEqual(local_review.approve(f.session, self.original, review["digest"]), "approved")
        self.assertTrue(local_review.run_approved(f.pilot, "owner", self.original))
        self.old_task = deepcopy(self.store.task(self.original))
        self.old = self.row(self.original)
        self.form = {
            "source_action_id": self.original,
            "source_digest": self.old["action_digest"],
            "at": NEW,
            "timezone": "America/Chicago",
            "text": NEW_TEXT,
        }
        self.before = deepcopy(f.http.calls)

    def turn(self, text):
        with patch.object(
            self.f.model, "respond", side_effect=AssertionError("exact replacement used model")
        ):
            return self.f.turn(text)

    def row(self, id):
        with self.store.read_db() as db:
            row = db.execute("SELECT * FROM studio_reminders WHERE action_id=?", (id,)).fetchone()
            return dict(row) if row else None

    def proposal(self, form=None):
        ans = self.turn(c.command(form or self.form))
        a = ans["action_id"]
        self.assertIsNotNone(a, ans)
        rv = local_review.prepare(self.f.session, a)
        self.assertEqual(
            rv["arguments"], {"at": (form or self.form)["at"], "text": (form or self.form)["text"]}
        )
        self.assertEqual(rv["replacement"]["original_action_id"], self.original)
        self.assertEqual(rv["replacement"]["original_text"], OLD_TEXT)
        self.assertEqual(self.row(self.original)["state"], "scheduled")
        self.assertIsNone(self.row(a))
        self.assertFalse(self.store.approve("owner", a))
        self.assertFalse(local_review.run_approved(self.f.pilot, "owner", a))
        self.assertEqual(self.f.http.calls, self.before)
        return a, rv

    def approve(self, a, v):
        self.assertEqual(local_review.approve(self.f.session, a, "0" * 64), "unavailable")
        self.assertEqual(local_review.approve(self.f.session, a, v["digest"]), "approved")

    def complete(self, a):
        self.assertEqual(self.store.task(a)["state"], "verified")
        self.assertEqual(self.row(self.original)["state"], "cancelled")
        self.assertEqual(self.row(a)["state"], "scheduled")
        self.assertEqual(self.row(a)["due_at"], datetime.fromisoformat(NEW).timestamp())
        self.assertEqual(self.store.task(self.original)["result"], self.old_task["result"])
        self.assertEqual(self.store.task(self.original)["args"], self.old_task["args"])
        self.assertEqual(self.f.http.calls, self.before)
        with self.store.read_db() as db:
            self.assertEqual(
                db.execute(
                    "SELECT count(*) FROM studio_reminders WHERE state IN ('scheduled','due')"
                ).fetchone()[0],
                1,
            )
            self.assertEqual(
                db.execute(
                    "SELECT count(*) FROM activity WHERE task_id=? AND event='studio-reminder-replaced'",
                    (self.original,),
                ).fetchone()[0],
                1,
            )

    def test_atomic_replacement_no_duplicate_or_old_notice(self):
        a, v = self.proposal()
        self.approve(a, v)
        self.assertTrue(local_review.run_approved(self.f.pilot, "owner", a))
        self.complete(a)
        self.assertFalse(local_review.run_approved(self.f.pilot, "owner", a))
        self.assertIsNone(self.turn(c.command(self.form))["action_id"])
        self.f.now = datetime.fromisoformat(OLD).timestamp() + 1
        self.assertEqual(r.tick(self.f.session)["due"], 0)
        self.assertEqual(r.notifications(self.f.session, self.f.session.context_generation()), [])
        self.f.now = datetime.fromisoformat(NEW).timestamp() + 1
        self.assertEqual(r.tick(self.f.session)["due"], 1)
        self.assertEqual(
            r.notifications(self.f.session, self.f.session.context_generation())[0]["action_id"], a
        )

    def test_effect_commit_failure_rolls_back_both(self):
        a, v = self.proposal()
        self.approve(a, v)
        task = local_review._claim(self.f.pilot, "owner", a)
        self.assertIsNotNone(task)
        with patch.object(self.store, "finish", return_value=False):
            with self.assertRaises(ProviderError):
                r.commit_approved(self.f.pilot, task)
        self.assertEqual(self.row(self.original), self.old)
        self.assertIsNone(self.row(a))
        with self.store.read_db() as db:
            self.assertEqual(
                db.execute(
                    "SELECT count(*) FROM activity WHERE task_id=? AND event='studio-reminder-replaced'",
                    (self.original,),
                ).fetchone()[0],
                0,
            )

    def test_due_during_atomic_commit_no_new_schedule(self):
        a, v = self.proposal()
        self.approve(a, v)
        task = local_review._claim(self.f.pilot, "owner", a)
        original = c.retire_original

        def advance(*args, **kwargs):
            self.f.now = datetime.fromisoformat(OLD).timestamp()
            return original(args[0], args[1], self.f.now)

        with patch.object(c, "retire_original", side_effect=advance):
            with self.assertRaises(ProviderError):
                r.commit_approved(self.f.pilot, task)
        self.assertEqual(self.row(self.original), self.old)
        self.assertIsNone(self.row(a))
        self.assertEqual(r.tick(self.f.session)["due"], 1)
        self.assertEqual(
            r.notifications(self.f.session, self.f.session.context_generation())[0]["action_id"],
            self.original,
        )

    def test_concurrent_scheduler_and_replacement_one_future_occurrence(self):
        a, v = self.proposal()
        self.approve(a, v)
        task = local_review._claim(self.f.pilot, "owner", a)
        barrier = threading.Barrier(2)
        errors = []

        def tick():
            try:
                barrier.wait(timeout=3)
                r.tick(self.f.session)
            except Exception as ex:
                errors.append(ex)

        thread = threading.Thread(target=tick)
        thread.start()
        barrier.wait(timeout=3)
        r.commit_approved(self.f.pilot, task)
        thread.join(3)
        self.assertFalse(thread.is_alive())
        self.assertFalse(errors)
        self.complete(a)
        self.f.now = datetime.fromisoformat(OLD).timestamp() + 1
        self.assertEqual(r.tick(self.f.session)["due"], 0)

    def test_noop_wrong_digest_and_source_cancel_before_approval(self):
        self.assertIsNone(self.turn(c.command(self.form | {"at": OLD, "text": OLD_TEXT}))["action_id"])
        self.assertIsNone(self.turn(c.command(self.form | {"source_digest": "0" * 64}))["action_id"])
        a, v = self.proposal()
        self.assertEqual(
            r.cancel(
                self.f.session, self.f.session.context_generation(), self.original, self.old["action_digest"]
            ),
            "cancelled",
        )
        self.assertEqual(local_review.approve(self.f.session, a, v["digest"]), "unavailable")
        self.assertIsNone(self.row(a))

    def test_cancelled_source_after_approval_no_replacement(self):
        a, v = self.proposal()
        self.approve(a, v)
        self.assertEqual(
            r.cancel(
                self.f.session, self.f.session.context_generation(), self.original, self.old["action_digest"]
            ),
            "cancelled",
        )
        local_review.run_approved(self.f.pilot, "owner", a)
        self.assertIsNone(self.row(a))
        self.assertEqual(self.row(self.original)["state"], "cancelled")
        self.assertNotEqual(self.store.task(a)["state"], "verified")

    def test_replacement_cancel_before_approval_leaves_original(self):
        a, v = self.proposal()
        self.assertTrue(local_review.cancel(self.f.session, a, v["digest"]))
        self.assertFalse(local_review.run_approved(self.f.pilot, "owner", a))
        self.assertEqual(self.row(self.original), self.old)
        self.assertIsNone(self.row(a))

    def test_route_or_session_end_after_approval_no_replace(self):
        a, v = self.proposal()
        self.approve(a, v)
        self.f.session.close()
        local_review.run_approved(self.f.pilot, "owner", a)
        self.assertEqual(self.row(self.original), self.old)
        self.assertIsNone(self.row(a))
