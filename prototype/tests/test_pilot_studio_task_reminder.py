"""Exact selected Google task to local reminder; no further provider reads."""

from copy import deepcopy
import unittest
from imperium.pilot import local_review, studio_task_reminder as t, studio_reminders
from imperium.pilot.local_voice import LocalVoiceSession
from imperium.pilot.google_tasks_provider import NAMESPACE
from imperium.pilot.store import encode
from test_pilot_studio_task_calendar import TaskCalendarTests

AT = "2026-11-17T13:00:00-06:00"
LITERAL = "Prepare exact task <review>"


class TaskReminderTests(unittest.TestCase):
    def setUp(self):
        f = TaskCalendarTests()
        f.setUp()
        self.addCleanup(f.doCleanups)
        self.f = f
        self.store = f.store
        self.pilot = f.f.pilot
        self.session = f.f.session
        self.manager = f.manager
        self.action = f.source
        self.pilot.local_reminders_enabled = True
        self.session.local_reminders_enabled = True
        # Reminder handoff never requires Calendar write service.
        self.pilot.connector = None
        self.pilot.local_token_store = None
        self.view = self.preview()
        self.assertIsNotNone(self.view)
        self.assertEqual([r["task_id"] for r in self.view["tasks"]], ["Task_1", "Task_2"])
        self.form = self.form_for(self.view)
        self.before = deepcopy(f.f.http.calls)

    def binding(self):
        return self.session.context_generation(), self.session.generation

    def preview(self, action=None):
        return t.preview(self.session, *self.binding(), action or self.action)

    def form_for(self, view, index=0):
        row = view["tasks"][index]
        return (
            {k: view[k] for k in ("source_action_id", "source_digest", "timezone")}
            | {k: row[k] for k in ("task_id", "task_digest")}
            | {"at": AT, "text": LITERAL}
        )

    def turn(self, form=None):
        return self.f.turn(t.command(form or self.form))

    def proposal(self, form=None):
        result = self.turn(form)
        a = result["action_id"]
        self.assertIsNotNone(a, result)
        r = local_review.prepare(self.session, a)
        self.assertIsNotNone(r)
        self.assertEqual(r["arguments"], {"at": AT, "text": (form or self.form)["text"]})
        return a, r

    def rows(self):
        with self.store.read_db() as db:
            if not db.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='studio_reminders'"
            ).fetchone():
                return []
            return [dict(r) for r in db.execute("SELECT * FROM studio_reminders")]

    def revoke(self):
        self.manager.revoke(
            "owner",
            expected_revision=self.manager.revision("owner"),
            expected_epoch=self.store.read_admission_epoch(NAMESPACE, "owner"),
        )

    def verify_one(self):
        a, r = self.proposal()
        self.assertEqual(self.rows(), [])
        self.assertFalse(self.store.approve("owner", a))
        self.assertFalse(local_review.run_approved(self.pilot, "owner", a))
        self.assertEqual(local_review.approve(self.session, a, r["digest"]), "approved")
        self.assertTrue(local_review.run_approved(self.pilot, "owner", a))
        self.assertEqual(self.store.task(a)["state"], "verified", self.store.task(a)["error"])
        self.assertEqual(len(self.rows()), 1)
        self.assertEqual(self.rows()[0]["action_id"], a)
        self.assertFalse(local_review.run_approved(self.pilot, "owner", a))
        self.assertEqual(self.f.f.http.calls, self.before)
        self.f.f.assert_no_carrier()
        return a

    def test_exact_separate_approval_one_local_schedule_no_calendar_grant(self):
        a = self.verify_one()
        self.assertEqual(self.store.task(a)["result"]["notification"], "local-visual-only")
        self.assertIsNone(self.turn()["action_id"])
        self.assertEqual(len(self.rows()), 1)

    def test_wrong_identity_digest_zone_and_invalid_past_time(self):
        for form in (
            self.form | {"task_id": "Task_2"},
            self.form | {"task_digest": "0" * 64},
            self.form | {"source_digest": "0" * 64},
            self.form | {"timezone": "America/New_York"},
            self.form | {"at": "2026-11-15T13:00:00-06:00"},
        ):
            self.assertIsNone(self.turn(form)["action_id"])
        self.assertEqual(self.rows(), [])

    def test_newer_exact_read_retires_old_and_duplicate_across_fresh_read(self):
        a = self.verify_one()
        newer = self.f.read()
        self.assertIsNone(self.preview(self.action))
        view = self.preview(newer)
        self.assertIsNotNone(view)
        form = self.form_for(view) | {"text": "Different wording same selected task and instant"}
        self.assertIsNone(self.turn(form)["action_id"])
        self.assertEqual(len(self.rows()), 1)
        self.assertEqual(self.rows()[0]["action_id"], a)

    def test_partial_read_and_newer_same_list_block_source(self):
        newer = self.f.read(partial=True)
        self.assertIsNone(self.preview(newer))
        self.assertIsNone(self.preview(self.action))
        self.assertIsNone(self.turn()["action_id"])
        self.assertEqual(self.rows(), [])

    def test_source_changed_before_approval_and_private_scope(self):
        a, r = self.proposal()
        result = deepcopy(self.store.task(self.action)["result"])
        result["data"]["tasks"][0]["title"]["text"] = "Modified source"
        with self.store.db() as db:
            db.execute("UPDATE tasks SET result=? WHERE id=?", (encode(result), self.action))
        self.assertEqual(local_review.approve(self.session, a, r["digest"]), "unavailable")
        self.assertFalse(local_review.run_approved(self.pilot, "owner", a))
        self.f.turn("Company on habitat")
        self.assertIsNone(self.preview())
        self.assertEqual(self.rows(), [])

    def test_disconnect_after_approval_scrubs_uncommitted_literal_and_source(self):
        a, r = self.proposal()
        self.assertEqual(local_review.approve(self.session, a, r["digest"]), "approved")
        self.revoke()
        local_review.run_approved(self.pilot, "owner", a)
        self.assertNotEqual(self.store.task(a)["state"], "verified")
        self.assertNotIn("arguments", self.store.task(a)["args"])
        self.assertIsNone(self.store.task(self.action)["result"])
        self.assertEqual(self.rows(), [])
        self.assertEqual(self.f.f.http.calls, self.before)

    def test_verified_local_record_preserved_no_replay_after_source_disconnect(self):
        a = self.verify_one()
        old = deepcopy(self.rows())
        self.revoke()
        self.assertEqual(self.rows(), old)
        self.assertEqual(self.store.task(a)["args"]["arguments"]["text"], LITERAL)
        self.f.f.session.close()
        s = LocalVoiceSession(self.pilot, "owner", browser_live=lambda: True, studio_origin=True)
        self.addCleanup(s.close)
        s.local_review_enabled = True
        s.local_reminders_enabled = True
        # Account epoch fence may archive the old verified local row.
        current = studio_reminders.read(s, s.context_generation())
        self.assertFalse(current and any(row.get("action_id") == a for row in current))
        self.assertEqual(self.f.f.http.calls, self.before)

    def test_known_unresolved_same_list_task_mutation_blocks_old_snapshot(self):
        with self.store.db() as db:
            self.store._enqueue(
                db,
                "owner",
                "action",
                {"name": "tasks.task.complete", "arguments": {"source_operation_id": "f" * 32}},
                "mutation-fixture",
                state="proposed",
            )
        self.assertIsNone(self.preview())
        self.assertIsNone(self.turn()["action_id"])
        self.assertEqual(self.rows(), [])

    def test_binding_lost_before_finish_rolls_back_local_insert(self):
        from unittest.mock import patch
        from imperium.pilot.contracts import ProviderError

        a, r = self.proposal()
        self.assertEqual(local_review.approve(self.session, a, r["digest"]), "approved")
        claimed = local_review._claim(self.pilot, "owner", a)
        self.assertIsNotNone(claimed)
        with patch.object(t, "binding_current", side_effect=[True, True, False]) as binding:
            with self.assertRaisesRegex(ProviderError, "task-reminder-source-unavailable"):
                studio_reminders.commit_approved(self.pilot, claimed)
        self.assertEqual(binding.call_count, 3)
        self.assertEqual(self.rows(), [])
        self.assertNotEqual(self.store.task(a)["state"], "verified")
