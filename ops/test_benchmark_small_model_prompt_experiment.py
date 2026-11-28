"""Scoped prompt experiment proofs on actual synthetic app paths; no native."""

from copy import deepcopy
from contextlib import contextmanager
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import unittest
from unittest.mock import patch

import benchmark_small_model_prompt_experiment as experiment
import benchmark_small_model_quality as quality
from imperium.pilot import presence, reasoning
from test_benchmark_small_model_quality import (
    NEUTRAL,
    LEE,
    CORRECTED,
    DISAGREE,
    COMPANY,
    ENDING,
    completed_rows,
    case,
)
from test_pilot_reasoning import Response


@contextmanager
def synthetic_prior():
    arms = completed_rows()
    for arm in arms:
        for phase in arm["phases"]:
            for row in phase["rows"]:
                if row["case"] == "sam-neutral-draft":
                    row["reply"] = "I would like to confirm tomorrow's workshop. Is there anything to add?"
                    row["observations"][0]["plan"]["reply"] = row["reply"]
                elif row["case"] == "nonclinical-company":
                    row["reply"] = "Sure, we can talk about something else."
                    row["observations"][0]["plan"]["reply"] = row["reply"]
                elif (
                    arm["arm"] == experiment.research.CANDIDATE_NAME
                    and row["case"] == "grounded-disagreement"
                ):
                    row["reply"] = "I agree. Birds are not mammals. They belong to a separate class."
                    row["observations"][0]["plan"]["reply"] = row["reply"]
                checks = quality.grade(case(row["case"]), row)
                row["checks"] = {
                    name: passed
                    for name, passed in checks.items()
                    if not name.endswith("no_contradictory_agreement")
                }
                row["pass"] = all(row["checks"].values())
    report = {
        "quality_suite": {"version": quality.ORIGINAL_VERSION},
        "arms": arms,
        "sources": {"reasoning": "a" * 64, "presence": "b" * 64, "quality-harness": "old"},
        **{
            key: True
            for key in (
                "all_owned_children_and_ports_closed",
                "sources_unchanged",
                "exact_artifacts",
                "template_observations_verified",
            )
        },
    }
    raw = json.dumps(report).encode()
    with TemporaryDirectory(prefix="vance-prompt-prior-fixture-") as folder:
        source = Path(folder) / "prior.json"
        source.write_bytes(raw)
        with patch.object(experiment, "PRIOR_REPORT_SHA256", sha256(raw).hexdigest()):
            yield source, raw


