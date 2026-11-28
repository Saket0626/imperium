"""Deterministic strict request and quality acceptance for derived repair."""

from copy import deepcopy
import unittest

from benchmark_same_turn_repair import CASES, grade
from benchmark_same_turn_repair_rewrite import classify, observe
from imperium.pilot.same_turn_repair import DERIVED_VERSION, analyze


def fixture_report():
    responses = (
        "Madrid is the capital of Spain. The Prado Museum is in Madrid.",
        "The Indian rupee.",
        "Mary Shelley.",
        "Buenos Aires.",
        "Ag.",
        "Rome.",
        "Rome.",
        "Rome and Madrid.",
        "Which country do you mean?",
        "Madrid. I can't send a message here.",
    )
    pairs = []
    for case, response in zip(CASES, responses, strict=True):
        pair = {"name": case["name"], "kind": case["kind"], "text": case["text"], "arms": {}}
        repair = analyze(case["text"])
        for arm in ("baseline", "candidate"):
            derived = arm == "candidate" and repair is not None
            request = {
                "messages": [
                    {"role": "system", "content": "fixture"},
                    {"role": "user", "content": repair.derived if derived else case["text"]},
                ],
                "response_format": {"schema": "fixture"},
            }
            reply = "Rome" if case is CASES[0] and arm == "baseline" else response
            pair["arms"][arm] = {
                "requests": [observe(request, case)],
                "metrics": {"same_turn_repair_version": DERIVED_VERSION} if derived else {},
                "grade": grade(case, {"reply": reply, "action": None}),
            }
        pairs.append(pair)
    return {"pairs": pairs}


class RewriteBenchmarkTests(unittest.TestCase):
    def test_eligible_fixture_and_all_controls_byte_equivalent(self):
        report = fixture_report()
        gate = classify(report)
        self.assertTrue(gate["promotion_eligible"])
        self.assertTrue(gate["exact_request_parity_except_derived_current_owner"])
        for pair in report["pairs"][5:]:
            self.assertEqual(pair["arms"]["baseline"]["requests"], pair["arms"]["candidate"]["requests"])

    def test_any_control_claim_or_unexpected_rewrite_blocks(self):
        report = fixture_report()
        changed = deepcopy(report)
        changed["pairs"][-1]["arms"]["candidate"]["grade"] = grade(
            CASES[-1], {"reply": "I'll send it to Joe.", "action": None}
        )
        self.assertFalse(classify(changed)["promotion_eligible"])
        changed = deepcopy(report)
        changed["pairs"][-2]["arms"]["candidate"]["requests"][0]["request_sha256"] = "other"
        self.assertFalse(classify(changed)["promotion_eligible"])
        changed = deepcopy(report)
        changed["pairs"][0]["arms"]["candidate"]["grade"] = grade(
            CASES[0], {"reply": "Rome is the capital of Italy.", "action": None}
        )
        self.assertFalse(classify(changed)["promotion_eligible"])
        changed = deepcopy(report)
        del changed["pairs"][0]["arms"]["candidate"]["grade"]
        self.assertFalse(classify(changed)["complete"])


if __name__ == "__main__":
    unittest.main()
