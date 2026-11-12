"""Current conservative refusals. Synthetic bytes only; not an admission.

A positive row under a raw CANCELLED master is identity until an explicit
reinstatement policy exists. A bare UTC EXDATE on an override is profile
for the whole preview until that list is scoped to its own component.
Neither refusal is accepted planning, and neither is universal profile coverage.
"""
import unittest

from imperium.calendar_projection import RUNTIME, project_calendar
from imperium.projection_candidates import ProjectionCandidateError, projection_candidates
from tests.test_projection_candidates import _document, _event, _row, _snapshot


def _series(*extra):
    return _event("synthetic-weekly", [
        "UID:synthetic-weekly", "DTSTART:20261026T140000Z", "DTEND:20261026T150000Z",
        "RRULE:FREQ=WEEKLY;COUNT=4", "SUMMARY:Synthetic class", *extra])


def _override(*extra):
    return _event("synthetic-weekly", [
        "UID:synthetic-weekly", "RECURRENCE-ID:20261026T140000Z", "DTSTART:20261109T160000Z",
        "DTEND:20261109T170000Z", "SUMMARY:Synthetic moved class", *extra])


class ProjectionCandidateReviewTests(unittest.TestCase):
    def _require_runtime(self):
        if not RUNTIME.exists():
            self.skipTest("optional reviewed recurrence runtime unavailable")

    def _preview(self, content):
        self._require_runtime()
        return project_calendar(content, "2026-11-01T00:00:00Z", "2026-11-20T00:00:00Z")

    def test_override_exdate_is_an_intentional_profile_fallback(self):
        # Desired later coverage, measured from the pinned engine for this
        # window. The current adapter must not accept the override EXDATE.
        # A canonical component-local map is later support, not this profile.
        content = _document(_series(), _override("EXDATE:20261116T140000Z"))
        preview = self._preview(content)
        self.assertEqual({(row["original_start"], row["start"], row["status"]) for row in preview["occurrences"]}, {
            ("2026-10-26T14:00:00Z", "2026-11-09T16:00:00Z", ""),
            ("2026-11-02T14:00:00Z", "2026-11-02T14:00:00Z", ""),
            ("2026-11-09T14:00:00Z", "2026-11-09T14:00:00Z", ""),
            ("2026-11-16T14:00:00Z", "2026-11-16T14:00:00Z", "")})
        self.assertEqual(preview["omitted"], [])
        with self.assertRaises(ProjectionCandidateError) as caught:
            projection_candidates(preview, content, _snapshot(content))
        self.assertEqual(caught.exception.reason, "profile")

    def test_cancelled_master_refuses_a_positive_override_the_engine_still_emits(self):
        # Desired later support: an explicit reinstatement policy for one
        # override. Today's rule refuses every positive row. The engine still
        # emits the override; that emission is not a saved planning row.
        cases = [((), ""), (("STATUS:CONFIRMED",), "CONFIRMED")]
        for extra, emitted in cases:
            content = _document(_series("STATUS:CANCELLED"), _override(*extra))
            preview = self._preview(content)
            self.assertEqual([(row["original_start"], row["status"]) for row in preview["occurrences"]],
                             [("2026-10-26T14:00:00Z", emitted)])
            with self.assertRaises(ProjectionCandidateError) as caught:
                projection_candidates(preview, content, _snapshot(content))
            self.assertEqual(caught.exception.reason, "identity")

    def test_cancelled_master_with_only_omitted_rows_stays_withheld(self):
        content = _document(_series("STATUS:CANCELLED"))
        preview = self._preview(content)
        self.assertEqual(preview["occurrences"], [])
        batch = projection_candidates(preview, content, _snapshot(content))
        self.assertEqual(batch["candidates"], [])
        self.assertEqual([row["original_start"] for row in batch["withheld"]], [
            "2026-11-02T14:00:00Z", "2026-11-09T14:00:00Z", "2026-11-16T14:00:00Z"])
        self.assertTrue(all(row["reason"] == "cancelled" and row["confirmable"] is False and "citation" not in row
                            for row in batch["withheld"]))

    def test_omitted_override_status_stays_blank_under_a_confirmed_master(self):
        content = _document(_series("STATUS:CONFIRMED"), _override())
        preview = self._preview(content)
        emitted = [row for row in preview["occurrences"] if row["original_start"] == "2026-10-26T14:00:00Z"]
        self.assertEqual(emitted[0]["status"], "")
        batch = projection_candidates(preview, content, _snapshot(content))
        chosen = [row for row in batch["candidates"] if row["original_start"] == "2026-10-26T14:00:00Z"]
        self.assertEqual(chosen[0]["derived"]["status"], "")
        self.assertNotIn("STATUS:", chosen[0]["quote"])

    def test_cancelled_override_of_a_confirmed_master_is_withheld(self):
        content = _document(_series("STATUS:CONFIRMED"), _override("STATUS:CANCELLED"))
        preview = self._preview(content)
        self.assertEqual([row["original_start"] for row in preview["omitted"]], ["2026-10-26T14:00:00Z"])
        batch = projection_candidates(preview, content, _snapshot(content))
        self.assertEqual([row["original_start"] for row in batch["withheld"]], ["2026-10-26T14:00:00Z"])
        self.assertNotIn("2026-10-26T14:00:00Z", [row["original_start"] for row in batch["candidates"]])
        self.assertTrue(all(row["derived"]["status"] == "CONFIRMED" for row in batch["candidates"]))

    def test_forged_row_status_cannot_contradict_a_cancelled_quote(self):
        cancelled = _event("synthetic-weekly", [
            "UID:synthetic-weekly", "DTSTART:20261109T140000Z", "DTEND:20261109T150000Z",
            "STATUS:CANCELLED", "SUMMARY:Synthetic class"])
        content = _document(cancelled)
        snapshot = _snapshot(content)
        start = content.find(b"BEGIN:VEVENT")
        end = content.find(b"END:VEVENT\r\n") + len(b"END:VEVENT\r\n")
        evidence = [{"uid": "synthetic-weekly", "start": start, "end": end,
                     "quote": content[start:end].decode(), "tzids": []}]
        omitted = _row("synthetic-weekly", "2026-11-09T14:00:00Z", "2026-11-09T14:00:00Z",
                       "2026-11-09T15:00:00Z", status="CANCELLED")
        omitted["reason"] = "cancelled"
        honest = {"status": "projection-preview", "occurrences": [], "omitted": [omitted],
                  "input_hash": snapshot.sha256, "evidence": evidence,
                  "window_start": "2026-11-01T00:00:00Z", "window_end": "2026-11-20T00:00:00Z",
                  "schedule_eligible": False}
        batch = projection_candidates(honest, content, snapshot)
        self.assertEqual([(row["reason"], row["confirmable"], "citation" in row) for row in batch["withheld"]],
                         [("cancelled", False, False)])
        forged = dict(honest, occurrences=[_row("synthetic-weekly", "2026-11-09T14:00:00Z",
                                                "2026-11-09T14:00:00Z", "2026-11-09T15:00:00Z")],
                      omitted=[])
        with self.assertRaises(ProjectionCandidateError) as caught:
            projection_candidates(forged, content, snapshot)
        self.assertEqual(caught.exception.reason, "identity")
