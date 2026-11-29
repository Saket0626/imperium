"""Unified local one-time/recurring agenda; no tick, model or duplicate text."""

import json
import unittest

from imperium.pilot import local_review, studio_reminders as reminders, studio_reminder_series as series
from imperium.pilot import studio_reminder_snooze as snoozing
import test_pilot_studio_reminder_series as fixture


class CombinedReminderStatusTests(unittest.TestCase):
    def owner(self, *, offline=False):
        f = fixture.StudioReminderSeriesTests()
        f.setUp()
        self.addCleanup(f.doCleanups)
        f.fixture(offline=offline)
        reminders.initialize(f.store)
        return f

    def ask(self, f, text, timings=None):
        return reminders.status_reply(f.session, f.binding()[0], text, timings=timings)

    def turn(self, f, text, *, displayed=True, heard=None):
        s = f.session
        request = f"{s.generation + 1:024x}"
        generation, event, token = s.begin(text, browser_request=request)
        reply = s.generate(text, generation, event, token)
        if displayed:
            self.assertTrue(s.acknowledge_displayed(generation, request, len(reply["text"])))
        elif heard is not None:
            self.assertTrue(
                s.acknowledge(
                    generation, min(len(reply["text"]), heard), complete=heard >= len(reply["text"])
                )
            )
            if heard < len(reply["text"]):
                s.interrupt()
        return reply, event

    def one_time(self, f, instant, text):
        request = f"Create local reminder at {instant} in America/Chicago with exact text {json.dumps(text)}"
        answer, _ = self.turn(f, request, displayed=False, heard=10000)
        action = answer["action_id"]
        self.assertIsNotNone(action, answer)
        review = local_review.prepare(f.session, action)
        self.assertEqual(local_review.approve(f.session, action, review["digest"]), "approved")
        self.assertTrue(local_review.run_approved(f.base.pilot, f.owner, action))
        return action, review["digest"]

    def snapshot(self, f):
        with f.store.read_db() as db:
            return {
                table: [tuple(r) for r in db.execute(f"SELECT * FROM {table} ORDER BY rowid")]
                for table in (
                    "studio_reminder_series",
                    "studio_reminder_series_occurrences",
                    "studio_reminder_series_events",
                    "studio_reminders",
                    "studio_reminder_snoozes",
                    "tasks",
                    "activity",
                    "usage",
                    "memories",
                    "schedules",
                )
            }

    def calls(self, f):
        return f.base.model.calls if f.session.owner_offline else f.base.model.contexts

    def assert_marker(self, f, event):
        with f.store.read_db() as db:
            row = db.execute(
                "SELECT content,journal_reply FROM messages WHERE account_id=? AND event_id=? AND role='assistant'",
                (f.owner, event),
            ).fetchone()
            self.assertEqual(tuple(row), (reminders.SERIES_HISTORY_REFERENCE, 1))

    def test_normal_actual_day_week_upcoming_next_combines_and_redacts(self):
        f = self.owner()
        f.create(fixture.FIELDS | {"text": "UNTRUSTED RECURRING TITLE <literal>"})
        earlier, _ = self.one_time(f, "2026-11-16T10:30:00-06:00", "UNTRUSTED ONE-TIME EARLY")
        later, _ = self.one_time(f, "2026-11-17T12:00:00-06:00", "UNTRUSTED ONE-TIME LATE")
        before = self.snapshot(f)
        calls = len(self.calls(f))
        today, event = self.turn(f, "What local reminders do I have today?")
        self.assertIn("2 active local reminder entries for Monday, November 16, 2026", today["text"])
        self.assertIn("1 one-time reminder; 1 recurring occurrence", today["text"])
        self.assertLess(
            today["text"].index("UNTRUSTED ONE-TIME EARLY"), today["text"].index("UNTRUSTED RECURRING")
        )
        self.assertNotIn("UNTRUSTED ONE-TIME LATE", today["text"])
        self.assertEqual(today["timing"]["tool_state"], "saved-local-reminder-status")
        self.assertTrue(today["timing"]["local_reminder_series_status"])
        self.assertIsNone(today["action_id"])
        self.assert_marker(f, event)
        week, event = self.turn(f, "Show my local reminders this week", displayed=False, heard=100)
        self.assertIn("2 one-time reminders; 4 recurring occurrences", week["text"])
        self.assertIn("November 16, 2026 through Sunday, November 22, 2026 (inclusive)", week["text"])
        self.assertIn("Showing the first 3 of 6", week["text"])
        self.assert_marker(f, event)
        self.assertIn(
            "2 one-time reminders; 4 recurring occurrences",
            self.ask(f, "Show my local reminders in the next seven days"),
        )
        self.assertIn(
            "0 one-time reminders; 0 recurring occurrences", self.ask(f, "Show my local reminders next week")
        )
        upcoming = self.ask(f, "Show my upcoming local reminders")
        self.assertIn("2 one-time reminders; 4 recurring occurrences", upcoming)
        next_item = self.ask(f, "When is my next local reminder?")
        self.assertIn("earliest verified upcoming", next_item)
        self.assertIn("UNTRUSTED ONE-TIME EARLY", next_item)
        self.assertNotIn("UNTRUSTED RECURRING", next_item)
        self.assertEqual(before, self.snapshot(f))
        self.assertEqual(len(self.calls(f)), calls)
        self.assertEqual(f.store.task(earlier)["state"], "verified")
        self.assertEqual(f.store.task(later)["state"], "verified")
        f.base.model.plan = {"reply": "An ordinary synthetic answer.", "action": None}
        self.turn(f, "How do telescopes work?")
        self.assertNotIn("UNTRUSTED RECURRING", json.dumps(self.calls(f)[-1], default=str))
        # The original owner-authored creation command remains independent history.

    def test_due_unposted_quiet_stopped_preserved_notice_and_expiry_no_tick(self):
        f = self.owner(offline=True)
        created = f.create(fixture.FIELDS | {"text": "PRIVATE RECURRING NOTICE"})
        f.rejoin(fixture.epoch("2026-11-16T17:01:00Z"))
        f.prefs(quiet_start="00:00", quiet_end="00:00")
        before = self.snapshot(f)
        calls = len(self.calls(f))
        result, event = self.turn(f, "Which local reminders are due?")
        self.assertIn("PRIVATE RECURRING NOTICE", result["text"])
        self.assertIn("Due; no notice has been posted yet", result["text"])
        self.assertIn("held by your contact settings", result["text"])
        self.assertTrue(result["timing"]["local_reminder_series_status"])
        self.assert_marker(f, event)
        self.assertEqual(before, self.snapshot(f))
        self.assertEqual(len(self.calls(f)), calls)
        self.assertEqual(f.events(created["id"]), ["created"])
        f.prefs(quiet_start=None, quiet_end=None)
        self.assertEqual(series.tick(f.session)["due"], 1)
        item = f.item()
        pending, _ = f.preview("stop", {"id": item["id"], "digest": item["digest"]})
        self.assertEqual(f.confirm(pending)["preserved_due"], 1)
        before = self.snapshot(f)
        due = self.ask(f, "Which reminders are due?")
        self.assertIn("A due notice is saved; not marked read", due)
        self.assertIn("series stopped, this previously saved due notice only", due)
        self.assertIn(
            "0 one-time reminders; 0 recurring occurrences", self.ask(f, "Show my upcoming local reminders")
        )
        self.assertIn(
            "No upcoming local reminders were found", self.ask(f, "When is my next local reminder?")
        )
        self.assertIn(
            "0 one-time reminders; 0 recurring occurrences", self.ask(f, "Show my local reminders tomorrow")
        )
        for wording in (
            "Show my missed reminders",
            "Show my snoozed reminders",
            "Show my past reminders",
            "Cancel my reminder for practice",
        ):
            reply = self.ask(f, wording)
            self.assertIn("one-time reminders only", reply)
            self.assertIn("Manage recurring reminders", reply)
            self.assertNotIn("PRIVATE RECURRING NOTICE", reply)
        self.assertEqual(before, self.snapshot(f))
        f.rejoin(fixture.epoch("2026-11-17T17:01:00Z"))
        before = self.snapshot(f)
        expired = self.ask(f, "Show my local reminders for 2026-11-16")
        self.assertIn("0 one-time reminders; 0 recurring occurrences", expired)
        self.assertNotIn("PRIVATE RECURRING NOTICE", expired)
        self.assertEqual(before, self.snapshot(f))
        f.base.model.plan = {"reply": "A local ordinary reply.", "action": None}
        # A second visible recurring read, then ordinary reasoning in same session.
        f.rejoin(fixture.epoch("2026-11-16T17:02:00Z"))
        self.turn(f, "List my active local reminders")
        self.turn(f, "What makes a quiet room comfortable?")
        context = json.dumps(self.calls(f)[-1], default=str)
        self.assertNotIn("PRIVATE RECURRING NOTICE", context)
        self.assertIn(reminders.SERIES_HISTORY_REFERENCE, context)
        self.turn(f, "Company on private")
        hidden, _ = self.turn(f, "What local reminders do I have today?")
        self.assertNotIn("PRIVATE RECURRING NOTICE", hidden["text"])

    def test_cross_midnight_snooze_order_and_no_duplicate_in_range(self):
        f = self.owner()
        f.rejoin(fixture.epoch("2026-11-18T05:50:00Z"))  # Nov17 23:50 CST
        f.create(
            fixture.FIELDS
            | {
                "text": "AFTER MIDNIGHT SERIES",
                "clock": "00:05",
                "start_date": "2026-11-18",
                "end_date": "2026-11-19",
            }
        )
        action, digest = self.one_time(f, "2026-11-17T23:55:00-06:00", "SNOOZE ACROSS MIDNIGHT")
        f.rejoin(fixture.epoch("2026-11-18T05:56:00Z"))
        self.assertEqual(reminders.tick(f.session)["due"], 1)
        self.assertEqual(snoozing.snooze(f.session, f.binding()[0], action, digest, 0, 10), "snoozed")
        before = self.snapshot(f)
        tomorrow = self.ask(f, "Show my local reminders tomorrow")
        self.assertIn("1 one-time reminder; 1 recurring occurrence", tomorrow)
        self.assertIn("Original due: Tuesday, November 17, 2026 at 11:55 PM CST", tomorrow)
        self.assertIn("can return at Wednesday, November 18, 2026 at 12:06 AM CST", tomorrow)
        self.assertLess(tomorrow.index("AFTER MIDNIGHT SERIES"), tomorrow.index("SNOOZE ACROSS MIDNIGHT"))
        next_item = self.ask(f, "When is my next local reminder?")
        self.assertIn("AFTER MIDNIGHT SERIES", next_item)
        self.assertNotIn("SNOOZE ACROSS MIDNIGHT", next_item)
        week = self.ask(f, "Show my local reminders this week")
        self.assertIn("1 one-time reminder; 2 recurring occurrences", week)
        self.assertEqual(before, self.snapshot(f))

    def test_skipped_dst_zone_drift_and_damaged_record_truthful_partial(self):
        f = self.owner()
        f.rejoin(fixture.epoch("2027-03-12T12:00:00Z"))
        created = f.create(
            fixture.FIELDS
            | {"text": "DST SERIES", "clock": "02:30", "start_date": "2027-03-13", "end_date": "2027-03-15"}
        )
        self.assertEqual(created["skipped"], 1)
        f.rejoin(fixture.epoch("2027-03-14T16:00:00Z"))
        before = self.snapshot(f)
        skipped = self.ask(f, "Show my local reminders for 2027-03-14")
        self.assertIn("0 one-time reminders; 0 recurring occurrences", skipped)
        self.assertNotIn("DST SERIES", skipped)
        next_item = self.ask(f, "When is my next local reminder?")
        self.assertIn("Monday, March 15, 2027 at 2:30 AM CDT", next_item)
        self.assertIn("DST SERIES", next_item)
        self.assertEqual(before, self.snapshot(f))
        with f.store.db() as db:
            db.execute("UPDATE accounts SET timezone='UTC' WHERE id=?", (f.owner,))
        before = self.snapshot(f)
        drift = self.ask(f, "When is my next local reminder?")
        self.assertIn("couldn't verify which local reminder is next", drift)
        self.assertNotIn("DST SERIES", drift)
        self.assertEqual(before, self.snapshot(f))
        with f.store.db() as db:
            db.execute("UPDATE accounts SET timezone='America/Chicago' WHERE id=?", (f.owner,))
            db.execute(
                "UPDATE studio_reminder_series SET plan_digest=? WHERE account_id=? AND id=?",
                ("0" * 64, f.owner, created["id"]),
            )
        before = self.snapshot(f)
        corrupt = self.ask(f, "List my active local reminders")
        self.assertIn("combined result may be incomplete", corrupt)
        self.assertNotIn("DST SERIES", corrupt)
        self.assertEqual(before, self.snapshot(f))


if __name__ == "__main__":
    unittest.main()
