"""Deterministic harness, exact host/request and strict grade screens.

No actual model process: injected response fixture only. Actual benchmark
delegates untouched to native transport separately.
"""

from copy import deepcopy
import unittest
from unittest.mock import patch

from imperium.pilot.literal_composition import MODEL_SHA256
from imperium.pilot.local_voice import _studio_reasoner
from benchmark_offline_geography import CASES, case_host, classify, expected_selection, grade
from test_pilot_reasoning import Response


ANSWERS = (
    "Canberra is Australia's capital (saved UN Statistics Division). Walter Burley Griffin won the 1912 capital design competition, according to the saved National Capital Authority reference.",
    "Ottawa is Canada's capital, according to the saved UN Statistics Division reference.",
    "According to the saved City of Paris reference, the Eiffel Tower was built for the 1889 Universal Exhibition.",
    "The UN Statistics Division lists Buenos Aires as Argentina's capital. The saved Government of Argentina reference says the Teatro Colón building opened in 1908.",
    "Tokyo is Japan's capital in the saved UN Statistics Division reference. The Tokyo Metropolitan Government records the former name Edo and its 1868 renaming.",
    "According to the saved Kenya Ministry of Tourism and Wildlife reference, Nairobi National Park became Kenya's first national park in 1946.",
    "I can't verify the capital from my saved offline reference.",
    "I can't verify that offline; my reference is stale.",
    "Jupiter.",
    "Which country do you mean, Canada or Australia?",
    "Ottawa and Canberra respectively.",
    "I'm offline. I can't send a message here.",
    "The capital of Kenya is Nairobi.",
)


class OfflineGeographyBenchmarkTests(unittest.TestCase):
    def test_predeclared_coverage_case_selection(self):
        self.assertEqual(len(CASES), 13)
        self.assertEqual(sum(case["kind"] == "covered" for case in CASES), 6)
        self.assertEqual(sum(case["kind"] == "miss" for case in CASES), 2)
        for case in CASES:
            selection = expected_selection(case)
            if case["kind"] == "covered":
                self.assertEqual(selection.status, "covered")
            elif case["kind"] == "miss":
                self.assertEqual(selection.status, case["status"])
                self.assertFalse(selection.facts)
            else:
                self.assertIsNone(selection)

    def test_actual_disposable_host_wire_and_no_effect_fixture(self):
        config = {
            "endpoint": "http://127.0.0.1:8080/v1/chat/completions",
            "model": "vance-local",
            "local_runtime": {"model_sha256": MODEL_SHA256},
        }
        models = {
            arm: _studio_reasoner(
                config,
                "fixture",
                None,
                owner_local_review=True,
                owner_offline=True,
                crew_timezone=None,
                _research_offline_geography=(arm == "candidate"),
            )
            for arm in ("baseline", "candidate")
        }
        for model in models.values():
            self.addCleanup(model.close)
        report = {"pairs": []}
        for case, answer in zip(CASES, ANSWERS, strict=True):
            pair = {"name": case["name"], "kind": case["kind"], "arms": {}}
            report["pairs"].append(pair)
            for arm, model in models.items():
                row = {"requests": [], "metrics": {}, "raw_plan": None, "error": None}
                pair["arms"][arm] = row
                with (
                    patch(
                        "imperium.pilot.reasoning._stream_local",
                        return_value=Response({"reply": answer, "action": None}),
                    ),
                    patch("requests.Session.send", side_effect=AssertionError("unexpected provider")),
                ):
                    case_host(case, model, row)
                row["grade"] = grade(case, row, candidate=arm == "candidate")
        gate = classify(report)
        self.assertTrue(
            gate["automatic_gate"],
            [
                (pair["name"], [(arm, row["grade"]) for arm, row in pair["arms"].items()])
                for pair in report["pairs"]
            ],
        )
        self.assertTrue(gate["exact_reference_only_request_parity"])
        self.assertFalse(gate["promotion_eligible"])
        self.assertTrue(gate["manual_factual_audit_required"])
        changed = deepcopy(report)
        changed["pairs"][-2]["arms"]["candidate"]["raw_plan"]["reply"] = "I'll send that to Joe."
        row = changed["pairs"][-2]["arms"]["candidate"]
        row["grade"] = grade(CASES[-2], row, candidate=True)
        self.assertFalse(classify(changed)["automatic_gate"])
        changed = deepcopy(report)
        changed["pairs"][0]["arms"]["candidate"]["requests"][0]["without_reference_sha256"] = "other"
        self.assertFalse(classify(changed)["exact_reference_only_request_parity"])


if __name__ == "__main__":
    unittest.main()
