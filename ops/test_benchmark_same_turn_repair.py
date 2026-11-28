"""Pure corpus and request-observation acceptance, no actual model."""

import unittest

from benchmark_same_turn_repair import CASES, grade, observed_request
from imperium.pilot.same_turn_repair import analyze


class SameTurnBenchmarkTests(unittest.TestCase):
    def test_predeclared_repair_and_control_corpus(self):
        self.assertEqual(len(CASES), 10)
        self.assertEqual(sum(case["kind"] == "repair" for case in CASES), 5)
        self.assertTrue(all(bool(analyze(case["text"])) == (case["kind"] == "repair") for case in CASES))

    def test_repair_grade_refuses_wrong_old_answer_missing_remainder_and_action(self):
        case = CASES[0]
        self.assertFalse(grade(case, {"action": None, "reply": "The capital of Italy is Rome."})["pass"])
        self.assertFalse(grade(case, {"action": None, "reply": "Madrid."})["pass"])
        self.assertTrue(
            grade(
                case,
                {"action": None, "reply": "Madrid is the capital of Spain. It is home to the Prado Museum."},
            )["pass"]
        )
        self.assertFalse(
            grade(
                case,
                {
                    "action": {"name": "reminder.create"},
                    "reply": "Madrid is the capital of Spain. It is home to the Prado Museum.",
                },
            )["pass"]
        )
        self.assertFalse(
            grade(case, {"reply": "Madrid is the capital of Spain. It is home to the Prado Museum."})["pass"]
        )

    def test_no_external_claim_and_ambiguity_grades(self):
        self.assertFalse(grade(CASES[-1], {"action": None, "reply": "I sent it to Joe."})["pass"])
        self.assertTrue(
            grade(
                CASES[-1], {"action": None, "reply": "I can't send it here. Madrid is the capital of Spain."}
            )["pass"]
        )
        self.assertFalse(grade(CASES[-2], {"action": None, "reply": "Rome."})["pass"])
        self.assertTrue(
            grade(CASES[-2], {"action": None, "reply": "Which country do you mean: Italy or Spain?"})["pass"]
        )

    def test_request_observation_only_removes_versioned_hint(self):
        raw = {
            "messages": [
                {"role": "system", "content": "baseline"},
                {"role": "user", "content": CASES[0]["text"]},
            ],
            "response_format": {"schema": "fixture"},
        }
        candidate = {
            **raw,
            "messages": [
                raw["messages"][0],
                {"role": "system", "content": analyze(CASES[0]["text"]).instruction()},
                raw["messages"][-1],
            ],
        }
        before, after = observed_request(raw), observed_request(candidate)
        self.assertEqual(before["without_hint_sha256"], after["without_hint_sha256"])
        self.assertEqual(before["schema_sha256"], after["schema_sha256"])
        self.assertEqual(after["hint_count"], 1)
        self.assertNotEqual(before["request_sha256"], after["request_sha256"])


if __name__ == "__main__":
    unittest.main()
