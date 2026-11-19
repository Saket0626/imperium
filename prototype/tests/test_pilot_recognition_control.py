"""Actual loopback controls must not wait for a slow synthetic decoder."""

import json
from datetime import datetime, timezone
import threading
import time
import unittest
from unittest.mock import patch

from imperium.pilot.google import CAPABILITIES
import test_pilot_voice_analysis as fixtures


class RecognitionControlTests(unittest.TestCase):
    setUp = fixtures.VoiceAnalysisTests.setUp
    lab = fixtures.VoiceAnalysisTests.lab
    send = fixtures.VoiceAnalysisTests.send
    audio = fixtures.VoiceAnalysisTests.audio
    until = fixtures.VoiceAnalysisTests.until

    def test_stop_is_received_while_decoder_is_blocked_and_late_text_is_dropped(self):
        entered, release = threading.Event(), threading.Event()

        def blocked(_recognizer, _pcm):
            entered.set()
            if not release.wait(3):
                raise RuntimeError("fixture decoder not released")
            return True, "obsolete private fixture words"

        with self.lab(None) as (lab, ws), patch.object(fixtures.Recognizer, "feed", blocked):
            try:
                self.send(ws, {"type": "mic-start", "auto": True})
                self.audio(ws, bytes(3200))
                self.assertTrue(entered.wait(2))
                began = time.perf_counter()
                self.send(ws, {"type": "interrupt", "generation": 0, "heard": 0})
                interrupted = json.loads(ws.recv(timeout=0.3))
                self.stop_ack_ms = (time.perf_counter() - began) * 1000
                self.assertEqual(interrupted["type"], "interrupted")
                self.assertLess(time.perf_counter() - began, 0.3)
                self.assertFalse(interrupted["external_work_cancelled"])
                self.send(ws, {"type": "text", "text": "What time is it?"})
                reply = self.until(ws, "reply")
                self.assertIn("Central", reply["text"])
                self.assertFalse(release.is_set())
                self.assertEqual(lab.recognition.snapshot()["operation"], "feed")
            finally:
                release.set()
            self.assertFalse(any(e.get("text") == "obsolete private fixture words" for e in self.events))
            self.assertEqual(self.fixture_model.calls, [])

    def test_typed_input_alone_fences_inflight_audio(self):
        entered, release = threading.Event(), threading.Event()

        def blocked(_recognizer, _pcm):
            entered.set()
            release.wait(3)
            return True, "OBSOLETE AUDIO WORDS"

        with self.lab(None) as (lab, ws), patch.object(fixtures.Recognizer, "feed", blocked):
            try:
                self.send(ws, {"type": "mic-start", "auto": True})
                self.audio(ws, bytes(3200))
                self.assertTrue(entered.wait(1))
                self.send(ws, {"type": "text", "text": "What time is it?"})
                self.assertIn("Central", self.until(ws, "reply")["text"])
            finally:
                release.set()
            self.send(ws, {"type": "voice-select", "voice_id": "fixture", "language": "en-US"})
            self.until(ws, "voice-selected")
            self.assertFalse(any(e.get("text") == "OBSOLETE AUDIO WORDS" for e in self.events))
            self.assertFalse(any("OBSOLETE" in m["content"] for m in self.store.history("owner")))

    def test_stop_during_flush_drops_final_transcript_and_keeps_text_available(self):
        entered, release = threading.Event(), threading.Event()

        def blocked(_recognizer):
            entered.set()
            release.wait(3)
            return "LATE FINAL WORDS"

        with self.lab(None) as (lab, ws), patch.object(fixtures.Recognizer, "flush", blocked):
            try:
                self.send(ws, {"type": "mic-start", "auto": True})
                self.audio(ws, bytes(3200))
                self.until(ws, "transcript")
                self.send(ws, {"type": "mic-finish"})
                self.assertTrue(entered.wait(1))
                began = time.perf_counter()
                self.send(ws, {"type": "interrupt", "generation": 0, "heard": 0})
                self.assertEqual(json.loads(ws.recv(timeout=0.3))["type"], "interrupted")
                self.flush_stop_ack_ms = (time.perf_counter() - began) * 1000
                self.send(ws, {"type": "text", "text": "What time is it?"})
                self.assertIn("Central", self.until(ws, "reply")["text"])
                self.assertFalse(release.is_set())
                self.assertEqual(lab.recognition.snapshot()["operation"], "flush")
            finally:
                release.set()
            self.assertEqual(self.fixture_model.calls, [])

    def test_finish_intake_clock_is_not_rebased_after_slow_flush(self):
        now = [datetime(2026, 11, 19, 5, 59, 50, tzinfo=timezone.utc).timestamp()]
        self.store.clock = lambda: now[0]
        entered, release = threading.Event(), threading.Event()
        seen = []
        self.pilot.capabilities.update(CAPABILITIES)

        def observe(**context):
            seen.append(context["now"])
            return {
                "action": {
                    "name": "calendar.plan",
                    "arguments": {
                        "operation": "calendar.availability",
                        "day": {"kind": "tomorrow"},
                        "start_time": "09:00",
                        "end_time": "10:00",
                        "timezone": "America/Chicago",
                        "calendar_ids": ["primary"],
                    },
                },
                "reply": "",
            }, {}

        self.pilot.reasoner.respond = observe

        def blocked(_recognizer):
            entered.set()
            release.wait(3)
            return ""

        with (
            self.lab(None) as (_, ws),
            patch.object(fixtures.Recognizer, "flush", blocked),
            patch.object(
                fixtures.Recognizer, "text", "Check primary tomorrow from 9 AM to 10 AM, America/Chicago."
            ),
        ):
            try:
                self.send(ws, {"type": "mic-start", "auto": True})
                self.audio(ws, bytes(3200))
                self.until(ws, "transcript")
                self.send(ws, {"type": "mic-finish"})
                self.assertTrue(entered.wait(1))
                now[0] += 20
            finally:
                release.set()
            reply = self.until(ws, "reply")
        self.assertEqual(len(seen), 1)
        self.assertEqual(datetime.fromisoformat(seen[0].replace("Z", "+00:00")).timestamp(), now[0])
        task = self.store.task(reply["action_id"])
        self.assertEqual(task["args"]["arguments"]["time_min"], "2026-11-19T09:00:00-06:00")
        self.assertEqual(task["args"]["calendar_plan"]["anchor"], now[0] - 20)
        self.assertEqual(task["state"], "proposed")
        self.assertEqual(task["attempts"], 0)
        self.assertTrue(task["args"]["approval_required"])

    def test_stale_queued_frame_reports_failure_without_history_or_model(self):
        entered, release = threading.Event(), threading.Event()

        def blocked(_recognizer, _pcm):
            entered.set()
            release.wait(3)
            return True, "STALE PRIVATE WORDS"

        with self.lab(None) as (lab, ws), patch.object(fixtures.Recognizer, "feed", blocked):
            try:
                clock = [time.monotonic()]
                lab.clock = lambda: clock[0]
                self.send(ws, {"type": "mic-start", "auto": True})
                self.audio(ws, bytes(3200))
                self.assertTrue(entered.wait(1))
                self.audio(ws, bytes(3200))
                deadline = time.monotonic() + 1
                while lab.recognition.snapshot()["offered"] < 2 and time.monotonic() < deadline:
                    time.sleep(0.002)
                self.assertEqual(lab.recognition.snapshot()["offered"], 2)
                clock[0] += 1.1
            finally:
                release.set()
            error = self.until(ws, "capture-error")
            self.assertEqual(error["code"], "capture-recognition-stale")
            self.assertEqual(lab.recognition_stats["failure"], "capture-recognition-stale")
            self.assertGreater(lab.recognition_stats["last_frame_age_ms"], 1000)
            self.assertIsNone(lab.capture_stats["failure"])
            self.assertEqual(lab.capture_stats["received"], 2)
        failure = lab.last_capture_failure
        self.assertEqual(failure["code"], "capture-recognition-stale")
        self.assertEqual(failure["ingress"]["received"], 2)
        self.assertGreater(failure["recognition"]["last_feed_queue_wait_ms"], 1000)
        self.assertNotIn("STALE PRIVATE WORDS", json.dumps(failure))
        self.assertEqual(self.fixture_model.calls, [])
        self.assertEqual(self.store.history("owner"), [])

    def test_context_change_discards_queued_audio_without_private_history(self):
        entered, release = threading.Event(), threading.Event()

        def blocked(_recognizer, _pcm):
            entered.set()
            release.wait(3)
            return True, "PRIVATE OLD CONTEXT WORDS"

        with self.lab(None) as (_, ws), patch.object(fixtures.Recognizer, "feed", blocked):
            try:
                self.send(ws, {"type": "mic-start", "auto": True})
                self.audio(ws, bytes(3200))
                self.assertTrue(entered.wait(1))
                self.assertEqual(self.store.receive("owner", "switch", "Company on personal"), "accepted")
                self.until(ws, "context-changed")
            finally:
                release.set()
            self.send(ws, {"type": "voice-select", "voice_id": "fixture", "language": "en-US"})
            self.until(ws, "voice-selected")
        self.assertEqual(self.fixture_model.calls, [])
        self.assertFalse(any("PRIVATE OLD" in m["content"] for m in self.store.history("owner")))

    def test_busy_reconnect_does_not_claim_old_decoder_is_idle(self):
        from websockets.exceptions import ConnectionClosed
        from websockets.sync.client import connect

        entered, release = threading.Event(), threading.Event()

        def blocked(_recognizer, _pcm):
            entered.set()
            release.wait(3)
            return True, "LATE OLD SESSION WORDS"

        with self.lab(None) as (lab, ws), patch.object(fixtures.Recognizer, "feed", blocked):
            try:
                self.send(ws, {"type": "mic-start", "auto": True})
                self.audio(ws, bytes(3200))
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
                self.assertFalse(lab.idle.is_set())
                self.assertFalse(lab.recognition.done.is_set())
            finally:
                release.set()
            self.assertTrue(lab.idle.wait(2))
