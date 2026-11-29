"""Exact aligned ASR confidence review; archived synthetic and actual WS fixtures."""

import unittest
from unittest.mock import patch

from imperium.pilot.studio_transcript_confidence import AlignedFinalScores
import test_pilot_voice_analysis as fixtures


# Exact decoded synthetic phone evidence, not owner audio:
# .vance/phone-delayed-readback-updated-candidate.jsonl (SHA a6e53fe4...)
# Its actual carrier readback gate withheld this corrupt repair opening.
ARCHIVED = "wait i'm in friday afternoon"
ARCHIVED_SCORES = (1.0, 0.65981, 0.42938, 1.0, 1.0)


class AlignedConfidenceTests(unittest.TestCase):
    def test_archived_weak_interruption_exact_single_and_split_segments(self):
        for split in (False, True):
            with self.subTest(split=split):
                scores = AlignedFinalScores()
                if split:
                    scores.append("wait i'm in", ARCHIVED_SCORES[:3])
                    scores.append("friday afternoon", ARCHIVED_SCORES[3:])
                else:
                    scores.append(ARCHIVED, ARCHIVED_SCORES)
                    scores.append("", ())  # a complete final feed then empty flush
                self.assertTrue(scores.review_required(ARCHIVED, automatic=True, confirmed_interruption=True))
                self.assertFalse(
                    scores.review_required(ARCHIVED, automatic=True, confirmed_interruption=False)
                )
                self.assertFalse(
                    scores.review_required(ARCHIVED, automatic=False, confirmed_interruption=True)
                )
                self.assertFalse(
                    scores.review_required(
                        "wait i meant friday afternoon", automatic=True, confirmed_interruption=True
                    )
                )
                scores.clear()
                scores.append("ordinary high confidence", (1.0, 1.0, 1.0))
                self.assertFalse(
                    scores.review_required(
                        "ordinary high confidence", automatic=True, confirmed_interruption=True
                    )
                )

    def test_explicit_repair_only_and_threshold_controls(self):
        for text in (
            "actually friday at four",
            "wait i meant friday afternoon",
            "no i meant december four same time",
        ):
            with self.subTest(text=text):
                scores = AlignedFinalScores()
                scores.append(text, (1.0,) * (len(text.split()) - 1) + (0.74,))
                self.assertTrue(scores.review_required(text, automatic=True, confirmed_interruption=False))
                scores.clear()
                scores.append(text, (1.0,) * (len(text.split()) - 1) + (0.75,))
                self.assertFalse(scores.review_required(text, automatic=True, confirmed_interruption=False))
        for text in (
            "what is your favorite number",
            "i meant well",
            "tell me about friday",
            "that is what i meant",
        ):
            with self.subTest(text=text):
                scores = AlignedFinalScores()
                scores.append(text, (0.1,) * len(text.split()))
                self.assertFalse(scores.review_required(text, automatic=True, confirmed_interruption=False))

    def test_no_misaligned_invalid_partial_or_previous_capture_scores(self):
        for segment, metadata in (
            ("actually friday", ()),
            ("actually friday", (0.2,)),
            ("actually 2:30", (0.1, 0.2)),
            ("actually friday", (1.0, float("nan"))),
            ("actually friday", (True, 0.2)),
            ("actually friday", (1.0, 1.1)),
            ("", (0.2,)),
        ):
            with self.subTest(segment=segment, metadata=metadata):
                scores = AlignedFinalScores()
                scores.append(segment, metadata)
                scores.append("same time", (0.1, 0.2))
                self.assertFalse(
                    scores.review_required(
                        (segment + " same time").strip(), automatic=True, confirmed_interruption=True
                    )
                )
                scores.clear()
                scores.append("actually friday", (1.0, 0.3))
                self.assertTrue(
                    scores.review_required("actually friday", automatic=True, confirmed_interruption=False)
                )
                self.assertFalse(
                    scores.review_required("actually saturday", automatic=True, confirmed_interruption=False)
                )


