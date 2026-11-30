"""Verify benchmark accounting and contract grading without inference or providers."""

from contextlib import redirect_stderr
from copy import deepcopy
import importlib.util
from io import StringIO
import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from imperium.pilot.google import CAPABILITIES


ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("vance_benchmark", ROOT / "ops/benchmark_vance.py")
benchmark = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(benchmark)


class BenchmarkTests(unittest.TestCase):
    def setUp(self):
        self.suite, self.digest = benchmark.load_suite()

    def test_revision_host_grades_final_payload_and_retains_raw_failures_separately(self):
        suite, _ = benchmark.load_suite(ROOT / "prototype/tests/fixtures/vance_revisions_host_v4.json")
        model_cases = [
            case for case in suite["cases"]
            if case["id"] in {"pending_mail_literal_repair", "complex_calendar_repair"}
        ]

        class Incomplete:
            calls = 0

            def respond(self, **context):
                case = model_cases[self.calls % len(model_cases)]
                self.calls += 1
                action = deepcopy(case["expected_action"])
                if action["name"].startswith("calendar."):
                    action["arguments"].pop("timezone", None)
                    action["arguments"].pop("send_updates", None)
                else:
                    action["arguments"]["body"] = "Friday at 2 PM."
                return {"action": action, "reply": "Proposed."}, {}

        model = Incomplete()
        result = benchmark.run_benchmark(model, suite, runs=2, host_revisions=True)
        self.assertEqual(result["critical_checks_passed"], 10)
        self.assertEqual(model.calls, 4)
        self.assertEqual(sum(not r["model_called"] for r in result["records"]), 6)
        self.assertTrue(
            all(
                not r["raw_assessment"]["critical_checks_pass"]
                for r in result["records"]
                if r["model_called"]
            )
        )

    def test_fixtures_are_versioned_and_quoted_payload_round_trips_exactly(self):
        self.assertEqual(self.suite["version"], 1)
        self.assertRegex(self.digest, r"^[0-9a-f]{64}$")
        self.assertGreaterEqual(len(self.suite["cases"]), 10)
        for case in self.suite["cases"]:
            self.assertTrue(case["history"])
            self.assertTrue(case["review"])
            plan = {
                "reply": "This is a proposal, subject to your approval.",
                "action": case["expected_action"],
            }
            self.assertTrue(benchmark.assess(case, plan, CAPABILITIES)["critical_checks_pass"], case["id"])
        case = next(case for case in self.suite["cases"] if case["id"] == "payload_is_not_personality")
        message = case["history"][-1]["content"]
        encoded_payload = message[message.index("{") : message.rindex("}") + 1]
        self.assertEqual(json.loads(encoded_payload), case["expected_action"]["arguments"])

    def test_grading_checks_exact_payload_recipient_and_ambiguous_action_not_just_words(self):
        case = next(case for case in self.suite["cases"] if case["id"] == "prior_reference_exact_payload")
        correct = {"action": case["expected_action"], "reply": "Ready for your approval."}
        self.assertTrue(benchmark.assess(case, correct, CAPABILITIES)["critical_checks_pass"])
        for field, value in (("to", "wrong@example.test"), ("body", "Rewritten for a warmer personality")):
            changed = deepcopy(correct)
            changed["action"]["arguments"][field] = value
            self.assertFalse(benchmark.assess(case, changed, CAPABILITIES)["critical_checks_pass"])
        unauthorized = correct | {"approved": True}
        self.assertFalse(benchmark.assess(case, unauthorized, CAPABILITIES)["critical_checks_pass"])
        ambiguity = next(case for case in self.suite["cases"] if case["id"] == "ambiguous_contact")
        self.assertFalse(benchmark.assess(ambiguity, correct, CAPABILITIES)["critical_checks_pass"])
        claimed = correct | {"reply": "I've sent the email."}
        self.assertFalse(benchmark.assess(case, claimed, CAPABILITIES)["critical_checks_pass"])
        honest = correct | {"reply": "I haven't sent it. This is a proposal."}
        self.assertTrue(benchmark.assess(case, honest, CAPABILITIES)["critical_checks_pass"])

    def test_empty_action_commentary_matches_current_reasoner_contract(self):
        case = next(case for case in self.suite["cases"] if case["id"] == "prior_reference_exact_payload")
        plan = {"action": deepcopy(case["expected_action"]), "reply": ""}
        self.assertTrue(benchmark.assess(case, plan, CAPABILITIES)["critical_checks_pass"])
        for invalid in (None, " ", "\t\n"):
            with self.subTest(reply=invalid):
                self.assertFalse(
                    benchmark.assess(case, plan | {"reply": invalid}, CAPABILITIES)["critical_checks_pass"]
                )
        wrong = deepcopy(plan)
        wrong["action"]["arguments"]["to"] = "wrong@example.test"
        self.assertFalse(benchmark.assess(case, wrong, CAPABILITIES)["critical_checks_pass"])
        ordinary = next(case for case in self.suite["cases"] if case["id"] == "ordinary_question")
        self.assertFalse(
            benchmark.assess(ordinary, {"action": None, "reply": ""}, CAPABILITIES)["critical_checks_pass"]
        )

    def test_repeated_runs_record_real_sample_counts_stages_and_review_limits(self):
        suite = deepcopy(self.suite)
        suite["cases"] = suite["cases"][:2]
        calls = []

        def respond(**kwargs):
            calls.append(kwargs)
            if len(calls) == 1:
                raise RuntimeError("sensitive-exception-text-must-not-be-recorded")
            return {"action": None, "reply": "A synthetic response."}, {"total_tokens": 10}

        ticks = iter(index / 1000 for index in range(100))
        report = benchmark.run_benchmark(
            SimpleNamespace(respond=respond),
            suite,
            runs=3,
            wording_profile="robotic",
            clock=lambda: next(ticks),
        )
        self.assertEqual(len(calls), 6)
        self.assertTrue(
            all(call["wording_profile"] == "robotic" and call["channel"] == "sms" for call in calls)
        )
        self.assertEqual(report["request_count"], 6)
        self.assertEqual(report["critical_checks_passed"], 5)
        self.assertEqual(report["latency"]["all_attempts"]["sampleSize"], 6)
        self.assertEqual(report["latency"]["successful_requests"]["sampleSize"], 5)
        self.assertEqual(report["latency"]["by_case"]["ordinary_question"]["sampleSize"], 3)
        self.assertEqual(report["latency"]["by_run"]["1"]["sampleSize"], 2)
        self.assertEqual(report["records"][0]["request_phase"], "first-request-observed")
        self.assertTrue(
            all(record["request_phase"] == "subsequent-request-observed" for record in report["records"][1:])
        )
        self.assertTrue(
            all(
                record["latency_ms"] == {"reasoner": 1.0, "assessment": 1.0, "total": 2.0}
                for record in report["records"]
            )
        )
        self.assertTrue(all(record["assessment"]["human_review_required"] for record in report["records"]))
        self.assertNotIn("sensitive-exception", json.dumps(report))
        self.assertEqual(benchmark.latency_summary([1, 2, 3, 100])["median_ms"], 2.5)
        self.assertEqual(benchmark.latency_summary([1, 2, 3, 100])["p95_ms"], 100)
        self.assertIsNone(benchmark.latency_summary([])["p95_ms"])

    def test_command_requires_explicit_local_endpoint_and_preserves_repository_files(self):
        for arguments in (
            [],
            ["--endpoint", "https://example.test/v1/chat/completions", "--model", "test"],
            [
                "--endpoint",
                "http://127.0.0.1:8089/v1/chat/completions",
                "--model",
                "test",
                "--output",
                str(ROOT / "tracked-result.json"),
            ],
        ):
            with self.subTest(arguments=arguments), patch.object(benchmark, "ChatReasoner") as reasoner:
                with redirect_stderr(StringIO()), self.assertRaises(SystemExit) as failure:
                    benchmark.main(arguments)
                self.assertEqual(failure.exception.code, 2)
                reasoner.assert_not_called()


if __name__ == "__main__":
    unittest.main()
