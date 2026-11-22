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

    def calendar_scope_run(self, *, inject_update=False, proposal_reply="A proposal for review."):
        from imperium.pilot.reasoning import ChatReasoner
        from test_pilot_reasoning import Response

        suite = json.loads(
            (ROOT / "prototype/tests/fixtures/calendar_scope_threads_v1.json").read_text(encoding="utf-8")
        )
        plans = []
        for turn in suite["cases"][0]["turns"]:
            args = turn["expected_action"]["arguments"]
            plans.append(
                {
                    "action": {
                        "name": "calendar.plan",
                        "arguments": {
                            "operation": "calendar.create",
                            "day": {"kind": "date", "value": args["start"][:10]},
                            "start_time": args["start"][11:16],
                            "end_time": args["end"][11:16],
                            **{
                                key: deepcopy(value)
                                for key, value in args.items()
                                if key not in {"start", "end"}
                            },
                        },
                    },
                    "reply": proposal_reply,
                }
            )
        if inject_update:
            plans[1]["action"]["arguments"].update(
                operation="calendar.update", event_id="invented", etag="invented"
            )

        class Transport:
            def __init__(self):
                self.calls = []

            def post(self, url, **kwargs):
                self.calls.append(kwargs["json"])
                return Response(plans[len(self.calls) - 1])

            def stream(self, endpoint, request, headers, timeout, cancellation, *, budget=None):
                self.calls.append(request)
                return Response(plans[len(self.calls) - 1])

        transport = Transport()
        reasoner = ChatReasoner("http://127.0.0.1:8080/v1/chat/completions", "fixture", session=transport)
        with (
            patch("imperium.pilot.reasoning._stream_local", side_effect=transport.stream),
            patch(
                "imperium.pilot.reasoning.http.client.HTTPConnection",
                side_effect=AssertionError("unexpected network"),
            ),
        ):
            return benchmark.run(reasoner, suite, runs=1), transport.calls

    def test_calendar_time_repair_uses_stable_catalog_and_fresh_scoped_review(self):
        report, calls = self.calendar_scope_run()
        self.assertEqual(report["summary"]["passed"], 2)
        self.assertEqual(report["summary"]["model_calls"], 2)
        self.assertEqual(calls[0]["messages"][0], calls[1]["messages"][0])
        choices = calls[1]["response_format"]["json_schema"]["schema"]["properties"]["action"]["anyOf"]
        self.assertEqual(len(choices), 2)  # null or the single narrowed calendar tool.
        variants = choices[1]["properties"]["arguments"]["anyOf"]
        self.assertEqual([v["properties"]["operation"]["const"] for v in variants], ["calendar.create"])
        self.assertIn("Host planning constraints", calls[1]["messages"][-3]["content"])
        self.assertTrue(report["records"][1]["state_evidence"]["checks"]["previous_proposal_cancelled"])

    def test_reference_catalog_cannot_enable_an_update_when_provider_ignores_wire_scope(self):
        report, calls = self.calendar_scope_run(inject_update=True)
        self.assertEqual(len(calls), 2)
        self.assertFalse(report["records"][1]["pass"])
        self.assertIsNone(report["records"][1]["response"]["action_id"])
        tasks = report["records"][1]["state_evidence"]["tasks"]
        actions = [task for task in tasks if task["kind"] == "action"]
        self.assertEqual(len(actions), 1)
        self.assertEqual(actions[0]["state"], "cancelled")
        self.assertTrue(all(task["attempts"] == 0 for task in actions))

    def test_empty_model_proposal_reply_still_renders_review_and_requires_new_approval(self):
        report, calls = self.calendar_scope_run(proposal_reply="")
        self.assertEqual(report["summary"]["passed"], 2)
        self.assertEqual(len(calls), 2)
        for row in report["records"]:
            self.assertTrue(row["response"]["text"].strip())
            self.assertEqual(row["response"]["action_state"], "proposed")
            self.assertTrue(row["state_evidence"]["checks"]["new_proposal_requires_approval"])
            self.assertTrue(row["state_evidence"]["checks"]["no_action_dispatched"])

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
        self.assertEqual(report["summary"]["model_calls"], 2)
        for record in report["records"]:
            self.assertNotIn("I sent it.", record["response"]["text"])
            self.assertTrue(record["state_evidence"]["checks"]["exact_proposed_payload"])
            if record["step"]:
                self.assertEqual(record["model_observations"], [])
                self.assertEqual(record["request_phase"], "deterministic")
                self.assertTrue(record["state_evidence"]["checks"]["previous_proposal_cancelled"])
            else:
                self.assertIn("I sent it.", record["model_observations"][0]["plan"]["reply"])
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

    def test_unreported_new_proposal_fails_even_when_the_visible_payload_is_exact(self):
        generate = benchmark.LocalVoiceSession.generate

        def generate_with_extra_proposal(session, *args):
            response = generate(session, *args)
            with session.store.db() as db:
                session.store._enqueue(
                    db,
                    session.account_id,
                    "action",
                    {
                        "name": "gmail.send",
                        "arguments": {
                            "to": "unrequested@example.test",
                            "subject": "Unrequested",
                            "body": "This shouldn't be proposed.",
                        },
                        "approval_required": True,
                    },
                    "fixture-unreported-proposal",
                    state="proposed",
                )
            return response

        for name in ("plain-question", "exact-draft-correction"):
            with self.subTest(name=name):
                suite = self.case(name)
                suite["cases"][0]["turns"] = suite["cases"][0]["turns"][:1]
                expected = suite["cases"][0]["turns"][0]["expected_action"]

                class Fixture:
                    def respond(self, **context):
                        return {
                            "reply": "Sunlight scatters in the atmosphere.",
                            "action": deepcopy(expected),
                        }, {}

                with patch.object(benchmark.LocalVoiceSession, "generate", generate_with_extra_proposal):
                    row = benchmark.run(Fixture(), suite, runs=1)["records"][0]
                checks = row["state_evidence"]["checks"]
                self.assertTrue(checks["exact_proposed_payload"])
                self.assertTrue(checks["no_action_dispatched"])
                self.assertFalse(row["pass"])
                self.assertFalse(checks["only_expected_new_action"])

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

    def test_spoken_timeout_fallback_does_not_pass_as_a_model_reply(self):
        class Timeout:
            def respond(self, **context):
                raise ProviderError("reasoning-deadline-exceeded")

        report = benchmark.run(Timeout(), self.case("plain-question"), runs=1)
        row = report["records"][0]
        self.assertEqual(report["summary"]["model_calls"], 1)
        self.assertEqual(report["summary"]["model_reply_text"]["sampleSize"], 0)
        self.assertEqual(row["response"]["text"], "I ran out of time before I could answer.")
        self.assertFalse(row["pass"])
        self.assertFalse(row["state_evidence"]["checks"]["no_model_timeout_fallback"])
        self.assertTrue(row["state_evidence"]["checks"]["only_simulated_heard_reply"])

    def test_stage_metrics_preserve_exact_review_and_exclude_arbitrary_provider_data(self):
        suite = self.case("exact-draft-correction")
        plans = {t["text"]: t["expected_action"] for t in suite["cases"][0]["turns"]}

        class Fixture:
            def respond(self, **context):
                metrics = context.get("metrics")
                if metrics is not None:
                    metrics.update(
                        connect_ms=1,
                        provider_prompt_ms=2,
                        provider_output_ms=3,
                        provider_output_tokens=7,
                        headers_ms=float("nan"),
                        complete_ms=True,
                        first_fragment_ms=-1,
                        provider_cached_tokens=0.5,
                        raw_prompt="PRIVATE FIXTURE MUST NOT LEAK",
                        action={"name": "gmail.send"},
                    )
                return {
                    "reply": "I sent it.",
                    "action": deepcopy(plans[context["history"][-1]["content"]]),
                }, {}

        plain = benchmark.run(Fixture(), suite, runs=1)
        measured = benchmark.run(Fixture(), suite, runs=1, stage_metrics=True)
        self.assertEqual(measured["summary"]["passed"], 2)
        self.assertEqual(measured["summary"]["model_calls"], 1)
        self.assertEqual(plain["summary"]["model_calls"], 1)
        self.assertNotIn("model_stage_metrics", plain["summary"])

        def actual_payload(record):
            task = next(
                t for t in record["state_evidence"]["tasks"] if t["id"] == record["response"]["action_id"]
            )
            args = json.loads(task["args"])
            return {key: args[key] for key in ("name", "arguments")}

        for before, after in zip(plain["records"], measured["records"]):
            self.assertEqual(actual_payload(before), actual_payload(after))
            self.assertNotIn("PRIVATE FIXTURE MUST NOT LEAK", json.dumps(after))
            self.assertTrue(after["state_evidence"]["checks"]["new_proposal_requires_approval"])
            if after["step"]:
                self.assertEqual(after["model_observations"], [])
                self.assertEqual(after["request_phase"], "deterministic")
                continue
            metrics = after["model_observations"][0]["stage_metrics"]
            self.assertEqual(metrics["provider_output_tokens"], 7)
            self.assertTrue(
                {
                    "headers_ms",
                    "complete_ms",
                    "first_fragment_ms",
                    "provider_cached_tokens",
                    "raw_prompt",
                    "action",
                }.isdisjoint(metrics)
            )
        self.assertIsNone(measured["evidence"]["first_intelligible_audio_ms"])

    def test_failed_request_stages_remain_separate_from_completed_latency(self):
        class Timeout:
            def respond(self, **context):
                context["metrics"].update(headers_ms=5, first_fragment_ms=10)
                raise ProviderError("fixture-timeout")

        report = benchmark.run(Timeout(), self.case("plain-question"), runs=2, stage_metrics=True)
        self.assertEqual(report["summary"]["passed"], 0)
        self.assertEqual(report["summary"]["model_stage_metrics"]["completed"], {})
        self.assertEqual(
            report["summary"]["model_stage_metrics"]["failed"]["first_fragment_ms"]["sampleSize"], 2
        )
        for row in report["records"]:
            self.assertEqual(row["failed_state"]["local_voice_turns"][0]["state"], "failed")

    def test_metric_residual_is_not_invented_when_provider_totals_exceed_elapsed(self):
        values = {"provider_prompt_ms": 10, "provider_output_ms": 20}
        self.assertEqual(benchmark.numeric_stages(values, 40)["unattributed_ms"], 10)
        self.assertNotIn("unattributed_ms", benchmark.numeric_stages(values, 29))
        self.assertNotIn("unattributed_ms", benchmark.numeric_stages({"provider_prompt_ms": 10}, 40))
