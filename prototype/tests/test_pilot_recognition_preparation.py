"""Prepare with synthetic silence while preserving text, control and privacy fences."""

import json
import sys
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from imperium.pilot.local_voice import OfflineRecognizer
from imperium.pilot.recognition import RecognitionError, RecognitionWorker
import test_pilot_recognition_worker as workers
import test_pilot_voice_analysis as fixtures


class NativeFixture:
    def __init__(self):
        self.frames = []
        self.resets = self.flushes = 0
        self.fail = False

    def AcceptWaveform(self, pcm):
        self.frames.append(pcm)
        if self.fail:
            raise RuntimeError("PRIVATE NATIVE FAILURE")
        return False

    def PartialResult(self):
        return '{"partial":"PRIVATE PREPARATION WORDS"}'

    def FinalResult(self):
        self.flushes += 1
        return '{"text":"PRIVATE PREPARATION WORDS"}'

    def Reset(self):
        self.resets += 1


class RecognitionPreparationTests(unittest.TestCase):
    setUp = fixtures.VoiceAnalysisTests.setUp
    lab = fixtures.VoiceAnalysisTests.lab
    send = fixtures.VoiceAnalysisTests.send
    audio = fixtures.VoiceAnalysisTests.audio
    until = fixtures.VoiceAnalysisTests.until

    def recognizer(self):
        native = NativeFixture()
        with patch.dict(sys.modules, {"vosk": SimpleNamespace(KaldiRecognizer=lambda *_: native)}):
            recognizer = OfflineRecognizer(object())
        return recognizer, native

    def test_preparation_uses_only_bounded_zero_pcm_and_clears_output_and_capture_timing(self):
        recognizer, native = self.recognizer()
        self.assertIsNone(recognizer.prepare())
        self.assertEqual(native.frames, [bytes(3200)] * 10)
        self.assertEqual(native.flushes, 1)
        self.assertEqual(native.resets, 2)
        self.assertEqual(recognizer.timing(), {"asr_feed_ms": 0, "asr_feed_calls": 0, "asr_flush_ms": 0})

    def test_preparation_deadline_stops_between_calls_and_always_resets(self):
        recognizer, native = self.recognizer()
        with patch("imperium.pilot.local_voice.time.monotonic", side_effect=[0, 0, 5.1]):
            with self.assertRaisesRegex(ValueError, "local-voice-recognition-prepare"):
                recognizer.prepare()
        self.assertEqual(native.frames, [bytes(3200)])
        self.assertEqual(native.flushes, 0)
        self.assertEqual(native.resets, 1)
        self.assertEqual(recognizer.timing()["asr_feed_calls"], 0)

    def test_native_preparation_error_still_resets_private_partial_state(self):
        recognizer, native = self.recognizer()
        native.fail = True
        with self.assertRaises(RuntimeError):
            recognizer.prepare()
        self.assertEqual(native.resets, 1)
        self.assertEqual(recognizer.timing()["asr_feed_calls"], 0)

    def test_stop_text_and_settings_work_while_preparing_and_early_audio_cannot_queue(self):
        entered, release = threading.Event(), threading.Event()

        def prepare(_recognizer):
            entered.set()
            if not release.wait(3):
                raise RuntimeError("fixture preparation release missing")

        with patch.object(fixtures.Recognizer, "prepare", prepare, create=True), self.lab(None) as (lab, ws):
            try:
                self.assertTrue(entered.wait(1))
                ready = next(event for event in self.events if event["type"] == "ready")
                self.assertFalse(ready["asr"])
                self.assertEqual(ready["recognition"]["state"], "preparing")
                began = time.perf_counter()
                self.send(ws, {"type": "interrupt", "generation": 0, "heard": 0})
                interrupted = json.loads(ws.recv(timeout=0.3))
                self.stop_ack_ms = (time.perf_counter() - began) * 1000
                self.assertEqual(interrupted["type"], "interrupted")
                self.assertFalse(interrupted["external_work_cancelled"])
                self.send(ws, {"type": "voice-select", "voice_id": "fixture", "language": "en-US"})
                self.until(ws, "voice-selected")
                self.send(ws, {"type": "mic-start", "auto": False})
                self.assertEqual(self.until(ws, "capture-error")["code"], "capture-recognition-preparing")
                self.assertEqual(lab.recognition.snapshot()["offered"], 0)
                self.send(ws, {"type": "text", "text": "What time is it?"})
                self.assertIn("Central", self.until(ws, "reply")["text"])
                self.assertFalse(release.is_set())
            finally:
                release.set()
            ready = self.until(ws, "recognition-state")
            self.assertEqual(ready["state"], "ready")
            self.assertGreaterEqual(ready["elapsed_ms"], 0)
            self.send(ws, {"type": "mic-start", "auto": False})
            self.audio(ws, bytes(3200))
            self.until(ws, "transcript")
            self.send(ws, {"type": "mic-finish"})
            final = self.until(ws, "transcript")
            self.assertTrue(final["final"])
            self.assertEqual(final["text"], "hello")
        self.assertEqual(self.fixture_model.calls, [])

    def test_preparation_failure_is_sanitized_and_text_remains_usable(self):
        def prepare(_recognizer):
            raise RuntimeError("PRIVATE PREPARATION FAILURE")

        with patch.object(fixtures.Recognizer, "prepare", prepare, create=True), self.lab(None) as (lab, ws):
            ready = next(event for event in self.events if event["type"] == "ready")
            if ready["recognition"]["state"] == "preparing":
                self.assertEqual(self.until(ws, "recognition-state")["state"], "unavailable")
            else:
                self.assertEqual(ready["recognition"]["state"], "unavailable")
            self.assertTrue(lab.recognition.done.wait(1))
            self.assertNotIn("PRIVATE", json.dumps(lab.recognition.snapshot()))
            self.send(ws, {"type": "text", "text": "What time is it?"})
            self.assertIn("Central", self.until(ws, "reply")["text"])
        self.assertEqual(self.fixture_model.calls, [])

    def test_disconnect_during_preparation_does_not_allow_another_decoder(self):
        from websockets.exceptions import ConnectionClosed
        from websockets.sync.client import connect

        entered, release = threading.Event(), threading.Event()

        def prepare(_recognizer):
            entered.set()
            release.wait(3)

        with patch.object(fixtures.Recognizer, "prepare", prepare, create=True), self.lab(None) as (lab, ws):
            try:
                self.assertTrue(entered.wait(1))
                ws.close()
                deadline = time.monotonic() + 1
                while lab.connection is not None and time.monotonic() < deadline:
                    time.sleep(0.002)
                self.assertIsNone(lab.connection)
                self.assertFalse(lab.idle.is_set())
                with connect(f"ws://127.0.0.1:{lab.port}/session", origin=lab.origin, proxy=None) as other:
                    self.send(other, {"token": lab.token})
                    with self.assertRaises(ConnectionClosed):
                        other.recv(timeout=1)
                self.assertFalse(lab.recognition.done.is_set())
            finally:
                release.set()
            self.assertTrue(lab.idle.wait(2))
        self.assertEqual(self.store.history("owner"), [])

    def test_worker_prepares_once_before_any_capture_and_never_publishes_preparation_text(self):
        class Prepared(workers.Decoder):
            preparations = 0

            def prepare(self):
                self.preparations += 1
                return "PRIVATE DISCARDED PREPARATION OUTPUT"

        decoder = Prepared()
        worker = RecognitionWorker(decoder)
        self.addCleanup(worker.close)
        deadline = time.monotonic() + 1
        while worker.readiness()["state"] == "preparing" and time.monotonic() < deadline:
            time.sleep(0.002)
        self.assertEqual(worker.readiness()["state"], "ready")
        self.assertEqual(worker.drain(), [])
        worker.start("first", object())
        worker.cancel()
        worker.start("second", object())
        self.assertEqual(decoder.preparations, 1)
        self.assertEqual(worker.snapshot()["offered"], 0)

    def test_worker_rejects_early_start_without_accepting_pcm(self):
        entered, release = threading.Event(), threading.Event()

        class Prepared(workers.Decoder):
            def prepare(self):
                entered.set()
                release.wait(3)

        worker = RecognitionWorker(Prepared())
        try:
            self.assertTrue(entered.wait(1))
            with self.assertRaisesRegex(RecognitionError, "capture-recognition-preparing"):
                worker.start("capture", object())
            self.assertEqual(worker.snapshot()["queued"], 0)
            self.assertFalse(worker.close(timeout=0.01))
            self.assertEqual(worker.readiness()["state"], "unavailable")
        finally:
            release.set()
            self.assertTrue(worker.done.wait(1))
