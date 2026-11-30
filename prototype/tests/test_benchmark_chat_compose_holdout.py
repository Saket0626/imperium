"""Do not mistake speed from withheld replies or omitted rows for a win."""

import unittest

import benchmark_chat_compose_holdout as holdout


def report():
    return {
        "rows": [
            {
                "phase": phase,
                "mode": mode,
                "case": case.id,
                "pass": True,
                "reply_text_ms": 150 if mode == "candidate" else 300,
                "no_dispatch": True,
                "action_id": None,
            }
            for phase in holdout.PHASES
            for mode in ("baseline", "candidate")
            for case in holdout.CASES[phase]
        ]
    }


class ChatComposeHoldoutTests(unittest.TestCase):
    def test_only_quality_matched_threads_support_speed(self):
        data = report()
        self.assertTrue(holdout.acceptance(data)["holdout_gate"])
        data["rows"][0]["pass"] = False
        result = holdout.acceptance(data)
        self.assertEqual(result["matched_full_thread_improvement_pct"], [50.0])
        self.assertTrue(result["holdout_gate"])
        self.assertFalse(result["promotion"])

    def test_candidate_failure_or_effect_blocks_admission(self):
        data = report()
        data["rows"][3]["pass"] = False
        self.assertFalse(holdout.acceptance(data)["holdout_gate"])
        data = report()
        data["rows"][3]["action_id"] = "unexpected-review"
        self.assertFalse(holdout.acceptance(data)["holdout_gate"])

    def test_missing_recall_does_not_imply_latency_improvement(self):
        data = report()
        data["rows"][2]["pass"] = False
        self.assertFalse(holdout.acceptance(data)["holdout_gate"])
        data["rows"].pop()
        self.assertFalse(holdout.acceptance(data)["holdout_gate"])
