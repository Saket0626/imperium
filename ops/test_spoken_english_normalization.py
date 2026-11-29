"""Original range and conservative abstention contracts; no native audio."""

import unittest

from imperium.pilot.pronunciation_aliases import Alias, MAX_ALIASES, MAX_EXPANSION, render_range
from spoken_english_normalization import automatic_aliases, merge_aliases


class SpokenEnglishNormalizationTests(unittest.TestCase):
    def spans(self, text):
        return {text[alias.start : alias.end]: alias.guide for alias in automatic_aliases(text)}

    def test_exact_times_and_meridiem(self):
        text = "At 12:05 AM or 12:05 PM, 8:30 PM and 01:01 AM, then 5:00 PM or 11:45 AM."
        self.assertEqual(
            self.spans(text),
            {
                "12:05 AM": "twelve oh five A M",
                "12:05 PM": "twelve oh five P M",
                "8:30 PM": "eight thirty P M",
                "01:01 AM": "one oh one A M",
                "5:00 PM": "five P M",
                "11:45 AM": "eleven forty five A M",
            },
        )
        for hour in range(1, 13):
            for minute in range(60):
                for meridiem in ("AM", "PM"):
                    literal = f"{hour}:{minute:02} {meridiem}"
                    aliases = automatic_aliases(literal)
                    self.assertEqual(len(aliases), 1, literal)
                    self.assertTrue(aliases[0].guide.endswith(" ".join(meridiem)), literal)
                    self.assertEqual((aliases[0].start, aliases[0].end), (0, len(literal)))

    def test_closed_initialisms_and_mathematical_decimals(self):
        text = "CPU GPU USB GPS PDF SMS API HTML RAM NASA SQL; the decimal 3.07 and decimal value 0.105."
        spans = self.spans(text)
        self.assertEqual(
            set(spans), {"CPU", "GPU", "USB", "GPS", "PDF", "SMS", "API", "HTML", "3.07", "0.105"}
        )
        self.assertEqual(spans["GPU"], "G P U")
        self.assertEqual(spans["3.07"], "three point zero seven")
        self.assertEqual(spans["0.105"], "zero point one zero five")
        self.assertEqual(
            self.spans("The decimal 120.0400."), {"120.0400": "one hundred twenty point zero four zero zero"}
        )

    def test_ambiguity_identifiers_and_critical_text_unchanged(self):
        for text in (
            "12:05",
            "13:05 AM",
            "0:05 PM",
            "12:66 AM",
            "12:05 AM/PM",
            "12:05PM",
            "12:05 A.M.",
            "211:05 AM",
            "12:05 AM-UTC",
            "Amount 3.07 and CPU.",
            "$3.07 at 12:05 PM",
            "The decimal 3.07 kg.",
            "The decimal 000.07.",
            "The decimal 3.07.2.",
            "The decimal -3.07.",
            "The decimal 3.07%",
            "The decimal 3.07000.",
            "Decimal 3.07e2.",
            "Call this phone: 940-279-6846 at 12:05 AM.",
            "CPU_foo GPU-2 API/token.",
            "See https://sample.test/CPU and PDF.",
            "user@example.test CPU.",
            "The identifier is CPU.",
            "The code is `CPU`.",
            'The string is "CPU".',
            "xCPU yPDFs éUSB βGPS",
            "12:05 AM on 2026-11-28.",
        ):
            with self.subTest(text=text):
                self.assertEqual(automatic_aliases(text), ())

    def test_saved_alias_precedence_and_original_range(self):
        text = "✨ The CPU is active at 12:05 AM. The decimal 3.07."
        start = text.index("CPU")
        user = Alias(start, start + 3, "central processor")
        aliases = merge_aliases(text, (user,))
        self.assertEqual(aliases[0], user)
        self.assertEqual(
            render_range(text, aliases, 0, len(text)),
            "✨ The central processor is active at twelve oh five A M. The decimal three point zero seven.",
        )
        time = aliases[1]
        with self.assertRaises(ValueError):
            render_range(text, aliases, time.start, time.end - 1)
        self.assertEqual(render_range(text, aliases, time.start, time.end), "twelve oh five A M")
        self.assertEqual(text[time.start : time.end], "12:05 AM")

    def test_bounded_alias_count_expansion_and_chunk_range(self):
        text = " ".join(["12:05 AM"] * 60)
        aliases = merge_aliases(text)
        self.assertLessEqual(len(aliases), MAX_ALIASES)
        self.assertLessEqual(sum(len(x.guide) - (x.end - x.start) for x in aliases), MAX_EXPANSION)
        with self.assertRaises(ValueError):
            render_range(text, aliases, 0, 179)  # expansion > native 180
        self.assertTrue(render_range(text, aliases, 0, 35))


if __name__ == "__main__":
    unittest.main()
