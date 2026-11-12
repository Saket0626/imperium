"""Human review fields only. No quote inference, store, or model."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import json
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from imperium.day_plan import propose_day
from imperium.reviewed_inputs import ReviewInputFault, planning_record, validate_human


UTC = timezone.utc
QUOTE = "Registration is NOT confirmed. The exam sits December 10 at 9 AM."


def human(**overrides):
    fields = {
        "title": "Synthetic exam",
        "role": "exam-sitting",
        "qualifier": None,
        "applicability": "applicable",
        "signup": "not-required",
        "time_form": "instant",
        "date": None,
        "start": "2026-12-10T15:00:00Z",
        "end": "2026-12-10T18:00:00Z",
        "earliest": None,
        "deadline": None,
        "minutes": None,
        "priority": 0,
        "state": "open",
        "work_key": None,
    }
    fields.update(overrides)
    return fields


def work_fields(**overrides):
    fields = human(
        title="Synthetic essay",
        role="assignment-due",
        signup="unknown",
        start=None,
        end=None,
        earliest="2026-12-03T21:40:00Z",
        deadline="2026-12-04T05:00:00Z",
        minutes=60,
        priority=2,
        state="complete",
    )
    fields.update(overrides)
    return fields


class ReviewedInputTests(unittest.TestCase):
    def test_eligible_exam_is_a_hard_interval_and_keeps_the_quote_outside(self):
        reviewed = validate_human(QUOTE, human(qualifier="NOT confirmed"))
        self.assertEqual(reviewed["schedule_eligible"], True)
        self.assertEqual(reviewed["ineligible_reasons"], [])
        self.assertEqual(reviewed["qualifier"], "NOT confirmed")
        self.assertNotIn("quote", reviewed)
        self.assertNotIn(QUOTE, json.dumps(reviewed))
        json.dumps(reviewed)
        record = planning_record("exam-1", reviewed)
        self.assertEqual(record["work"], [])
        self.assertEqual(set(record["hard"][0]), {"id", "title", "start", "end"})
        self.assertEqual(record["hard"][0]["start"], datetime(2026, 12, 10, 15, 0, tzinfo=UTC))
        self.assertEqual(record["hard"][0]["end"], datetime(2026, 12, 10, 18, 0, tzinfo=UTC))

    def test_eligible_work_preserves_a_complete_label_without_a_receipt(self):
        reviewed = validate_human(QUOTE, work_fields(qualifier=None))
        self.assertEqual(reviewed["schedule_eligible"], True)
        self.assertEqual(reviewed["signup"], "unknown")
        record = planning_record("essay-1", reviewed)
        row = record["work"][0]
        self.assertEqual(record["hard"], [])
        self.assertEqual(set(row), {"id", "title", "minutes", "earliest", "deadline", "priority", "state"})
        self.assertEqual(row["state"], "complete")
        self.assertEqual(row["minutes"], 60)
        self.assertNotIn("receipt", row)
        open_work = planning_record("essay-1", validate_human(QUOTE, work_fields(state="open")))["work"]
        proposal = propose_day(
            datetime(2026, 12, 3, 21, 0, tzinfo=UTC),
            datetime(2026, 12, 4, 21, 0, tzinfo=UTC),
            [],
            open_work,
        )
        self.assertEqual(proposal["unmet"], [])
        self.assertEqual(proposal["blocks"][0]["kind"], "work")

    def test_ineligible_shapes_are_preserved_and_plan_nothing(self):
        cases = {
            "contingent": human(applicability="contingent"),
            "unknown applicability": human(applicability="unknown"),
            "pending": human(signup="pending"),
            "exam signup unknown": human(signup="unknown"),
            "unresolved": human(time_form="unresolved", start=None, end=None),
            "date": human(time_form="date", date="2026-12-10", start=None, end=None),
            "unknown minutes": work_fields(minutes=None, state="open"),
        }
        expected = {
            "contingent": ["applicability-contingent"],
            "unknown applicability": ["applicability-unknown"],
            "pending": ["signup-pending"],
            "exam signup unknown": ["exam-signup-unknown"],
            "unresolved": ["time-unresolved"],
            "date": ["time-date"],
            "unknown minutes": ["minutes-unknown"],
        }
        for name, fields in cases.items():
            with self.subTest(name=name):
                reviewed = validate_human(QUOTE, fields)
                self.assertEqual(reviewed["schedule_eligible"], False)
                self.assertEqual(reviewed["ineligible_reasons"], expected[name])
                self.assertEqual(planning_record("row-1", reviewed), {"hard": [], "work": []})
                self.assertNotIn(QUOTE, json.dumps(reviewed))

    def test_combined_ineligibility_stays_ordered_and_a_forged_flag_is_refused(self):
        fields = work_fields(
            applicability="contingent",
            signup="pending",
            time_form="date",
            date="2026-12-12",
            earliest=None,
            deadline=None,
            minutes=None,
            state="open",
        )
        reviewed = validate_human(QUOTE, fields)
        self.assertEqual(reviewed["ineligible_reasons"], [
            "applicability-contingent", "time-date", "signup-pending", "minutes-unknown",
        ])
        forged = dict(reviewed, schedule_eligible=True, ineligible_reasons=[])
        with self.assertRaises(ReviewInputFault) as error:
            planning_record("essay-1", forged)
        self.assertEqual(str(error.exception), "schema")

    def test_structural_and_closed_field_failures_do_not_normalize(self):
        refusals = {
            "end not after start": (human(end="2026-12-10T15:00:00Z"), "range"),
            "deadline before earliest": (work_fields(deadline="2026-12-03T21:39:00Z"), "range"),
            "exam earliest": (human(earliest="2026-12-10T15:00:00Z"), "schema"),
            "exam minutes": (human(minutes=30), "schema"),
            "work start": (work_fields(start="2026-12-03T21:40:00Z"), "schema"),
            "missing earliest": (work_fields(earliest=None), "schema"),
            "date with instant": (human(time_form="date", date="2026-12-10"), "schema"),
            "unresolved date": (human(time_form="unresolved", date="2026-12-10", start=None, end=None), "schema"),
            "instant date": (human(date="2026-12-10"), "schema"),
            "bad date": (human(time_form="date", date="2026-13-40", start=None, end=None), "time"),
            "fractional instant": (human(end="2026-12-10T18:00:00.5Z"), "time"),
            "unknown offset": (human(end="2026-12-10T18:00:00-00:00"), "time"),
            "qualifier absent": (human(qualifier="registered"), "quote"),
            "empty qualifier": (human(qualifier=""), "schema"),
            "confirmed signup": (human(signup="confirmed"), "schema"),
            "extra key": (dict(human(), note="synthetic"), "schema"),
            "bool priority": (human(priority=True), "schema"),
            "bool minutes": (work_fields(minutes=True), "schema"),
            "surrogate title": (human(title="\ud800"), "schema"),
            "nul title": (human(title="Synthetic\x00exam"), "schema"),
            "blank work key": (human(work_key="  "), "schema"),
            "long title": (human(title="x" * 257), "bounds"),
            "long qualifier": (human(qualifier="x" * 769), "bounds"),
            "priority high": (human(priority=101), "bounds"),
            "minutes zero": (work_fields(minutes=0), "bounds"),
        }
        for name, (fields, reason) in refusals.items():
            with self.subTest(name=name):
                with self.assertRaises(ReviewInputFault) as error:
                    validate_human(QUOTE, fields)
                self.assertEqual(str(error.exception), reason)

    def test_equal_deadline_is_kept_and_quote_length_is_bounded(self):
        same = "2026-12-04T05:00:00Z"
        reviewed = validate_human(QUOTE, work_fields(earliest=same, deadline=same, minutes=1))
        self.assertEqual(reviewed["schedule_eligible"], True)
        row = planning_record("essay-1", reviewed)["work"][0]
        self.assertEqual(row["earliest"], row["deadline"])
        with self.assertRaises(ReviewInputFault) as error:
            validate_human("y" * 769, human())
        self.assertEqual(str(error.exception), "bounds")
        self.assertEqual(str(ReviewInputFault("schema")), "schema")
