"""Startup deadlines and native constructor cancellation; no acoustic/user data."""

from contextlib import contextmanager
import json
import sys
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from websockets.exceptions import ConnectionClosed
from websockets.sync.client import connect
from websockets.sync.server import serve

from imperium.pilot.local_voice import BrowserVoiceLab, OfflineRecognizer
from imperium.pilot.recognition import RecognitionError, RecognitionWorker
from test_pilot_recognition_preparation import NativeFixture
from test_pilot_recognition_worker import Decoder
import test_pilot_voice_analysis as fixtures


class RecognitionStartupBudgetTests(unittest.TestCase):
    def recognizer(self):
        native = NativeFixture()
        with patch.dict(sys.modules, {"vosk": SimpleNamespace(KaldiRecognizer=lambda *_: native)}):
            return OfflineRecognizer(object()), native

    def test_native_controlled_wall_slack_keeps_fixed_pcm_volume_and_no_private_output(self):
        recognizer, native = self.recognizer()
        # Simulated scheduling stall exceeds historical wall limit without
        # consuming native CPU. Exact silence/flush/reset work is unchanged.
        with patch("imperium.pilot.local_voice.time.monotonic", return_value=5.25):
            self.assertIsNone(recognizer.prepare_controlled(lambda: False, 20))
        self.assertEqual(native.frames, [bytes(3200)] * 10)
        self.assertEqual(native.flushes, 1)
        self.assertEqual(native.resets, 2)
        self.assertEqual(recognizer.word_confidences, ())
        self.assertEqual(recognizer.timing(), {"asr_feed_ms": 0, "asr_feed_calls": 0, "asr_flush_ms": 0})

    def test_controlled_cpu_budget_and_cancel_stop_between_native_calls(self):
        recognizer, native = self.recognizer()
        with (
            patch("imperium.pilot.local_voice.time.monotonic", return_value=1),
            patch("imperium.pilot.local_voice.time.thread_time", side_effect=[0, 0, 5.01]),
            self.assertRaisesRegex(RecognitionError, "capture-recognition-prepare-cpu-budget"),
        ):
            recognizer.prepare_controlled(lambda: False, 20)
        self.assertEqual(native.frames, [bytes(3200)])
        self.assertEqual(native.flushes, 0)
        self.assertEqual(native.resets, 1)
        self.assertEqual(recognizer.timing()["asr_feed_calls"], 0)

        recognizer, native = self.recognizer()
        stops = iter((False, True))
        with self.assertRaisesRegex(RecognitionError, "capture-recognition-prepare-cancelled"):
            recognizer.prepare_controlled(lambda: next(stops), time.monotonic() + 5)
        self.assertEqual(native.frames, [bytes(3200)])
        self.assertEqual(native.flushes, 0)
        self.assertEqual(native.resets, 1)

    def test_host_deadline_is_terminal_while_native_constructor_still_blocked(self):
        entered, release = threading.Event(), threading.Event()
        decoder = Decoder()
        preparation_called = threading.Event()
        decoder.prepare = preparation_called.set

        def factory():
            entered.set()
            release.wait(3)
            return decoder

        worker = RecognitionWorker(decoder_factory=factory, preparation_timeout=0.5)
        try:
            self.assertTrue(entered.wait(1))
            self.assertEqual(worker.readiness(), {"state": "preparing", "elapsed_ms": None, "reason": None})
            deadline = time.monotonic() + 1
            while worker.readiness()["state"] == "preparing" and time.monotonic() < deadline:
                time.sleep(0.005)
            terminal = worker.readiness()
            self.assertEqual(terminal["state"], "unavailable")
            self.assertEqual(terminal["reason"], "deadline")
            self.assertGreaterEqual(terminal["elapsed_ms"], 490)
            self.assertFalse(worker.done.is_set())
            with self.assertRaisesRegex(RecognitionError, "capture-recognition-unavailable"):
                worker.start("new", object())
            self.assertEqual(worker.snapshot()["offered"], 0)
            self.assertEqual(worker.drain(), [])
        finally:
            release.set()
            self.assertTrue(worker.done.wait(1))
        self.assertFalse(preparation_called.is_set())
        self.assertEqual(worker.readiness(), terminal)
        self.assertGreaterEqual(worker.snapshot()["preparation_worker_ms"], 0)

    def test_close_during_constructor_has_bounded_ack_and_never_prepares_late_decoder(self):
        entered, release = threading.Event(), threading.Event()
        decoder = Decoder()
        preparation_called = threading.Event()
        decoder.prepare = preparation_called.set

        def factory():
            entered.set()
            release.wait(3)
            return decoder

        worker = RecognitionWorker(decoder_factory=factory)
        try:
            self.assertTrue(entered.wait(1))
            self.assertFalse(worker.close(timeout=0.01))
            terminal = worker.readiness()
            self.assertEqual(terminal["state"], "unavailable")
            self.assertEqual(terminal["reason"], "cancelled")
            self.assertIsNotNone(terminal["elapsed_ms"])
            self.assertFalse(worker.done.is_set())
        finally:
            release.set()
            self.assertTrue(worker.done.wait(1))
        self.assertFalse(preparation_called.is_set())
        self.assertEqual(worker.readiness(), terminal)

    def test_factory_failure_report_is_atomic_and_redacted(self):
        def factory():
            raise RuntimeError("PRIVATE NATIVE DETAILS")

        worker = RecognitionWorker(decoder_factory=factory)
        self.assertTrue(worker.done.wait(1))
        terminal = worker.readiness()
        self.assertEqual(terminal["state"], "unavailable")
        self.assertEqual(terminal["reason"], "native-error")
        self.assertGreaterEqual(terminal["elapsed_ms"], 0)
        self.assertNotIn("PRIVATE", json.dumps(worker.snapshot()))


