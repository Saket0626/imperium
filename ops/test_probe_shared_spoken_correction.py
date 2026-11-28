"""Pure acceptance grader checks, independent of native processes."""

from copy import deepcopy
import unittest

from probe_shared_spoken_correction import acceptance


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


if __name__ == "__main__":
    unittest.main()
