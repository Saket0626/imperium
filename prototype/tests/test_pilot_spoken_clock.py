"""Clock pronunciation candidates preserve exact literal source coordinates."""

import unittest

from imperium.pilot.pronunciation_aliases import Alias, render_range, spoken_reference
from spoken_clock_candidate import clock_aliases, minute_words
import probe_spoken_clock_readback as trial


class SpokenClockTests(unittest.TestCase):
    def test_explicit_clock_and_original_offsets(self):
        text = "☀️ Free at 12:00 PM and 2:30 PM, then 08:05 AM."
        aliases = clock_aliases(text)
        self.assertEqual([text[a.start : a.end] for a in aliases], ["12:00 PM", "2:30 PM", "08:05 AM"])
        self.assertEqual(
            spoken_reference(text, aliases),
            "☀️ Free at twelve P M and two thirty P M, then eight oh five A M.",
        )
        self.assertEqual(render_range(text, aliases, 0, len(text)), spoken_reference(text, aliases))
        with self.assertRaisesRegex(ValueError, "split-pronunciation-range"):
            render_range(text, aliases, 0, aliases[0].start + 1)

    def test_no_guessing_and_no_embedded_identifier_changes(self):
        for text in (
            "at 13:00 PM",
            "at 2:99 PM",
            "at 9:05",
            "at 8 am",
            "at 8A.M.",
            "id-8:05 AM",
            "x08:05 AM",
            "https://site/8 AM",
            "x@8 AM",
            "8 AM.com",
            "8 AM/other",
            "α8 AM",
            "8 AMé",
            "8 AM\u0301",
            "123:45 PM",
            "+8 AM",
        ):
            self.assertEqual(clock_aliases(text), (), text)

    def test_owner_guide_takes_priority_and_global_expansion_is_bounded(self):
        text = "Meet at 8 AM then 9:05 AM."
        start = text.index("AM")
        user = Alias(start, start + 2, "owner guide")
        aliases = clock_aliases(text, (user,))
        self.assertEqual(aliases[0], user)
        self.assertEqual(text[aliases[1].start : aliases[1].end], "9:05 AM")
        self.assertEqual(len(clock_aliases("; ".join(["12:59 AM"] * 100))), 24)
        self.assertEqual(
            [minute_words(n) for n in (0, 1, 9, 10, 19, 21, 59)],
            ["", "oh one", "oh nine", "ten", "nineteen", "twenty one", "fifty nine"],
        )

    def test_readback_grader_cannot_credit_wrong_period_or_missing_minute(self):
        expect = ((12, 0, "pm"), (2, 30, "pm"))
        self.assertTrue(
            trial.grade("free thursday at twelve p m and two thirty pm", expect, ("thursday",))["times_exact"]
        )
        self.assertFalse(
            trial.grade("free thursday at twelve a m and two thirty pm", expect, ("thursday",))["times_exact"]
        )
        self.assertFalse(
            trial.grade("free thursday at twelve p m and two pm", expect, ("thursday",))["times_exact"]
        )
        self.assertTrue(trial.grade("pickup eight o five am", ((8, 5, "am"),), ("pickup",))["times_exact"])
