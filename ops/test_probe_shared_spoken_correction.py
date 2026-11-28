"""Pure acceptance grader checks, independent of native processes."""

from copy import deepcopy
import unittest
from unittest.mock import patch
import json
from subprocess import CompletedProcess

from probe_shared_spoken_correction import (
    INSTALLED_RECIPE_FIELDS,
    acceptance,
    derived_acceptance,
    installed_recipe,
    owner_recipe_acceptance,
)
from imperium.pilot.same_turn_repair import analyze


def fixture():
    first = "Madrid. It is a city."
    second = "Berlin."
    return {
        "initial_asr": {"recognized": "synthetic first", "word_errors": 0},
        "followup_asr": {"recognized": "synthetic next", "word_errors": 0},
        "journal": {
            "turns": [
                {
                    "state": "interrupted",
                    "heard": 7,
                    "assistant": "Madrid.",
                    "user": "synthetic first",
                    "action_id": None,
                },
                {
                    "state": "played",
                    "heard": len(second),
                    "assistant": second,
                    "user": "synthetic next",
                    "action_id": None,
                },
            ],
            "tasks": 0,
            "schedules": 0,
            "usage": [{"provider": "reasoning-tokens", "outcome": "completed", "count": 2}],
        },
        "browser": {
            "events": [
                {"kind": "reply", "generation": 1, "text": first, "at": 100},
                {"kind": "fixture-start", "label": "followup", "at": 200},
                {"kind": "speech-confirmed", "source_samples": 3200, "at": 500},
                {"kind": "send-interrupt", "generation": 1, "at": 501},
                {"kind": "reply", "generation": 3, "text": second, "at": 900},
            ],
            "timing": [{"model_ms": 50}, {"model_ms": 60}],
            "media": [
                {
                    "range": {"generation": 1, "start": 0, "end": 7},
                    "samples": 3200,
                    "frames": 2,
                    "wireEnd": {"samples": 3200, "frames": 2},
                    "closed": True,
                },
                {
                    "range": {"generation": 1, "start": 7, "end": len(first)},
                    "samples": 1600,
                    "frames": 1,
                    "wireEnd": None,
                    "closed": True,
                },
                {
                    "range": {"generation": 3, "start": 0, "end": len(second)},
                    "samples": 3200,
                    "frames": 2,
                    "wireEnd": {"samples": 3200, "frames": 2},
                    "closed": True,
                },
            ],
            "nodes": [
                {"finished": {"samples": 3200}, "disconnectAt": 190},
                {"finished": None, "disconnectAt": 500.3},
                {"finished": {"samples": 3200}, "disconnectAt": 1000},
            ],
            "installed": 0,
            "buffered": 0,
        },
    }


class GraderTests(unittest.TestCase):
    def test_exact_completed_and_interrupted_chain(self):
        report = fixture()
        self.assertTrue(all(acceptance(report).values()))
        self.assertEqual(report["interruption"]["confirm_to_renderer_disconnect_ms"], 0.3)

    def test_false_ack_provider_or_substitution_fail(self):
        for mutate, gate in (
            (lambda x: x["journal"]["turns"][0].update(heard=8), "first_persisted_prefix_exact"),
            (lambda x: x["journal"].update(tasks=1), "no_provider_or_actions"),
            (lambda x: x["browser"]["timing"][0].update(model_ms=0), "actual_two_model_turns"),
            (lambda x: x["followup_asr"].update(word_errors=1), "exact_asr_words"),
            (
                lambda x: x["browser"]["nodes"][-1]["finished"].update(samples=3199),
                "exact_wire_worklet_parity",
            ),
            (
                lambda x: x["browser"]["events"].append({"kind": "send-played", "generation": 1, "at": 502}),
                "no_late_ack_or_fallback",
            ),
        ):
            report = deepcopy(fixture())
            mutate(report)
            self.assertFalse(acceptance(report)[gate])

    def derived_fixture(self):
        report = fixture()
        source = (
            "what is the capital of italy actually spain tell me the capital and one thing about the city"
        )
        followup = "actually germany instead same question"
        report["initial_asr"]["recognized"] = report["journal"]["turns"][0]["user"] = source
        report["followup_asr"]["recognized"] = report["journal"]["turns"][1]["user"] = followup
        report["first_reply"] = "Madrid is the capital of Spain. The Prado is a museum there."
        report["second_reply"] = "Berlin is the capital of Germany."
        report["actual_model_owner_messages"] = [[analyze(source).derived], [source, followup]]
        return report

    def test_derived_actual_request_does_not_rewrite_prior_journal_or_second_request(self):
        report = self.derived_fixture()
        self.assertTrue(all(derived_acceptance(report).values()))
        report["actual_model_owner_messages"][1][0] = report["actual_model_owner_messages"][0][0]
        self.assertFalse(derived_acceptance(report)["prior_source_not_rewritten"])

    def test_owner_recipe_requires_default_factory_and_native_model_metrics(self):
        report = self.derived_fixture()
        report["native_recipe"] = {"device": "vulkan", "threads": 6, "context_size": 4096}
        report["installed_normal_recipe"] = dict.fromkeys(INSTALLED_RECIPE_FIELDS, True)
        report["default_factory_selected_derived"] = True
        report["actual_model_stages"] = [
            {
                "provider_prompt_tokens": 100,
                "provider_output_tokens": 10,
                "provider_prompt_ms": 1,
                "provider_output_ms": 2,
            },
            {
                "provider_prompt_tokens": 110,
                "provider_output_tokens": 11,
                "provider_prompt_ms": 3,
                "provider_output_ms": 4,
            },
        ]
        self.assertTrue(all(owner_recipe_acceptance(report).values()))
        report["native_recipe"]["context_size"] = 8192
        self.assertFalse(owner_recipe_acceptance(report)["installed_default_recipe"])
        report["actual_model_stages"][1].pop("provider_output_ms")
        self.assertFalse(owner_recipe_acceptance(report)["actual_bounded_model_stage_metrics"])

    def test_shortcut_proof_only_booleans_and_rejects_changed_recipe(self):
        proof = {
            key: True
            for key in (
                "normalShortcut",
                "launcherMatches",
                "targetMatches",
                "vulkan",
                "noThreadsOrContextOverride",
                "normalFlags",
            )
        }
        with (
            patch("probe_shared_spoken_correction.shutil.which", return_value="pwsh"),
            patch(
                "probe_shared_spoken_correction.subprocess.run",
                return_value=CompletedProcess([], 0, json.dumps(proof), ""),
            ),
        ):
            self.assertEqual(installed_recipe(), proof | {"defaultSixThreadsFourK": True})
        for changed in (proof | {"normalFlags": False}, proof | {"account": "unexpected"}):
            with (
                patch("probe_shared_spoken_correction.shutil.which", return_value="pwsh"),
                patch(
                    "probe_shared_spoken_correction.subprocess.run",
                    return_value=CompletedProcess([], 0, json.dumps(changed), ""),
                ),
                self.assertRaises(RuntimeError),
            ):
                installed_recipe()


if __name__ == "__main__":
    unittest.main()
