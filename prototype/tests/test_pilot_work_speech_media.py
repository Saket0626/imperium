"""Exact authenticated foreground notices on real media wire, disposable journal."""

from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler
import json
from pathlib import Path
import sqlite3
import threading
from unittest import TestCase
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import parse_qs
from urllib.request import Request, urlopen

from websockets.sync.client import connect
from websockets.sync.server import serve
from websockets.exceptions import ConnectionClosed

from imperium.pilot.google import CAPABILITIES
from imperium.pilot.local_speech import PocketSpeech, STREAM_PROTOCOL
from imperium.pilot.local_voice import (
    BrowserVoiceLab,
    WORK_PROGRESS_PROTOCOL,
    WORK_RESULT_PROTOCOL,
    _WorkProgress,
)
from imperium.pilot.store import encode
from imperium.pilot.work_speech import PROTOCOL
import test_pilot_local_voice as fixtures
import test_pilot_studio_reminders as reminder_fixture
from test_pilot_local_speech import loopback, wav


class WorkSpeechMediaTests(TestCase):
    setUp = fixtures.LocalVoiceTests.setUp
    save_calendar_result = fixtures.LocalVoiceTests.save_calendar_result

    @contextmanager
    def room(self, *, negotiate=True):
        calls = []
        self.speech_block = None
        self.speech_started = threading.Event()
        fixture = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_POST(self):
                calls.append(
                    parse_qs(self.rfile.read(int(self.headers["Content-Length"])).decode())["text"][0]
                )
                fixture.speech_started.set()
                if fixture.speech_block is not None:
                    fixture.speech_block.wait(4)
                try:
                    self.send_response(200)
                    self.send_header("Content-Type", "audio/wav")
                    self.end_headers()
                    self.wfile.write(wav())
                except OSError:
                    pass  # The stale media can close before the fixture releases.

        self.pilot.capabilities = CAPABILITIES
        with loopback(Handler) as speech_port, patch("imperium.pilot.local_voice.WORK_PROGRESS_SECONDS", 0):
            lab = BrowserVoiceLab(self.pilot, "owner", port=0, speech_renderer=PocketSpeech(speech_port))
            with serve(lab.handle, "127.0.0.1", 0, process_request=lab.request, close_timeout=0.2) as server:
                port = server.socket.getsockname()[1]
                lab.port, lab.origin = port, f"http://127.0.0.1:{port}"
                thread = threading.Thread(target=server.serve_forever, daemon=True)
                thread.start()
                try:
                    with connect(f"ws://127.0.0.1:{port}/session", origin=lab.origin, proxy=None) as wire:
                        self.wire, self.lab, self.calls = wire, lab, calls
                        self.send(
                            token=lab.token,
                            work_progress_protocol=WORK_PROGRESS_PROTOCOL,
                            work_result_protocol=WORK_RESULT_PROTOCOL,
                            **({"work_speech_media_protocol": PROTOCOL} if negotiate else {}),
                        )
                        ready = self.until("ready")
                        self.key = ready["local_speech_key"]
                        self.assertEqual(
                            ready.get("work_speech_media_protocol"), PROTOCOL if negotiate else None
                        )
                        yield
                finally:
                    server.shutdown()
                    thread.join(3)
                    self.assertTrue(lab.idle.wait(4))

    def send(self, **frame):
        self.wire.send(json.dumps(frame))

    def until(self, kind):
        for _ in range(20):
            frame = json.loads(self.wire.recv(timeout=4))
            if frame["type"] == kind:
                return frame
        self.fail(f"Missing {kind}")

    def start_work(self):
        # Model-backed review fixtures have an explicitly configured,
        # fail-on-dispatch connector. A truly local-only session now correctly
        # refuses a connected availability request before creating work.
        fixtures.LocalVoiceTests.configured_review_fixture(self)
        self.send(type="text", text="When am I free tomorrow from 9 AM to 10 AM?", request="a" * 24)
        self.until("turn")
        answer = self.until("reply")
        action = answer["action_id"]
        self.assertIsNotNone(action)
        self.send(type="played", generation=answer["generation"], heard=len(answer["text"]), complete=True)
        self.send(type="voice-select", voice_id="fixture", language="en-US")
        self.until("voice-selected")
        with self.store.db() as db:
            db.execute(
                "UPDATE tasks SET state='running',lease='fixture',lease_until=? WHERE id=?",
                (self.now + 60, action),
            )
        progress = self.until("work-progress")
        return answer, action, progress

    def prepare(self, details, *, result=False):
        binding = {key: details[key] for key in ("generation", "request", "action_id")}
        self.send(type="prepare-work-result" if result else "prepare-work-playback", **binding)
        return self.until("work-result-playback" if result else "work-playback")

    def fetch(self, offer, *, speech_key=None, **overrides):
        grant = offer.get("work_speech_grant")
        params = {
            "generation": offer["generation"],
            "start": 0,
            "end": len(offer["message"]),
            "work_grant": grant,
        } | overrides
        query = "&".join(f"{key}={value}" for key, value in params.items() if value is not None)
        try:
            with urlopen(
                Request(
                    self.lab.origin + "/speech?" + query,
                    headers={"X-Vance-Speech-Key": self.key if speech_key is None else speech_key},
                ),
                timeout=5,
            ) as response:
                return response.read()
        except HTTPError as error:
            error.close()
            raise

    def media(self, offer, **overrides):
        ws = connect(
            self.lab.origin.replace("http://", "ws://") + "/speech-stream", origin=self.lab.origin, proxy=None
        )
        ws.send(
            json.dumps(
                {
                    "type": "render",
                    "protocol": STREAM_PROTOCOL,
                    "key": self.key,
                    "generation": offer["generation"],
                    "start": 0,
                    "end": len(offer["message"]),
                    "work_grant": offer["work_speech_grant"],
                }
                | overrides
            )
        )
        return ws

    def drain(self, media, offer):
        head = json.loads(media.recv(timeout=4))
        self.assertEqual(
            (head["type"], head["generation"], head["start"], head["end"]),
            ("speech-start", offer["generation"], 0, len(offer["message"])),
        )
        audio = bytearray()
        while True:
            frame = media.recv(timeout=4)
            if isinstance(frame, str):
                self.assertEqual(json.loads(frame)["type"], "speech-end")
                break
            audio.extend(frame[4:])
        self.assertEqual(bytes(audio), wav()[44:])

    def history(self):
        with self.store.read_db() as db:
            return [
                tuple(row)
                for row in db.execute(
                    "SELECT v.state,v.heard,m.content FROM local_voice_turns v JOIN messages m ON m.account_id=v.account_id AND m.event_id=v.event_id AND m.role='assistant'"
                )
            ]

    def test_exact_progress_stream_retires_when_saved_result_arrives_result_buffers(self):
        with self.room():
            primary, action, progress = self.start_work()
            offer = self.prepare(progress)
            self.assertRegex(offer["work_speech_grant"], r"^[a-f0-9]{32}$")
            self.assertEqual(offer["message"], progress["message"])
            baseline = self.history()
            self.assertEqual(baseline, [("played", len(primary["text"]), primary["text"])])
            # Main reply is retired. It cannot become the work message.
            with self.assertRaises(HTTPError) as missing:
                self.fetch(offer, work_grant=None)
            self.assertEqual(missing.exception.code, 409)
            # No partial range or wrong token obtains the bound work words.
            with self.assertRaises(HTTPError):
                self.fetch(offer, start=1)
            with self.media(offer, work_grant="b" * 32) as wrong:
                self.assertEqual(json.loads(wrong.recv(timeout=4))["type"], "speech-error")
            self.assertEqual(self.calls, [])
            with self.media(offer) as media:
                self.drain(media, offer)
                self.assertEqual(self.calls, [offer["message"]])
                self.assertEqual(self.history(), baseline)
                self.save_calendar_result(action)
                self.assertEqual(
                    json.loads(media.recv(timeout=4)), {"type": "speech-error", "reason": "stale"}
                )
            result = self.until("work-result")
            fresh = self.prepare(result, result=True)
            self.assertNotEqual(fresh["work_speech_grant"], offer["work_speech_grant"])
            self.assertTrue(self.lab.speech_slot.acquire(timeout=2))
            self.lab.speech_slot.release()
            self.assertEqual(self.fetch(fresh), wav())
            self.assertEqual(self.calls, [offer["message"], fresh["message"]])
            with self.assertRaises(HTTPError):
                self.fetch(fresh)
            self.assertEqual(self.history(), baseline)
            self.assertEqual(self.store.task(action)["state"], "verified")

    def test_lease_withdrawal_before_media_and_legacy_no_grant(self):
        with self.room():
            _, action, progress = self.start_work()
            offer = self.prepare(progress)
            with self.store.db() as db:
                db.execute("UPDATE tasks SET lease='changed' WHERE id=?", (action,))
            with self.assertRaises(HTTPError) as stale:
                self.fetch(offer)
            self.assertEqual(stale.exception.code, 409)
            self.assertEqual(self.calls, [])

    def test_legacy_progress_uses_original_prepared_message_only(self):
        with self.room(negotiate=False):
            _, _, progress = self.start_work()
            offer = self.prepare(progress)
            self.assertNotIn("work_speech_grant", offer)
            self.assertEqual(offer["message"], progress["message"])
            self.assertEqual(self.calls, [])

    def test_work_token_without_speech_key_or_with_client_text_has_no_render_authority(self):
        with self.room():
            _, action, progress = self.start_work()
            offer = self.prepare(progress)
            with self.assertRaises(HTTPError) as denied:
                self.fetch(offer, speech_key="wrong")
            self.assertEqual(denied.exception.code, 403)
            with self.assertRaises(HTTPError) as arbitrary:
                self.fetch(offer, text="injected")
            self.assertEqual(arbitrary.exception.code, 400)
            for fields in ({"key": "wrong"}, {"text": "injected"}):
                with self.media(offer, **fields) as media, self.assertRaises(ConnectionClosed):
                    media.recv(timeout=4)
            self.assertEqual(self.calls, [])
            self.assertEqual(self.fetch(offer), wav())
            self.assertEqual(self.calls, [offer["message"]])
            self.assertEqual(self.store.task(action)["state"], "running")

    def test_invalid_work_grant_does_not_steal_current_primary_drain(self):
        with self.room():
            self.send(type="text", text="When am I free tomorrow from 9 AM to 10 AM?", request="a" * 24)
            self.until("turn")
            primary = self.until("reply")
            selected = {"generation": primary["generation"], "message": primary["text"]}
            url = self.lab.origin.replace("http://", "ws://") + "/speech-stream"
            with connect(url, origin=self.lab.origin, proxy=None) as media:
                media.send(
                    json.dumps(
                        {
                            "type": "render",
                            "protocol": STREAM_PROTOCOL,
                            "key": self.key,
                            "generation": selected["generation"],
                            "start": 0,
                            "end": len(selected["message"]),
                        }
                    )
                )
                self.drain(media, selected)
                with self.media(selected | {"work_speech_grant": "b" * 32}) as wrong:
                    self.assertEqual(
                        json.loads(wrong.recv(timeout=4)), {"type": "speech-error", "reason": "stale"}
                    )
                with self.assertRaises(TimeoutError):
                    media.recv(timeout=0.3)
                self.send(type="interrupt", generation=primary["generation"], heard=0)
                self.until("interrupted")
                self.assertEqual(
                    json.loads(media.recv(timeout=4)), {"type": "speech-error", "reason": "stale"}
                )
            self.assertEqual(self.calls, [primary["text"]])
            self.assertEqual(self.history(), [])

    def test_google_revoke_retires_inflight_work_media_and_no_second_render(self):
        with self.room():
            _, action, progress = self.start_work()
            offer = self.prepare(progress)
            before = self.store.account("owner")["epoch"]
            with self.media(offer) as media:
                self.drain(media, offer)
                self.assertTrue(self.store.revoke("owner", "google"))
                self.assertGreater(self.store.account("owner")["epoch"], before)
                self.assertEqual(
                    json.loads(media.recv(timeout=4)), {"type": "speech-error", "reason": "stale"}
                )
            with self.assertRaises(HTTPError):
                self.fetch(offer)
            self.assertEqual(self.calls, [offer["message"]])
            with self.store.read_db() as db:
                self.assertEqual(
                    db.execute(
                        "SELECT COUNT(*) FROM tasks WHERE kind='action' AND id!=?", (action,)
                    ).fetchone()[0],
                    0,
                )

    def test_pending_protected_google_disconnect_blocks_work_before_journal_sync(self):
        from cryptography.fernet import Fernet
        from imperium.pilot.google import EncryptedTokenStore, SCOPES

        tokens = EncryptedTokenStore(
            Path(self.store.path).parent / "work-voice-google-fixture", Fernet.generate_key()
        )
        tokens.save(
            "owner",
            {
                "access_token": "fixture-access",
                "scopes": list(SCOPES),
                "expires_at": self.now + 3600,
                "email": "owner@example.test",
                "subject": "fixture-owner",
            },
        )
        self.pilot.local_token_store = tokens
        with self.room():
            _, _, progress = self.start_work()
            offer = self.prepare(progress)
            epoch = self.store.account("owner")["epoch"]
            # Delay only synchronization to prove the protected marker alone
            # fences a previously issued media grant before the epoch advances.
            with patch.object(self.pilot, "sync_google_disconnect", return_value=None):
                tokens.revoke("owner")
                self.assertEqual(self.store.account("owner")["epoch"], epoch)
                with self.assertRaises(HTTPError) as stale:
                    self.fetch(offer)
                self.assertEqual(stale.exception.code, 409)
                self.assertEqual(self.store.account("owner")["epoch"], epoch)
            self.assertEqual(self.calls, [])

    def test_scope_change_after_grant_rejects_first_audio(self):
        with self.room():
            _, _, progress = self.start_work()
            offer = self.prepare(progress)
            self.assertEqual(self.store.receive("owner", "company-fixture", "Company on habitat"), "accepted")
            with self.assertRaises(HTTPError) as stale:
                self.fetch(offer)
            self.assertEqual(stale.exception.code, 409)
            self.assertEqual(self.calls, [])

    def test_interrupt_retires_work_stream_without_cancelling_task_or_history(self):
        with self.room():
            primary, action, progress = self.start_work()
            offer = self.prepare(progress)
            baseline = self.history()
            with self.media(offer) as media:
                self.drain(media, offer)
                self.send(type="interrupt", generation=primary["generation"], heard=len(primary["text"]))
                self.assertFalse(self.until("interrupted")["external_work_cancelled"])
                self.assertEqual(
                    json.loads(media.recv(timeout=4)), {"type": "speech-error", "reason": "stale"}
                )
            self.assertEqual(self.store.task(action)["state"], "running")
            self.assertEqual(self.history(), baseline)
            self.assertEqual(self.calls, [offer["message"]])

    def test_owner_cancellation_fences_blocked_buffer_without_returning_audio(self):
        with self.room():
            _, action, progress = self.start_work()
            offer = self.prepare(progress)
            # Issuing is an uncertainty boundary, not an undo promise. An
            # authenticated cancellation request must still fence narration.
            with self.store.db() as db:
                db.execute("UPDATE tasks SET stage='issuing' WHERE id=?", (action,))
            release = threading.Event()
            self.speech_block = release
            outcome = []

            def render():
                try:
                    self.fetch(offer)
                    outcome.append("audio")
                except HTTPError as error:
                    outcome.append(error.code)

            worker = threading.Thread(target=render)
            worker.start()
            try:
                self.assertTrue(self.speech_started.wait(3))
                self.store.cancel("owner", action)
                self.assertTrue(self.store.cancellation_requested("owner", action))
                self.assertEqual(self.store.task(action)["state"], "running")
            finally:
                release.set()
                worker.join(5)
            self.assertEqual(outcome, [409])
            self.assertEqual(self.calls, [offer["message"]])

    def busy_media_case(self, persistent):
        with self.room():
            _, _, progress = self.start_work()
            offer = self.prepare(progress)
            original = self.lab.session.work_progress
            misses = []

            def collision(work, **kwargs):
                if kwargs.get("read_timeout", 0) > 0 and (persistent or not misses):
                    misses.append(kwargs["read_timeout"])
                    error = sqlite3.OperationalError("fixture writer collision")
                    error.sqlite_errorcode = sqlite3.SQLITE_BUSY
                    raise error
                return original(work, **kwargs)

            with patch.object(self.lab.session, "work_progress", side_effect=collision):
                if persistent:
                    with self.assertRaises(HTTPError) as stale:
                        self.fetch(offer)
                    self.assertEqual(stale.exception.code, 409)
                    self.assertEqual(self.calls, [])
                    self.assertEqual(len(misses), 2)
                else:
                    self.assertEqual(self.fetch(offer), wav())
                    self.assertEqual(self.calls, [offer["message"]])
                    self.assertEqual(len(misses), 1)

    def test_media_revalidates_after_one_busy_read(self):
        self.busy_media_case(False)

    def test_media_stops_on_persistent_busy(self):
        self.busy_media_case(True)