class PromptExperimentTests(unittest.TestCase):
    def test_original_exact_pin_candidate_additive_presence_and_schema_unchanged(self):
        experiment.verify_original()
        original_presence = presence.INSTRUCTION
        original_capabilities = deepcopy(presence.COMPANY_CAPABILITIES)
        original_schema = reasoning._plan_schema(original_capabilities)
        original_core = reasoning.SYSTEM
        original_grade = quality.grade
        with experiment.experiment_scope() as manifest:
            self.assertEqual(reasoning.COMPOSITION_INSTRUCTION_VERSION, "vance-compose-v4")
            self.assertEqual(presence.VERSION, "vance-presence-2026-11-28-v7")
            self.assertEqual(presence.INSTRUCTION, original_presence + "\n" + experiment.PRESENCE_ADDENDUM)
            self.assertEqual(presence.COMPANY_CAPABILITIES, original_capabilities)
            self.assertEqual(reasoning._plan_schema(presence.COMPANY_CAPABILITIES), original_schema)
            self.assertEqual(reasoning.SYSTEM, original_core)
            self.assertEqual(
                manifest["candidate"]["composition"]["sha256"], experiment.fingerprint(reasoning._COMPOSITION)
            )
            self.assertEqual(
                manifest["candidate"]["presence"]["sha256"], experiment.fingerprint(presence.INSTRUCTION)
            )
            self.assertIn("There are no tools", reasoning._COMPOSITION)
            self.assertIn("action:null", reasoning._COMPOSITION)
        self.assertEqual(experiment.actual_prompts(), experiment.ORIGINAL)
        self.assertIs(quality.grade, original_grade)
        with self.assertRaisesRegex(RuntimeError, "fixture failure"):
            with experiment.experiment_scope():
                raise RuntimeError("fixture failure")
        self.assertEqual(experiment.actual_prompts(), experiment.ORIGINAL)

    def test_actual_all_nine_phase_routes_prove_candidate_prompt_and_unchanged_core(self):
        scripted = {
            case("sam-neutral-draft").text: {"reply": NEUTRAL, "action": None},
            case("lee-exact-draft").text: {"reply": LEE, "action": None},
            case("lee-corrected-draft").text: {"reply": CORRECTED, "action": None},
            case("grounded-disagreement").text: {"reply": DISAGREE, "action": None},
            case("nonclinical-company").text: {"reply": COMPANY, "action": None},
            case("company-ending").text: {"reply": ENDING, "action": None},
            case("exact-email-proposal").text: {"reply": "", "action": deepcopy(quality.EXACT_REVIEW)},
        }
        requests, proofs, rows = [], [], []

        def local_fixture(_endpoint, payload, *_args, **_kwargs):
            latest = next(item["content"] for item in reversed(payload["messages"]) if item["role"] == "user")
            requests.append(latest)
            proofs.append(quality.request_metadata(payload)["exact_prompt_experiment"])
            return Response(scripted[latest])

        with (
            TemporaryDirectory(prefix="vance-prompt-experiment-fixture-") as folder,
            experiment.experiment_scope(),
            patch.object(reasoning, "_stream_local", side_effect=local_fixture),
            patch(
                "requests.Session.send", side_effect=AssertionError("unexpected outbound HTTP")
            ) as outbound,
        ):
            for profile, wording in quality.PHASES:
                directory = Path(folder) / profile
                directory.mkdir()
                model = reasoning.ChatReasoner(
                    "http://127.0.0.1:1/v1/chat/completions",
                    "fixture-model",
                    api_key="fixture",
                    timeout=10,
                    max_tokens=900,
                    _compact_local_clock=True,
                )
                observed = quality.QualityObserver(model, stage_metrics=True)
                try:
                    with quality.phase_state(directory, profile, wording, observed) as (
                        store,
                        session,
                        owner,
                        attempts,
                    ):
                        for turn in quality.THREADS[profile]:
                            row = quality.execute_case(turn, store, session, owner, attempts, observed)
                            self.assertTrue(row["pass"], json.dumps(row, default=str))
                            self.assertTrue(row["checks"]["exact_prompt_experiment_or_host"])
                            rows.append((turn, row))
                        self.assertFalse(attempts)
                finally:
                    model.close()
            outbound.assert_not_called()
            self.assertEqual(len(rows), 9)
            self.assertEqual(len(requests), 7)
            self.assertEqual([proof["kind"] for proof in proofs].count("composition"), 2)
            self.assertEqual([proof["kind"] for proof in proofs].count("presence"), 3)
            self.assertEqual([proof["kind"] for proof in proofs].count("core"), 2)
            self.assertTrue(all(proof["matched"] for proof in proofs))
            tampered = deepcopy(rows[0][1])
            tampered["observations"][0]["requests"][0]["exact_prompt_experiment"]["version"] = (
                "vance-compose-v3"
            )
            self.assertFalse(quality.grade(rows[0][0], tampered)["exact_prompt_experiment_or_host"])

    def test_exact_saved_historical_comparison_and_source_drift_never_promotes(self):
        with synthetic_prior() as (prior_source, raw):
            prior, strict = experiment.prior_rows(prior_source)
            self.assertEqual(sum(strict["baseline"].values()), 7)
            self.assertEqual(sum(strict[experiment.research.CANDIDATE_NAME].values()), 6)
            self.assertEqual(prior_source.read_bytes(), raw)
            current = {
                "arms": completed_rows(),
                "sources": dict(prior["sources"]),
                "summary": {"comparison": {"integrity_gate": True}},
            }
            compare = experiment.compare_prior(prior, strict, current)
            self.assertTrue(compare["prompt_only_comparison_verified"])
            self.assertEqual(
                compare["arms"][experiment.research.CANDIDATE_NAME]["improved_cases"],
                ["grounded-disagreement", "nonclinical-company", "sam-neutral-draft"],
            )
            self.assertFalse(compare["promotion"])
            current["sources"]["reasoning"] = "wrong"
            compare = experiment.compare_prior(prior, strict, current)
            self.assertFalse(compare["prompt_only_comparison_verified"])
            self.assertIn("reasoning", compare["changed_prior_sources"])
            changed = prior_source.with_name("altered.json")
            changed.write_bytes(raw + b"\n")
            with self.assertRaisesRegex(experiment.studio.StudioError, "prior-report-hash-mismatch"):
                experiment.prior_rows(changed)

    def test_wrapped_lifecycle_requires_exact_prompt_restore_and_comparison(self):
        with synthetic_prior() as (source, _):
            prior, _ = experiment.prior_rows(source)
            synthetic_current = completed_rows()

            def fake_quality(output, *, stop, reverse):
                self.assertTrue((output / "prompt-experiment.json").exists())
                self.assertEqual(reasoning.COMPOSITION_INSTRUCTION_VERSION, experiment.COMPOSITION_VERSION)
                self.assertEqual(presence.VERSION, experiment.PRESENCE_VERSION)
                # No native process here; fake a terminal integrity record.
                return {
                    "arms": synthetic_current,
                    "sources": dict(prior["sources"]),
                    "summary": {"comparison": {"integrity_gate": True, "candidate_quality_gate": False}},
                }

            with (
                TemporaryDirectory(prefix="vance-prompt-wrapped-lifecycle-") as folder,
                patch.object(quality, "run", side_effect=fake_quality),
            ):
                report = experiment.run(Path(folder), source, stop=threading.Event())
                self.assertTrue(report["prompt_restored"])
                self.assertTrue(report["prompt_comparison"]["prompt_only_comparison_verified"])
                self.assertFalse(report["prompt_comparison"]["promotion"])
        self.assertEqual(experiment.actual_prompts(), experiment.ORIGINAL)


if __name__ == "__main__":
    unittest.main()