class ConfidenceTransportTests(unittest.TestCase):
    setUp = fixtures.VoiceAnalysisTests.setUp
    lab = fixtures.VoiceAnalysisTests.lab
    send = fixtures.VoiceAnalysisTests.send
    audio = fixtures.VoiceAnalysisTests.audio
    until = fixtures.VoiceAnalysisTests.until

    def test_archived_weak_confirmed_interruption_reuses_existing_manual_review(self):
        class ArchivedRecognizer(fixtures.Recognizer):
            def reset(self):
                super().reset()
                self.word_confidences = ()

            def feed(self, pcm):
                self.frames += 1
                self.word_confidences = ARCHIVED_SCORES
                return True, ARCHIVED

            def flush(self):
                self.word_confidences = ()
                return ""

        with patch.object(fixtures, "Recognizer", ArchivedRecognizer), self.lab(None) as (_, ws):
            self.send(ws, {"type": "text", "text": "hello"})
            original = self.until(ws, "reply")
            previous_calls = len(self.fixture_model.calls)
            self.send(
                ws, {"type": "mic-start", "auto": True, "watch": True, "generation": original["generation"]}
            )
            self.audio(ws, bytes(3200))
            confirmed = self.until(ws, "speech-confirmed")
            self.assertFalse(confirmed["review_required"])  # lexical gate itself is not the review
            self.send(
                ws,
                {
                    "type": "interrupt",
                    "generation": original["generation"],
                    "capture": self.capture_id,
                    "heard": 5,
                },
            )
            self.until(ws, "interrupted")
            self.send(ws, {"type": "mic-finish"})
            final = self.until(ws, "transcript")
            self.assertTrue(final["final"])
            self.assertTrue(final["review_required"])
            self.assertEqual(final["text"], ARCHIVED)
            self.assertNotIn("scores", final)
            self.assertNotIn("word_confidences", final)
            self.assertEqual(len(self.fixture_model.calls), previous_calls)
            self.assertNotIn(ARCHIVED, [row["content"] for row in self.store.history("owner")])
            # Actual owner manual edit follows the existing capture-bound
            # review protocol, not an automatic guess at the corrupt words.
            corrected = "Actually Friday afternoon"
            self.send(ws, {"type": "text", "text": corrected, "request": "a" * 24, "review": self.capture_id})
            self.until(ws, "reply")
            self.assertEqual(self.fixture_model.calls[-1], corrected)
            self.assertNotIn(ARCHIVED, [row["content"] for row in self.store.history("owner")])

    def test_explicit_weak_correction_then_fresh_ordinary_and_high_confidence_auto(self):
        class ScoredRecognizer(fixtures.Recognizer):
            result = "actually friday at four"
            result_scores = (1.0, 0.3, 1.0, 1.0)

            def reset(self):
                super().reset()
                self.word_confidences = ()

            def feed(self, pcm):
                self.frames += 1
                self.word_confidences = self.result_scores
                return True, self.result

            def flush(self):
                self.word_confidences = ()
                return ""

        with patch.object(fixtures, "Recognizer", ScoredRecognizer), self.lab(None) as (_, ws):
            for text, scores, review in (
                ("actually friday at four", (1.0, 0.3, 1.0, 1.0), True),
                ("tell me about stars", (0.1, 0.1, 0.1, 0.1), False),
                ("actually friday at four", (1.0, 1.0, 1.0, 1.0), False),
            ):
                with self.subTest(text=text, review=review):
                    ScoredRecognizer.result = text
                    ScoredRecognizer.result_scores = scores
                    before = len(self.fixture_model.calls)
                    self.send(ws, {"type": "mic-start", "auto": True})
                    self.audio(ws, bytes(3200))
                    self.until(ws, "transcript")
                    self.send(ws, {"type": "mic-finish"})
                    final = self.until(ws, "transcript")
                    self.assertTrue(final["final"])
                    self.assertEqual(final["text"], text)
                    self.assertEqual(final["review_required"], review)
                    if review:
                        self.assertEqual(len(self.fixture_model.calls), before)
                    else:
                        self.until(ws, "reply")
                        self.assertEqual(len(self.fixture_model.calls), before + 1)


if __name__ == "__main__":
    unittest.main()
