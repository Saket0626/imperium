"""Recurrence identities outside the host instant years must be refused before a worker runs."""
import unittest
from unittest.mock import patch

from imperium import calendar_projection as cp


def calendar(body):
    text = ("BEGIN:VCALENDAR\nVERSION:2.0\nPRODID:-//Synthetic projection//EN\n"
            + body + "\nEND:VCALENDAR\n")
    return text.replace("\n", "\r\n").encode()


BODY = """BEGIN:VEVENT
UID:synthetic-weekly
DTSTART;TZID=America/Chicago:20261026T090000
DTEND;TZID=America/Chicago:20261026T100000
RRULE:FREQ=WEEKLY;COUNT=2
SUMMARY:Synthetic class
END:VEVENT
BEGIN:VEVENT
UID:synthetic-weekly
RECURRENCE-ID;TZID=America/Chicago:19991026T090000
DTSTART;TZID=America/Chicago:20261026T110000
DTEND;TZID=America/Chicago:20261026T120000
SUMMARY:Synthetic old identity
END:VEVENT"""


class ProjectionIdentityReviewTests(unittest.TestCase):
    def test_recurrence_id_outside_instant_years_is_temporal_before_spawn(self):
        with patch.object(cp.subprocess, "Popen", wraps=cp.subprocess.Popen) as spawn:
            with self.assertRaises(cp.ProjectionError) as caught:
                cp.project_calendar(calendar(BODY), "2026-10-25T00:00:00Z", "2026-11-10T00:00:00Z")
        self.assertEqual(caught.exception.reason, "temporal")
        spawn.assert_not_called()

    @unittest.skipUnless(cp._TZDATA.exists(), "optional pinned timezone package not provisioned")
    def test_east_zone_identity_whose_utc_year_is_outside_is_temporal_before_spawn(self):
        body = """BEGIN:VEVENT
UID:synthetic-weekly
DTSTART;TZID=Pacific/Kiritimati:20000108T100000
DTEND;TZID=Pacific/Kiritimati:20000108T110000
RRULE:FREQ=WEEKLY;COUNT=2
SUMMARY:Synthetic class
END:VEVENT
BEGIN:VEVENT
UID:synthetic-weekly
RECURRENCE-ID;TZID=Pacific/Kiritimati:20000101T130000
DTSTART;TZID=Pacific/Kiritimati:20000108T120000
DTEND;TZID=Pacific/Kiritimati:20000108T130000
SUMMARY:Synthetic east identity
END:VEVENT"""
        with patch.object(cp.subprocess, "Popen", wraps=cp.subprocess.Popen) as spawn:
            with self.assertRaises(cp.ProjectionError) as caught:
                cp.project_calendar(calendar(body), "2000-01-01T00:00:00Z", "2000-01-20T00:00:00Z")
        self.assertEqual(caught.exception.reason, "temporal")
        spawn.assert_not_called()
