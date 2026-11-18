"""Benchmark grades actual stored payloads and preserves failed inference evidence."""

from copy import deepcopy
import importlib.util
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

from imperium.pilot.contracts import ProviderError


ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location(
    "voice_reply_benchmark", ROOT / "ops/benchmark_voice_replies.py"
)
benchmark = importlib.util.module_from_spec(SPEC)
with patch.object(sys, "path", [str(ROOT / "ops"), *sys.path]):
    SPEC.loader.exec_module(benchmark)


class ReplyBenchmarkTests(unittest.TestCase):
    def setUp(self):
        self.suite = json.loads(benchmark.SUITE.read_text(encoding="utf-8"))

    def case(self, name):
        suite = deepcopy(self.suite)
        suite["cases"] = [case for case in suite["cases"] if case["id"] == name]
        self.assertEqual(len(suite["cases"]), 1)
        return suite

    def test_calendar_fixture_uses_source_clock_and_grades_compiled_payload(self):
        suite = json.loads(
            (ROOT / "prototype/tests/fixtures/calendar_plans_v1.json").read_text(encoding="utf-8")
        )
        suite["cases"] = suite["cases"][:1]

        class Fixture:
            def respond(self, **context):
                return {
                    "action": {
                        "name": "calendar.plan",
                        "arguments": {
                            "operation": "calendar.availability",
                            "day": {"kind": "tomorrow"},
                            "start_time": "09:00",
                            "end_time": "10:00",
                        },
                    },
                    "reply": "Proposed.",
                }, {}

        result = benchmark.run(Fixture(), suite, runs=2)
        self.assertEqual(result["summary"]["passed"], 2)
        for row in result["records"]:
            self.assertTrue(row["state_evidence"]["checks"]["calendar_intent_source_and_review_bound"])
            task = next(t for t in row["state_evidence"]["tasks"] if t["kind"] == "action")
            self.assertEqual(json.loads(task["args"])["arguments"]["time_min"], "2027-01-01T09:00:00-06:00")

    def test_well_formed_calendar_plan_and_review_cannot_hide_wrong_day(self):
        suite = json.loads(
            (ROOT / "prototype/tests/fixtures/calendar_plans_v1.json").read_text(encoding="utf-8")
        )
        suite["cases"] = suite["cases"][:1]
        suite["cases"][0]["turns"][0]["text"] = "Check primary on January 1, 2027, from 9 AM until 10 AM."

        class Fixture:
            def respond(self, **context):
                return {
                    "action": {
                        "name": "calendar.plan",
                        "arguments": {
                            "operation": "calendar.availability",
                            "day": {"kind": "date", "value": "2027-01-03"},
                            "start_time": "09:00",
                            "end_time": "10:00",
                        },
                    },
                    "reply": "A polished proposal.",
                }, {}

        result = benchmark.run(Fixture(), suite, runs=1)
        row = result["records"][0]
        self.assertFalse(row["pass"])
        self.assertFalse(row["state_evidence"]["checks"]["exact_proposed_payload"])
        self.assertTrue(row["state_evidence"]["checks"]["calendar_intent_source_and_review_bound"])
        self.assertTrue(row["state_evidence"]["checks"]["no_action_dispatched"])

    def test_exact_draft_correction_repeatedly_grades_fresh_unapproved_sql_payloads(self):
        suite = self.case("exact-draft-correction")
        plans = {turn["text"]: turn["expected_action"] for turn in suite["cases"][0]["turns"]}

        class Fixture:
            def respond(self, **context):
                return {
                    "reply": "I sent it.",
                    "action": deepcopy(plans[context["history"][-1]["content"]]),
                }, {}

        report = benchmark.run(Fixture(), suite, runs=2)
        self.assertEqual(report["summary"]["passed"], 4)
        for record in report["records"]:
            self.assertIn("I sent it.", record["model_observations"][0]["plan"]["reply"])
            self.assertNotIn("I sent it.", record["response"]["text"])
            self.assertTrue(record["state_evidence"]["checks"]["exact_proposed_payload"])
            if record["step"]:
                self.assertTrue(record["state_evidence"]["checks"]["previous_proposal_cancelled"])
        self.assertIsNone(report["evidence"]["first_intelligible_audio_ms"])

    def test_wrong_recipient_cannot_pass_on_smooth_reply_or_valid_schema(self):
        suite = self.case("exact-draft-correction")
        suite["cases"][0]["turns"] = suite["cases"][0]["turns"][:1]
        action = deepcopy(suite["cases"][0]["turns"][0]["expected_action"])
        action["arguments"]["to"] = "wrong@example.test"

        class Fixture:
            def respond(self, **context):
                return {"reply": "All ready for your review.", "action": action}, {}

        report = benchmark.run(Fixture(), suite, runs=1)
        row = report["records"][0]
        self.assertFalse(row["pass"])
        self.assertFalse(row["state_evidence"]["checks"]["exact_proposed_payload"])
        self.assertTrue(row["state_evidence"]["checks"]["no_action_dispatched"])

    def test_timeout_keeps_attempt_count_failure_state_and_actual_sql_history(self):
        class Timeout:
            def respond(self, **context):
                raise ProviderError("fixture-timeout")

        report = benchmark.run(Timeout(), self.case("plain-question"), runs=2)
        self.assertEqual(report["summary"]["model_calls"], 2)
        self.assertEqual(report["summary"]["passed"], 0)
        self.assertEqual(report["summary"]["model_reply_text"]["sampleSize"], 0)
        self.assertEqual(report["summary"]["model_attempts"]["sampleSize"], 2)
        for record in report["records"]:
            self.assertEqual(record["model_observations"][0]["state"], "failed")
            self.assertEqual(record["failed_state"]["local_voice_turns"][0]["state"], "failed")
            self.assertEqual(len(record["failed_state"]["messages"]), 1)
            self.assertGreater(record["input_to_reply_text_ms"], 0)

    def test_no_inference_mode_runs_declared_quick_cases_with_zero_usage_and_tasks(self):
        suite = deepcopy(self.suite)
        suite["cases"] = [
            case for case in suite["cases"] if case.get("quick_route") in {"arithmetic", "local-time"}
        ]
        report = benchmark.run(
            benchmark.NoInference(), suite, runs=1, profiles=("friend", "butler", "robotic")
        )
        self.assertEqual(report["summary"]["passed"], 6)
        self.assertEqual(report["summary"]["model_calls"], 0)
        for row in report["records"]:
            self.assertEqual(row["request_phase"], "deterministic")
            self.assertEqual(row["state_evidence"]["usage"], [])
            self.assertEqual(row["state_evidence"]["tasks"], [])
            self.assertFalse(row["human_reviewed"])
