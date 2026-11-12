"""Projection candidate batch. Synthetic bytes only; not an admission."""
import hashlib
import unittest

from imperium.broker import SourceSnapshot
from imperium.projection_candidates import ProjectionCandidateError, projection_candidates
from imperium.reviewed_obligations import Rejected, validate_citation


def _event(uid, lines):
    return "BEGIN:VEVENT\r\n" + "".join(line + "\r\n" for line in lines) + "END:VEVENT\r\n"


def _document(*events):
    text = "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//Synthetic//EN\r\n" + "".join(events) + "END:VCALENDAR\r\n"
    return text.encode()


def _snapshot(content, generation=1):
    return SourceSnapshot("calendar:synthetic", content, "selected-calendar-v1",
                          hashlib.sha256(content).hexdigest(), "calendar-upload:synthetic", generation, "epoch")


def _span(content, event):
    raw = event.encode()
    start = content.find(raw)
    if start < 0:
        raise AssertionError("event missing")
    return start, start + len(raw), event


def _row(uid, original, start, end, summary="Synthetic class", status="", nominal=3600, elapsed=3600):
    return {"uid": uid, "original_start": original, "start": start, "end": end, "summary": summary,
            "status": status, "nominal_seconds": nominal, "elapsed_seconds": elapsed,
            "temporal_review": nominal != elapsed}


def _preview(content, evidence, occurrences, omitted, start="2026-11-01T00:00:00Z", end="2026-11-20T00:00:00Z"):
    return {"status": "projection-preview", "occurrences": occurrences, "omitted": omitted,
            "input_hash": hashlib.sha256(content).hexdigest(), "evidence": evidence,
            "window_start": start, "window_end": end, "schedule_eligible": False}


MASTER = _event("synthetic-weekly", [
    "UID:synthetic-weekly", "DTSTART:20261026T140000Z", "DTEND:20261026T150000Z",
    "RRULE:FREQ=WEEKLY;COUNT=4", "EXDATE:20261102T140000Z", "SUMMARY:Synthetic class"])
MOVE = _event("synthetic-weekly", [
    "UID:synthetic-weekly", "RECURRENCE-ID:20261026T140000Z", "DTSTART:20261109T160000Z",
    "DTEND:20261109T170000Z", "SUMMARY:Synthetic moved class"])
ZONE = _event("synthetic-weekly", [
    "UID:synthetic-weekly", "RECURRENCE-ID;TZID=America/Chicago:20261109T090000",
    "DTSTART;TZID=America/Chicago:20261109T100000", "DTEND;TZID=America/Chicago:20261109T110000",
    "SUMMARY:Synthetic named move"])
LOCAL = _event("synthetic-local", [
    "UID:synthetic-local", "DTSTART;TZID=America/Chicago:20261109T090000",
    "DTEND;TZID=America/Chicago:20261109T100000", "SUMMARY:Synthetic local class"])


