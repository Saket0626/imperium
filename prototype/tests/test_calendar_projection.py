"""Projection component checks with synthetic calendars and disposable children."""
import copy
import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

from imperium import calendar_projection as cp

START = "2026-10-25T00:00:00Z"
END = "2026-11-20T00:00:00Z"


def calendar(body, headers=""):
    return ("BEGIN:VCALENDAR\nVERSION:2.0\nPRODID:-//Synthetic projection//EN\n" + headers
            + body + "\nEND:VCALENDAR\n").replace("\n", "\r\n").encode()


EVENT = """BEGIN:VEVENT
UID:synthetic-weekly
DTSTART;TZID=America/Chicago:20261026T090000
DTEND;TZID=America/Chicago:20261026T100000
RRULE:FREQ=WEEKLY;COUNT=4
EXDATE;TZID=America/Chicago:20261102T090000
SUMMARY:Synthetic class
END:VEVENT"""

EXCEPTIONS = """
BEGIN:VEVENT
UID:synthetic-weekly
RECURRENCE-ID;TZID=America/Chicago:20261109T090000
DTSTART;TZID=America/Chicago:20261109T100000
DTEND;TZID=America/Chicago:20261109T110000
SUMMARY:Synthetic moved class
END:VEVENT
BEGIN:VEVENT
UID:synthetic-weekly
RECURRENCE-ID;TZID=America/Chicago:20261116T090000
DTSTART;TZID=America/Chicago:20261116T090000
DTEND;TZID=America/Chicago:20261116T100000
STATUS:CANCELLED
END:VEVENT"""


