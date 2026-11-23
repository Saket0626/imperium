import json
import unittest
from unittest.mock import patch

from ops.grade_voice_render import grade_phone_packets, grade_prefix
from ops.probe_bandwidth_interruptions import reply_boundary


class RenderGradeTests(unittest.TestCase):
    def test_checks_distinct_audio_across_the_cancellation_boundary(self):
        original, replacement = b"old audio", b"new audio"
        for next_reply, before, after, clears, expected in (
            (replacement, replacement, b"", 0, ("cancelled-before-submission", 0)),
            (replacement, b"old", replacement, 1, ("cleared-after-submission", 3)),
            (b"", original, b"", 0, ("original-reply-complete", len(original))),
            (replacement, b"old" + replacement, b"", 0, ("unverified-reply-boundary", None)),
            (replacement, b"old", replacement[:-1], 1, ("unverified-reply-boundary", None)),
            (replacement, b"", replacement, 1, ("unverified-reply-boundary", None)),
        ):
            with self.subTest(before=before, after=after, clears=clears):
                self.assertEqual(reply_boundary(original, next_reply, before, after, clears), expected)
        for ambiguous in (original, b"old", original + b" tail"):
            with self.subTest(ambiguous=ambiguous):
                with self.assertRaisesRegex(ValueError, "distinct-audio"):
                    reply_boundary(original, ambiguous, b"", b"", 0)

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

    def test_phone_opening_maps_word_ends_to_their_received_packets(self):
        words = [
            {"word": "the", "start": 0.010, "end": 0.040},
            {"word": "time", "start": 0.040, "end": 0.085},
        ]
        packets = [(10.040, b"\xff" * 320), (10.141, b"\xff" * 320), (10.149, b"\xff" * 320)]
        with patch("ops.grade_voice_render.grade_render") as grade:
            grade.side_effect = lambda _, pcm, expected: grade_prefix(words, expected, len(pcm) / 32000)
            result = grade_phone_packets(None, packets, "the time", 10.0)
        self.assertTrue(result["verified"])
        self.assertEqual(result["first_packet_ms"], 40.0)
        self.assertEqual(result["opening_start_packet_ms"], 40.0)
        self.assertEqual(result["first_word_packet_ms"], 40.0)
        self.assertEqual(result["opening_packet_ms"], 149.0)
        self.assertEqual(result["graded_samples"], 960)

    def test_phone_opening_at_packet_boundary_starts_in_the_next_packet(self):
        words = [
            {"word": "the", "start": 0.040, "end": 0.080},
            {"word": "time", "start": 0.080, "end": 0.110},
        ]
        packets = [(10.040, b"\xff" * 320), (10.141, b"\xff" * 320), (10.149, b"\xff" * 320)]
        with patch("ops.grade_voice_render.grade_render") as grade:
            grade.side_effect = lambda _, pcm, expected: grade_prefix(words, expected, len(pcm) / 32000)
            result = grade_phone_packets(None, packets, "the time", 10.0)
        self.assertEqual(result["first_packet_ms"], 40.0)
        self.assertEqual(result["opening_start_packet_ms"], 141.0)
        self.assertEqual(result["first_word_packet_ms"], 141.0)

    def test_phone_packet_arrival_cannot_prove_a_missing_opening(self):
        packets = [(2.10, b"\xff" * 320), (2.14, b"\xff" * 320)]
        with patch("ops.grade_voice_render.grade_render", return_value=grade_prefix([], "the time", 0.08)):
            self.assertEqual(
                grade_phone_packets(None, packets, "the time", 2.0),
                {
                    "verified": False,
                    "reason": "too-few-recognized-words",
                    "first_packet_ms": 100.0,
                    "graded_samples": 640,
                },
            )
        for malformed in (
            [(float("nan"), b"\xff")],
            [(2.0, b"")],
            [(2.14, b"\xff"), (2.10, b"\xff")],
            [(1.9, b"\xff")],
        ):
            with self.subTest(packets=malformed):
                with self.assertRaisesRegex(ValueError, "invalid-phone-render-packet"):
                    grade_phone_packets(None, malformed, "the time", 2.0)