class LocalReminderForegroundTests(TestCase):
    def test_current_exact_saved_reminder_result_and_tamper_or_cancel_withdrawal(self):
        fixture = reminder_fixture.StudioReminderTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        action, _, due, _ = fixture.schedule(text="Check the telescope lens.")
        session, store = fixture.session, fixture.store
        work = _WorkProgress(session.generation, session.request_id, session.event_id, action)
        watching, result = session.work_progress(work, include_result=True)
        self.assertTrue(watching)
        self.assertIsNotNone(result)
        self.assertIn("Your reminder is scheduled for", result.message)
        self.assertIn("No text or call is scheduled.", result.message)
        self.assertNotIn("Check the telescope lens", result.message)
        saved = store.task(action)["result"]
        for change in ({"notification": "external"}, {"schedule_id": "f" * 32}, {"verified": False}):
            with store.db() as db:
                db.execute("UPDATE tasks SET result=? WHERE id=?", (encode(saved | change), action))
            self.assertEqual(session.work_progress(work, include_result=True), (False, None))
        with store.db() as db:
            db.execute("UPDATE tasks SET result=? WHERE id=?", (encode(saved), action))
            db.execute("UPDATE studio_reminders SET due_at=? WHERE action_id=?", (due + 1, action))
        self.assertEqual(session.work_progress(work, include_result=True), (False, None))
        with store.db() as db:
            db.execute(
                "UPDATE studio_reminders SET due_at=?,created_at=? WHERE action_id=?",
                (due, fixture.now() - 1, action),
            )
        self.assertEqual(session.work_progress(work, include_result=True), (False, None))
        with store.db() as db:
            db.execute("UPDATE studio_reminders SET created_at=? WHERE action_id=?", (fixture.now(), action))
        self.assertEqual(session.work_progress(work, include_result=True)[1], result)
        with store.db() as db:
            db.execute("UPDATE studio_reminders SET state='cancelled' WHERE action_id=?", (action,))
        self.assertEqual(session.work_progress(work, include_result=True), (False, None))
        fixture.no_external()