class ProjectionAdmissionTests(unittest.TestCase):
    def refuse(self, reason, content=None, start=START, end=END):
        with self.assertRaises(cp.ProjectionError) as caught:
            cp.preflight(calendar(EVENT) if content is None else content, start, end)
        self.assertEqual(caught.exception.reason, reason)

    def test_raw_evidence_preserves_original_crlf_and_no_role(self):
        content = calendar(EVENT + EXCEPTIONS)
        rows = cp.preflight(content, START, END)
        self.assertEqual(len(rows), 3)
        for row in rows:
            self.assertEqual(row["quote"].encode(), content[row["start"]:row["end"]])
            self.assertNotIn("role", row)

    def test_window_profile_and_exact_input_bounds(self):
        for start, end in [(START, START), (START, "2027-01-01T00:00:00Z"),
                           ("2026-10-25T00:00:00+00:00", END), ("1999-10-25T00:00:00Z", END)]:
            self.refuse("window", start=start, end=end)
        for content in [b"", b"X" * 16385, calendar(EVENT).replace(b"\r\n", b"\n")]:
            self.refuse("input", content)

    def test_high_density_and_undefined_rules_refused_before_spawn(self):
        for rule in ["FREQ=SECONDLY", "FREQ=WEEKLY;BYMONTHDAY=2", "FREQ=DAILY;BYDAY=1MO",
                     "FREQ=DAILY;COUNT=1001", "FREQ=DAILY;COUNT=2;UNTIL=20261101T000000Z",
                     "FREQ=DAILY;BYHOUR=0,1,2", "FREQ=DAILY;INTERVAL=0", "FREQ=WEEKLY;BYSETPOS=1"]:
            self.refuse("unsupported", calendar(EVENT.replace("FREQ=WEEKLY;COUNT=4", rule)))
        self.refuse("history-bound", calendar(EVENT.replace("20261026", "19701026")))

    def test_orphan_duplicate_nested_and_external_calendar_semantics_refused(self):
        self.refuse("unsupported", calendar(EXCEPTIONS.strip()))
        self.refuse("unsupported", calendar(EVENT + "\n" + EVENT))
        self.refuse("unsupported", calendar(EVENT.replace("END:VEVENT", "BEGIN:VALARM\nACTION:DISPLAY\nEND:VALARM\nEND:VEVENT")))
        self.refuse("unsupported", calendar(EVENT, "METHOD:CANCEL\n"))
        self.refuse("unsupported", calendar(EVENT, "X-WR-TIMEZONE:America/Chicago\n"))
        self.refuse("unsupported", calendar(EVENT.replace("RRULE:", "ATTACH:https://example.invalid/never-fetch\nRRULE:")))

    def test_floating_date_numeric_offset_duration_and_range_are_not_silently_converted(self):
        for body in [EVENT.replace(";TZID=America/Chicago", ""),
                     EVENT.replace("TZID=America/Chicago", "VALUE=DATE"),
                     EVENT.replace("20261026T090000", "20261026T090000-0500"),
                     EVENT.replace("RRULE:", "DURATION:PT1H\nRRULE:"),
                     (EVENT + EXCEPTIONS).replace("RECURRENCE-ID;", "RECURRENCE-ID;RANGE=THISANDFUTURE;")]:
            self.refuse("unsupported", calendar(body))
        for zone in ["/Users/synthetic/private", "../private", "America//Chicago"]:
            self.refuse("unsupported", calendar(EVENT.replace("America/Chicago", zone)))

    def test_cancel_before_spawn_and_missing_runtime_are_bounded(self):
        event = threading.Event(); event.set()
        with patch.object(cp.subprocess, "Popen") as spawn:
            with self.assertRaisesRegex(cp.ProjectionError, "^cancel$"):
                cp.project_calendar(calendar(EVENT), START, END, event)
            spawn.assert_not_called()
        with patch.object(cp, "RUNTIME", "/imperium-disposable-missing/python"):
            with self.assertRaisesRegex(cp.ProjectionError, "^unavailable$"):
                cp.project_calendar(calendar(EVENT), START, END)

    def test_host_rejects_untrusted_output_shapes_and_wrong_identity(self):
        evidence = cp.preflight(calendar(EVENT), START, END)
        valid = {"status": "projection-preview", "occurrences": [{"uid": "synthetic-weekly",
            "original_start": "2026-10-26T14:00:00Z", "start": "2026-10-26T14:00:00Z",
            "end": "2026-10-26T15:00:00Z", "summary": "Synthetic class", "status": "",
            "nominal_seconds": 3600, "elapsed_seconds": 3600, "temporal_review": False}], "omitted": []}
        cp._validate_result(valid, evidence, START, END)
        bad = []
        for key, value in [("uid", "unknown"), ("end", "2026-10-26T14:00:00Z"),
                           ("summary", "\ud800"), ("start", []), ("original_start", None)]:
            item = copy.deepcopy(valid); item["occurrences"][0][key] = value; bad.append(item)
        item = copy.deepcopy(valid); item["occurrences"] *= 2; bad.append(item)
        item = copy.deepcopy(valid); item["omitted"] = [{"uid": "synthetic-weekly", "reason": []}]; bad.append(item)
        for item in bad:
            with self.assertRaisesRegex(cp.ProjectionError, "^output$"):
                cp._validate_result(item, evidence, START, END)

    def test_timeout_output_limit_and_midflight_cancel_reap_disposable_child(self):
        for mode in ("timeout", "output", "cancel"):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory(prefix="imperium-projection-test-") as folder:
                worker = Path(folder) / "worker.py"
                worker.write_text("import time\ntime.sleep(5)\n" if mode != "output" else "print('X'*300000)\n")
                event = threading.Event()
                timer = threading.Timer(.08, event.set) if mode == "cancel" else None
                processes = []
                original = cp.subprocess.Popen
                def spawn(*args, **kwargs):
                    process = original(*args, **kwargs); processes.append(process); return process
                if timer: timer.start()
                try:
                    with patch.object(cp, "WORKER", worker), patch.object(cp, "RUNTIME", sys.executable), patch.object(cp, "TIMEOUT", .25), patch.object(cp.subprocess, "Popen", side_effect=spawn):
                        with self.assertRaisesRegex(cp.ProjectionError, "^" + mode + "$"):
                            cp.project_calendar(calendar(EVENT), START, END, event)
                    self.assertIsNotNone(processes[0].poll())
                finally:
                    if timer: timer.join()

    def test_failed_kill_still_waits_and_unreaped_child_is_not_claimed_settled(self):
        from unittest.mock import Mock
        exited = Mock(); exited.poll.side_effect = [None, 0]; exited.kill.side_effect = OSError("synthetic race")
        self.assertTrue(cp._reap(exited))
        exited.wait.assert_called_once_with(timeout=1)
        live = Mock(); live.poll.return_value = None; live.wait.side_effect = cp.subprocess.TimeoutExpired("synthetic", 1)
        self.assertFalse(cp._reap(live))


