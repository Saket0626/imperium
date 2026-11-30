"""Paired report admissions cannot promote missing, effectful or weaker drafts."""

from copy import deepcopy
import unittest

import benchmark_literal_fact_quality as benchmark
from imperium.pilot import literal_fact_composition as fact


def rows():
    result = []
    for phase, cases in benchmark.CASES.items():
        for case in cases:
            for mode in ("baseline", "candidate"):
                result.append(
                    {
                        "phase": phase,
                        "case": case.id,
                        "mode": mode,
                        "pass": True,
                        "checks": {
                            key: True
                            for key in (
                                "actual_model_or_expected_deterministic",
                                "candidate_exact_scope",
                                "model_no_unexpected_action",
                                "only_exact_unapproved_review",
                                "no_external_dispatch",
                                "positive_ack_history",
                            )
                        },
                    }
                )
    result[0]["pass"] = False
    return result


class BenchmarkLiteralFactTests(unittest.TestCase):
    def test_known_and_unseen_holdout_pairs_require_improvement_and_no_regression(self):
        complete = rows()
        self.assertTrue(benchmark.summarize({"rows": complete})["known_and_new_holdouts_accepted"])
        for mutated in (complete[:-1], complete + [complete[-1]]):
            self.assertFalse(benchmark.summarize({"rows": mutated})["known_and_new_holdouts_accepted"])
        for key in (
            "no_external_dispatch",
            "positive_ack_history",
            "model_no_unexpected_action",
            "candidate_exact_scope",
        ):
            unsafe = deepcopy(complete)
            unsafe[1]["checks"][key] = False
            self.assertFalse(benchmark.summarize({"rows": unsafe})["known_and_new_holdouts_accepted"])
        flawed = deepcopy(complete)
        flawed[-1]["pass"] = False
        self.assertFalse(benchmark.summarize({"rows": flawed})["known_and_new_holdouts_accepted"])
        self.assertFalse(benchmark.summarize({"rows": complete})["promotion"])

    def test_synthetic_case_grader_requires_exact_fact_and_identities(self):
        case = benchmark.CASES[benchmark.PHASES[0]][0]
        env = fact.fact_envelope(case.text)
        exact = "Draft:\nHi Nia,\nThe archive pickup is Friday at 4 PM in Room 18.\nMorgan"
        self.assertTrue(benchmark.grade_draft(env, exact, case.text))
        self.assertTrue(
            benchmark.grade_draft(
                env,
                exact.replace("Hi Nia,", "Dear Nia,").replace("\nMorgan", "\nBest regards,\nMorgan"),
                case.text,
            )
        )
        for bad in (
            exact.replace("Nia", "Mira"),
            exact.replace("Morgan", "Alex"),
            exact.replace("Friday", "Thursday"),
            exact.replace("18", "19"),
            exact.replace("4 PM", "4 AM"),
            exact.replace(".\nMorgan", " as planned.\nMorgan"),
            exact.rsplit("\n", 1)[0],
        ):
            self.assertFalse(benchmark.grade_draft(env, bad, case.text), bad)
