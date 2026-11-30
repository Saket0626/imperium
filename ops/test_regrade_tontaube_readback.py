"""Literal clock typography is not a semantic ASR repair."""

import unittest
from regrade_tontaube_readback import clock_typography
from probe_spoken_clock_readback import grade


class ClockTypographyTests(unittest.TestCase):
    def test_explicit_digit_formats_preserve_period_and_minutes(self):
        cases = {
            "12 p.m.": "12 pm",
            "2.30 p.m.": "2:30 pm",
            "805 AM": "8:05 am",
            "9am": "9 am",
            "10:45 PM": "10:45 pm",
            "2 30 PM": "2:30 pm",
        }
        for old, new in cases.items():
            with self.subTest(old=old):
                self.assertEqual(clock_typography(old), new)

    def test_no_inference_of_period_or_homophone(self):
        for literal in (
            "12 0 RPM",
            "to thirty pm",
            "pick up",
            "13:00 PM",
            "2.65 pm",
            "930",
            "9amazing",
            "seven thirty",
        ):
            with self.subTest(literal=literal):
                self.assertEqual(clock_typography(literal), literal)

    def test_wrong_period_or_minute_still_fails_strict_fact_grade(self):
        self.assertTrue(
            grade(clock_typography("Friday pickup at 805 AM"), ((8, 5, "am"),), ("friday", "pickup"))[
                "times_exact"
            ]
        )
        for phrase in ("Friday pickup at 805 PM", "Friday pickup at 815 AM", "Friday pickup at 805"):
            self.assertFalse(
                grade(clock_typography(phrase), ((8, 5, "am"),), ("friday", "pickup"))["times_exact"]
            )
