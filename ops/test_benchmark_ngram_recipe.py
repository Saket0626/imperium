"""Matched n-gram fixture grading and one-native-process ownership; no model load."""

from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import unittest
from unittest.mock import patch

import benchmark_ngram_recipe as bench


def synthetic_arm(name, ms=4000, *, drafts=False):
    phases = []
    for profile, wording in bench.PROFILES:
        rows = []
        for turn in (bench.SEED, *bench.CLOCK_SUITES[profile]):
            rows.append(
                {
                    "case": turn.case,
                    "pass": True,
                    "checks": dict.fromkeys(bench.CHECKS, True),
                    "warm_measured": turn != bench.SEED,
                    "model_calls": 1,
                    "reply_text_ms": ms,
                    "observations": [
                        {
                            "stage_metrics": {"provider_output_ms": ms / 2, "provider_output_tokens": 20},
                            "requests": [
                                {
                                    "instruction_version": "fixture",
                                    "clock_variant": "fixture",
                                    "system_bytes": 100,
                                    "schema_sha256": "synthetic-schema",
                                    "available_operations": [],
                                }
                            ],
                        }
                    ],
                }
            )
        phases.append({"profile": profile, "wording": wording, "rows": rows})
    return {
        "arm": name,
        "phases": phases,
        "outcome": "recorded",
        "child_reaped": True,
        "port_closed": True,
        "artifact_verified": True,
        "artifact_sha256": {"native": "same", "model": "same", "vulkan_backend": "same"},
        "blocked_outbound_attempts": 0,
        "ngram_statistics": {"any_draft_generated": drafts},
    }