class ProjectionCandidateTests(unittest.TestCase):
    def build(self, events, occurrences, omitted=None):
        content = _document(*events)
        evidence = []
        for event in events:
            start, end, quote = _span(content, event)
            tzids = ["America/Chicago"] if "TZID=America/Chicago" in event else []
            evidence.append({"uid": quote.split("UID:", 1)[1].split("\r\n", 1)[0], "start": start,
                             "end": end, "quote": quote, "tzids": tzids})
        snapshot = _snapshot(content)
        preview = _preview(content, evidence, occurrences, omitted or [])
        return content, snapshot, preview

    def test_moved_original_outside_the_window_cites_the_utc_override(self):
        content, snapshot, preview = self.build([MASTER, MOVE], [
            _row("synthetic-weekly", "2026-10-26T14:00:00Z", "2026-11-09T16:00:00Z", "2026-11-09T17:00:00Z",
                 "Synthetic moved class"),
            _row("synthetic-weekly", "2026-11-01T06:30:00Z", "2026-11-01T06:30:00Z", "2026-11-01T08:30:00Z",
                 nominal=3600, elapsed=7200)])
        batch = projection_candidates(preview, content, snapshot)
        self.assertEqual(batch["admission"], "unavailable")
        self.assertFalse(batch["schedule_eligible"])
        self.assertEqual(batch["override_association"], "utc-recurrence-id")
        self.assertNotIn("batch_id", batch)
        moved, fold = batch["candidates"]
        self.assertEqual(moved["instance_id"], "synthetic-weekly\n2026-10-26T14:00:00Z")
        self.assertNotEqual(moved["instance_id"].split("\n", 1)[1], moved["derived"]["start"])
        self.assertTrue(moved["confirmable"])
        self.assertEqual(set(moved["citation"]),
                         {"source_id", "revision", "sha256", "grant_generation", "start", "end", "offset_basis"})
        self.assertEqual(moved["citation"]["grant_generation"], 1)
        self.assertIn("RECURRENCE-ID:20261026T140000Z", moved["quote"])
        self.assertEqual([item["kind"] for item in moved["evidence"]], ["master", "override"])
        self.assertNotEqual(moved["evidence"][0]["citation"]["start"], moved["citation"]["start"])
        validate_citation(snapshot, moved["citation"], moved["quote"])
        with self.assertRaises(Rejected):
            validate_citation(snapshot, moved["citation"], moved["derived"]["start"])
        self.assertTrue(fold["derived"]["temporal_review"])
        self.assertEqual(fold["derived"]["elapsed_seconds"], 7200)
        self.assertEqual(fold["evidence"][0]["kind"], "master")
        for row in batch["candidates"]:
            self.assertEqual(set(row) & {"role", "applicability", "signup", "human_timing"}, set())
        self.assertNotIn("2026-11-02T14:00:00Z", [row["original_start"] for row in batch["candidates"]])

    def test_named_zone_override_refuses_without_blocking_a_zoned_master(self):
        content, snapshot, preview = self.build([MASTER, ZONE], [
            _row("synthetic-weekly", "2026-11-09T16:00:00Z", "2026-11-09T16:00:00Z", "2026-11-09T17:00:00Z")])
        with self.assertRaises(ProjectionCandidateError) as caught:
            projection_candidates(preview, content, snapshot)
        self.assertEqual(caught.exception.reason, "non-utc-rid")
        local, local_snapshot, local_preview = self.build([LOCAL], [
            _row("synthetic-local", "2026-11-09T15:00:00Z", "2026-11-09T15:00:00Z", "2026-11-09T16:00:00Z")])
        batch = projection_candidates(local_preview, local, local_snapshot)
        self.assertEqual(batch["candidates"][0]["evidence"][0]["kind"], "master")
        self.assertIn("TZID=America/Chicago", batch["candidates"][0]["quote"])

    def test_cancelled_nonpositive_and_exdate_are_not_confirmable(self):
        cancel = _event("synthetic-weekly", ["UID:synthetic-weekly", "RECURRENCE-ID:20261116T150000Z", "DTSTART:20261116T150000Z", "DTEND:20261116T160000Z", "STATUS:CANCELLED"])
        content, snapshot, preview = self.build([MASTER,cancel], [
            _row("synthetic-weekly", "2026-11-09T14:00:00Z", "2026-11-09T14:00:00Z", "2026-11-09T15:00:00Z")], [
            _row("synthetic-weekly", "2026-11-16T15:00:00Z", "2026-11-16T15:00:00Z", "2026-11-16T16:00:00Z",
                 status="CANCELLED") | {"reason": "cancelled"},
            _row("synthetic-weekly", "2026-11-08T08:30:00Z", "2026-11-08T08:30:00Z", "2026-11-08T08:30:00Z",
                 nominal=3600, elapsed=0) | {"reason": "nonpositive-interval"}])
        batch = projection_candidates(preview, content, snapshot)
        self.assertEqual([row["original_start"] for row in batch["candidates"]], ["2026-11-09T14:00:00Z"])
        self.assertEqual([(row["reason"], row["confirmable"], "citation" in row) for row in batch["withheld"]],
                         [("cancelled", False, False), ("nonpositive-interval", False, False)])
        preview["occurrences"].append(
            _row("synthetic-weekly", "2026-11-02T14:00:00Z", "2026-11-02T14:00:00Z", "2026-11-02T15:00:00Z"))
        with self.assertRaises(ProjectionCandidateError) as caught:
            projection_candidates(preview, content, snapshot)
        self.assertEqual(caught.exception.reason, "identity")

    def test_tamper_duplicate_and_nonoverlap_fail_the_whole_batch(self):
        content, snapshot, preview = self.build([MASTER, MOVE], [
            _row("synthetic-weekly", "2026-10-26T14:00:00Z", "2026-11-09T16:00:00Z", "2026-11-09T17:00:00Z"),
            _row("synthetic-weekly", "2026-11-15T14:00:00Z", "2026-11-15T14:00:00Z", "2026-11-15T15:00:00Z")])
        changed = dict(preview, input_hash="0" * 64)
        with self.assertRaises(ProjectionCandidateError) as caught:
            projection_candidates(changed, content, snapshot)
        self.assertEqual(caught.exception.reason, "hash")
        other = bytearray(content)
        other[0] ^= 1
        with self.assertRaises(ProjectionCandidateError) as caught:
            projection_candidates(preview, bytes(other), snapshot)
        self.assertEqual(caught.exception.reason, "hash")
        spanned = dict(preview, evidence=[dict(preview["evidence"][0], end=preview["evidence"][0]["end"] - 1),
                                          preview["evidence"][1]])
        with self.assertRaises(ProjectionCandidateError) as caught:
            projection_candidates(spanned, content, snapshot)
        self.assertEqual(caught.exception.reason, "span")
        duplicated = dict(preview, occurrences=preview["occurrences"] + [preview["occurrences"][0]])
        with self.assertRaises(ProjectionCandidateError) as caught:
            projection_candidates(duplicated, content, snapshot)
        self.assertEqual(caught.exception.reason, "identity")
        outside = dict(preview, occurrences=[
            preview["occurrences"][0],
            _row("synthetic-weekly", "2026-11-20T14:00:00Z", "2026-11-20T14:00:00Z", "2026-11-20T15:00:00Z")])
        with self.assertRaises(ProjectionCandidateError) as caught:
            projection_candidates(outside, content, snapshot)
        self.assertEqual(caught.exception.reason, "profile")
        with self.assertRaises(ProjectionCandidateError) as caught:
            projection_candidates(dict(preview, status="projection-refused", reason="temporal"), content, snapshot)
        self.assertEqual(caught.exception.reason, "profile")
        orphan = self.build([MOVE], [
            _row("synthetic-weekly", "2026-10-26T14:00:00Z", "2026-11-09T16:00:00Z", "2026-11-09T17:00:00Z")])
        with self.assertRaises(ProjectionCandidateError) as caught:
            projection_candidates(orphan[2], orphan[0], orphan[1])
        self.assertEqual(caught.exception.reason, "identity")
        twin = _event("synthetic-weekly", [
            "UID:synthetic-weekly", "RECURRENCE-ID:20261026T140000Z", "DTSTART:20261116T160000Z",
            "DTEND:20261116T170000Z", "SUMMARY:Synthetic second move"])
        ambiguous = self.build([MASTER, MOVE, twin], [
            _row("synthetic-weekly", "2026-10-26T14:00:00Z", "2026-11-09T16:00:00Z", "2026-11-09T17:00:00Z")])
        with self.assertRaises(ProjectionCandidateError) as caught:
            projection_candidates(ambiguous[2], ambiguous[0], ambiguous[1])
        self.assertEqual(caught.exception.reason, "identity")
