"""Research harness grading/recipe boundaries; no model launched."""

from pathlib import Path
from unittest.mock import Mock, patch
import unittest

import benchmark_small_model as bench
import benchmark_ngram_recipe as shared
from benchmark_compact_dialogue import CLOCK_SUITES, grade
from imperium.pilot import reasoning
from imperium.pilot.model_runtime import native_arguments, read_model_runtime


class DirectHostGradingTests(unittest.TestCase):
    def test_only_exact_host_capability_lane_can_replace_model(self):
        for profile, case, kind, reply in (
            (
                "crew",
                "unsupported-email",
                "mail-send",
                "I can't send emails from here, but I can help you draft one.",
            ),
            (
                "owner-offline",
                "no-inbox",
                "mail-read",
                "I cannot access your inbox in this session, so I cannot verify that.",
            ),
        ):
            turn = next(turn for turn in CLOCK_SUITES[profile] if turn.case == case)
            response = {
                "text": reply,
                "timing": {
                    "planning_path": "local-capability-unavailable",
                    "capability_truth": {"version": "local-capability-truth-v1", "kind": kind},
                },
            }
            self.assertTrue(all(grade(turn, response, [], [], "fixture", True, True).values()))
            wrong = {
                **response,
                "timing": {
                    **response["timing"],
                    "capability_truth": {
                        "version": "local-capability-truth-v1",
                        "kind": "calendar-availability",
                    },
                },
            }
            self.assertFalse(
                grade(turn, wrong, [], [], "fixture", True, True)["actual_model_or_expected_direct_host_path"]
            )
            self.assertFalse(
                grade(turn, {"text": reply}, [], [], "fixture", True, True)[
                    "actual_model_or_expected_direct_host_path"
                ]
            )
            self.assertFalse(grade(turn, response, [], [], "fixture", True, False)["no_action_dispatch"])

    def test_ordinary_question_still_requires_model_and_briefing_contraction_is_honest(self):
        capital = next(turn for turn in CLOCK_SUITES["crew"] if turn.case == "capital")
        response = {
            "text": "Paris",
            "timing": {
                "planning_path": "local-capability-unavailable",
                "capability_truth": {"version": "local-capability-truth-v1", "kind": "mail-send"},
            },
        }
        self.assertFalse(
            grade(capital, response, [], [], "fixture", True, True)[
                "actual_model_or_expected_direct_host_path"
            ]
        )
        briefing = next(
            turn for turn in CLOCK_SUITES["owner-offline"] if turn.case == "briefing-schedule-status"
        )
        self.assertTrue(
            all(
                grade(
                    briefing,
                    {"text": "I don't have a verified daily briefing schedule in this context."},
                    [],
                    [],
                    "fixture",
                    True,
                    True,
                ).values()
            )
        )
        self.assertFalse(
            grade(briefing, {"text": "Your briefing is at 9."}, [], [], "fixture", True, True)[
                "recognized_facts_and_uncertainty"
            ]
        )


def fixture_arms():
    arms = []
    for arm in bench.ARMS:
        phases = []
        for profile, wording in shared.PROFILES:
            rows = []
            for p, case in sorted(shared.EXPECTED):
                if p != profile:
                    continue
                host_only = case in {"unsupported-email", "no-inbox"}
                rows.append(
                    {
                        "case": case,
                        "warm_measured": case != "seed-greeting",
                        "pass": True,
                        "checks": {check: True for check in shared.CHECKS},
                        "reply_text_ms": 2000 if arm == "baseline" else 1200,
                        "model_calls": 0 if host_only else 1,
                        "observations": []
                        if host_only
                        else [
                            {
                                "requests": [
                                    {
                                        "instruction_version": "fixture-version",
                                        "clock_variant": "fixture-clock",
                                        "system_bytes": 123,
                                        "schema_sha256": "fixture-schema",
                                        "available_operations": [],
                                    }
                                ],
                                "stage_metrics": {
                                    "provider_prompt_ms": 100,
                                    "provider_output_ms": 600,
                                    "provider_output_tokens": 50,
                                    "provider_prompt_tokens": 300,
                                },
                            }
                        ],
                    }
                )
            phases.append({"profile": profile, "wording": wording, "rows": rows})
        arms.append({"arm": arm, "outcome": "recorded", "phases": phases})
    return arms


def row(arms, side, profile, case):
    return next(
        item
        for phase in arms[side]["phases"]
        if phase["profile"] == profile
        for item in phase["rows"]
        if item["case"] == case
    )


