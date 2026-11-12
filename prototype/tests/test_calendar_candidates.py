"""Synthetic calendar bytes. No store, model, network, or parser package."""

from __future__ import annotations

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from imperium.calendar_candidates import ics_candidates


def _calendar(body):
    return (b"BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:synthetic\r\n"
            + body + b"END:VCALENDAR\r\n")


def _event(uid, start=b"DTSTART:20300101T150000Z", extra=b""):
    return (b"BEGIN:VEVENT\r\nUID:" + uid + b"\r\n" + start + b"\r\n"
            + extra + b"END:VEVENT\r\n")


def _names(value):
    found = set()
    if type(value) is dict:
        found.update(value)
        for item in value.values():
            found.update(_names(item))
    elif type(value) is list:
        for item in value:
            found.update(_names(item))
    return found


class CalendarCandidateTests(unittest.TestCase):
    def test_utc_and_date_candidates_keep_original_slices(self):
        body = _event(b"utc", extra=b"SEQUENCE:3\r\nDTEND:20300101T160000Z\r\n") + _event(
            b"day", b"DTSTART;VALUE=DATE:20320229")
        content = _calendar(body)
        result = ics_candidates(content)
        self.assertEqual(result["status"], "calendar-candidates")
        self.assertEqual(result["coverage"], "complete")
        self.assertEqual(result["unparsed"], [])
        self.assertEqual(len(result["candidates"]), 2)
        utc, day = result["candidates"]
        self.assertEqual(content[utc["start"]:utc["end"]], utc["quote"].encode("utf-8"))
        self.assertIn("DTSTART:20300101T150000Z\r\n", utc["quote"])
        self.assertEqual(utc["semantic"], {
            "uid": "utc", "summary": None, "dtstart": "20300101T150000Z",
            "dtend": "20300101T160000Z", "value_type": "date-time", "sequence": "3"})
        self.assertIs(utc["schedule_eligible"], False)
        self.assertEqual(day["semantic"]["dtstart"], "20320229")
        self.assertEqual(day["semantic"]["value_type"], "date")
        self.assertIsNone(day["semantic"]["dtend"])
        self.assertTrue(_names(result).isdisjoint({"role", "signup", "applicability"}))

    def test_numeric_offset_is_refused_and_the_sibling_remains(self):
        content = _calendar(_event(b"offset", b"DTSTART:19980119T230000-0800")
                            + _event(b"colon", b"DTSTART:19980119T230000-08:00")
                            + _event(b"kept"))
        result = ics_candidates(content)
        self.assertEqual(result["coverage"], "partial")
        self.assertEqual([row["uid"] for row in result["unparsed"]], ["offset", "colon"])
        self.assertEqual({row["reason"] for row in result["unparsed"]}, {"utc-offset"})
        self.assertEqual([row["semantic"]["uid"] for row in result["candidates"]], ["kept"])
        self.assertNotIn("19980119T230000-0800",
                         result["candidates"][0]["semantic"]["dtstart"])

    def test_folds_stay_in_the_original_quote_and_split_utf8_is_refused(self):
        folded = _event(b"fold", extra="SUMMARY:Café\r\n note\r\n".encode())
        content = _calendar(folded)
        result = ics_candidates(content)
        candidate = result["candidates"][0]
        self.assertEqual(content[candidate["start"]:candidate["end"]],
                         candidate["quote"].encode("utf-8"))
        self.assertEqual(candidate["semantic"]["summary"], "Cafénote")
        self.assertNotIn("Cafénote", candidate["quote"])
        self.assertIn("\r\n ", candidate["quote"])
        split = _calendar(_event(b"split", extra=b"SUMMARY:\xc3\r\n \xa9\r\n"))
        refused = ics_candidates(split)
        self.assertEqual(refused, {"status": "calendar-refused", "coverage": "refused",
                                   "reason": "encoding", "candidates": [], "unparsed": []})

    def test_duplicates_nesting_and_component_coverage(self):
        content = _calendar(
            _event(b"same", extra=b"SUMMARY:same words\r\n")
            + _event(b"same", extra=b"SUMMARY:same words\r\nURL:https://example.test/inert\r\n")
            + _event(b"other", extra=b"SUMMARY:uid same is only text\r\n")
            + _event(b"alarm", extra=b"BEGIN:VALARM\r\nACTION:DISPLAY\r\nEND:VALARM\r\n")
            + b"BEGIN:VTODO\r\nUID:todo\r\nEND:VTODO\r\n"
            + b"BEGIN:VTIMEZONE\r\nTZID:synthetic\r\nEND:VTIMEZONE\r\n"
            + _event(b"rule", extra=b"RRULE:FREQ=DAILY\r\n")
            + _event(b"moved", extra=b"RECURRENCE-ID:20300101T150000Z\r\n")
            + _event(b"zone", b"DTSTART;TZID=America/Chicago:20300101T150000")
            + _event(b"float", b"DTSTART:20300101T150000")
            + _event(b"fraction", b"DTSTART:20300101T150000.5Z")
            + _event(b"cancel", extra=b"STATUS:CANCELLED\r\nSUMMARY:exam already registered\r\n"))
        result = ics_candidates(content)
        self.assertEqual(result["coverage"], "partial")
        self.assertEqual([row["semantic"]["uid"] for row in result["candidates"]], ["other"])
        by_uid = {row["uid"]: row for row in result["unparsed"] if "uid" in row}
        self.assertEqual(by_uid["same"]["reason"], "duplicate-uid")
        self.assertEqual(sum(row["reason"] == "duplicate-uid" for row in result["unparsed"]), 2)
        self.assertEqual(by_uid["alarm"]["reason"], "nested-component")
        self.assertNotIn("quote", by_uid["alarm"])
        self.assertEqual(by_uid["todo"]["reason"], "other-component")
        self.assertEqual(sum(row["reason"] == "other-component" for row in result["unparsed"]), 2)
        self.assertEqual(sum(row["reason"] == "recurrence" for row in result["unparsed"]), 2)
        self.assertEqual(by_uid["zone"]["reason"], "tzid")
        self.assertEqual(by_uid["float"]["reason"], "floating")
        self.assertEqual(by_uid["fraction"]["reason"], "value-type")
        self.assertEqual(by_uid["cancel"]["reason"], "cancelled-in-source")
        self.assertNotIn("https://example.test/inert",
                         "".join(row["quote"] for row in result["candidates"]))
        self.assertTrue(_names(result).isdisjoint({"role", "signup", "applicability", "url"}))

    def test_missing_uid_long_uid_missing_start_and_bad_nesting(self):
        missing = _calendar(b"BEGIN:VEVENT\r\nDTSTART:20300101T150000Z\r\nEND:VEVENT\r\n")
        missing_row = ics_candidates(missing)["unparsed"][0]
        self.assertEqual(set(missing_row), {"start", "end", "reason"})
        self.assertEqual(missing_row["reason"], "uid-missing")
        long_uid = b"u" * 257
        bounded = ics_candidates(_calendar(_event(long_uid)))
        self.assertEqual(bounded["unparsed"][0]["reason"], "uid-bound")
        self.assertNotIn("uid", bounded["unparsed"][0])
        self.assertNotIn(long_uid.decode(), str(bounded))
        absent = ics_candidates(_calendar(_event(b"no-start", b"SUMMARY:no start")))
        self.assertEqual(absent["unparsed"][0]["reason"], "missing-property")
        self.assertEqual(absent["candidates"], [])
        mismatched = _calendar(_event(
            b"nest", extra=b"BEGIN:VALARM\r\nACTION:DISPLAY\r\nEND:VEVENT\r\n"))
        refused = ics_candidates(mismatched)
        self.assertEqual(refused["status"], "calendar-refused")
        self.assertEqual(refused["reason"], "nesting")
        self.assertEqual(refused["candidates"], [])
        self.assertEqual(refused["unparsed"], [])

    def test_caps_encoding_framing_and_calendar_header(self):
        self.assertEqual(ics_candidates(b"")["reason"], "bounds")
        self.assertEqual(ics_candidates(b"x" * 16385), {
            "status": "calendar-refused", "coverage": "refused", "reason": "bounds",
            "candidates": [], "unparsed": []})
        padded = _calendar(_event(b"kept")) + b"x" * 16384
        self.assertEqual(ics_candidates(padded)["candidates"], [])
        self.assertEqual(ics_candidates(b"\xff")["reason"], "encoding")
        self.assertEqual(ics_candidates(b"BEGIN:VCALENDAR\r\n\x00")["reason"], "encoding")
        self.assertEqual(ics_candidates("BEGIN:VCALENDAR\r\n")["reason"], "encoding")
        self.assertEqual(ics_candidates(b"BEGIN:VCALENDAR\nVERSION:2.0\n")["reason"], "framing")
        many = _calendar(b"".join(_event(str(index).encode()) for index in range(101)))
        self.assertEqual(ics_candidates(many)["reason"], "bounds")
        self.assertEqual(ics_candidates(many)["candidates"], [])
        exact = ics_candidates(_calendar(b"".join(
            _event(str(index).encode()) for index in range(100))))
        self.assertEqual(exact["coverage"], "complete")
        self.assertEqual(len(exact["candidates"]), 100)
        alarms = b"".join(b"BEGIN:VALARM\r\nACTION:DISPLAY\r\nEND:VALARM\r\n" for _ in range(100))
        self.assertEqual(ics_candidates(_calendar(_event(b"a", extra=alarms)))["reason"], "bounds")
        self.assertEqual(ics_candidates(
            b"BEGIN:VCALENDAR\r\nPRODID:synthetic\r\nEND:VCALENDAR\r\n")["reason"], "calendar")
        self.assertEqual(ics_candidates(_calendar(_event(b"a")) + _calendar(_event(b"b")))["reason"],
                         "calendar")
        dated = ics_candidates(_calendar(_event(b"bad-day", b"DTSTART;VALUE=DATE:20300229")))
        self.assertEqual(dated["unparsed"][0]["reason"], "value-type")
        leap = ics_candidates(_calendar(_event(b"leap", b"DTSTART;VALUE=DATE:20320229")))
        self.assertEqual(leap["candidates"][0]["semantic"]["dtstart"], "20320229")
        for start in (b"DTSTART:20300101T240000Z", b"DTSTART:20300101T230060Z",
                      b"DTSTART;VALUE=DATE:20300101T150000Z"):
            result = ics_candidates(_calendar(_event(b"bad", start)))
            self.assertEqual(result["unparsed"][0]["reason"], "value-type", start)
        wide = _event(b"wide", extra=b"X-PAD:" + b"a" * 800 + b"\r\n") + _event(b"slim")
        wide_result = ics_candidates(_calendar(wide))
        self.assertEqual(wide_result["coverage"], "partial")
        self.assertEqual(wide_result["unparsed"][0]["reason"], "quote-bound")
        self.assertGreater(wide_result["unparsed"][0]["end"] - wide_result["unparsed"][0]["start"], 768)
        self.assertNotIn("quote", wide_result["unparsed"][0])
        self.assertEqual(wide_result["candidates"][0]["semantic"]["uid"], "slim")
        doubled = ics_candidates(_calendar(_event(b"two", extra=b"DTSTART:20300102T150000Z\r\n")))
        self.assertEqual(doubled["unparsed"][0]["reason"], "duplicate-property")
        mismatch = ics_candidates(_calendar(_event(
            b"mix", extra=b"DTEND;VALUE=DATE:20300102\r\n")))
        self.assertEqual(mismatch["unparsed"][0]["reason"], "value-type")

    def test_hostile_depth_digits_uid_value_and_interval(self):
        deep = b"BEGIN:A\r\n" * 1020 + b"END:A\r\n" * 1020
        packed = _calendar(deep)
        self.assertLessEqual(len(packed), 16384)
        self.assertGreater(packed.count(b"BEGIN:"), 100)
        refused = ics_candidates(packed)
        self.assertEqual(refused, {"status": "calendar-refused", "coverage": "refused",
                                   "reason": "bounds", "candidates": [], "unparsed": []})
        over = _calendar(b"BEGIN:A\r\n" * 101 + b"END:A\r\n" * 101)
        self.assertEqual(ics_candidates(over)["reason"], "bounds")
        at_cap = ics_candidates(_calendar(b"BEGIN:A\r\n" * 100 + b"END:A\r\n" * 100))
        self.assertEqual(at_cap["status"], "calendar-candidates")
        self.assertEqual(at_cap["coverage"], "partial")
        self.assertEqual([row["reason"] for row in at_cap["unparsed"]], ["other-component"])
        self.assertEqual(at_cap["candidates"], [])
        fullwidth = "２０３００１０１".encode()
        superscript = "²".encode()
        hostile = _calendar(
            _event(b"full", b"DTSTART;VALUE=DATE:" + fullwidth)
            + _event(b"super", b"DTSTART;VALUE=DATE:2030010" + superscript)
            + _event(b"seq", extra=b"SEQUENCE:" + superscript + b"\r\n")
            + _event(b"wide-seq", extra="SEQUENCE:３".encode() + b"\r\n")
            + _event(b"wide-time", b"DTSTART:20300101T15000" + "０".encode() + b"Z")
            + _event(b"kept"))
        digits = ics_candidates(hostile)
        self.assertEqual(digits["coverage"], "partial")
        self.assertEqual([row["semantic"]["uid"] for row in digits["candidates"]], ["kept"])
        self.assertEqual({row["uid"] for row in digits["unparsed"]},
                         {"full", "super", "seq", "wide-seq", "wide-time"})
        self.assertTrue(all(row["reason"] == "value-type" for row in digits["unparsed"]))
        self.assertNotIn("３", str(digits["candidates"]))
        empty = ics_candidates(_calendar(
            b"BEGIN:VEVENT\r\nUID:\r\nDTSTART:20300101T150000Z\r\nEND:VEVENT\r\n"
            + _event(b"kept")))
        self.assertEqual(empty["unparsed"][0]["reason"], "uid-missing")
        self.assertNotIn("uid", empty["unparsed"][0])
        self.assertEqual(empty["candidates"][0]["semantic"]["uid"], "kept")
        repeated = ics_candidates(_calendar(
            _event(b"same-type", b"DTSTART;VALUE=DATE;VALUE=DATE:20320229")
            + _event(b"last", b"DTSTART;VALUE=DATE-TIME;VALUE=DATE:20320229")
            + _event(b"kept")))
        self.assertEqual([row["uid"] for row in repeated["unparsed"]], ["same-type", "last"])
        self.assertTrue(all(row["reason"] == "value-type" for row in repeated["unparsed"]))
        self.assertEqual([row["semantic"]["uid"] for row in repeated["candidates"]], ["kept"])
        self.assertNotEqual(repeated["coverage"], "complete")
        intervals = ics_candidates(_calendar(
            _event(b"equal", extra=b"DTEND:20300101T150000Z\r\n")
            + _event(b"before", extra=b"DTEND:20300101T140000Z\r\n")
            + _event(b"same-day", b"DTSTART;VALUE=DATE:20300102",
                     b"DTEND;VALUE=DATE:20300102\r\n")
            + _event(b"earlier-day", b"DTSTART;VALUE=DATE:20300102",
                     b"DTEND;VALUE=DATE:20300101\r\n")
            + _event(b"kept", extra=b"DTEND:20300101T160000Z\r\n")))
        self.assertEqual(intervals["coverage"], "partial")
        self.assertEqual([row["reason"] for row in intervals["unparsed"]],
                         ["range", "range", "range", "range"])
        self.assertEqual(intervals["candidates"][0]["semantic"]["dtend"], "20300101T160000Z")
        alone = ics_candidates(_calendar(_event(b"equal", extra=b"DTEND:20300101T150000Z\r\n")))
        self.assertEqual(alone["coverage"], "partial")
        self.assertEqual(alone["candidates"], [])
        self.assertEqual(alone["unparsed"][0]["reason"], "range")