class BrowserNativeStartupTests(unittest.TestCase):
    setUp = fixtures.VoiceAnalysisTests.setUp
    send = fixtures.VoiceAnalysisTests.send
    until = fixtures.VoiceAnalysisTests.until

    @contextmanager
    def room(self, constructor):
        lab = BrowserVoiceLab(self.pilot, "owner", port=0, lifetime=30, model=object())
        with (
            patch.dict(sys.modules, {"vosk": SimpleNamespace(KaldiRecognizer=constructor)}),
            serve(lab.handle, "127.0.0.1", 0, process_request=lab.request, close_timeout=0.2) as server,
        ):
            lab.port = server.socket.getsockname()[1]
            lab.origin = f"http://127.0.0.1:{lab.port}"
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with connect(f"ws://127.0.0.1:{lab.port}/session", origin=lab.origin, proxy=None) as ws:
                    self.send(ws, {"token": lab.token})
                    ready = self.until(ws, "ready")
                    yield lab, ws, ready
            finally:
                server.shutdown()
                thread.join(3)
                self.assertTrue(lab.idle.wait(3))

    def test_blocked_native_constructor_does_not_hold_browser_controls_or_allow_second_decoder(self):
        entered, release = threading.Event(), threading.Event()
        native = NativeFixture()

        def constructor(*_):
            entered.set()
            release.wait(5)
            return native

        with self.room(constructor) as (lab, ws, ready):
            try:
                self.assertTrue(entered.wait(1))
                self.assertEqual(ready["recognition"]["state"], "preparing")
                self.send(ws, {"type": "text", "text": "What time is it?"})
                self.assertIn("Central", self.until(ws, "reply")["text"])
                self.send(ws, {"type": "mic-start", "auto": False})
                self.assertEqual(self.until(ws, "capture-error")["code"], "capture-recognition-preparing")
                self.assertEqual(native.frames, [])
                ws.close()
                deadline = time.monotonic() + 1
                while lab.connection is not None and time.monotonic() < deadline:
                    time.sleep(0.005)
                self.assertIsNone(lab.connection)
                self.assertFalse(lab.idle.is_set())
                with connect(f"ws://127.0.0.1:{lab.port}/session", origin=lab.origin, proxy=None) as other:
                    self.send(other, {"token": lab.token})
                    with self.assertRaises(ConnectionClosed):
                        other.recv(timeout=1)
                self.assertEqual(lab.recognition.readiness()["reason"], "cancelled")
            finally:
                release.set()
            self.assertTrue(lab.idle.wait(2))
            self.assertEqual(native.frames, [])
            self.assertIsNone(lab.recognition.decoder)
        self.assertEqual(self.fixture_model.calls, [])

    def test_native_constructor_exception_keeps_authenticated_text_and_no_leak(self):
        def constructor(*_):
            raise RuntimeError("PRIVATE PATH OR NATIVE DETAILS")

        with self.room(constructor) as (lab, ws, ready):
            result = ready["recognition"]
            if result["state"] == "preparing":
                result = self.until(ws, "recognition-state")
            self.assertEqual(result["state"], "unavailable")
            self.assertEqual(result["reason"], "native-error")
            self.assertIsNotNone(result["elapsed_ms"])
            self.assertNotIn("PRIVATE", json.dumps(result))
            self.send(ws, {"type": "text", "text": "What time is it?"})
            self.assertIn("Central", self.until(ws, "reply")["text"])
            self.assertTrue(lab.recognition.done.wait(1))
        self.assertEqual(self.fixture_model.calls, [])