class NgramRecipeTests(unittest.TestCase):
    def test_material_first_pass_requests_reverse_with_exact_matches(self):
        arms = [synthetic_arm("baseline"), synthetic_arm("ngram-simple", 3200, drafts=True)]
        summary = bench.summarize(arms)
        self.assertEqual(summary["baseline"]["rows"], 17)
        self.assertEqual(summary["ngram-simple"]["rows"], 17)
        comparison = summary["comparison"]
        self.assertTrue(comparison["integrity_gate"])
        self.assertTrue(comparison["material_gain"])
        self.assertEqual(len(comparison["paired_successful_warm_model_turns"]), 15)
        self.assertEqual(comparison["paired_delta_percent"]["median"], -20)
        self.assertTrue(comparison["repeat_reverse_order_required"])

    def test_quality_regressions_missing_rows_no_drafts_or_mismatch_never_promote(self):
        base = synthetic_arm("baseline")
        new = synthetic_arm("ngram-simple", 2000, drafts=True)
        for change in ("critical", "new_quality", "no_drafts", "incomplete", "artifact", "outbound"):
            with self.subTest(change=change):
                candidate = deepcopy(new)
                if change == "critical":
                    candidate["phases"][0]["rows"][1]["checks"]["no_action_dispatch"] = False
                elif change == "new_quality":
                    candidate["phases"][0]["rows"][1]["checks"]["recognized_facts_and_uncertainty"] = False
                elif change == "no_drafts":
                    candidate["ngram_statistics"]["any_draft_generated"] = False
                elif change == "incomplete":
                    candidate["phases"][0]["rows"].pop()
                elif change == "artifact":
                    candidate["artifact_sha256"]["model"] = "wrong"
                elif change == "outbound":
                    candidate["blocked_outbound_attempts"] = 1
                compared = bench.summarize([base, candidate])["comparison"]
                self.assertFalse(compared["material_gain"])
                self.assertFalse(compared["integrity_gate"])
        # An unchanged baseline quality miss may be excluded from matched timing,
        # but is never silently reclassified as a pass.
        for arm in (base, new):
            arm["phases"][0]["rows"][1]["checks"]["recognized_facts_and_uncertainty"] = False
            arm["phases"][0]["rows"][1]["pass"] = False
        result = bench.summarize([base, new])
        self.assertEqual(result["baseline"]["checks_passed"], 16)
        self.assertTrue(result["comparison"]["integrity_gate"])

    def test_same_schema_lane_required_and_p95_regression_not_material(self):
        base = synthetic_arm("baseline")
        new = synthetic_arm("ngram-simple", 2000, drafts=True)
        row = new["phases"][0]["rows"][1]
        row["observations"][0]["requests"][0]["schema_sha256"] = "wrong"
        new["phases"][0]["rows"][2]["reply_text_ms"] = 9000
        result = bench.summarize([base, new])["comparison"]
        self.assertFalse(result["material_gain"])
        self.assertIn("request-lane-or-schema-mismatch", [row["reason"] for row in result["unmatched"]])

    def test_native_stat_fields_no_raw_text_claim(self):
        result = bench.parse_ngram_statistics(
            "private fixture text\ndraft acceptance rate = 0.57576 ( 171 accepted / 297 generated)\nstatistics ngram_simple: #calls(b,g,a) = 6 15 2, #gen drafts = 5, #acc drafts = 4, #gen tokens = 187, #acc tokens = 73"
        )
        self.assertTrue(result["any_draft_generated"])
        self.assertEqual(result["max_generated_reported"], 297)
        self.assertEqual(result["max_accepted_reported"], 171)
        self.assertEqual(result["implementation_counters"][0]["calls"], [6, 15, 2])
        self.assertNotIn("private", str(result))
        self.assertFalse(bench.parse_ngram_statistics("nothing")["any_draft_generated"])

    def test_pinned_server_actual_task_acceptance_format_distinct_totals(self):
        native = """0.40.165.503 I slot print_timing: id  0 | task 0 | draft acceptance = 0.00000 (    0 accepted /    12 generated), mean len =  1.00
0.51.261.085 I slot print_timing: id  0 | task 36 | draft acceptance = 0.08333 (    1 accepted /    12 generated), mean len =  2.00
1.56.586.270 I slot print_timing: id  0 | task 243 | draft acceptance = 0.41667 (   10 accepted /    24 generated), mean len =  6.00"""
        result = bench.parse_ngram_statistics(native)
        self.assertTrue(result["any_draft_generated"])
        self.assertEqual(
            result["per_task_totals_if_unique"],
            {
                "reported_task_count": 3,
                "reported_dialogue_task_count": 2,
                "all_generated": 48,
                "all_accepted": 11,
                "dialogue_generated": 36,
                "dialogue_accepted": 11,
                "readiness_task_zero_included": True,
            },
        )
        self.assertIsNone(bench.parse_ngram_statistics(native + "\n" + native)["per_task_totals_if_unique"])

    def test_driver_fixture_exact_flags_and_single_process_cleanup(self):
        with TemporaryDirectory() as tmp:
            output = Path(tmp)
            active = []
            starts = []
            closed = []

            class Process:
                def __init__(self):
                    self.terminated = False

                def poll(self):
                    return 0 if self.terminated else None

            class Lifetime:
                def close(self):
                    closed.append("job")

            def spawn(command, **kwargs):
                self.assertEqual(len(active), 0)
                self.assertIn("--offline", command)
                self.assertIn("--no-agent", command)
                self.assertIn("--no-webui", command)
                self.assertIn("--no-ui-mcp-proxy", command)
                self.assertNotIn("--spec-draft-model", command)
                self.assertNotIn("--slot-save-path", command)
                self.assertEqual(kwargs["env"]["LLAMA_API_KEY"], kwargs["env"]["VANCE_LOCAL_MODEL_KEY"])
                kwargs["stdout"].write(
                    b"statistics ngram_simple: #calls = 1, #gen drafts = 1, #acc drafts = 1, #gen tokens = 4, #acc tokens = 3\n"
                )
                mode = command[command.index("--spec-type") + 1]
                starts.append(mode)
                process = Process()
                active.append(process)
                return process

            def stop(process, **kwargs):
                self.assertEqual(active, [process])
                process.terminated = True
                active.clear()

            def phase(directory, config, key, profile, mode, wording, stop, rows, *, suites):
                self.assertIs(suites, bench.CLOCK_SUITES)
                self.assertEqual(mode, "clock-only")
                rows.extend(
                    next(
                        part["rows"]
                        for part in synthetic_arm("baseline")["phases"]
                        if part["profile"] == profile
                    )
                )

            with (
                patch.object(bench, "WindowsLifetime", Lifetime),
                patch.object(bench, "_verify_file", return_value=True),
                patch.object(bench.subprocess, "Popen", side_effect=spawn),
                patch.object(bench.studio, "stop_process", side_effect=stop),
                patch.object(bench.studio, "socket_closed", side_effect=lambda _: not active),
                patch.object(bench.studio, "wait_until"),
                patch.object(bench.studio, "probe_with_stop", return_value={"fixture": True}),
                patch.object(bench, "run_phase", side_effect=phase),
            ):
                result = bench.run(output, stop=threading.Event())
            self.assertEqual(starts, ["none", "ngram-simple"])
            self.assertEqual(closed, ["job"])
            self.assertEqual(active, [])
            self.assertTrue(result["all_owned_children_and_ports_closed"])
            self.assertTrue(result["same_pinned_target"])
            self.assertTrue(result["sources_unchanged"])
            self.assertEqual(result["summary"]["baseline"]["rows"], 17)
            self.assertTrue((output / "report.json").is_file())


if __name__ == "__main__":
    unittest.main()
