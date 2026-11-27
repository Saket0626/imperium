"""Optional recognition reviewer lifecycle; native fixture is explicitly local."""

from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import unittest
import wave

from imperium.pilot.audio import TurnBinding
from imperium.pilot.asr_final_review import (
    FinalRecognitionReviewer,
    LocalAsrReviewError,
    MAX_PCM,
    PinnedWhisperFinal,
)


BINDING = TurnBinding("fixture-session", "fixture-speaker", "fixture-turn", 1)
PCM = bytes(32000)


class FinalReviewLifecycleTests(unittest.TestCase):
    """Controlled decode callbacks are lifecycle fixtures, not ASR evidence."""

    def test_targeted_disagreement_is_readback_not_transcript_replacement(self):
        reviewer = FinalRecognitionReviewer(lambda _: "What is the capital of France?", clock=lambda: 1.1)
        observed = reviewer.observe(
            BINDING,
            PCM,
            "what did the capital of friend",
            completed_at=1.0,
            current=lambda binding: binding == BINDING,
            critical_detail=True,
        )
        self.assertIsNotNone(observed)
        self.assertEqual(observed.binding, BINDING)
        self.assertEqual(observed.primary, "what did the capital of friend")
        self.assertEqual(observed.alternate, "What is the capital of France?")
        self.assertEqual(observed.comparison, "other-disagreement")
        self.assertTrue(observed.readback_suggested)
        self.assertIsNone(observed.confidence)
        self.assertNotIn("France", repr(observed))
        self.assertNotIn("friend", repr(observed))
        self.assertFalse(hasattr(observed, "authority"))
        ordinary = reviewer.observe(
            BINDING, PCM, "what did the capital of friend", completed_at=1.0, current=lambda _: True
        )
        self.assertFalse(ordinary.readback_suggested)

    def test_equivalent_clock_and_known_opening_disagreement(self):
        clock = FinalRecognitionReviewer(lambda _: "Was that 3:15?", clock=lambda: 1)
        same = clock.observe(
            BINDING,
            PCM,
            "was that three fifteen",
            completed_at=1,
            current=lambda _: True,
            critical_detail=True,
        )
        self.assertEqual(same.comparison, "equivalent-clock-format")
        self.assertFalse(same.readback_suggested)
        opening = FinalRecognitionReviewer(lambda _: "Please do not cancel our appointment", clock=lambda: 1)
        changed = opening.observe(
            BINDING, PCM, "do not cancel our appointment", completed_at=1, current=lambda _: True
        )
        self.assertEqual(changed.comparison, "opening-disagreement")
        self.assertTrue(changed.readback_suggested)

    def test_invalid_bounds_never_call_decoder(self):
        calls = []
        reviewer = FinalRecognitionReviewer(lambda data: calls.append(data), clock=lambda: 1)
        for data in (b"", b"x", bytes(MAX_PCM + 2), bytearray(PCM)):
            with self.subTest(size=len(data)), self.assertRaisesRegex(ValueError, "review-input"):
                reviewer.observe(BINDING, data, "hello", completed_at=1, current=lambda _: True)
        for text in ("x" * 2001, "bad\x00input"):
            with self.assertRaises(ValueError):
                reviewer.observe(BINDING, PCM, text, completed_at=1, current=lambda _: True)
        self.assertEqual(calls, [])

    def test_stale_binding_and_expiry_rechecked_after_decode(self):
        now = [1.1]
        active = [BINDING]

        def changed(_):
            active[0] = TurnBinding("fixture-session", "fixture-speaker", "later", 2)
            return "different transcript"

        reviewer = FinalRecognitionReviewer(changed, clock=lambda: now[0])
        self.assertIsNone(
            reviewer.observe(BINDING, PCM, "hello", completed_at=1, current=lambda b: b == active[0])
        )
        self.assertIsNone(reviewer.observe(BINDING, PCM, "hello", completed_at=1, current=lambda _: False))
        active[0] = BINDING

        def delayed(_):
            now[0] = 3.1
            return "different transcript"

        deadline = FinalRecognitionReviewer(delayed, clock=lambda: now[0])
        self.assertIsNone(deadline.observe(BINDING, PCM, "hello", completed_at=1, current=lambda _: True))
        self.assertIsNone(deadline.observe(BINDING, PCM, "hello", completed_at=1, current=lambda _: True))

    def test_busy_close_and_late_native_failure_never_publish(self):
        entered, release = threading.Event(), threading.Event()
        calls = []

        def delayed(pcm):
            calls.append(pcm)
            entered.set()
            release.wait(5)
            return "private fixture phrase"

        reviewer = FinalRecognitionReviewer(delayed, clock=lambda: 1)
        with ThreadPoolExecutor(max_workers=1) as executor:
            future = executor.submit(
                reviewer.observe, BINDING, PCM, "first", completed_at=1, current=lambda _: True
            )
            try:
                self.assertTrue(entered.wait(5))
                self.assertIsNone(
                    reviewer.observe(BINDING, PCM, "second", completed_at=1, current=lambda _: True)
                )
                reviewer.close()
            finally:
                release.set()
            self.assertIsNone(future.result(timeout=5))
        self.assertEqual(len(calls), 1)
        failed = FinalRecognitionReviewer(
            lambda _: (_ for _ in ()).throw(RuntimeError("private failure")), clock=lambda: 1
        )
        self.assertIsNone(failed.observe(BINDING, PCM, "first", completed_at=1, current=lambda _: True))

    def test_asset_pin_refuses_unapproved_bytes_without_native_dependency(self):
        with TemporaryDirectory() as directory:
            path = Path(directory)
            (path / "tiny.en-encoder.int8.onnx").write_bytes(b"wrong bytes")
            with self.assertRaisesRegex(LocalAsrReviewError, "asset-pin-mismatch") as error:
                PinnedWhisperFinal(path)
            self.assertNotIn(directory, str(error.exception))


@unittest.skipUnless(os.environ.get("VANCE_ASR_NATIVE_FIXTURE") == "1", "Opt-in pinned local model fixture")
class ActualWhisperFixtureTests(unittest.TestCase):
    def test_exact_prior_france_failure_is_real_alternate_observation(self):
        from time import monotonic

        root = Path(__file__).resolve().parents[2]
        private = root / ".vance"
        with wave.open(str(private / "studio-browser-qa-local-3/microphone.wav"), "rb") as wav:
            self.assertEqual((wav.getframerate(), wav.getsampwidth(), wav.getnchannels()), (16000, 2, 1))
            pcm = wav.readframes(wav.getnframes())
        model = PinnedWhisperFinal(private / "whisper-tiny-en-d026532")
        self.assertEqual(model.transcribe(pcm), "What is the capital of France?")
        reviewer = FinalRecognitionReviewer(model.transcribe)
        result = reviewer.observe(
            BINDING,
            pcm,
            "what did the capital of friend",
            completed_at=monotonic(),
            current=lambda binding: binding == BINDING,
            critical_detail=True,
        )
        self.assertIsNotNone(result)
        self.assertEqual(result.alternate, "What is the capital of France?")
        self.assertTrue(result.readback_suggested)
        reviewer.close()


if __name__ == "__main__":
    unittest.main()
