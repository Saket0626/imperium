"""Synthetic calendar admission. No files, store, model, or network."""

from __future__ import annotations

from dataclasses import FrozenInstanceError
from pathlib import Path
import hashlib
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from imperium.calendar_candidates import ics_candidates
from imperium.selected_calendar import SelectedCalendarFault, validate_calendar_upload
from imperium.selected_text import SelectedTextFault, validate_upload


def _calendar(body):
    return ("BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:synthetic\r\n"
            + body + "END:VCALENDAR\r\n")


def _event(uid, start="DTSTART:20300101T150000Z", extra=""):
    return "BEGIN:VEVENT\r\nUID:" + uid + "\r\n" + start + "\r\n" + extra + "END:VEVENT\r\n"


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


class _List(list):
    pass


class _Str(str):
    pass


ORIGIN = (
    "caller-supplied selected calendar; basename is a label, not a path or a feed; "
    "filename and consent assertion not independently verified"
)


def admit(chunks, filename="class.ics", human_selected=True):
    return validate_calendar_upload(filename, chunks, human_selected)


class SelectedCalendarTests(unittest.TestCase):
    def test_record_preserves_original_bytes_and_raw_quote(self):
        folded = _calendar(_event("fold", extra="SUMMARY:Café\r\n note\r\n"))
        left, right = folded.split(" note", 1)
        record = admit([left, " note" + right], filename="Notes.ICS")
        self.assertEqual(record.filename, "Notes.ICS")
        self.assertEqual(record.content, folded.encode("utf-8"))
        self.assertEqual(record.sha256, hashlib.sha256(record.content).hexdigest())
        self.assertEqual(record.origin, ORIGIN)
        self.assertNotIn("selected-text", record.origin)
        self.assertEqual(record.parsed, ics_candidates(record.content))
        self.assertEqual(record.parsed["coverage"], "complete")
        candidate = record.parsed["candidates"][0]
        self.assertEqual(record.content[candidate["start"]:candidate["end"]],
                         candidate["quote"].encode("utf-8"))
        self.assertEqual(candidate["semantic"]["summary"], "Cafénote")
        self.assertNotIn("Cafénote", candidate["quote"])
        self.assertIn("\r\n ", candidate["quote"])
        self.assertIs(candidate["schedule_eligible"], False)
        self.assertTrue(_names(record.parsed).isdisjoint({"role", "signup", "applicability"}))
        with self.assertRaises(FrozenInstanceError):
            record.filename = "other.ics"
        composed = "Café".encode("utf-8")
        nfd = _calendar(_event("mark", extra="SUMMARY:Cafe\u0301\r\n"))
        kept = admit([nfd])
        self.assertIn("Cafe\u0301".encode("utf-8"), kept.content)
        self.assertNotIn(composed, kept.content)

    def test_partial_coverage_keeps_the_sibling_quote(self):
        body = _calendar(_event("offset", "DTSTART:19980119T230000-0800") + _event("kept"))
        record = admit([body[:20], body[20:]])
        self.assertEqual(record.content, body.encode("utf-8"))
        self.assertEqual(record.parsed["coverage"], "partial")
        self.assertEqual([row["reason"] for row in record.parsed["unparsed"]], ["utc-offset"])
        candidate = record.parsed["candidates"][0]
        self.assertEqual(candidate["semantic"]["uid"], "kept")
        self.assertEqual(record.content[candidate["start"]:candidate["end"]],
                         candidate["quote"].encode("utf-8"))
        self.assertNotIn("19980119T230000-0800", candidate["quote"])

    def test_caps_framing_and_whole_file_refusal(self):
        wide = "é" * 512
        self.assertEqual(len(wide.encode("utf-8")), 1024)
        chunks = [
            "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:synthetic\r\n"
            "BEGIN:VEVENT\r\nUID:wide\r\nDTSTART:20300101T150000Z\r\nX-PAD:",
            wide,
            "\r\nEND:VEVENT\r\n" + _event("slim") + "END:VCALENDAR\r\n",
        ]
        record = admit(chunks)
        self.assertEqual(record.content, "".join(chunks).encode("utf-8"))
        self.assertEqual(record.parsed["coverage"], "partial")
        self.assertEqual(record.parsed["unparsed"][0]["reason"], "quote-bound")
        self.assertNotIn("quote", record.parsed["unparsed"][0])
        slim = record.parsed["candidates"][0]
        self.assertEqual(record.content[slim["start"]:slim["end"]], slim["quote"].encode("utf-8"))
        self.assertIn("é".encode("utf-8") * 512, record.content)
        self._refuses("class.ics", ["BEGIN:VCALENDAR\r\n", "é" * 513], "chunks-bound",
                      hidden="BEGIN")
        self._refuses("class.ics", ["x" * 1025], "chunks-bound", hidden="x")
        exact = ["y" * 1024] * 16
        self.assertEqual(len("".join(exact).encode("utf-8")), 16384)
        self._refuses("class.ics", exact, "calendar-framing", hidden="yyyy")
        self._refuses("class.ics", ["z"] * 17, "chunks")
        framed = _calendar(_event("row")).replace("\r\n", "\n")
        self._refuses("class.ics", [framed], "calendar-framing", hidden="UID:row")
        many = _calendar("".join(_event(str(index)) for index in range(101)))
        parts = [many[index:index + 1000] for index in range(0, len(many), 1000)]
        self.assertLessEqual(len(parts), 16)
        self._refuses("class.ics", parts, "calendar-bounds", hidden="UID:100")
        nested = _calendar(_event("nest", extra="BEGIN:VALARM\r\nACTION:DISPLAY\r\nEND:VEVENT\r\n"))
        self._refuses("class.ics", [nested], "calendar-nesting", hidden="VALARM")
        self._refuses("class.ics", ["BEGIN:NOPE\r\n"], "calendar-calendar", hidden="NOPE")

    def test_name_chunk_shape_and_consent(self):
        self.assertEqual(admit(["BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:synthetic\r\n"
                                "END:VCALENDAR\r\n"], filename="笔记.ics").filename, "笔记.ics")
        exactly = "a" * 116 + ".ics"
        self.assertEqual(len(exactly.encode("utf-8")), 120)
        empty = _calendar("")
        self.assertEqual(admit([empty], filename=exactly).filename, exactly)
        self._refuses("a" * 117 + ".ics", [empty], "filename-bound")
        for name in (".ics", "notes.txt", "notes.md", "notes.markdown", "a.pdf", " "):
            self._refuses(name, [empty], "filename")
        for name in ("dir/class.ics", "dir\\class.ics", "a\nb.ics", "a\x00b.ics", "a\x7fb.ics"):
            self._refuses(name, ["CANARY_NAME"], "filename", hidden="CANARY_NAME")
        with self.assertRaises(SelectedTextFault) as text:
            validate_upload("class.ics", ["ok"], True)
        self.assertEqual(text.exception.reason, "filename")
        self._refuses("class.ics", (), "chunks")
        self._refuses("class.ics", [], "chunks")
        self._refuses("class.ics", _List([empty]), "chunks")
        self._refuses("class.ics", [_Str(empty)], "chunks")
        self._refuses("class.ics", [""], "chunks")
        self._refuses("class.ics", ["before\x00after"], "chunks", hidden="before")
        self._refuses("bad\ud800.ics", [empty], "encoding", hidden="bad")
        self._refuses("class.ics", ["keep\ud800"], "encoding", hidden="keep")
        for flag in (False, 1, "true", None):
            self._refuses("secret.ics", ["CANARY_CONSENT"], "consent", flag, hidden="CANARY_CONSENT")
            self._refuses("secret.ics", ["CANARY_CONSENT"], "consent", flag, hidden="secret.ics")

    def _refuses(self, filename, chunks, reason, human_selected=True, hidden=None):
        with self.assertRaises(SelectedCalendarFault) as caught:
            validate_calendar_upload(filename, chunks, human_selected)
        self.assertEqual(caught.exception.reason, reason)
        self.assertEqual(str(caught.exception), reason)
        if hidden is not None:
            self.assertNotIn(hidden, str(caught.exception))
