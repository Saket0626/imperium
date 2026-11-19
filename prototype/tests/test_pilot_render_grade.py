import json
import unittest

from ops.grade_voice_render import grade_prefix


class RenderGradeTests(unittest.TestCase):
    def test_reports_word_boundaries_without_decoded_text(self):
        words = [
            {"word": "the", "start": 0.12, "end": 0.24},
            {"word": "time", "start": 0.24, "end": 0.53},
            {"word": "is", "start": 0.55, "end": 0.63},
            {"word": "private", "start": 0.63, "end": 0.95},
        ]
        expected = {
            "verified": True,
            "opening_start_ms": 120.0,
            "first_word_end_ms": 240.0,
            "opening_end_ms": 630.0,
            "matched_word_count": 3,
        }
        self.assertEqual(grade_prefix(words, "THE TIME IS", 1), expected)
        self.assertNotIn("private", json.dumps(expected))

    def test_signal_or_a_later_match_cannot_prove_the_opening(self):
        words = [
            {"word": word, "start": i * 0.1, "end": (i + 1) * 0.1}
            for i, word in enumerate(("noise", "the", "time", "is"))
        ]
        self.assertEqual(grade_prefix([], "the time is", 1)["reason"], "too-few-recognized-words")
        self.assertEqual(grade_prefix(words, "the time is", 1)["reason"], "opening-phrase-mismatch")

    def test_rejects_invalid_alignment(self):
        first = {"word": "the", "start": 0.0, "end": 0.15}
        for start, end in ((0.1, 0.2), (0.2, 1.5), (0.2, float("nan")), (True, 0.5)):
            with self.subTest(start=start, end=end):
                words = [first, {"word": "time", "start": start, "end": end}]
                self.assertEqual(grade_prefix(words, "the time", 1)["reason"], "invalid-alignment")

    def test_requires_more_than_a_single_guessable_word(self):
        with self.assertRaisesRegex(ValueError, "two-to-six"):
            grade_prefix([], "time", 1)
