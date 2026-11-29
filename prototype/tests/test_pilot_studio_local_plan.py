"""Owner-local date-only checklist views and a coherent read-only daily plan."""

import json
import unittest
from unittest.mock import patch

from imperium.pilot import studio_local_checklist as checklist
from imperium.pilot import studio_reminder_series as series, studio_reminders as reminders
from imperium.pilot import studio_reminder_snooze as snoozing
import test_pilot_studio_reminder_series_status as fixture
import test_pilot_studio_reminder_series as series_fixture


class StudioLocalPlanTests(unittest.TestCase):
    def owner(self, *, offline=False):
        self.fixture = fixture.CombinedReminderStatusTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.f = self.fixture.owner(offline=offline)
        return self.f

    def create_checklist(self, title, due_date, *, completed=False):
        f = self.f
        s = f.session
        scope, generation = f.binding()
        pending, _ = checklist.preview(s, scope, generation, "create", {"title": title, "due_date": due_date})
        saved = checklist.confirm(
            s, pending, scope=scope, generation=generation, token=pending.token, confirmed=True
        )
        self.assertEqual(saved["status"], "created")
        if completed:
            pending, _ = checklist.preview(
                s, scope, generation, "complete", {"id": saved["id"], "digest": saved["digest"]}
            )
            result = checklist.confirm(
                s, pending, scope=scope, generation=generation, token=pending.token, confirmed=True
            )
            self.assertEqual(result["status"], "completed")

    def snapshot(self):
        value = self.fixture.snapshot(self.f)
        with self.f.store.read_db() as db:
            value["checklist"] = [
                tuple(row) for row in db.execute("SELECT * FROM studio_local_checklist ORDER BY rowid")
            ]
        return value

    def turn(self, text, **options):
        reply, event = self.fixture.turn(self.f, text, **options)
        self.assertIsNone(reply["action_id"])
        self.assertEqual(reply["timing"]["tool_state"], "saved-local-checklist-status")
        self.assertEqual(reply["timing"]["model_ms"], 0)
        with self.f.store.read_db() as db:
            row = db.execute(
                "SELECT content,journal_reply FROM messages WHERE account_id=? AND event_id=? AND role='assistant'",
                (self.f.owner, event),
            ).fetchone()
            self.assertEqual(tuple(row), (checklist.CHECKLIST_HISTORY_REFERENCE, 1))
            turn = db.execute(
                "SELECT reply,action_id FROM local_voice_turns WHERE event_id=?", (event,)
            ).fetchone()
            self.assertEqual(tuple(turn), (None, None))
        return reply["text"]

    def test_explicit_grammar_does_not_take_general_chat_or_mutation(self):
        expected = {
            "What local checklist items are due today?": "date:today",
            "Vance, could you show my local checklist items due tomorrow, please?": "date:tomorrow",
            "Which open local checklist items are due this week?": "date:this week",
            "What's due next week on my local checklist?": "date:next week",
            "Show my local checklist items due in the next seven days": "date:next 7 days",
            "Show local checklist items due on 2026-12-01": "date:2026-12-01",
            "What's overdue on my local checklist?": "overdue",
            "Which local checklist items have no due date?": "undated",
            "What's on my local plan today?": "plan:today",
            "What is today's local plan?": "plan:today",
            "Show my local daily plan tomorrow": "plan:tomorrow",
            "Show my local plan on 2026-02-30": "plan:2026-02-30",
        }
        for text, value in expected.items():
            self.assertEqual(checklist.status_request(text), value, text)
        for text in (
            "What should I do today?",
            "What do I have due tomorrow?",
            "Show my checklist",
            "What is my plan today?",
            "Show my local checklist for tomorrow",
            "Show my local plan today and delete checklist",
            '"Show my local plan today"',
            'Show my local plan today "and email Joe"',
            "Complete my overdue local checklist items",
            "Show my local plan yesterday",
            "Show my local plan on Friday",
            "Show my local plan today and calendar",
        ):
            self.assertIsNone(checklist.status_request(text), text)

    def test_actual_date_filters_completion_order_and_local_midnight(self):
        f = self.owner()
        for title, due, complete in (
            ("OVERDUE", "2026-11-15", False),
            ("DUE TODAY", "2026-11-16", False),
            ("DUE TOMORROW", "2026-11-17", False),
            ("DUE SUNDAY", "2026-11-22", False),
            ("DUE NEXT MONDAY", "2026-11-23", False),
            ("UNDATED", None, False),
            ("COMPLETED", "2026-11-16", True),
        ):
            self.create_checklist(title, due, completed=complete)
        before = self.snapshot()
        calls = len(self.fixture.calls(f))
        reply = self.turn("What local checklist items are due today?")
        self.assertIn("1 open local checklist item due Monday, November 16, 2026", reply)
        self.assertIn('"DUE TODAY"', reply)
        self.assertNotIn('"COMPLETED"', reply)
        self.assertNotIn('"OVERDUE"', reply)
        self.assertIn("date only", reply)
        tomorrow = self.turn("Show my local checklist items due tomorrow")
        self.assertIn('"DUE TOMORROW"', tomorrow)
        self.assertNotIn('"DUE TODAY"', tomorrow)
        week = self.turn("Which local checklist items are due this week?")
        self.assertIn("November 16, 2026 through Sunday, November 22, 2026 (inclusive)", week)
        self.assertIn('"DUE SUNDAY"', week)
        self.assertLess(week.index('"DUE TODAY"'), week.index('"DUE TOMORROW"'))
        self.assertNotIn('"DUE NEXT MONDAY"', week)
        self.assertIn('"DUE NEXT MONDAY"', self.turn("What's due next week on my local checklist?"))
        self.assertIn('"DUE SUNDAY"', self.turn("Show local checklist items due in the next seven days"))
        self.assertIn('"DUE SUNDAY"', self.turn("Show local checklist items due on 2026-11-22"))
        overdue = self.turn("What's overdue on my local checklist?")
        self.assertIn('"OVERDUE"', overdue)
        self.assertNotIn('"DUE TODAY"', overdue)
        undated = self.turn("Show my undated local checklist items")
        self.assertIn('"UNDATED"', undated)
        self.assertNotIn('"DUE TODAY"', undated)
        self.assertIn("isn't valid", self.turn("Show local checklist items due on 2026-02-30"))
        # UTC has advanced to Nov 17 but the owner-local date is still Nov 16.
        f.rejoin(series_fixture.epoch("2026-11-17T05:59:00Z"))
        self.assertIn('"DUE TODAY"', self.turn("What local checklist items are due today?"))
        f.rejoin(series_fixture.epoch("2026-11-17T06:00:00Z"))
        self.assertIn('"DUE TOMORROW"', self.turn("What local checklist items are due today?"))
        self.assertEqual(len(self.fixture.calls(f)), calls)
        self.assertEqual(self.snapshot(), before)

    def test_actual_normal_plan_separates_date_items_one_time_recurring_and_provider_work(self):
        f = self.owner()
        self.create_checklist("PREPARE REPORT", "2026-11-16")
        self.create_checklist("PAST OPEN ITEM", "2026-11-15")
        self.create_checklist("UNDATED OWNER ITEM", None)
        self.create_checklist("DONE ITEM", "2026-11-16", completed=True)
        self.create_checklist("NEXT DAY ITEM", "2026-11-17")
        self.fixture.one_time(f, "2026-11-16T10:30:00-06:00", "ONE TIME NOTICE")
        f.create(series_fixture.FIELDS | {"text": "RECURRING NOTICE"})
        self.fixture.one_time(f, "2026-11-17T15:00:00-06:00", "NEXT DAY NOTICE")
        before = self.snapshot()
        calls = len(self.fixture.calls(f))
        with (
            patch("requests.Session.send", side_effect=AssertionError("provider read")),
            patch.object(reminders, "tick", side_effect=AssertionError("reminder tick")),
            patch.object(series, "tick", side_effect=AssertionError("series tick")),
        ):
            plan = self.turn("What's on my local plan today?")
            self.assertIn("Local plan for Monday, November 16, 2026. Saved timezone: America/Chicago", plan)
            self.assertIn('"PREPARE REPORT"', plan)
            self.assertIn("1 open overdue and 1 open undated checklist items", plan)
            self.assertIn("1 one-time reminder; 1 recurring occurrence", plan)
            self.assertIn('"ONE TIME NOTICE"', plan)
            self.assertIn('"RECURRING NOTICE"', plan)
            self.assertIn("not a priority decision or a connected Calendar or task check", plan)
            for value in (
                "DONE ITEM",
                "NEXT DAY ITEM",
                "NEXT DAY NOTICE",
                '"PAST OPEN ITEM"',
                '"UNDATED OWNER ITEM"',
            ):
                self.assertNotIn(value, plan)
            tomorrow = self.turn("Show my local plan tomorrow")
            self.assertIn('"NEXT DAY ITEM"', tomorrow)
            self.assertIn('"NEXT DAY NOTICE"', tomorrow)
            self.assertNotIn('"PREPARE REPORT"', tomorrow)
        self.assertEqual(len(self.fixture.calls(f)), calls)
        self.assertEqual(self.snapshot(), before)
        f.base.model.plan = {"reply": "Synthetic ordinary conversation.", "action": None}
        self.fixture.turn(f, "Tell me something interesting")
        context = json.dumps(self.fixture.calls(f)[-1], default=str)
        self.assertNotIn("PREPARE REPORT", context)
        self.assertNotIn("RECURRING NOTICE", context)

    def test_offline_quiet_plan_partial_coverage_and_company_boundary(self):
        f = self.owner(offline=True)
        self.create_checklist("OFFLINE PLAN ITEM", "2026-11-16")
        created = f.create(series_fixture.FIELDS | {"text": "QUIET SERIES NOTICE"})
        f.rejoin(series_fixture.epoch("2026-11-16T17:01:00Z"))
        f.prefs(quiet_start="00:00", quiet_end="00:00")
        before = self.snapshot()
        self.assertIn('"OFFLINE PLAN ITEM"', self.turn("Show my local plan today"))
        reply = self.turn("What's on my local plan today?")
        self.assertIn('"QUIET SERIES NOTICE"', reply)
        self.assertIn("Due; no notice has been posted yet", reply)
        self.assertIn("Automatic local notices are currently held", reply)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(f.events(created["id"]), ["created"])
        f.session.local_reminders_enabled = False
        reply = self.turn("Show my local plan today")
        self.assertIn('"OFFLINE PLAN ITEM"', reply)
        self.assertIn("not a complete local plan", reply)
        self.assertNotIn("QUIET SERIES NOTICE", reply)
        f.session.local_reminders_enabled = True
        self.fixture.turn(f, "Company on workshop")
        reply = self.turn("What's on my local plan today?")
        self.assertIn("can't access the local checklist", reply)
        self.assertNotIn("OFFLINE PLAN ITEM", reply)
        self.assertNotIn("QUIET SERIES NOTICE", reply)

    def test_plan_cross_midnight_snooze_and_damaged_receipt_partial_not_zero(self):
        f = self.owner()
        action, digest = self.fixture.one_time(f, "2026-11-16T23:55:00-06:00", "MIDNIGHT NOTICE")
        damaged, _ = self.fixture.one_time(f, "2026-11-17T08:00:00-06:00", "UNVERIFIED NOTICE")
        f.rejoin(series_fixture.epoch("2026-11-17T05:56:00Z"))
        f.prefs(quiet_start=None, quiet_end=None)
        self.assertEqual(reminders.tick(f.session)["due"], 1)
        scope, generation = f.binding()
        self.assertEqual(snoozing.snooze(f.session, scope, action, digest, 0, 10), "snoozed")
        with f.store.db() as db:
            db.execute("UPDATE tasks SET result=NULL WHERE id=?", (damaged,))
        before = self.snapshot()
        reply = self.turn("Show my local plan tomorrow")
        self.assertIn('"MIDNIGHT NOTICE"', reply)
        self.assertIn("original due Monday, November 16, 2026 at 11:55 PM CST", reply)
        self.assertIn("Snoozed; the same notice can return at 12:06 AM CST", reply)
        self.assertIn("Some local reminder records could not be verified", reply)
        self.assertIn("may be incomplete", reply)
        self.assertNotIn("UNVERIFIED NOTICE", reply)
        self.assertEqual(self.snapshot(), before)


if __name__ == "__main__":
    unittest.main()
