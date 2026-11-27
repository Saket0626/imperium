"""Negotiated private transcript shadow over actual loopback WebSocket.

Decoder callbacks here are explicit lifecycle fixtures; real Vosk/Whisper
recognition evidence is collected separately in the synthetic Chrome probe.
"""

from contextlib import contextmanager
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import time
import unittest
from unittest.mock import patch

from imperium.pilot.asr_capture_review import TRANSCRIPT_SHADOW_PROTOCOL
from imperium.pilot.engine import Pilot
from imperium.pilot.local_voice import BrowserVoiceLab
from imperium.pilot.store import Store
from imperium.pilot.voice_capture import packet
from test_pilot_voice_analysis import ConversationFixture, Recognizer


PRIMARY = "what did the capital of friend"
ALTERNATE = "What is the capital of France?"
CAPTURE = "a" * 24


class TranscriptShadowHostTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.store = Store(Path(temporary.name) / "fixture.sqlite3")
        self.store.register("fixture", "+13125550101", "+13125550102", "AC" + "1" * 32, "America/Chicago")
        self.store.set_provisioned("fixture", verified=True)
        with self.store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='fixture'")
        self.model = ConversationFixture()
        self.pilot = Pilot(
            self.store, reasoner=self.model, sms_adapter=None, capabilities={}, daily_model_calls=5
        )

    @contextmanager
    def lab(self, decoder=None, *, negotiate=True):
        from websockets.sync.client import connect
        from websockets.sync.server import serve

        lab = BrowserVoiceLab(
            self.pilot, "fixture", port=0, lifetime=30, model=object(), transcript_shadow_decoder=decoder
        )
        with (
            patch("imperium.pilot.local_voice.OfflineRecognizer", Recognizer),
            patch.object(Recognizer, "text", PRIMARY),
            serve(
                lab.handle,
                "127.0.0.1",
                0,
                process_request=lab.request,
                close_timeout=0.2,
            ) as server,
        ):
            lab.port = server.socket.getsockname()[1]
            lab.origin = f"http://127.0.0.1:{lab.port}"
            worker = threading.Thread(target=server.serve_forever, daemon=True)
            worker.start()
            try:
                with connect(f"ws://127.0.0.1:{lab.port}/session", origin=lab.origin, proxy=None) as ws:
                    auth = {"token": lab.token, "studio_protocol": "vance-studio-v1"}
                    if negotiate:
                        auth["transcript_shadow_protocol"] = TRANSCRIPT_SHADOW_PROTOCOL
                    self.send(ws, auth)
                    ready = self.until(ws, "ready")
                    self.assertEqual(
                        ready.get("transcript_shadow_protocol"),
                        TRANSCRIPT_SHADOW_PROTOCOL if decoder and negotiate else None,
                    )
                    yield lab, ws
            finally:
                server.shutdown()
                worker.join(3)
                self.assertTrue(lab.idle.wait(3))

    @staticmethod
    def send(ws, value):
        ws.send(json.dumps(value))

    def until(self, ws, kind):
        for _ in range(30):
            event = json.loads(ws.recv(timeout=3))
            if event["type"] == kind and (kind != "transcript" or event["final"]):
                return event
        self.fail("missing expected event")

    def no_shadow(self, ws, seconds=0.4):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            try:
                event = json.loads(ws.recv(timeout=max(0, deadline - time.monotonic())))
            except TimeoutError:
                return
            self.assertNotEqual(event["type"], "transcript-shadow")

    def capture(self, ws, *, auto=False, capture=CAPTURE):
        self.send(ws, {"type": "mic-start", "auto": auto, "capture": capture, "format": "pcm16"})
        ws.send(packet(capture, 0, 0, bytes(3200), final=True))
        self.send(ws, {"type": "mic-finish", "capture": capture})
        return self.until(ws, "transcript")

    def assert_no_unsubmitted_transcript_or_actions(self):
        with self.store.db() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM tasks").fetchone()[0], 0)
            dump = "\n".join(db.iterdump())
        self.assertNotIn(PRIMARY, dump)
        self.assertNotIn(ALTERNATE, dump)

    def test_negotiated_manual_review_one_shot_exact_scope_no_persistence(self):
        calls = []

        def decode(data):
            calls.append(data)
            return ALTERNATE

        with self.lab(decode) as (lab, ws):
            primary = self.capture(ws)
            self.assertEqual(primary["text"], PRIMARY)
            self.assertTrue(primary["review_required"])
            suggestion = self.until(ws, "transcript-shadow")
            self.assertEqual(
                (
                    suggestion["capture"],
                    suggestion["generation"],
                    suggestion["primary"],
                    suggestion["alternate"],
                ),
                (CAPTURE, lab.session.generation, PRIMARY, ALTERNATE),
            )
            self.assertEqual(calls, [bytes(3200)])
            self.assertEqual(self.model.calls, [])
            self.no_shadow(ws)
            self.assert_no_unsubmitted_transcript_or_actions()
            # Selecting is a separate user edit/submission. Only the text the
            # authenticated user actually sends may enter the conversation.
            self.send(
                ws,
                {
                    "type": "transcript-review-dismiss",
                    "capture": CAPTURE,
                    "generation": lab.session.generation,
                },
            )
            self.send(ws, {"type": "text", "text": ALTERNATE, "request": "b" * 24, "review": CAPTURE})
            self.assertIn(ALTERNATE, self.until(ws, "reply")["text"])
            self.assertEqual(self.model.calls, [ALTERNATE])

    def test_dismissal_before_native_result_preserves_primary_review(self):
        entered, release = threading.Event(), threading.Event()

        def decode(_):
            entered.set()
            release.wait(3)
            return ALTERNATE

        with self.lab(decode) as (lab, ws):
            self.capture(ws)
            try:
                self.assertTrue(entered.wait(3))
                self.send(
                    ws,
                    {
                        "type": "transcript-review-dismiss",
                        "capture": CAPTURE,
                        "generation": lab.session.generation,
                    },
                )
                # Ordered round trip proves the dismissal reached the handler.
                self.send(ws, {"type": "studio-state"})
                self.until(ws, "studio-state")
            finally:
                release.set()
            self.no_shadow(ws)
            self.assert_no_unsubmitted_transcript_or_actions()
            self.send(ws, {"type": "text", "text": PRIMARY, "request": "b" * 24, "review": CAPTURE})
            self.assertEqual(self.until(ws, "reply")["type"], "reply")
            self.assertEqual(self.model.calls, [PRIMARY])

    def test_context_change_drops_result_and_exact_old_review(self):
        entered, release = threading.Event(), threading.Event()

        def decode(_):
            entered.set()
            release.wait(3)
            return ALTERNATE

        with self.lab(decode) as (_, ws):
            self.capture(ws)
            try:
                self.assertTrue(entered.wait(3))
                self.assertEqual(
                    self.store.receive("fixture", "change-context", "Company on habitat"), "accepted"
                )
                self.until(ws, "context-changed")
            finally:
                release.set()
            self.no_shadow(ws)
            self.send(ws, {"type": "text", "text": ALTERNATE, "request": "b" * 24, "review": CAPTURE})
            self.assertEqual(self.until(ws, "error")["code"], "voice-transcript-stale")
            self.assertEqual(self.model.calls, [])

    def test_submit_during_native_review_does_not_wait_or_replay_alternate(self):
        entered, release = threading.Event(), threading.Event()

        def decode(_):
            entered.set()
            release.wait(3)
            return ALTERNATE

        with self.lab(decode) as (_, ws):
            self.capture(ws)
            try:
                self.assertTrue(entered.wait(3))
                self.send(ws, {"type": "text", "text": PRIMARY, "request": "b" * 24, "review": CAPTURE})
                self.assertEqual(self.until(ws, "reply")["type"], "reply")
                self.assertEqual(self.model.calls, [PRIMARY])
            finally:
                release.set()
            self.no_shadow(ws)
            with self.store.db() as db:
                self.assertNotIn(ALTERNATE, "\n".join(db.iterdump()))

    def test_interrupt_retires_pending_review_without_cancelling_external_work(self):
        entered, release = threading.Event(), threading.Event()

        def decode(_):
            entered.set()
            release.wait(3)
            return ALTERNATE

        with self.lab(decode) as (lab, ws):
            self.capture(ws)
            try:
                self.assertTrue(entered.wait(3))
                self.send(ws, {"type": "interrupt", "generation": lab.session.generation, "heard": 0})
                notice = self.until(ws, "interrupted")
                self.assertFalse(notice["external_work_cancelled"])
            finally:
                release.set()
            self.no_shadow(ws)
            self.send(ws, {"type": "text", "text": ALTERNATE, "request": "b" * 24, "review": CAPTURE})
            self.assertEqual(self.until(ws, "error")["code"], "voice-transcript-stale")
            self.assert_no_unsubmitted_transcript_or_actions()

    def test_owner_epoch_revocation_closes_review_before_late_result(self):
        from websockets.exceptions import ConnectionClosed

        entered, release = threading.Event(), threading.Event()

        def decode(_):
            entered.set()
            release.wait(3)
            return ALTERNATE

        with self.lab(decode) as (_, ws):
            self.capture(ws)
            try:
                self.assertTrue(entered.wait(3))
                self.store.revoke("fixture", "calendar.create")
                with self.assertRaises(ConnectionClosed):
                    while True:
                        event = json.loads(ws.recv(timeout=3))
                        self.assertNotEqual(event["type"], "transcript-shadow")
            finally:
                release.set()
            self.assert_no_unsubmitted_transcript_or_actions()

    def test_off_unnegotiated_auto_and_shared_room_never_copy_pcm(self):
        calls = []

        def decode(data):
            calls.append(data)
            return ALTERNATE

        with self.lab(None) as (_, ws):
            self.capture(ws)
            self.no_shadow(ws)
        with self.lab(decode, negotiate=False) as (_, ws):
            self.capture(ws)
            self.no_shadow(ws)
        with self.lab(decode) as (_, ws):
            self.capture(ws, auto=True)
            self.until(ws, "reply")
            self.no_shadow(ws)
        self.assertEqual(self.store.receive("fixture", "room", "Company on drycrew"), "accepted")
        with self.lab(decode) as (_, ws):
            self.assertTrue(self.capture(ws)["review_required"])
            self.no_shadow(ws)
        self.assertEqual(calls, [])


if __name__ == "__main__":
    unittest.main()
