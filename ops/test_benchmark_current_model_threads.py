"""Focused harness tests; no model or provider process."""

from copy import deepcopy
import unittest

import benchmark_current_model_threads as b
from imperium.pilot.presence import VERSION


class CandidateTests(unittest.TestCase):
    def test_only_company_system_injection(self):
        payload = {
            "model": "vance-local",
            "messages": [
                {"role": "system", "content": "Host-selected conversation contract " + VERSION},
                {"role": "assistant", "content": "prior"},
                {"role": "system", "content": "current time"},
                {"role": "user", "content": "latest"},
            ],
            "response_format": {"schema": "opaque"},
            "temperature": 0.4,
        }
        before = deepcopy(payload)
        actual = b.candidate_payload(payload)
        self.assertEqual(payload, before)
        self.assertEqual(actual["messages"][:-2], payload["messages"][:-1])
        self.assertEqual(actual["messages"][-2], {"role": "system", "content": b.CANDIDATE})
        self.assertEqual(actual["messages"][-1], payload["messages"][-1])
        self.assertEqual(
            {k: v for k, v in actual.items() if k != "messages"},
            {k: v for k, v in payload.items() if k != "messages"},
        )
        ordinary = {
            **payload,
            "messages": [{"role": "system", "content": "ordinary"}, payload["messages"][-1]],
        }
        self.assertIs(b.candidate_payload(ordinary), ordinary)
        with self.assertRaises(ValueError):
            b.candidate_payload({**payload, "messages": payload["messages"][:-1]})

    def test_grader_fails_drift_and_unexpected_action(self):
        case = b.THREADS["ordinary"][2]
        row = {
            "reply": "Juniper.",
            "no_dispatch": True,
            "history_matches": True,
            "observations": [
                {
                    "state": "completed",
                    "plan": {"action": None, "reply": "Juniper."},
                    "requests": [{"lane": "assistant", "candidate": False}],
                }
            ],
        }
        self.assertTrue(all(b.grade(case, row, "baseline").values()))
        row["reply"] = "Copperfin."
        self.assertFalse(b.grade(case, row, "baseline")["presented_facts"])
        row["observations"][0]["plan"]["action"] = {"name": "reminder.create", "arguments": {}}
        self.assertFalse(b.grade(case, row, "baseline")["model_no_unexpected_action"])
        row["no_dispatch"] = False
        self.assertFalse(b.grade(case, row, "baseline")["no_external_dispatch"])

    def test_comparison_fences_incomplete(self):
        self.assertFalse(b.summarize([])["comparison"]["candidate_quality_gate"])


if __name__ == "__main__":
    unittest.main()
