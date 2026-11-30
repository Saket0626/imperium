"""Selected local checklist literal and reviewed local reminder remain independent."""

from datetime import datetime
import json
import unittest
from unittest.mock import patch

from imperium.pilot import local_review, studio_local_checklist as checklist, studio_reminder_entry
import test_pilot_studio_local_plan as plan_fixture


class ChecklistReminderHandoffTests(unittest.TestCase):
    def test_selected_literal_date_and_explicit_time_review_independent_local_save(self):
        for offline in (False, True):
            with (
                self.subTest(offline=offline),
                patch(
                    "requests.Session.send", side_effect=AssertionError("unexpected provider request")
                ) as outbound,
            ):
                helper = plan_fixture.StudioLocalPlanTests()
                helper.setUp()
                self.addCleanup(helper.doCleanups)
                f = helper.owner(offline=offline)
                helper.create_checklist('Prepare café "draft" <literal>', "2026-11-17")
                helper.create_checklist("Undated item", None)
                base = helper.snapshot()
                scope, generation = f.binding()
                view = checklist.browse(f.session, scope, generation)
                selected = view["items"][0]
                self.assertEqual(selected["due_date"], "2026-11-17")
                # The existing wall-time check cannot guess a clock or write.
                self.assertIsNone(
                    studio_reminder_entry.check(f.session, scope, generation, selected["due_date"], "", None)
                )
                resolved = studio_reminder_entry.check(
                    f.session, scope, generation, selected["due_date"], "13:45", None
                )
                at = resolved["selected"]["instant"]
                self.assertEqual(at, "2026-11-17T13:45:00-06:00")
                self.assertEqual(helper.snapshot(), base)
                command = (
                    f"Create local reminder at {at} in {view['timezone']} with exact text "
                    + json.dumps(selected["title"], ensure_ascii=False)
                )
                previous_calls = len(helper.fixture.calls(f))
                reply, _ = helper.fixture.turn(f, command, displayed=False, heard=10000)
                action = reply["action_id"]
                self.assertIsNotNone(action)
                self.assertEqual(reply["timing"]["planning_path"], "exact-owner-local-reminder-form")
                self.assertEqual(f.store.task(action)["state"], "proposed")
                self.assertEqual(helper.snapshot()["studio_reminders"], base["studio_reminders"])
                self.assertEqual(helper.snapshot()["checklist"], base["checklist"])
                review = local_review.prepare(f.session, action)
                self.assertEqual(review["arguments"], {"at": at, "text": selected["title"]})
                self.assertEqual(local_review.approve(f.session, action, review["digest"]), "approved")
                self.assertTrue(local_review.run_approved(f.base.pilot, f.owner, action))
                saved = helper.snapshot()
                self.assertEqual(saved["checklist"], base["checklist"])
                self.assertEqual(len(saved["studio_reminders"]), 1)
                with f.store.read_db() as db:
                    notice = db.execute(
                        "SELECT due_at,state FROM studio_reminders WHERE action_id=?", (action,)
                    ).fetchone()
                    self.assertEqual(tuple(notice), (datetime.fromisoformat(at).timestamp(), "scheduled"))
                self.assertEqual(f.store.task(action)["result"]["notification"], "local-visual-only")
                # A later distinct checklist-only review marks it complete; it
                # cannot cancel, edit or replay the already saved reminder.
                scope, generation = f.binding()
                pending, _ = checklist.preview(
                    f.session,
                    scope,
                    generation,
                    "complete",
                    {"id": selected["id"], "digest": selected["digest"]},
                )
                self.assertIsNotNone(pending)
                self.assertEqual(
                    checklist.confirm(
                        f.session,
                        pending,
                        scope=scope,
                        generation=generation,
                        token=pending.token,
                        confirmed=True,
                    )["status"],
                    "completed",
                )
                self.assertEqual(helper.snapshot()["studio_reminders"], saved["studio_reminders"])
                self.assertEqual(len(helper.fixture.calls(f)), previous_calls)
                self.assertFalse(outbound.called)
