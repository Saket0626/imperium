"""Exact dated local reminder queries, normal/offline and local calendar time."""

from datetime import datetime
import unittest
from zoneinfo import ZoneInfo

from imperium.pilot import local_review, studio_reminders as reminders, studio_reminder_snooze as snoozing
from imperium.pilot.local_voice import LocalVoiceSession
from imperium.pilot.store import utc
import test_pilot_studio_reminders as reminder_fixture
import test_pilot_offline_owner as offline_fixture


CENTRAL = ZoneInfo("America/Chicago")
LIMIT = "This is only your local reminder list; I haven't checked your connected calendar or external tasks."


class StudioReminderAgendaTests(unittest.TestCase):
    def local_fixture(self, now):
        f = reminder_fixture.StudioReminderTests()
        f.setUp()
        self.addCleanup(f.doCleanups)
        f.session.close()
        f.fixture.now = now.timestamp()
        f.session = f.fixture.session = LocalVoiceSession(f.pilot, "owner")
        f.session.local_review_enabled = True
        f.session.local_reminders_enabled = True
        self.addCleanup(f.session.close)
        return f

    def rejoin(self, f):
        f.session.close()
        f.session = f.fixture.session = LocalVoiceSession(f.pilot, "owner")
        f.session.local_review_enabled = True
        f.session.local_reminders_enabled = True
        self.addCleanup(f.session.close)

    def ask(self, f, text):
        return reminders.status_reply(f.session, f.scope(), text)

    def saved_state(self, f):
        with f.store.read_db() as db:
            return {
                table: [tuple(row) for row in db.execute(f"SELECT * FROM {table} ORDER BY rowid")]
                for table in (
                    "studio_reminders",
                    "studio_reminder_snoozes",
                    "tasks",
                    "activity",
                    "usage",
                    "schedules",
                )
            }

    def test_closed_whole_turn_parser_and_ambiguous_requests(self):
        for wording, selector in (
            ("What local reminders do I have today?", "day:today"),
            ("Vance, could you show my local reminders tomorrow, please?", "day:tomorrow"),
            ("What’s on my local agenda today?", "day:today"),
            ("Show my local reminders for 2026-11-18", "day:2026-11-18"),
            ("Show my local reminders for 2026-02-30", "day:2026-02-30"),
            ("What local reminders do I have this week?", "day:this week"),
            ("Show my local agenda next week", "day:next week"),
            ("Show my local reminders in the next seven days", "day:next 7 days"),
        ):
            self.assertEqual(reminders.reminder_request(wording), selector)
        for wording in (
            "What do I have today?",
            "What’s on my agenda today?",
            "Show my reminders tomorrow",
            "Show my calendar today",
            "Show my local reminders next Friday",
            "Show my local reminders next week and send a text",
            "Show my connected calendar in the next seven days",
            "Show my local reminders for 11/18",
            "Show my local reminders tomorrow and email Joe",
            'Show my local reminders today "and send"',
            'Say "Show my local reminders tomorrow"',
            '"What local reminders do I have today?"',
            "Move my local reminder to tomorrow",
            "Show my local agenda and then book a meeting today",
            "What local reminders do I have today in UTC?",
            "What local reminders do I have today and tomorrow?",
        ):
            self.assertIsNone(reminders.reminder_request(wording), wording)
        self.assertEqual(reminders.reminder_request("What reminders do I have?"), "active")
        self.assertEqual(reminders.reminder_request("Cancel my reminder for practice"), "manage")

    def test_midnight_local_date_partial_and_normal_model_bypass(self):
        # Local Tuesday is still active, although UTC is already Wednesday.
        f = self.local_fixture(datetime(2026, 11, 17, 23, 45, tzinfo=CENTRAL))
        for i in range(4):
            f.schedule(due=f.now() + 60 * (i + 1), text=f"Today's item {i + 1}")
        f.schedule(due=datetime(2026, 11, 18, 0, 15, tzinfo=CENTRAL).timestamp(), text="Tomorrow's item")
        cancelled, cancel_digest, *_ = f.schedule(due=f.now() + 400, text="Cancelled item")
        self.assertEqual(reminders.cancel(f.session, f.scope(), cancelled, cancel_digest), "cancelled")
        before = self.saved_state(f)
        today = self.ask(f, "What local reminders do I have today?")
        self.assertIn("Tuesday, November 17, 2026", today)
        self.assertIn("4 active local reminders", today)
        self.assertIn("Original due: Tuesday, November 17, 2026 at 11:46 PM CST", today)
        for i in range(1, 4):
            self.assertIn(f"Today's item {i}", today)
        self.assertNotIn("Today's item 4", today)
        self.assertNotIn("Tomorrow's item", today)
        self.assertNotIn("Cancelled item", today)
        self.assertIn("Showing the first 3 of 4", today)
        self.assertIn("Open Reminders, then Manage", today)
        self.assertTrue(today.endswith(LIMIT))
        tomorrow = self.ask(f, "Show my local reminders tomorrow")
        self.assertIn("Wednesday, November 18, 2026", tomorrow)
        self.assertIn("Tomorrow's item", tomorrow)
        self.assertNotIn("Today's item", tomorrow)
        self.assertEqual(tomorrow, self.ask(f, "Show my local reminders for 2026-11-18"))
        self.assertEqual(before, self.saved_state(f))
        calls = len(f.fixture.model.contexts)
        reply = f.fixture.turn("What's on my local agenda today?")
        self.assertEqual(reply["text"], today)
        self.assertEqual(reply["timing"]["tool_state"], "saved-local-reminder-status")
        self.assertIsNone(reply.get("action_id"))
        self.assertEqual(len(f.fixture.model.contexts), calls)
        invalid = f.fixture.turn("Show my local reminders for 2026-02-30")
        self.assertIn("date isn't valid", invalid["text"])
        self.assertEqual(len(f.fixture.model.contexts), calls)
        f.no_external()

    def test_snooze_crosses_local_midnight_original_and_notice_time_distinct(self):
        f = self.local_fixture(datetime(2026, 11, 17, 23, 55, tzinfo=CENTRAL))
        action, digest, *_ = f.schedule(text="Observe the comet")
        f.advance(61)
        self.assertEqual(reminders.tick(f.session)["due"], 1)
        self.assertEqual(snoozing.snooze(f.session, f.scope(), action, digest, 0, 10), "snoozed")
        f.preferences(quiet_start="00:00", quiet_end="00:00")
        before = self.saved_state(f)
        today = self.ask(f, "Show my local reminders today")
        tomorrow = self.ask(f, "Show my local reminders tomorrow")
        for reply in (today, tomorrow):
            self.assertIn("1 active local reminder", reply)
            self.assertIn("Original due: Tuesday, November 17, 2026 at 11:56 PM CST", reply)
            self.assertIn(
                "Snoozed; the same local notice can return at Wednesday, November 18, 2026 at 12:06 AM CST",
                reply,
            )
            self.assertIn("held by your contact settings", reply)
        self.assertEqual(before, self.saved_state(f))
        f.advance(12 * 60)
        self.rejoin(f)
        resumed = self.ask(f, "What's on my local agenda today?")
        self.assertIn("Wednesday, November 18, 2026", resumed)
        self.assertIn("Observe the comet", resumed)
        self.assertIn("saved snooze ended at Wednesday, November 18, 2026 at 12:06 AM CST", resumed)
        self.assertEqual(f.events(action, "due"), 1)
        self.assertEqual(f.events(action, "acknowledged"), 0)
        self.assertEqual(before, self.saved_state(f))
        f.advance(reminders.MAX_LATE_SECONDS)
        self.rejoin(f)
        expired = self.ask(f, "Show my local reminders for 2026-11-17")
        self.assertIn("0 active local reminders", expired)
        self.assertNotIn("Observe the comet", expired)
        self.assertEqual(f.events(action, "expired"), 0)
        f.no_external()

    def test_repeated_dst_hour_and_acknowledged_excluded(self):
        f = self.local_fixture(datetime(2026, 11, 1, 0, 30, tzinfo=CENTRAL))
        first = datetime(2026, 11, 1, 1, 30, tzinfo=CENTRAL, fold=0).timestamp()
        second = datetime(2026, 11, 1, 1, 30, tzinfo=CENTRAL, fold=1).timestamp()
        f.schedule(due=first, text="First repeated hour")
        f.schedule(due=second, text="Second repeated hour")
        done, digest, *_ = f.schedule(text="Already acknowledged")
        f.advance(61)
        self.assertEqual(reminders.tick(f.session)["due"], 1)
        self.assertEqual(reminders.acknowledge(f.session, f.scope(), done, digest), "acknowledged")
        reply = self.ask(f, "Show my local reminders for 2026-11-01")
        self.assertIn("2 active local reminders", reply)
        self.assertIn("1:30 AM CDT", reply)
        self.assertIn("1:30 AM CST", reply)
        self.assertNotIn("Already acknowledged", reply)
        stale = f.scope()
        f.store.receive("owner", "private-agenda", "Company on habitat")
        for scope in (stale, f.scope()):
            self.assertIn(
                "can't access", reminders.status_reply(f.session, scope, "Show my local reminders today")
            )
        f.no_external()

    def test_week_ranges_local_sunday_boundary_snooze_deduplicated(self):
        # UTC is already Monday. The owner's saved local date is Sunday.
        f = self.local_fixture(datetime(2026, 11, 29, 23, 55, tzinfo=CENTRAL))
        action, digest, *_ = f.schedule(text="Sunday to Monday snooze")
        f.schedule(due=datetime(2026, 11, 30, 11, tzinfo=CENTRAL).timestamp(), text="Monday item")
        f.schedule(due=datetime(2026, 12, 5, 10, tzinfo=CENTRAL).timestamp(), text="Saturday item")
        f.schedule(due=datetime(2026, 12, 6, 10, tzinfo=CENTRAL).timestamp(), text="Next Sunday item")
        f.schedule(due=datetime(2026, 12, 7, 10, tzinfo=CENTRAL).timestamp(), text="Outside both ranges")
        f.advance(61)
        self.assertEqual(reminders.tick(f.session)["due"], 1)
        self.assertEqual(snoozing.snooze(f.session, f.scope(), action, digest, 0, 10), "snoozed")
        before = self.saved_state(f)
        this_week = self.ask(f, "What local reminders do I have this week?")
        self.assertIn("Monday, November 23, 2026 through Sunday, November 29, 2026 (inclusive)", this_week)
        self.assertIn("1 active local reminder", this_week)
        self.assertIn("Sunday to Monday snooze", this_week)
        self.assertNotIn("Monday item", this_week)
        next_week = self.ask(f, "Show my local agenda next week")
        self.assertIn("Monday, November 30, 2026 through Sunday, December 6, 2026 (inclusive)", next_week)
        self.assertIn("4 active local reminders", next_week)
        self.assertIn("Showing the first 3 of 4", next_week)
        self.assertNotIn("Outside both ranges", next_week)
        rolling = self.ask(f, "Show my local reminders in the next seven days")
        self.assertIn("Sunday, November 29, 2026 through Saturday, December 5, 2026 (inclusive)", rolling)
        self.assertIn("3 active local reminders", rolling)
        self.assertEqual(rolling.count("Sunday to Monday snooze"), 1)
        self.assertIn("Monday item", rolling)
        self.assertIn("Saturday item", rolling)
        self.assertNotIn("Next Sunday item", rolling)
        self.assertNotIn("Outside both ranges", rolling)
        self.assertTrue(rolling.endswith(LIMIT))
        self.assertEqual(before, self.saved_state(f))
        calls = len(f.fixture.model.contexts)
        frame = f.fixture.turn("Show my local agenda next week")
        self.assertEqual(frame["text"], next_week)
        self.assertIsNone(frame.get("action_id"))
        self.assertEqual(len(f.fixture.model.contexts), calls)
        f.no_external()

    def test_offline_owner_exact_day_bypasses_model_and_private(self):
        f = offline_fixture.OfflineOwnerTests()
        f.setUp()
        self.addCleanup(f.doCleanups)
        f.build_offline()
        f.model.plan = {
            "reply": "",
            "action": {
                "name": "reminder.create",
                "arguments": {"at": utc(f.f.now + 900), "text": "Review notes"},
            },
        }
        response = f.turn("Remind me in five minutes to review notes.", hear=False)
        self.assertIsNotNone(response["action_id"], response)
        review = local_review.prepare(f.session, response["action_id"])
        self.assertEqual(local_review.approve(f.session, review["action_id"], review["digest"]), "approved")
        self.assertTrue(local_review.run_approved(f.pilot, f.owner, review["action_id"]))
        calls = len(f.model.calls)
        reply = f.turn("What local reminders do I have today?")
        self.assertIn("review notes", reply["text"].lower())
        self.assertTrue(reply["text"].endswith(LIMIT))
        self.assertEqual(reply["timing"]["tool_state"], "saved-local-reminder-status")
        self.assertIsNone(reply.get("action_id"))
        self.assertEqual(len(f.model.calls), calls)
        week = f.turn("Show my local reminders in the next 7 days")
        self.assertIn("review notes", week["text"].lower())
        self.assertIn("inclusive", week["text"])
        self.assertEqual(len(f.model.calls), calls)
        f.turn("Company on private")
        private = f.turn("What's on my local agenda today?")
        self.assertIn("outside this private Company context", private["text"])
        self.assertNotIn("review notes", private["text"].lower())
        self.assertEqual(len(f.model.calls), calls)


if __name__ == "__main__":
    unittest.main()