@unittest.skipUnless(cp.RUNTIME.exists(), "optional reviewed recurrence runtime not provisioned")
class ProjectionRuntimeTests(unittest.TestCase):
    def test_utc_year_edges_use_pinned_zone_and_keep_valid_same_day_identity(self):
        east = EVENT.replace("America/Chicago", "Pacific/Kiritimati").replace("20261026", "20000108")
        override = """
BEGIN:VEVENT
UID:synthetic-weekly
RECURRENCE-ID;TZID=Pacific/Kiritimati:20000101T150000
DTSTART;TZID=Pacific/Kiritimati:20000108T120000
DTEND;TZID=Pacific/Kiritimati:20000108T130000
END:VEVENT"""
        self.assertEqual(len(cp.preflight(calendar(east+override), "2000-01-01T00:00:00Z", "2000-01-20T00:00:00Z")), 2)
        west = override.replace("Pacific/Kiritimati", "America/Chicago").replace("20000101T150000", "21001231T200000").replace("20000108", "21001224")
        master = EVENT.replace("20261026", "21001224")
        with patch.object(cp.subprocess, "Popen") as spawn:
            with self.assertRaisesRegex(cp.ProjectionError, "^temporal$"):
                cp.project_calendar(calendar(master+west), "2100-12-20T00:00:00Z", "2100-12-31T23:59:59Z")
            spawn.assert_not_called()

    def test_unregistered_zone_is_refused_before_library_calendar_parse(self):
        with self.assertRaisesRegex(cp.ProjectionError, "^temporal$"):
            cp.project_calendar(calendar(EVENT.replace("America/Chicago", "Unregistered/Synthetic")), START, END)

    def test_dtstart_must_match_its_rule_before_library_adds_implicit_master(self):
        with self.assertRaisesRegex(cp.ProjectionError, "^temporal$"):
            cp.project_calendar(calendar(EVENT.replace("COUNT=4", "COUNT=4;BYDAY=TU")), START, END)

    def test_weekly_exclusion_move_identity_cancellation_and_source_evidence(self):
        content = calendar(EVENT + EXCEPTIONS)
        result = cp.project_calendar(content, START, END)
        self.assertEqual(result["status"], "projection-preview")
        self.assertFalse(result["schedule_eligible"])
        self.assertEqual([(r["start"], r["original_start"]) for r in result["occurrences"]],
            [("2026-10-26T14:00:00Z", "2026-10-26T14:00:00Z"),
             ("2026-11-09T16:00:00Z", "2026-11-09T15:00:00Z")])
        self.assertEqual([(r["reason"], r["original_start"], r["status"]) for r in result["omitted"]],
                         [("cancelled", "2026-11-16T15:00:00Z", "CANCELLED")])
        for row in result["evidence"]:
            self.assertEqual(content[row["start"]:row["end"]], row["quote"].encode())

    def test_corrected_gap_oracle_retains_count_but_no_nonpositive_fixed_interval(self):
        body = EVENT.replace("20261026T090000", "20260301T023000").replace("20261026T100000", "20260301T033000")
        body = body.replace("COUNT=4", "COUNT=3").replace("EXDATE;TZID=America/Chicago:20261102T090000\n", "")
        result = cp.project_calendar(calendar(body), "2026-03-01T00:00:00Z", "2026-03-20T00:00:00Z")
        self.assertEqual([r["start"] for r in result["occurrences"]], ["2026-03-01T08:30:00Z", "2026-03-15T07:30:00Z"])
        self.assertEqual([(r["reason"], r["original_start"], r["elapsed_seconds"], r["nominal_seconds"])
                          for r in result["omitted"]],
                         [("nonpositive-interval", "2026-03-08T08:30:00Z", 0, 3600)])

    def test_over_occurrence_cap_refuses_whole_result_without_prefix(self):
        body = EVENT.replace("FREQ=WEEKLY;COUNT=4", "FREQ=DAILY;COUNT=60").replace("EXDATE;TZID=America/Chicago:20261102T090000\n", "")
        content = calendar("\n".join(body.replace("UID:synthetic-weekly", "UID:series-" + str(i)) for i in range(5)))
        with self.assertRaisesRegex(cp.ProjectionError, "^projection-bound$"):
            cp.project_calendar(content, START, END)

    def test_fold_duration_is_visible_and_cancelled_master_does_not_refill_count(self):
        body = EVENT.replace("20261026T090000", "20261025T013000").replace("20261026T100000", "20261025T023000")
        body = body.replace("COUNT=4", "COUNT=3").replace("EXDATE;TZID=America/Chicago:20261102T090000\n", "")
        result = cp.project_calendar(calendar(body), START, END)
        fold = next(row for row in result["occurrences"] if row["start"] == "2026-11-01T06:30:00Z")
        self.assertEqual((fold["nominal_seconds"], fold["elapsed_seconds"], fold["temporal_review"]), (3600, 7200, True))
        result = cp.project_calendar(calendar(EVENT.replace("COUNT=4", "COUNT=2").replace("EXDATE;TZID=America/Chicago:20261102T090000", "STATUS:CANCELLED")), START, END)
        self.assertEqual(result["occurrences"], [])
        self.assertEqual([r["original_start"] for r in result["omitted"]], ["2026-10-26T14:00:00Z", "2026-11-02T15:00:00Z"])

    def test_end_boundary_is_exclusive(self):
        body = EVENT.replace("FREQ=WEEKLY;COUNT=4", "FREQ=DAILY;COUNT=2").replace("EXDATE;TZID=America/Chicago:20261102T090000\n", "")
        result = cp.project_calendar(calendar(body), "2026-10-26T14:00:00Z", "2026-10-27T14:00:00Z")
        self.assertEqual(len(result["occurrences"]), 1)
