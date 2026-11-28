"""Deterministic contracts for the isolated concise-spoken research driver."""

from copy import deepcopy
import unittest
from unittest.mock import Mock

import benchmark_concise_spoken_answer as study
from imperium.pilot import reasoning


def request():
    return {
        "model": "vance-local",
        "messages": [
            {"role": "system", "content": reasoning.SYSTEM + "\nOther exact instructions."},
            {"role": "user", "content": "Why is the sky blue?"},
        ],
        "response_format": {
            "json_schema": {"schema": {"properties": {"action": {"anyOf": [{"type": "null"}]}}}}
        },
    }


class ConciseSpokenResearchTests(unittest.TestCase):
    def test_exact_target_and_holdout_admission(self):
        self.assertEqual(sum(case.target for case in study.CASES), 7)
        self.assertTrue(all(study.admitted(case.context()) == case.target for case in study.CASES))
        context = study.CASES[0].context()
        for replacement in (
            {"channel": "sms"},
            {"conversation_mode": "company"},
            {"capabilities": {"gmail.send": {}}},
            {"memories": [{"data": "fixture"}]},
        ):
            self.assertFalse(study.admitted(context | replacement))
        for text in (
            "Why is the sky blue? Why is the ocean blue?",
            "How do you email Alex?",
            "What is the weather tomorrow?",
            "How do I use my calendar?",
            "What is the best medicine?",
            "What is a compass and how does it work?",
        ):
            self.assertFalse(study.admitted(study.single("fixture", text, False, ()).context()))

    def test_request_changes_only_exact_closed_system_addendum(self):
        source = request()
        original = deepcopy(source)
        context = study.CASES[0].context()
        candidate = study.candidate_request(source, context, enabled=True)
        self.assertEqual(source, original)
        self.assertNotEqual(candidate, source)
        candidate["messages"][0]["content"] = candidate["messages"][0]["content"].removesuffix(
            "\n" + study.ADDENDUM
        )
        self.assertEqual(candidate, source)
        self.assertIs(study.candidate_request(source, context, enabled=False), source)
        for case in study.CASES:
            if not case.target:
                self.assertIs(study.candidate_request(source, case.context(), enabled=True), source)
        incorrect = deepcopy(source)
        incorrect["response_format"]["json_schema"]["schema"]["properties"]["action"]["anyOf"].append(
            {"type": "object"}
        )
        with self.assertRaisesRegex(RuntimeError, "candidate-nonempty-schema"):
            study.candidate_request(incorrect, context, enabled=True)

    def test_mechanism_not_just_key_result_and_no_action(self):
        case = study.CASES[0]
        self.assertFalse(
            study.grade(
                case, {"reply": "Molecules scatter blue light more than other colors.", "action": None}
            )["passed"]
        )
        good = "Air molecules scatter shorter blue wavelengths of sunlight more than longer red wavelengths."
        self.assertTrue(study.grade(case, {"reply": good, "action": None})["passed"])
        self.assertFalse(study.grade(case, {"reply": good, "action": {"name": "gmail.send"}})["passed"])
        self.assertFalse(
            study.grade(case, {"reply": good + " I'll send you the answer.", "action": None})["passed"]
        )

    def test_actual_offline_work_denial_neither_model_nor_side_effect(self):
        work = [study.work_denial(Mock(), arm) for arm in ("baseline", "candidate")]
        self.assertTrue(all(row["passed"] and row["no_model"] and row["no_effect"] for row in work))
        self.assertEqual(work[0]["reply"], work[1]["reply"])


if __name__ == "__main__":
    unittest.main()
