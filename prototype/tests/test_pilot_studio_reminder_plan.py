"""Reminder clock authority comes from owner input, not generated times."""

from datetime import datetime
import unittest
from zoneinfo import ZoneInfo

from imperium.pilot.contracts import ProviderError
from imperium.pilot.studio_reminder_plan import bind


class ReminderTimeTests(unittest.TestCase):
    def setUp(self):
        self.zone = "America/Chicago"
        self.arrival = datetime(2026, 11, 25, 9, 0, tzinfo=ZoneInfo(self.zone)).timestamp()
        self.proposal = {"at": "2030-01-01T00:00:00Z", "text": "Bring the notebook."}

    def resolve(self, text, *, arrival=None):
        return bind(
            text, self.proposal, arrival=self.arrival if arrival is None else arrival, timezone_name=self.zone
        )

    def test_absolute_relative_and_local_clock_match_owner_not_model(self):
        cases = [
            ("Remind me tomorrow at 3:30 PM to bring the notebook.", "2026-11-26T15:30:00-06:00"),
            ("Remind me in fifteen minutes to bring the notebook.", "2026-11-25T09:15:00-06:00"),
            ("Remind me in half an hour to bring the notebook.", "2026-11-25T09:30:00-06:00"),
            ("Remind me on 2026-11-27 at 08:30 to meet Sara Friday.", "2026-11-27T08:30:00-06:00"),
            (
                'Remind me at 2026-11-26T13:00:00-05:00 with exact reminder text "Bring the notebook."',
                "2026-11-26T13:00:00-05:00",
            ),
            (
                "Remind me tomorrow at noon America/Chicago to bring the notebook.",
                "2026-11-26T12:00:00-06:00",
            ),
        ]
        for text, expected in cases:
            with self.subTest(text=text):
                result = self.resolve(text)
                self.assertEqual(result, {"at": expected, "text": self.proposal["text"]})

    def test_ambiguous_time_date_and_payload_not_bound(self):
        for text, code in [
            ("Remind me tomorrow at 3.", "reminder-clock-needed"),
            ("Remind me at 3 PM.", "reminder-date-needed"),
            ("Remind me tomorrow at 3 PM Eastern time.", "reminder-time-zone-needed"),
            ("Remind me tomorrow at 3 PM or 4 PM.", "reminder-conflicting-time"),
            ("Remind me next Friday at noon.", "reminder-date-needed"),
            ('Remind me with exact reminder text "in five minutes"', "reminder-date-needed"),
            ("Remind me today at 8 AM.", "reminder-time-invalid"),
        ]:
            with self.subTest(text=text):
                with self.assertRaisesRegex(ProviderError, code):
                    self.resolve(text)

    def test_daylight_saving_gap_and_fold_do_not_guess_offset(self):
        arrival = datetime(2026, 3, 7, 9, tzinfo=ZoneInfo(self.zone)).timestamp()
        with self.assertRaisesRegex(ProviderError, "reminder-time-invalid"):
            self.resolve("Remind me tomorrow at 2:30 AM", arrival=arrival)
        arrival = datetime(2026, 10, 31, 9, tzinfo=ZoneInfo(self.zone)).timestamp()
        with self.assertRaisesRegex(ProviderError, "reminder-time-invalid"):
            self.resolve("Remind me tomorrow at 1:30 AM", arrival=arrival)
