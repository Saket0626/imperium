"""Scalar profile tests. Gold defaults to the pair one over two."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from imperium.checker import check_scalar


class CheckerTests(unittest.TestCase):
    def test_equivalent_forms_reduce_to_the_gold_pair(self):
        for raw in ("1/2", "2/4", "0.5", ".5", "+1/2", "00.50"):
            result = check_scalar(raw)
            self.assertEqual(result["status"], "equivalent", raw)
            self.assertEqual(result["pair"], (1, 2), raw)
            self.assertEqual(result["reason"], "exact-match", raw)

    def test_trailing_dot_is_a_valid_wrong_value(self):
        result = check_scalar("1.")
        self.assertEqual(result["status"], "supported-but-wrong")
        self.assertEqual(result["pair"], (1, 1))

    def test_negative_parses_and_misses_positive_gold(self):
        result = check_scalar("-1/2")
        self.assertEqual(result["status"], "supported-but-wrong")
        self.assertEqual(result["reason"], "gold-mismatch")
        self.assertEqual(result["pair"], (-1, 2))
        signed_dot = check_scalar("-.5")
        self.assertEqual(signed_dot["pair"], (-1, 2))
        self.assertEqual(signed_dot["status"], "supported-but-wrong")

    def test_zero_denominator_lone_dot_and_expression(self):
        self.assertEqual(check_scalar("1/0")["reason"], "zero-denominator")
        self.assertEqual(check_scalar("1/0")["status"], "invalid-for-profile")
        self.assertIsNone(check_scalar(".")["pair"])
        self.assertEqual(check_scalar(".")["reason"], "lone-dot")
        self.assertEqual(check_scalar("1+1/2")["reason"], "expression")
        self.assertEqual(check_scalar("1/-2")["reason"], "second-sign")
        self.assertIsNone(check_scalar("1+1/2")["pair"])

    def test_overlong_exponent_underscore_and_whitespace(self):
        self.assertEqual(check_scalar("1" * 17)["reason"], "overlong")
        self.assertEqual(check_scalar("1" * 41)["reason"], "overlong")
        self.assertEqual(check_scalar("7e-6")["reason"], "exponent")
        self.assertEqual(check_scalar("1E+2")["reason"], "exponent")
        self.assertEqual(check_scalar("1_2")["reason"], "underscore")
        self.assertEqual(check_scalar(" 1/2")["reason"], "whitespace")
        self.assertEqual(check_scalar("2 / 3")["reason"], "whitespace")
        for raw in ("1" * 17, "7e-6", "1_2", " 1/2"):
            self.assertEqual(check_scalar(raw)["status"], "invalid-for-profile")
            self.assertIsNone(check_scalar(raw)["pair"])

    def test_words_units_and_non_ascii_stay_undecided(self):
        self.assertEqual(check_scalar("half")["status"], "unsupported-undecided")
        self.assertEqual(check_scalar("half")["reason"], "word")
        self.assertEqual(check_scalar("1/2kg")["reason"], "unit")
        self.assertEqual(check_scalar("½")["reason"], "non-ascii")
        self.assertEqual(check_scalar("１/2")["reason"], "non-ascii")
        for raw in ("half", "1/2kg", "½"):
            self.assertIsNone(check_scalar(raw)["pair"])

    def test_long_word_and_wide_utf8_hit_the_cap_first(self):
        word = check_scalar("word" * 20)
        self.assertEqual(word["status"], "invalid-for-profile")
        self.assertEqual(word["reason"], "overlong")
        self.assertIsNone(word["pair"])
        wide = check_scalar("🙂" * 11)
        self.assertEqual(wide["status"], "invalid-for-profile")
        self.assertEqual(wide["reason"], "overlong")
        self.assertIsNone(wide["pair"])

    def test_lone_surrogate_does_not_crash(self):
        result = check_scalar("1\ud800")
        self.assertEqual(result["status"], "invalid-for-profile")
        self.assertEqual(result["reason"], "invalid-encoding")
        self.assertIsNone(result["pair"])

    def test_invalid_gold_is_not_a_student_verdict(self):
        zero = check_scalar(".5", gold_den=0)
        self.assertEqual(zero["status"], "invalid-reference")
        self.assertEqual(zero["reason"], "invalid-gold")
        self.assertIsNone(zero["pair"])
        huge = check_scalar("1/2", gold_num=10**16)
        self.assertEqual(huge["status"], "invalid-reference")
        self.assertIsNone(huge["pair"])
        flagged = check_scalar("1/2", gold_den=True)
        self.assertEqual(flagged["status"], "invalid-reference")
        self.assertIsNone(flagged["pair"])

    def test_nonfinite_is_invalid_for_the_profile(self):
        for raw in ("NaN", "Infinity", "-inf", "+Infinity"):
            result = check_scalar(raw)
            self.assertEqual(result["status"], "invalid-for-profile", raw)
            self.assertEqual(result["reason"], "nonfinite", raw)
            self.assertIsNone(result["pair"])


if __name__ == "__main__":
    unittest.main()
