"""Decoder stage accounting is ephemeral, capture-local and content-free."""

import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from imperium.pilot.local_voice import OfflineRecognizer


class Decoder:
    def AcceptWaveform(self, pcm):
        return False

    def PartialResult(self):
        return '{"partial":"synthetic private words"}'

    def FinalResult(self):
        return '{"text":"synthetic final words"}'

    def Reset(self):
        pass


class RecognitionTimingTests(unittest.TestCase):
    def test_feed_flush_snapshot_and_new_capture_reset(self):
        with patch.dict(sys.modules, {"vosk": SimpleNamespace(KaldiRecognizer=lambda *_: Decoder())}):
            recognizer = OfflineRecognizer(object())
        with patch("imperium.pilot.local_voice.time.perf_counter", side_effect=[1, 1.01, 2, 2.02]):
            self.assertEqual(recognizer.feed(bytes(3200)), (False, "synthetic private words"))
            self.assertEqual(recognizer.flush(), "synthetic final words")
        measured = recognizer.timing()
        self.assertEqual(set(measured), {"asr_feed_ms", "asr_feed_calls", "asr_flush_ms"})
        self.assertAlmostEqual(measured["asr_feed_ms"], 10)
        self.assertAlmostEqual(measured["asr_flush_ms"], 20)
        self.assertEqual(measured["asr_feed_calls"], 1)
        measured["asr_feed_calls"] = 99
        self.assertEqual(recognizer.timing()["asr_feed_calls"], 1)
        recognizer.reset()
        self.assertEqual(recognizer.timing(), {"asr_feed_ms": 0, "asr_feed_calls": 0, "asr_flush_ms": 0})

    def test_invalid_media_does_not_count_as_decoder_work(self):
        with patch.dict(sys.modules, {"vosk": SimpleNamespace(KaldiRecognizer=lambda *_: Decoder())}):
            recognizer = OfflineRecognizer(object())
        for pcm in (b"", b"x", bytes(6402), "not audio"):
            with self.subTest(pcm_type=type(pcm).__name__), self.assertRaises(ValueError):
                recognizer.feed(pcm)
        self.assertEqual(recognizer.timing()["asr_feed_calls"], 0)