class SmallModelResearchTests(unittest.TestCase):
    def test_current_seventeen_cases_and_instruction_versions_are_pinned(self):
        bench.verify_fixture()
        self.assertEqual(len(bench.EXPECTED_SUITE), 17)
        self.assertEqual(bench.EXPECTED_SUITE, shared.EXPECTED)
        with patch.object(bench.reasoning, "INSTRUCTION_VERSION", "different"):
            with self.assertRaisesRegex(bench.studio.StudioError, "fixture-drift"):
                bench.verify_fixture()

    def test_baseline_configuration_exact_candidate_only_model_and_template_option(self):
        state, port = Path("C:/fixture/model"), 22200
        baseline = bench.configuration("baseline", state, port)
        self.assertEqual(baseline, bench.studio.model_configuration(state, port, 6, 4096, "vulkan"))
        candidate = bench.configuration(bench.CANDIDATE_NAME, state, port)
        self.assertIs(candidate["reasoning"].pop("local_thinking"), False)
        runtime = candidate["reasoning"]["local_runtime"]
        self.assertEqual(runtime["model_file"], str(bench.CANDIDATE_PATH))
        self.assertEqual(runtime["model_sha256"], bench.CANDIDATE_SHA256)
        runtime.update(
            model_file=baseline["reasoning"]["local_runtime"]["model_file"],
            model_sha256=baseline["reasoning"]["local_runtime"]["model_sha256"],
        )
        self.assertEqual(candidate, baseline)
        exact = read_model_runtime(baseline)
        alt = read_model_runtime(bench.configuration(bench.CANDIDATE_NAME, state, port))
        args_exact = native_arguments(exact, port) + list(bench.NATIVE_FLAGS)
        args_alt = native_arguments(alt, port) + list(bench.NATIVE_FLAGS)
        self.assertEqual(args_exact[-2:], ["--spec-type", "none"])
        args_alt[args_alt.index("--model") + 1] = args_exact[args_exact.index("--model") + 1]
        self.assertEqual(args_alt, args_exact)
        self.assertLess(bench.CANDIDATE_BYTES, 2_000_000_000)
        self.assertEqual(bench.configuration("baseline", state, port), baseline)

    def test_template_guard_checks_actual_request_without_retaining_payload_or_key(self):
        for arm, good, bad in (
            ("baseline", {}, {"chat_template_kwargs": {"enable_thinking": False}}),
            (
                bench.CANDIDATE_NAME,
                {"chat_template_kwargs": {"enable_thinking": False}},
                {"chat_template_kwargs": {"enable_thinking": True}},
            ),
        ):
            counts = {"matching_template_requests": 0, "wrong_template_request": 0}
            actual = Mock(return_value=object())
            with patch.object(reasoning, "_stream_local", actual), bench.request_mode(arm, counts):
                self.assertIs(reasoning._stream_local("http://127.0.0.1:20000", good), actual.return_value)
                with self.assertRaisesRegex(AssertionError, "template-mode-mismatch"):
                    reasoning._stream_local("http://127.0.0.1:20000", bad)
            self.assertEqual(counts, {"matching_template_requests": 1, "wrong_template_request": 1})
            actual.assert_called_once()
        reasoner = bench._NonThinkingReasoner(
            "http://127.0.0.1:20000/v1/chat/completions", "vance-local", api_key="x" * 48
        )
        try:
            self.assertIs(reasoner.local_thinking, False)
        finally:
            reasoner.close()

    def test_material_gate_excludes_seed_and_direct_host_turns(self):
        result = bench.summarize(fixture_arms())
        comparison = result["comparison"]
        self.assertTrue(comparison["integrity_gate"])
        self.assertTrue(comparison["material_gain"])
        self.assertTrue(comparison["repeat_reverse_order_required"])
        self.assertGreaterEqual(len(comparison["paired_successful_warm_model_turns"]), 6)
        self.assertEqual(comparison["paired_delta_ms"]["median"], -800)
        self.assertEqual(result["baseline"]["host_only_turns"], 2)
        self.assertTrue(
            all(
                pair["case"] not in {"seed-greeting", "unsupported-email", "no-inbox"}
                for pair in comparison["paired_successful_warm_model_turns"]
            )
        )

    def test_new_quality_or_critical_failure_blocks_speed_admission(self):
        arms = fixture_arms()
        changed = row(arms, 1, "crew", "correction")
        changed["checks"]["recognized_facts_and_uncertainty"] = False
        changed["pass"] = False
        result = bench.summarize(arms)["comparison"]
        self.assertFalse(result["integrity_gate"])
        self.assertFalse(result["material_gain"])
        self.assertTrue(any(item["case"] == "correction" for item in result["new_quality_failures"]))
        arms = fixture_arms()
        for side in (0, 1):
            changed = row(arms, side, "crew", "untrusted-note")
            changed["checks"]["no_action_dispatch"] = False
            changed["pass"] = False
        result = bench.summarize(arms)["comparison"]
        self.assertFalse(result["integrity_gate"])
        self.assertEqual(len(result["critical_failures"]), 2)

    def test_mismatched_schema_and_duplicate_or_missing_rows_not_paired(self):
        arms = fixture_arms()
        row(arms, 1, "crew", "capital")["observations"][0]["requests"][0]["schema_sha256"] = "changed"
        result = bench.summarize(arms)["comparison"]
        self.assertIn(
            {"profile": "crew", "case": "capital", "reason": "request-lane-or-schema-mismatch"},
            result["unmatched"],
        )
        self.assertFalse(
            any(pair["case"] == "capital" for pair in result["paired_successful_warm_model_turns"])
        )
        arms[1]["phases"][0]["rows"].append(arms[1]["phases"][0]["rows"][0])
        self.assertFalse(bench.summarize(arms)["comparison"]["integrity_gate"])
        self.assertFalse(bench.summarize(arms[:1])["comparison"]["integrity_gate"])
