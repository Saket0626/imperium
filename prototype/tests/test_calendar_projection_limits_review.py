"""Resource and spawn bounds for the optional projection parent. No library child."""

from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch

from imperium import calendar_projection as cp


START = "2026-10-25T00:00:00Z"
END = "2026-11-20T00:00:00Z"


def calendar(day, rule):
    body = (
        "BEGIN:VEVENT\r\n"
        "UID:synthetic-limit\r\n"
        f"DTSTART;TZID=America/Chicago:{day}T090000\r\n"
        f"DTEND;TZID=America/Chicago:{day}T100000\r\n"
        f"RRULE:{rule}\r\n"
        "SUMMARY:Synthetic class\r\n"
        "END:VEVENT\r\n"
    )
    text = (
        "BEGIN:VCALENDAR\r\nVERSION:2.0\r\n"
        "PRODID:-//Synthetic projection//EN\r\n" + body + "END:VCALENDAR\r\n"
    )
    return text.encode()


class ProjectionLimitReviewTests(unittest.TestCase):
    def reason(self, content, start=START, end=END):
        try:
            cp.preflight(content, start, end)
        except cp.ProjectionError as caught:
            return caught.reason
        return None

    def test_year_bucket_window_and_count_edges(self):
        self.assertEqual(cp.OUTPUT_CAP, 262144)
        self.assertEqual(cp.TIMEOUT, 3.0)
        self.assertIsNone(self.reason(calendar("20160101", "FREQ=WEEKLY;COUNT=1")))
        self.assertEqual(self.reason(calendar("20151231", "FREQ=WEEKLY;COUNT=1")), "history-bound")
        self.assertIsNone(self.reason(
            calendar("20261026", "FREQ=WEEKLY;COUNT=1"),
            "2026-10-25T00:00:00Z", "2026-11-24T00:00:00Z"))
        self.assertEqual(self.reason(
            calendar("20261026", "FREQ=WEEKLY;COUNT=1"),
            "2026-10-25T00:00:00Z", "2026-11-24T00:00:01Z"), "window")
        self.assertIsNone(self.reason(calendar("20261026", "FREQ=DAILY;COUNT=1000")))
        self.assertIsNone(self.reason(calendar("20261026", "FREQ=WEEKLY")))
        self.assertIsNone(self.reason(self._span("20261026T090000", "20261026T090001")))
        self.assertEqual(self.reason(self._span("20261026T090000", "20261026T090000")), "temporal")
        self.assertIsNone(self.reason(self._span("20261026T090000", "20261102T090000")))
        self.assertEqual(self.reason(self._span("20261026T090000", "20261102T090001")), "temporal")

    @staticmethod
    def _span(start, end):
        body = (
            "BEGIN:VEVENT\r\nUID:synthetic-limit\r\n"
            f"DTSTART;TZID=America/Chicago:{start}\r\n"
            f"DTEND;TZID=America/Chicago:{end}\r\n"
            "RRULE:FREQ=WEEKLY;COUNT=1\r\nSUMMARY:Synthetic class\r\nEND:VEVENT\r\n"
        )
        text = (
            "BEGIN:VCALENDAR\r\nVERSION:2.0\r\n"
            "PRODID:-//Synthetic projection//EN\r\n" + body + "END:VCALENDAR\r\n"
        )
        return text.encode()

    def test_parent_spawns_isolated_interpreter_with_fixed_environment(self):
        calls = []

        def stop(*args, **kwargs):
            calls.append((args, kwargs))
            raise OSError("review-stop")

        with patch.object(cp.subprocess, "Popen", side_effect=stop):
            with self.assertRaises(cp.ProjectionError) as caught:
                cp.project_calendar(calendar("20261026", "FREQ=WEEKLY;COUNT=1"), START, END)
        self.assertEqual(caught.exception.reason, "unavailable")
        argv, kwargs = calls[0]
        command = argv[0]
        self.assertEqual(Path(command[0]), cp.RUNTIME)
        self.assertEqual(command[1], "-I")
        self.assertEqual(Path(command[2]), cp.WORKER)
        self.assertEqual(kwargs["env"], {"PATH": "/usr/bin:/bin", "LANG": "C"})
        self.assertIs(kwargs["stderr"], subprocess.DEVNULL)
        self.assertFalse(kwargs["shell"])


if __name__ == "__main__":
    unittest.main()
