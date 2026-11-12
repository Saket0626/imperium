"""Duration changes the interval. A complete candidate must not hide that."""

from __future__ import annotations

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from imperium.calendar_candidates import ics_candidates


def _calendar(body):
    return (b"BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:synthetic\r\n"
            + body + b"END:VCALENDAR\r\n")


def _event(uid, extra=b""):
    return (b"BEGIN:VEVENT\r\nUID:" + uid + b"\r\nDTSTART:20300101T150000Z\r\n"
            + extra + b"END:VEVENT\r\n")


class CalendarDurationReviewTests(unittest.TestCase):
    def test_duration_does_not_become_a_complete_start_only_event(self):
        alone = _calendar(_event(b"span", extra=b"DURATION:PT1H\r\n") + _event(b"kept"))
        both = _calendar(_event(
            b"pair", extra=b"DTEND:20300101T160000Z\r\nDURATION:PT1H\r\n") + _event(b"kept"))
        for content, uid in ((alone, "span"), (both, "pair")):
            result = ics_candidates(content)
            kept = result["candidates"]
            self.assertEqual([row["semantic"]["uid"] for row in kept], ["kept"])
            self.assertNotEqual(result["coverage"], "complete")
            self.assertEqual(content[kept[0]["start"]:kept[0]["end"]], kept[0]["quote"].encode("utf-8"))
            self.assertIn(uid, [row.get("uid") for row in result["unparsed"]])
            self.assertNotIn(b"DURATION", kept[0]["quote"].encode("utf-8"))
