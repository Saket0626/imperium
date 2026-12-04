"""Actual local voice WebSocket + shared Store + real expression-parser fixtures."""

from contextlib import contextmanager
import json
from pathlib import Path
import socket
import secrets
import sqlite3
from tempfile import TemporaryDirectory
import threading
import time
import unittest
from unittest.mock import patch

from imperium.pilot.engine import Pilot
from imperium.pilot.local_voice import BrowserVoiceLab, LocalVoiceSession
from imperium.pilot.store import Store
from imperium.pilot.audio import PcmFrame, TurnBinding
from imperium.pilot.expression import AnalysisPermit, ExpressionSidecar, HumeExpression
from imperium.pilot.profiles import validate_communication
from imperium.pilot.voice_analysis import CaptureAnalysis, FixtureTransport
from imperium.pilot.voice_capture import packet


class Recognizer:
    text = "hello"

    def __init__(self, model):
        self.reset()

    def reset(self):
        self.frames = 0

    def feed(self, pcm):
        self.frames += 1
        return True, self.text if self.frames == 1 else ""

    def flush(self):
        return ""


class ConversationFixture:
    """Explicit synthetic reasoner; greetings now use the real reasoning path."""

    def __init__(self):
        self.calls = []

    def respond(self, **context):
        text = context["history"][-1]["content"]
        self.calls.append(text)
        return {"action": None, "reply": "Fixture reply for: " + text}, {"total_tokens": 0}


class VoiceAnalysisTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = Store(Path(temp.name) / "pilot.sqlite3")
        self.store.register("owner", "+13125550101", "+13125550102", "AC" + "1" * 32, "America/Chicago")
        self.store.set_provisioned("owner", verified=True)
        with self.store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
        self.fixture_model = ConversationFixture()
        self.pilot = Pilot(self.store, reasoner=self.fixture_model, sms_adapter=None, daily_model_calls=100)
        self.events = []

    def preferences(self, *, enabled=True, speed=None):
        prefs = {"communication": {"analysis": {"enabled": enabled, "provider": "hume-expression"}}}
        if speed is not None:
            prefs["communication"]["voice"] = {"speed": speed}
        with self.store.db() as db:
            db.execute("UPDATE accounts SET preferences=? WHERE id='owner'", (json.dumps(prefs),))

    def test_retiring_an_old_capture_preserves_the_new_binding(self):
        session = LocalVoiceSession(self.pilot, "owner")
        self.addCleanup(session.close)
        capture = CaptureAnalysis(session, session.analysis_preferences)
        old = capture.start(None)
        new = capture.start(None)
        capture.invalidate(old)
        self.assertFalse(capture.current(old))
        self.assertTrue(capture.current(new))
        capture.invalidate(new)
        self.assertFalse(capture.current(new))

    @contextmanager
    def lab(self, mode="confusion", activity_factory=None, *, clock=None):
        from websockets.sync.client import connect
        from websockets.sync.server import serve

        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        lab = BrowserVoiceLab(
            self.pilot,
            "owner",
            port=port,
            lifetime=30,
            model=object(),
            analysis_fixture=mode,
            activity_factory=activity_factory,
            **({"clock": clock} if clock is not None else {}),
        )
        with (
            patch("imperium.pilot.local_voice.OfflineRecognizer", Recognizer),
            serve(
                lab.handle,
                "127.0.0.1",
                port,
                process_request=lab.request,
                close_timeout=0.2,
                max_size=16384,
                max_queue=8,
            ) as server,
        ):
            thread = threading.Thread(target=server.serve_forever)
            thread.start()
            try:
                with connect(f"ws://127.0.0.1:{port}/session", origin=lab.origin, proxy=None) as ws:
                    self.send(ws, {"token": lab.token})
                    self.assertEqual(self.until(ws, "ready")["external_execution"], False)
                    yield lab, ws
            finally:
                server.shutdown()
                thread.join(3)
                self.assertTrue(lab.idle.wait(3))
                self.assertTrue(lab.analysis.last_cleanup)

    def send(self, ws, value):
        if value.get("type") == "mic-start":
            self.capture_id = secrets.token_hex(12)
            self.sequence = 0
            self.position = 0
            value = {**value, "capture": self.capture_id, "format": "pcm16"}
        if value.get("type") == "mic-finish":
            value = {"capture": self.capture_id, **value}
        ws.send(json.dumps(value))

    def audio(self, ws, data):
        ws.send(packet(self.capture_id, self.sequence, self.position, data))
        self.sequence += 1
        self.position += len(data) // 2

    def until(self, ws, kind, *, timeout=3):
        for _ in range(30):
            try:
                event = json.loads(ws.recv(timeout=timeout))
            except TimeoutError as error:
                recent = [(event["type"], event.get("code")) for event in self.events[-8:]]
                raise AssertionError(f"Missing {kind}; recent event types/codes: {recent}") from error
            self.events.append(event)
            if event["type"] == kind:
                return event
        self.fail("missing event " + kind)

    def capture(self, lab, ws, *, auto=True):
        self.send(ws, {"type": "mic-start", "auto": auto})
        if lab.analysis_fixture:
            self.until(ws, "capture")
        # Same 100-ms s16le frames as the browser worklet, paced in real time.
        # Analysis responses must not become capture backpressure. Waiting for
        # each cadence adds round-trip/Store time to every sample interval and
        # eventually (correctly) trips the production stale-frame fence.
        started = time.monotonic()
        for i in range(4):
            remaining = started + i * 0.1 - time.monotonic()
            if remaining > 0:
                time.sleep(remaining)
            self.audio(ws, bytes(3200))
        if lab.analysis_fixture:
            for _ in range(4):
                self.until(ws, "cadence")
        self.send(ws, {"type": "mic-finish"})
        return lab.analysis.binding

    def assert_no_effects_or_scores(self):
        with self.store.db() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM tasks").fetchone()[0], 0)
            self.assertEqual(
                db.execute(
                    "SELECT COUNT(*) FROM usage WHERE provider NOT IN ('reasoning','reasoning-tokens')"
                ).fetchone()[0],
                0,
            )
            dump = "\n".join(db.iterdump())
        for marker in (
            "hesitation",
            "confusion",
            "multiple speakers",
            "expressions",
            "voice_attributes",
            "probability",
            "unverified-input",
        ):
            self.assertNotIn(marker, dump)

    def test_default_no_factory_cannot_open_live_transport_even_with_preference(self):
        self.preferences()
        with patch("imperium.pilot.expression.HumeSocket.open") as network, self.lab(None) as (lab, ws):
            self.capture(lab, ws)
            reply = self.until(ws, "reply")
            self.assertEqual(reply["delivery"], {"extra_silence_ms": 0, "speed_factor": 1.0})
            self.assertEqual(reply["analysis"]["mode"], "off")
            network.assert_not_called()
        self.assert_no_effects_or_scores()

    def test_opt_in_same_text_and_voice_only_ephemeral_rate_changes(self):
        self.preferences(enabled=False)
        with self.lab() as (lab, ws):
            self.capture(lab, ws)
            baseline = self.until(ws, "reply")
            self.assertEqual(baseline["analysis"]["sidecar"]["sent"], 0)
            self.assertEqual(baseline["delivery"]["speed_factor"], 1)
        self.preferences()
        with self.lab() as (lab, ws):
            self.capture(lab, ws)
            adjusted = self.until(ws, "reply")
            self.assertEqual(adjusted["delivery"]["speed_factor"], 0.9)
            self.assertEqual(adjusted["text"], baseline["text"])
            self.assertEqual(adjusted["voice"], baseline["voice"])
            self.assertIsNone(adjusted["action_id"])
            self.send(
                ws,
                {
                    "type": "played",
                    "generation": adjusted["generation"],
                    "heard": len(adjusted["text"]),
                    "complete": True,
                },
            )
        self.assertEqual(self.store.history("owner")[-1]["content"], adjusted["text"])
        self.assertNotIn(
            "speed", self.store.account("owner")["preferences"]["communication"].get("voice", {})
        )
        self.assert_no_effects_or_scores()

    def test_explicit_speed_wins_including_explicit_normal(self):
        for speed in (1.0, 0.8):
            with self.subTest(speed=speed):
                self.preferences(speed=speed)
                with self.lab() as (lab, ws):
                    self.capture(lab, ws)
                    reply = self.until(ws, "reply")
                    self.assertEqual(reply["delivery"]["speed_factor"], 1)
                    self.assertEqual(reply["voice"]["speed"], speed)

    def test_hesitation_only_extends_current_capture_silence(self):
        self.preferences()
        with self.lab("hesitation") as (lab, ws):
            binding = self.capture(lab, ws)
            reply = self.until(ws, "reply")
            cues = [e for e in self.events if e["type"] == "cadence"]
            self.assertTrue(any(e["extra_silence_ms"] == 200 for e in cues))
            self.assertTrue(all(e["capture"] == binding.turn for e in cues))
            self.assertEqual(reply["delivery"]["speed_factor"], 1)
            self.assertNotIn("simplify", reply["delivery"])
        self.assert_no_effects_or_scores()

    def test_loss_throttle_and_lag_never_delay_or_invent_completion(self):
        self.preferences()
        for mode in ("loss", "throttle", "lag"):
            with self.subTest(mode=mode), self.lab(mode) as (lab, ws):
                self.capture(lab, ws)
                started = time.monotonic()
                reply = self.until(ws, "reply")
                self.assertLess(time.monotonic() - started, 1.5)
                self.assertEqual(reply["delivery"], {"extra_silence_ms": 0, "speed_factor": 1.0})
                self.assertIsNone(reply["action_id"])
                if mode != "lag":
                    self.assertEqual(reply["analysis"]["sidecar"]["status"], "unavailable")
        self.assert_no_effects_or_scores()

    def test_overlap_fixture_keeps_current_capture_and_reply_neutral(self):
        self.preferences()
        with self.lab("overlap") as (lab, ws):
            self.capture(lab, ws)
            reply = self.until(ws, "reply")
            self.assertGreater(reply["analysis"]["sidecar"]["measurements"], 0)
            self.assertEqual(reply["delivery"], {"extra_silence_ms": 0, "speed_factor": 1.0})
            cues = [event for event in self.events if event["type"] == "cadence"]
            self.assertTrue(cues)
            self.assertTrue(all(event["extra_silence_ms"] == 0 for event in cues))
            self.assertIsNone(reply["action_id"])
        self.assert_no_effects_or_scores()

    def test_shared_room_transcription_does_not_open_expression_transport(self):
        self.preferences()
        self.assertEqual(self.store.receive("owner", "crew", "Company on drycrew"), "accepted")
        with self.lab() as (lab, ws):
            self.send(ws, {"type": "mic-start", "auto": True})
            capture = self.until(ws, "capture")
            self.audio(ws, bytes(3200))
            self.assertEqual(self.until(ws, "transcript")["text"], "hello")
            self.send(ws, {"type": "mic-finish"})
            final = self.until(ws, "transcript")
            self.assertTrue(final["final"] and final["review_required"])
            self.assertIsNone(lab.session.event_id)
            self.assertIsNone(capture["analysis"]["sidecar"])
            self.assertIsNone(lab.analysis.sidecar)
            self.assertIsNone(lab.session.analysis_preferences())
            cues = [event for event in self.events if event["type"] == "cadence"]
            self.assertTrue(
                all(event["speed_factor"] == 1 and not event["extra_silence_ms"] for event in cues)
            )

    def test_analysis_worker_rechecks_room_and_mute_without_waiting_for_browser(self):
        self.preferences()
        session = LocalVoiceSession(self.pilot, "owner")
        self.addCleanup(session.close)
        self.assertIsNotNone(session.analysis_preferences())
        for event, command, available in (
            ("crew", "Company on drycrew", False),
            ("private", "Company on personal", True),
            ("mute", "Priority mute", False),
            ("resume", "Resume company", True),
        ):
            self.assertEqual(self.store.receive("owner", event, command), "accepted")
            self.assertEqual(session.analysis_preferences() is not None, available)

    def test_cached_cadence_is_neutral_after_context_change_while_reader_is_held(self):
        self.preferences()
        session = LocalVoiceSession(self.pilot, "owner")
        self.addCleanup(session.close)
        armed, entered, release = threading.Event(), threading.Event(), threading.Event()

        def preferences(**kwargs):
            if armed.is_set():
                entered.set()
                release.wait(3)
            return session.analysis_preferences(**kwargs)

        analysis = CaptureAnalysis(session, preferences, fixture="confusion")
        self.addCleanup(analysis.close)
        self.addCleanup(release.set)
        settings = validate_communication(self.store.account("owner")["preferences"]["communication"])
        binding = analysis.start(settings, context=session.context_generation())
        analysis.offer(bytes(3200), communication=settings)
        deadline = time.monotonic() + 1
        while not analysis.sidecar.snapshot()["measurements"] and time.monotonic() < deadline:
            time.sleep(0.005)
        self.assertEqual(analysis.delivery(binding, settings)["speed_factor"], 0.9)
        armed.set()
        self.assertTrue(entered.wait(0.5))
        self.assertEqual(self.store.receive("owner", "other-context", "Company on personal"), "accepted")
        self.assertEqual(analysis.delivery(binding, settings), {"extra_silence_ms": 0, "speed_factor": 1.0})
        self.assertFalse(release.is_set())
        self.assertEqual(analysis.sidecar.snapshot()["retired_by"], "invalidated")

    def test_busy_cadence_context_discards_cue_and_accepts_a_fresh_measurement(self):
        self.preferences()
        session = LocalVoiceSession(self.pilot, "owner")
        self.addCleanup(session.close)
        analysis = CaptureAnalysis(session, session.analysis_preferences, fixture="confusion")
        self.addCleanup(analysis.close)
        settings = validate_communication(self.store.account("owner")["preferences"]["communication"])
        binding = analysis.start(settings, context=session.context_generation())
        sidecar = analysis.sidecar
        normal = {"extra_silence_ms": 0, "speed_factor": 1.0}
        read_db = self.store.read_db

        def offer_and_wait(count):
            analysis.offer(bytes(3200), communication=settings)
            deadline = time.monotonic() + 1
            while sidecar.snapshot()["measurements"] < count and time.monotonic() < deadline:
                time.sleep(0.005)
            self.assertEqual(sidecar.snapshot()["measurements"], count)

        def fail_context_read(code):
            def read(**kwargs):
                if kwargs == {"timeout": 0, "snapshot": False}:
                    error = sqlite3.OperationalError("fixture context read failure")
                    error.sqlite_errorcode = code
                    raise error
                return read_db(**kwargs)

            return patch.object(self.store, "read_db", read)

        offer_and_wait(1)
        self.assertEqual(analysis.delivery(binding, settings)["speed_factor"], 0.9)
        with fail_context_read(sqlite3.SQLITE_BUSY_RECOVERY):
            self.assertEqual(analysis.delivery(binding, settings), normal)
        self.assertIsNone(sidecar.snapshot()["retired_by"])
        self.assertEqual(analysis.delivery(binding, settings), normal)
        offer_and_wait(2)
        self.assertEqual(analysis.delivery(binding, settings)["speed_factor"], 0.9)
        with fail_context_read(sqlite3.SQLITE_CORRUPT):
            self.assertEqual(analysis.delivery(binding, settings), normal)
        self.assertEqual(sidecar.snapshot()["retired_by"], "invalidated")
        self.assertEqual(analysis.delivery(binding, settings), normal)
        self.assert_no_effects_or_scores()

    def test_asr_segment_does_not_cut_off_a_sentence_before_patience_finish(self):
        self.preferences()
        with self.lab() as (lab, ws):
            self.send(ws, {"type": "mic-start", "auto": True})
            self.until(ws, "capture")
            self.audio(ws, bytes(3200))
            self.assertEqual(self.until(ws, "transcript")["text"], "hello")
            with self.assertRaises(TimeoutError):
                ws.recv(timeout=0.15)
            self.assertIsNone(lab.session.event_id)
            self.send(ws, {"type": "mic-finish"})
            self.assertEqual(self.until(ws, "reply")["type"], "reply")

    def test_interrupt_retires_capture_and_late_frames_cannot_reach_next_turn(self):
        self.preferences()
        with self.lab() as (lab, ws):
            self.send(ws, {"type": "mic-start", "auto": True})
            self.until(ws, "capture")
            old = lab.analysis.binding
            self.audio(ws, bytes(3200))
            self.until(ws, "transcript")
            self.send(ws, {"type": "interrupt", "generation": 0, "heard": 0})
            self.until(ws, "interrupted")
            self.assertFalse(lab.analysis.current(old))
            self.assertFalse(lab.analysis.sidecar.provider.authorized(old))
            self.audio(ws, bytes(3200))
            self.send(ws, {"type": "text", "text": "hello"})
            reply = self.until(ws, "reply")
            self.assertNotIn("delivery", reply)
            self.assertEqual(len([e for e in self.events if e["type"] == "turn"]), 1)

    def test_manual_transcript_edit_drops_original_audio_observation(self):
        self.preferences()
        for text, expected in (("hello", True), ("hi", False)):
            with self.subTest(text=text), self.lab() as (lab, ws):
                self.capture(lab, ws, auto=False)
                self.until(ws, "transcript")
                self.send(ws, {"type": "text", "text": text, "request": "a" * 24, "review": self.capture_id})
                reply = self.until(ws, "reply")
                self.assertEqual("delivery" in reply, expected)

    def test_opt_out_during_capture_prevents_further_media_and_adaptation(self):
        self.preferences()
        with self.lab() as (lab, ws):
            self.send(ws, {"type": "mic-start", "auto": True})
            self.until(ws, "capture")
            self.audio(ws, bytes(3200))
            self.until(ws, "transcript")
            self.preferences(enabled=False)
            time.sleep(0.1)
            sent = lab.analysis.sidecar.snapshot()["sent"]
            self.audio(ws, bytes(3200))
            self.until(ws, "cadence")
            self.send(ws, {"type": "mic-finish"})
            reply = self.until(ws, "reply")
            self.assertEqual(lab.analysis.sidecar.snapshot()["sent"], sent)
            self.assertEqual(reply["delivery"]["speed_factor"], 1)

    def test_slow_analysis_preferences_do_not_hold_audio_or_reply_after_opt_out(self):
        self.preferences()
        original = LocalVoiceSession.analysis_preferences
        block, worker_waiting, voice_waiting, release = (threading.Event() for _ in range(4))

        def delayed_preferences(session, **kwargs):
            if block.is_set():
                waiting = (
                    worker_waiting if threading.current_thread().name == "vance-expression" else voice_waiting
                )
                waiting.set()
                release.wait(3)
            return original(session, **kwargs)

        with (
            patch.object(LocalVoiceSession, "analysis_preferences", delayed_preferences),
            self.lab("hesitation") as (lab, ws),
        ):
            try:
                self.send(ws, {"type": "mic-start", "auto": True})
                self.until(ws, "capture")
                self.audio(ws, bytes(3200))
                self.until(ws, "transcript")
                deadline = time.monotonic() + 1
                while not lab.analysis.sidecar.snapshot()["measurements"] and time.monotonic() < deadline:
                    time.sleep(0.005)
                self.assertEqual(lab.analysis.sidecar.snapshot()["measurements"], 1)
                block.set()
                self.assertTrue(worker_waiting.wait(0.8))
                self.preferences(enabled=False)
                self.audio(ws, bytes(3200))
                self.send(ws, {"type": "mic-finish"})
                reply = None
                while reply is None:
                    try:
                        event = json.loads(ws.recv(timeout=0.8))
                    except TimeoutError:
                        self.fail("No voice reply while the analysis preference worker was held")
                    if event["type"] == "cadence":
                        self.assertEqual(event["extra_silence_ms"], 0)
                    if event["type"] == "reply":
                        reply = event
                self.assertFalse(voice_waiting.is_set())
                self.assertEqual(reply["delivery"], {"extra_silence_ms": 0, "speed_factor": 1.0})
                self.assertEqual(lab.analysis.sidecar.snapshot()["sent"], 1)
            finally:
                release.set()
        self.assert_no_effects_or_scores()

    def test_slow_initial_analysis_check_does_not_hold_the_first_voice_capture(self):
        self.preferences()
        original = LocalVoiceSession.analysis_preferences
        waiting, release = threading.Event(), threading.Event()

        def delayed_preferences(session, **kwargs):
            waiting.set()
            release.wait(3)
            return original(session, **kwargs)

        with (
            patch.object(LocalVoiceSession, "analysis_preferences", delayed_preferences),
            patch.object(FixtureTransport, "open") as provider_open,
            self.lab() as (lab, ws),
        ):
            try:
                self.send(ws, {"type": "mic-start", "auto": True})
                self.until(ws, "capture", timeout=0.8)
                self.assertTrue(waiting.wait(0.8))
                self.audio(ws, bytes(3200))
                self.assertEqual(self.until(ws, "transcript", timeout=0.8)["text"], "hello")
                self.send(ws, {"type": "mic-finish"})
                reply = self.until(ws, "reply", timeout=0.8)
                self.assertEqual(reply["delivery"], {"extra_silence_ms": 0, "speed_factor": 1.0})
                self.assertEqual(lab.analysis.sidecar.snapshot()["sent"], 0)
            finally:
                release.set()
        provider_open.assert_not_called()
        self.assert_no_effects_or_scores()

    def test_invalid_audio_frame_closes_without_model_or_external_effect(self):
        self.preferences()
        with self.lab() as (lab, ws):
            self.send(ws, {"type": "mic-start", "auto": True})
            self.until(ws, "capture")
            self.audio(ws, bytes(3199))
            self.assertEqual(self.until(ws, "capture-error")["code"], "capture-packet-size")
            self.send(ws, {"type": "text", "text": "hello"})
            self.assertEqual(self.until(ws, "reply")["type"], "reply")
        self.assert_no_effects_or_scores()

    def test_normal_command_opt_in_allows_adaptation_but_explicit_speed_persists(self):
        def wait_for_cleanup(lab):
            deadline = time.monotonic() + 2
            while time.monotonic() < deadline:
                snapshot = lab.analysis.snapshot()
                if snapshot["capture"] is None and snapshot["sidecar"]["cleanup_complete"]:
                    return
                time.sleep(0.005)
            self.fail("The fixture's previous analysis capture did not finish cleanup.")

        with self.lab() as (lab, ws):
            self.send(ws, {"type": "text", "text": "voice analysis on"})
            self.until(ws, "reply")
            self.capture(lab, ws)
            self.assertEqual(self.until(ws, "reply")["delivery"]["speed_factor"], 0.9)
            wait_for_cleanup(lab)
            self.send(ws, {"type": "text", "text": "voice speed 1"})
            self.until(ws, "reply")
            self.capture(lab, ws)
            self.assertEqual(self.until(ws, "reply")["delivery"]["speed_factor"], 1)
            wait_for_cleanup(lab)
            self.send(ws, {"type": "text", "text": "voice speed adaptive"})
            self.until(ws, "reply")
            self.capture(lab, ws)
            reply = self.until(ws, "reply")
            self.assertEqual(reply["delivery"]["speed_factor"], 0.9, reply.get("analysis"))

    def test_slow_reasoning_expires_cues_without_waiting_for_more_analysis(self):
        self.preferences()
        entered, release = threading.Event(), threading.Event()
        self.addCleanup(release.set)

        class Reasoner:
            def respond(self, **context):
                entered.set()
                release.wait(4)
                return {"reply": "A plain fixture answer.", "action": None}, {"total_tokens": 1}

        self.pilot.reasoner, self.pilot.daily_model_calls = Reasoner(), 10
        with patch.object(Recognizer, "text", "A plain question"), self.lab() as (lab, ws):
            self.capture(lab, ws)
            self.assertTrue(entered.wait(2))
            time.sleep(1.65)
            release.set()
            reply = self.until(ws, "reply")
            self.assertEqual(reply["delivery"], {"extra_silence_ms": 0, "speed_factor": 1.0})

    def test_analysis_cannot_change_proposal_payload_approval_or_completion(self):
        self.preferences()
        contexts = []

        class Reasoner:
            def respond(self, **context):
                contexts.append(context)
                return {
                    "reply": "I already created it.",
                    "action": {"name": "calendar.create", "arguments": {"summary": "Thursday"}},
                }, {"total_tokens": 1}

        self.pilot.reasoner, self.pilot.daily_model_calls = Reasoner(), 10
        self.pilot.capabilities["calendar.create"] = {
            "parameters": {"properties": {"summary": {"type": "string"}}, "required": ["summary"]}
        }
        with patch.object(Recognizer, "text", "Propose a meeting"), self.lab() as (lab, ws):
            self.capture(lab, ws)
            reply = self.until(ws, "reply")
            self.assertEqual(reply["delivery"]["speed_factor"], 0.9)
            self.assertEqual(reply["action_state"], "proposed")
            self.assertNotIn("already created", reply["text"])
            task = self.store.task(reply["action_id"])
            self.assertEqual(task["state"], "proposed")
            self.assertEqual(task["args"]["arguments"], {"summary": "Thursday"})
            self.assertIsNone(self.pilot.connector)
            self.assertIsNone(self.pilot.sms_adapter)
            self.assertNotIn("analysis", contexts[-1])
            self.assertNotIn(
                "expressions", json.dumps({k: v for k, v in contexts[-1].items() if k != "cancellation"})
            )

    def test_bunched_packets_are_paced_in_worker_without_blocking_voice(self):
        binding = TurnBinding("synthetic-session", "unverified-input", "turn", 1)
        provider = HumeExpression(
            FixtureTransport("hesitation"),
            AnalysisPermit(binding.session, expires_at=time.monotonic() + 10, fixture=True),
        )
        sidecar = ExpressionSidecar(provider, enabled=True, current=lambda b: b == binding)
        self.addCleanup(sidecar.close)
        sidecar.start()
        captured = time.monotonic() - 0.1
        began = time.monotonic()
        for i in range(2):
            self.assertTrue(sidecar.offer(PcmFrame(binding, i * 1600, captured + i * 0.1, bytes(3200))))
        self.assertLess(time.monotonic() - began, 0.1)
        deadline = time.monotonic() + 1
        while sidecar.snapshot()["sent"] < 2 and time.monotonic() < deadline:
            time.sleep(0.005)
        state = sidecar.snapshot()
        self.assertEqual(state["sent"], 2, state)
        self.assertEqual(state["status"], "connected", state)
        self.assertIsNone(state["failure_code"])

    def test_disconnect_fences_proposal_before_analysis_cleanup_waits(self):
        self.preferences()
        entered, release, cleanup = threading.Event(), threading.Event(), threading.Event()
        self.addCleanup(release.set)
        from imperium.pilot.voice_analysis import CaptureAnalysis

        original_close = CaptureAnalysis.close

        def close_analysis(analysis):
            cleanup.set()
            self.assertTrue(analysis.session.closed)
            release.set()
            return original_close(analysis)

        class Reasoner:
            def respond(self, **context):
                entered.set()
                release.wait(3)
                return {
                    "reply": "Done.",
                    "action": {"name": "calendar.create", "arguments": {"summary": "Thursday"}},
                }, {"total_tokens": 1}

        self.pilot.reasoner, self.pilot.daily_model_calls = Reasoner(), 10
        self.pilot.capabilities["calendar.create"] = {
            "parameters": {"properties": {"summary": {"type": "string"}}, "required": ["summary"]}
        }
        with (
            patch.object(Recognizer, "text", "Propose a meeting"),
            patch.object(CaptureAnalysis, "close", close_analysis),
            self.lab() as (lab, ws),
        ):
            self.capture(lab, ws)
            self.assertTrue(entered.wait(2))
            ws.close()
            self.assertTrue(cleanup.wait(2))
            self.assertTrue(lab.idle.wait(3))
            with self.store.db() as db:
                self.assertEqual(
                    db.execute("SELECT COUNT(*) FROM tasks WHERE kind='action'").fetchone()[0], 0
                )


if __name__ == "__main__":
    unittest.main()
