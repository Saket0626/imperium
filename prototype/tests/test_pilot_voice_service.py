"""Shared voice service behavior; every carrier/model effect here is synthetic."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import threading
import time
import unittest
from unittest.mock import patch
from urllib.parse import urlencode, urlsplit
from xml.etree import ElementTree

from cryptography.fernet import Fernet
from twilio.request_validator import RequestValidator

from imperium.pilot import contacts
from imperium.pilot.contracts import ProviderError
from imperium.pilot.engine import Pilot
from imperium.pilot.google import (
    CAPABILITIES as GOOGLE_CAPABILITIES,
    SCOPES,
    EncryptedTokenStore,
    GoogleConnector,
)
from imperium.pilot.service import Application
from imperium.pilot.privacy import erase_company
from imperium.pilot.store import Store, encode, identity, utc
from imperium.pilot.voice import voice_journal_path
from imperium.pilot.voice_service import VoiceRuntime, VoiceServices, build_voice_services, voice_event_id
from imperium.text_channel import TwilioTextAdapter
from test_pilot_google import GoogleHTTP


ACCOUNT, CALL, CALL2 = "AC" + "1" * 32, "CA" + "2" * 32, "CA" + "3" * 32
OWNER, SERVICE = "+13125550101", "+13125550102"
BASE = "https://voice.example.test"
CAPABILITIES = {
    "calendar.create": {
        "mutation": True,
        "parameters": {"properties": {"summary": {"type": "string"}}, "required": ["summary"]},
    }
}


class Model:
    def __init__(self):
        self.contexts = []
        self.plan = {"reply": "The project is called Iris.", "action": None}
        self.entered, self.release = threading.Event(), threading.Event()
        self.block = False

    def respond(self, **context):
        self.contexts.append(context)
        self.entered.set()
        if self.block and not self.release.wait(3):
            raise AssertionError("test model was not released")
        return self.plan, {"total_tokens": 12}


class VoiceServiceTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.now = 1794844800.0
        self.store = Store(Path(self.temp.name) / "pilot.sqlite3", clock=lambda: self.now)
        self.store.register("owner", OWNER, SERVICE, ACCOUNT, "America/Chicago")
        self.store.set_provisioned("owner", verified=True)
        with self.store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
        self.store.grant("owner", "voice.inbound", {}, self.now + 86400)
        self.model = Model()
        self.addCleanup(self.model.release.set)
        self.pilot = Pilot(
            self.store,
            reasoner=self.model,
            sms_adapter=lambda _: None,
            capabilities=CAPABILITIES,
            daily_model_calls=20,
        )
        self.validator = RequestValidator("synthetic-voice-secret")
        self.calls = []

        def create(**kwargs):
            self.calls.append(kwargs)
            return SimpleNamespace(
                sid=CALL,
                account_sid=ACCOUNT,
                from_=SERVICE,
                to=OWNER,
                direction="outbound-api",
                status="queued",
            )

        self.runtime = VoiceRuntime(
            self.pilot,
            "owner",
            voice_journal_path(self.temp.name, "owner", "twilio"),
            public_base_url=BASE,
            validate=self.validator.validate,
            create=create,
            fetch=lambda _: None,
            calls_per_24h=1,
        )
        self.services = VoiceServices(self.pilot, [self.runtime])
        self.addCleanup(self.services.close)

    def request(
        self,
        path,
        *,
        call_sid=CALL,
        direction="inbound",
        fields=None,
        overrides=None,
        raw=None,
        signed_origin=BASE,
        application=None,
    ):
        params = {
            "AccountSid": ACCOUNT,
            "CallSid": call_sid,
            "Direction": direction,
            "From": OWNER if direction == "inbound" else SERVICE,
            "To": SERVICE if direction == "inbound" else OWNER,
        } | (fields or {})
        encoded = urlencode(params).encode() if raw is None else raw
        split = path.split("?", 1)
        environ = {
            "PATH_INFO": split[0],
            "QUERY_STRING": split[1] if len(split) == 2 else "",
            "REQUEST_METHOD": "POST",
            "CONTENT_TYPE": "application/x-www-form-urlencoded",
            "CONTENT_LENGTH": str(len(encoded)),
            "wsgi.input": BytesIO(encoded),
            "HTTP_X_TWILIO_SIGNATURE": self.validator.compute_signature(signed_origin + path, params),
        } | (overrides or {})
        result = []
        app = application if application is not None else self.services
        body = b"".join(app(environ, lambda status, headers: result.append((status, dict(headers)))))
        return result[0][0], body.decode()

    def authenticate(self, *, call_sid=CALL, pin=None):
        pin = pin or self.services.issue_pin("owner")
        status, body = self.request("/voice/inbound", call_sid=call_sid)
        self.assertEqual(status, "200 OK")
        self.assertIn("call code", body)
        status, body = self.request("/voice/auth?call=" + call_sid, call_sid=call_sid, fields={"Digits": pin})
        self.assertEqual(status, "200 OK")
        self.assertIn("How can I help?", body)
        return pin

    def test_signed_pin_reserves_one_stream_and_clears_queued_audio(self):
        from websockets.exceptions import InvalidStatus
        from websockets.sync.client import connect
        from websockets.sync.server import serve

        from imperium.pilot.twilio_media import MediaError, PlayedPrefix
        from test_pilot_twilio_media import CONNECTED, event, media, start

        with self.assertRaisesRegex(ProviderError, "voice-media-refused"):
            self.runtime.adapter.prepare_media(CALL)
        self.authenticate()
        offer = self.runtime.adapter.prepare_media(CALL)
        parameter = ElementTree.fromstring(offer.twiml()).find("Connect/Stream/Parameter")
        ticket = parameter.attrib["value"]
        with self.assertRaisesRegex(ProviderError, "voice-media-already-offered"):
            self.runtime.adapter.prepare_media(CALL)
        status, gather = self.turn("Hello")
        self.assertEqual(status, "200 OK")
        self.assertIn("<Hangup", gather)

        errors, outcomes, streams = [], [], {}
        done = threading.Event()
        pending_revocation = threading.Event()

        def upgrade(socket, request):
            try:
                streams[socket] = offer.open(
                    request.path, request.headers.get("X-Twilio-Signature"), socket.send
                )
            except MediaError:
                return socket.respond(403, "Unavailable")
            return None

        def run(socket):
            stream = streams.pop(socket)
            try:
                for _ in range(2):
                    self.assertIsNone(stream.receive(socket.recv(timeout=3)))
                audio = stream.receive(socket.recv(timeout=3))
                self.assertEqual((audio.start_sample, audio.samples, audio.pcm), (0, 318, bytes(636)))
                self.assertTrue(stream.play(0, 4, b"\xff" * 160))
                outcomes.append(stream.receive(socket.recv(timeout=3)))
                self.assertTrue(stream.play(0, 13, b"\xfe" * 160))
                self.assertEqual(stream.interrupt(), 1)
                self.assertFalse(stream.play(0, 15, b"\xfe" * 160))
                outcomes.append(stream.receive(socket.recv(timeout=3)))
                self.assertTrue(stream.play(1, 3, b"\xff" * 160))
                outcomes.append(stream.receive(socket.recv(timeout=3)))
                self.assertTrue(stream.play(1, 8, b"\xfe" * 160))
                pending_revocation.set()
                with self.assertRaisesRegex(MediaError, "media-session-unavailable"):
                    stream.receive(socket.recv(timeout=3))
            except BaseException as error:
                errors.append(error)
            finally:
                stream.close()
                done.set()

        with serve(run, "127.0.0.1", 0, process_request=upgrade, close_timeout=0.2) as server:
            port = server.socket.getsockname()[1]
            serving = threading.Thread(target=server.serve_forever)
            serving.start()
            try:
                url = f"ws://127.0.0.1:{port}/voice/media"
                with self.assertRaises(InvalidStatus) as denied, connect(url, proxy=None):
                    self.fail("unsigned fixture socket was admitted")
                self.assertEqual(denied.exception.response.status_code, 403)
                signature = self.validator.compute_signature(offer.url, {})
                with connect(url, additional_headers={"X-Twilio-Signature": signature}, proxy=None) as socket:
                    socket.send(CONNECTED)
                    socket.send(start(ticket))
                    socket.send(media(2, 1, 0))
                    self.assertEqual(json.loads(socket.recv(timeout=3))["event"], "media")
                    first = json.loads(socket.recv(timeout=3))["mark"]
                    socket.send(event(3, "mark", first))
                    self.assertEqual(json.loads(socket.recv(timeout=3))["event"], "media")
                    pending = json.loads(socket.recv(timeout=3))["mark"]
                    self.assertEqual(json.loads(socket.recv(timeout=3))["event"], "clear")
                    socket.send(event(4, "mark", pending))
                    self.assertEqual(json.loads(socket.recv(timeout=3))["event"], "media")
                    new = json.loads(socket.recv(timeout=3))["mark"]
                    socket.send(event(5, "mark", new))
                    self.assertTrue(pending_revocation.wait(3))
                    self.assertEqual(json.loads(socket.recv(timeout=3))["event"], "media")
                    revoked = json.loads(socket.recv(timeout=3))["mark"]
                    self.store.revoke("owner", "voice.inbound")
                    socket.send(event(6, "mark", revoked))
                    self.assertTrue(done.wait(3))
            finally:
                server.shutdown()
                serving.join(3)
        self.assertFalse(serving.is_alive())
        self.assertFalse(errors)
        self.assertEqual(outcomes, [PlayedPrefix(0, 4), None, PlayedPrefix(1, 3)])
        self.assertEqual(self.calls, [])
        self.assertEqual(self.model.contexts, [])

    def turn(self, text, *, call_sid=CALL, sequence=1):
        return self.request(
            f"/voice/turn?call={call_sid}&turn={sequence}", call_sid=call_sid, fields={"SpeechResult": text}
        )

    def test_gather_reads_pending_review_without_speaking_identifiers(self):
        self.authenticate()
        task = self.store.enqueue(
            "owner", "action", {"name": "calendar.create", "arguments": {"summary": "Private project"}},
            "call-review", state="proposed",
        )
        self.assertEqual(self.turn("What needs my approval?")[0], "200 OK")
        self.assertEqual(self.wait_turn(), "ready")
        status, body = self.request(f"/voice/result?call={CALL}&turn=1")
        self.assertEqual(status, "200 OK")
        self.assertIn("New calendar event", body)
        self.assertNotIn(task, body)
        self.assertNotIn("Private project", body)
        self.assertEqual(self.store.task(task)["state"], "proposed")
        self.assertEqual(self.turn("Show my pending reviews", sequence=2)[0], "200 OK")
        self.assertEqual(self.wait_turn(sequence=2), "ready")
        self.assertTrue(self.store.cancel("owner", task))
        _, refreshed = self.request(f"/voice/result?call={CALL}&turn=2")
        self.assertIn("no pending", refreshed)
        self.assertNotIn("New calendar event", refreshed)
        self.assertEqual(self.model.contexts, [])

    def wait_turn(self, *, call_sid=CALL, sequence=1, runtime=None):
        runtime = runtime or self.runtime
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            with runtime.adapter._db() as db:
                row = db.execute(
                    "SELECT state FROM voice_turns WHERE call_sid=? AND sequence=?", (call_sid, sequence)
                ).fetchone()
            if row and row[0] != "running":
                return row[0]
            time.sleep(0.005)
        self.fail("synthetic voice turn did not finish")

    def ready_trial_turn(self, text, *, sequence=1):
        adapter = self.runtime.adapter
        render = adapter._render_result

        def render_ready(call_sid, turn, poll):
            self.assertEqual(self.wait_turn(call_sid=call_sid, sequence=turn), "ready")
            return render(call_sid, turn, poll)

        with patch.object(adapter, "_render_result", side_effect=render_ready):
            return self.turn(text, sequence=sequence)

    def tasks(self):
        with self.store.db() as db:
            return [dict(row) for row in db.execute("SELECT * FROM tasks ORDER BY rowid")]

    def test_gather_capture_policy_refuses_signed_shared_room_transcript(self):
        self.authenticate()
        self.assertTrue(self.runtime.authorized(CALL, "voice.turn"))
        self.assertEqual(self.store.receive("owner", "enter-room", "Company on drycrew"), "accepted")
        self.assertFalse(self.runtime.authorized(CALL, "voice.turn"))
        self.assertEqual(self.turn("Company offline")[0], "403 Forbidden")

    def test_gather_capture_policy_rejects_stale_session_check_in_journal_transaction(self):
        self.authenticate()
        current = self.runtime.authorized(CALL, "voice.turn")
        self.assertTrue(current)
        self.assertEqual(self.store.receive("owner", "late-mute", "Priority mute"), "accepted")
        event = self.runtime.note_turn(CALL, 1)
        with self.assertRaisesRegex(ProviderError, "voice-turn-interrupted"):
            self.runtime.handle_turn("Private fixture speech", event, lambda: current)
        with self.store.db() as db:
            self.assertIsNone(db.execute("SELECT 1 FROM messages WHERE event_id=?", (event,)).fetchone())
            self.assertIsNone(
                db.execute("SELECT 1 FROM voice_bridge_turns WHERE event_id=?", (event,)).fetchone()
            )
        self.assertEqual(self.model.contexts, [])

    def test_gather_resume_keeps_pre_mute_call_closed_and_allows_a_fresh_call(self):
        self.authenticate()
        self.assertEqual(self.store.receive("owner", "priority", "Priority mute"), "accepted")
        self.assertEqual(self.store.receive("owner", "resume", "Resume company"), "accepted")
        self.assertEqual(self.turn("This transcript came from the old call.")[0], "403 Forbidden")
        with self.store.db() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM voice_events").fetchone()[0], 0)
        self.assertEqual(self.model.contexts, [])

        self.authenticate(call_sid=CALL2)
        self.assertEqual(self.turn("123 + 456", call_sid=CALL2)[0], "200 OK")
        self.assertEqual(self.wait_turn(call_sid=CALL2), "ready")
        self.assertIn("579", self.request(f"/voice/result?call={CALL2}&turn=1", call_sid=CALL2)[1])

    def test_gather_resume_rejects_retired_call_when_callback_check_was_stale(self):
        self.authenticate()
        current = self.runtime.authorized(CALL, "voice.turn")
        self.assertTrue(current)
        self.assertEqual(self.store.receive("owner", "priority", "Priority mute"), "accepted")
        self.assertEqual(self.store.receive("owner", "resume", "Resume company"), "accepted")
        event = self.runtime.note_turn(CALL, 1)
        with self.assertRaisesRegex(ProviderError, "voice-turn-interrupted"):
            self.runtime.handle_turn("Private fixture speech", event, lambda: current)
        with self.store.db() as db:
            self.assertIsNone(db.execute("SELECT 1 FROM messages WHERE event_id=?", (event,)).fetchone())
        self.assertEqual(self.model.contexts, [])

    def test_signed_call_can_continue_after_the_model_deadline(self):
        self.authenticate()
        with patch.object(self.model, "respond", side_effect=ProviderError("reasoning-deadline-exceeded")):
            self.assertEqual(self.turn("Tell me about the workshop.")[0], "200 OK")
            self.assertEqual(self.wait_turn(), "ready")
        status, body = self.request(f"/voice/result?call={CALL}&turn=1")
        self.assertEqual(status, "200 OK")
        self.assertIn("I ran out of time before I could answer.", body)
        self.assertEqual(self.tasks(), [])
        with self.store.db() as db:
            detail = db.execute(
                "SELECT detail FROM activity WHERE event='voice-presentation' AND task_id=?",
                (voice_event_id(ACCOUNT, CALL, 1),),
            ).fetchone()
        self.assertEqual(json.loads(detail[0])["model_error"], "reasoning-deadline-exceeded")
        self.assertEqual(self.turn("Which project did we discuss?", sequence=2)[0], "200 OK")
        self.assertEqual(self.wait_turn(sequence=2), "ready")
        _, body = self.request(f"/voice/result?call={CALL}&turn=2")
        self.assertIn("The project is called Iris.", body)

    def test_exhausted_trial_link_has_bounded_wait_and_cannot_publish_late_result(self):
        adapter = self.runtime.adapter
        adapter.trial_mode = True
        self.authenticate()
        # Synthetic exact journal setup: the admitted first turn is the
        # final available link. No extra carrier link may be reserved.
        with adapter._db() as db:
            while adapter._links_left(db, CALL):
                slot = adapter._links_left(db, CALL)
                self.assertIsNotNone(adapter._reserve_link(db, CALL, f"fixture:{slot}"))
        entered, release = threading.Event(), threading.Event()
        original = adapter.handle_turn

        def held(*args, **kwargs):
            entered.set()
            release.wait(3)
            return original(*args, **kwargs)

        try:
            with patch("imperium.pilot.voice._TRIAL_FINAL_RESULT_WAIT", 0.1), patch.object(
                adapter, "handle_turn", side_effect=held
            ):
                status, body = self.turn("What is 2 plus 2?", sequence=1)
                self.assertTrue(entered.is_set())
                self.assertEqual(status, "200 OK")
                self.assertIn("Hangup", body)
                self.assertNotIn("2 + 2 = 4", body)
                release.set()
                self.assertEqual(self.wait_turn(sequence=1), "interrupted")
                status, duplicate = self.turn("What is 2 plus 2?", sequence=1)
                self.assertEqual(status, "200 OK")
                self.assertIn("Hangup", duplicate)
                self.assertNotIn("2 + 2 = 4", duplicate)
        finally:
            release.set()
        with adapter._db() as db:
            row = db.execute(
                "SELECT state,reply FROM voice_turns WHERE call_sid=? AND sequence=1", (CALL,)
            ).fetchone()
            self.assertEqual((row["state"], row["reply"]), ("interrupted", None))
            self.assertEqual(adapter._links_left(db, CALL), 0)
        self.assertEqual(self.model.contexts, [])
        self.assertEqual(self.tasks(), [])

    def test_trial_call_shares_redirects_across_slow_turns_and_a_fast_followup(self):
        self.runtime.adapter.trial_mode = True
        self.authenticate()
        with self.assertRaisesRegex(ProviderError, "voice-media-refused"):
            self.runtime.adapter.prepare_media(CALL)

        for sequence, duration in enumerate((18, 32), 1):
            self.model.block = True
            self.model.entered.clear()
            self.model.release.clear()
            start_time = self.now
            text = f"Tell me about the project for turn {sequence}."
            status, body = self.turn(text, sequence=sequence)
            self.assertEqual(status, "200 OK")
            self.assertTrue(self.model.entered.wait(1))
            self.assertEqual(self.turn(text, sequence=sequence), (status, body))
            self.assertEqual(
                self.request(f"/voice/result?call={CALL}&turn={sequence}&poll=8")[0], "403 Forbidden"
            )
            pauses, notices = [], []
            while (redirect := ElementTree.fromstring(body).find("Redirect")) is not None:
                node = ElementTree.fromstring(body)
                pause = int(node.find("Pause").attrib["length"])
                pauses.append(pause)
                notices.extend(say.text for say in node.findall("Say"))
                next_time = self.now + pause
                if start_time + duration <= next_time and not self.model.release.is_set():
                    self.now = start_time + duration
                    self.model.release.set()
                    self.assertEqual(self.wait_turn(sequence=sequence), "ready")
                self.now = next_time
                target = urlsplit(redirect.text)
                path = target.path + "?" + target.query
                status, body = self.request(path)
                self.assertEqual(status, "200 OK")
                self.assertEqual(self.request(path), (status, body))
                self.assertLessEqual(len(pauses), 2)
            self.assertEqual(pauses, [6, 26])
            self.assertEqual(notices, ["I'm still working on that."])
            self.assertIn(self.model.plan["reply"], body)
            self.assertIn(f"turn={sequence + 1}", body)
            # Persisted mode and reservations control this call after config changes.
            self.runtime.adapter.trial_mode = False

        # The final trial link has no redirect budget. A slow journal/worker
        # scheduling interval must not discard an otherwise fast verified answer.
        original = self.runtime.adapter.handle_turn
        def delayed(*args, **kwargs):
            time.sleep(0.35)
            return original(*args, **kwargs)

        with patch.object(self.runtime.adapter, "handle_turn", side_effect=delayed):
            with ThreadPoolExecutor(max_workers=2) as requests:
                first = requests.submit(self.turn, "What is 2 plus 2?", sequence=3)
                duplicate = requests.submit(self.turn, "What is 2 plus 2?", sequence=3)
                status, body = first.result(timeout=4)
                self.assertEqual(duplicate.result(timeout=4), (status, body))
        self.assertEqual(status, "200 OK")
        self.assertEqual(ElementTree.fromstring(body).find("Say").text, "2 + 2 = 4.")
        self.assertIn("Hangup", body)
        self.assertNotIn("Gather", body)
        with self.runtime.adapter._db() as db:
            targets = [
                row[0] for row in db.execute("SELECT target FROM voice_trial_links WHERE call_sid=?", (CALL,))
            ]
        self.assertEqual(
            set(targets),
            {"auth", "turn:1", "result:1:1", "result:1:2", "turn:2", "result:2:1", "result:2:2", "turn:3"},
        )
        self.assertEqual(len(self.model.contexts), 2)
        self.assertEqual(self.tasks(), [])

    def test_trial_poll_after_revocation_ends_without_announcing_or_emitting_a_reply(self):
        self.runtime.adapter.trial_mode = True
        self.authenticate()
        self.model.block = True
        status, first = self.turn("Tell me what you remember about the project.")
        self.assertEqual(status, "200 OK")
        self.assertIn("poll=1", first)
        self.assertTrue(self.model.entered.wait(1))
        self.store.revoke("owner", "voice.inbound")
        self.now += 6
        status, body = self.request(f"/voice/result?call={CALL}&turn=1&poll=1")
        self.model.release.set()
        self.assertEqual(status, "200 OK")
        self.assertEqual([node.tag for node in ElementTree.fromstring(body)], ["Hangup"])
        with self.runtime.adapter._db() as db:
            turn = db.execute("SELECT state,reply FROM voice_turns WHERE call_sid=?", (CALL,)).fetchone()
            self.assertEqual(tuple(turn), ("cancelled", None))
        self.assertEqual(self.tasks(), [])

    def test_trial_ready_reply_is_fenced_when_the_call_closes_during_budget_reservation(self):
        adapter = self.runtime.adapter
        adapter.trial_mode = True
        self.authenticate()
        reserve = adapter._reserve_link

        def close_during_reservation(db, sid, target, pause=0):
            reserved = reserve(db, sid, target, pause)
            if target == "turn:2":
                adapter._close_call(db, sid)
            return reserved

        with patch.object(adapter, "_reserve_link", side_effect=close_during_reservation):
            status, body = self.ready_trial_turn("What is 2 plus 2?")
        self.assertEqual(status, "200 OK")
        self.assertEqual([node.tag for node in ElementTree.fromstring(body)], ["Hangup"])
        self.assertEqual(self.model.contexts, [])

    def test_trial_wait_respects_the_call_deadline(self):
        self.runtime.adapter.trial_mode = True
        self.runtime.adapter.max_call_seconds = 30
        self.authenticate()
        self.now += 27
        self.model.block = True
        status, body = self.turn("Tell me where we left off.")
        self.assertEqual(status, "200 OK")
        self.assertEqual(ElementTree.fromstring(body).find("Pause").attrib["length"], "3")
        self.now += 3
        status, body = self.request(f"/voice/result?call={CALL}&turn=1&poll=1")
        self.model.release.set()
        self.assertEqual(status, "200 OK")
        self.assertEqual([node.tag for node in ElementTree.fromstring(body)], ["Hangup"])
        self.assertEqual(self.tasks(), [])

    def test_authenticated_phone_fast_reply_needs_no_model_and_replays_without_effects(self):
        self.pilot.daily_model_calls = 0
        self.authenticate()
        self.assertEqual(self.turn("123 + 456")[0], "200 OK")
        self.assertEqual(self.wait_turn(), "ready")
        status, body = self.request(f"/voice/result?call={CALL}&turn=1")
        self.assertEqual(status, "200 OK")
        self.assertIn("123 + 456 = 579.", body)
        self.assertEqual(self.turn("123 + 456")[0], "200 OK")
        self.assertEqual(self.turn("Is an hour and a half equal to ninety minutes?", sequence=2)[0], "200 OK")
        self.assertEqual(self.wait_turn(sequence=2), "ready")
        status, duration = self.request(f"/voice/result?call={CALL}&turn=2")
        self.assertEqual(status, "200 OK")
        self.assertIn("Yes, 1.5 hours equals 90 minutes.", duration)
        self.assertEqual(self.model.contexts, [])
        self.assertEqual(self.calls, [])
        self.assertFalse(any(task["kind"] in {"sms", "action"} for task in self.tasks()))
        with self.store.db() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM usage").fetchone()[0], 0)

    def fixture_mailbox(self):
        sends = []

        def create(**kwargs):
            sends.append(kwargs)
            return SimpleNamespace(
                sid="SM" + f"{len(sends):032x}",
                account_sid=ACCOUNT,
                from_=SERVICE,
                to=OWNER,
                direction="outbound-api",
            )

        sms = TwilioTextAdapter(
            account=ACCOUNT,
            user_number=OWNER,
            service_number=SERVICE,
            inbound_url=BASE + "/sms/owner/inbound",
            delivery_url=BASE + "/sms/owner/delivery",
            validate=self.validator.validate,
            create=create,
            fetch=lambda _: None,
        )
        self.pilot.sms_adapter = lambda _: sms
        self.pilot.sms_adapter.handoff_available = lambda account: account["id"] == "owner"
        return sends, Application(self.pilot, voice=self.services)

    def test_signed_text_handoff_closes_once_and_continues_in_owner_sms(self):
        sends, app = self.fixture_mailbox()
        self.authenticate()
        earlier = "My next workshop project is to repair a radio."
        self.model.plan = {"reply": "Let's talk through the radio repair.", "action": None}
        self.turn(earlier)
        self.assertEqual(self.wait_turn(), "ready")
        self.assertIn("radio repair", self.request(f"/voice/result?call={CALL}&turn=1")[1])
        utterance = "Actually, text me instead."
        self.assertEqual(self.turn(utterance, sequence=2)[0], "200 OK")
        self.assertEqual(self.wait_turn(sequence=2), "ready")
        self.assertIn("Redirect", self.turn(utterance, sequence=2)[1])
        result = f"/voice/result?call={CALL}&turn=2"
        _, queued = self.request(result, application=app)
        gather = ElementTree.fromstring(queued).find("Gather")
        self.assertIsNotNone(gather)
        self.assertIn("queued a text", gather.findtext("Say"))
        watch = gather.attrib["action"].removeprefix(BASE)
        self.assertTrue(watch.endswith("&turn=3&handoff=1"))
        [handoff] = self.tasks()
        self.assertEqual((handoff["kind"], handoff["state"]), ("sms", "waiting"))
        self.assertEqual(len(self.model.contexts), 1)
        self.assertTrue(self.pilot.run_once())
        [send] = sends
        self.assertEqual(
            (send["to"], send["from_"], send["body"]), (OWNER, SERVICE, "We can pick up here by text.")
        )
        self.assertEqual(self.store.task(handoff["id"])["state"], "submitted")
        _, submitted = self.request(result, application=app)
        self.assertIn("awaiting delivery", ElementTree.fromstring(submitted).findtext("Gather/Say"))
        status, _ = self.request(
            send["status_callback"].removeprefix(BASE),
            direction="outbound-api",
            fields={"MessageSid": "SM" + "0" * 31 + "1", "MessageStatus": "delivered"},
            application=app,
        )
        self.assertEqual(status, "204 No Content")
        self.assertEqual(self.store.task(handoff["id"])["state"], "delivered")
        ready = threading.Barrier(2, timeout=3)
        read_state = self.runtime.adapter.handoff_state

        def synchronized(*args):
            state = read_state(*args)
            ready.wait()
            return state

        with (
            patch.object(self.runtime.adapter, "handoff_state", side_effect=synchronized),
            ThreadPoolExecutor(2) as pool,
        ):
            replies = [pool.submit(self.request, watch, application=app) for _ in range(2)]
            documents = []
            for reply in replies:
                status, body = reply.result(timeout=5)
                self.assertEqual(status, "200 OK")
                documents.append(ElementTree.fromstring(body))
        self.assertCountEqual(
            [[element.tag for element in document] for document in documents], [["Say", "Hangup"], ["Hangup"]]
        )
        self.assertIn(
            "text was delivered",
            next(document.findtext("Say") for document in documents if document.find("Say") is not None),
        )
        for _, replay in (
            self.request(result),
            self.request(watch, application=app),
            self.turn(utterance, sequence=2),
            self.turn("A late callback must not start new work.", sequence=3),
            self.request("/voice/inbound"),
        ):
            self.assertEqual([element.tag for element in ElementTree.fromstring(replay)], ["Hangup"])
        with self.runtime.adapter._db() as db:
            row = db.execute(
                "SELECT state,sequence,epoch FROM voice_calls WHERE call_sid=?", (CALL,)
            ).fetchone()
            self.assertEqual(tuple(row), ("closed", 2, 1))
            row = db.execute(
                "SELECT state,reply FROM voice_turns WHERE call_sid=? AND sequence=2", (CALL,)
            ).fetchone()
            self.assertEqual(tuple(row), ("handed-off", None))
        self.assertEqual(
            self.request("/voice/status", fields={"CallStatus": "completed"})[0], "204 No Content"
        )
        status, _ = self.request(
            "/sms/owner/inbound",
            fields={"Body": "Can we keep going here?", "NumMedia": "0", "MessageSid": "SM" + "a" * 32},
            application=app,
        )
        self.assertEqual(status, "200 OK")
        for _ in range(5):
            if not self.pilot.run_once():
                break
        self.assertEqual(len(sends), 2)
        history = [item["content"] for item in self.model.contexts[-1]["history"]]
        self.assertIn(utterance, history)
        self.assertIn(earlier, history)
        self.assertEqual(self.calls, [])

    def test_signed_handoff_silence_keeps_call_after_unconfirmed_delivery(self):
        sends, app = self.fixture_mailbox()
        self.authenticate()
        self.turn("Text me instead.")
        self.assertEqual(self.wait_turn(), "ready")
        result = f"/voice/result?call={CALL}&turn=1"
        watch = f"/voice/turn?call={CALL}&turn=2&handoff=1"
        self.assertEqual(self.request(watch, application=app)[0], "403 Forbidden")
        _, pending = self.request(result, application=app)
        self.assertEqual(ElementTree.fromstring(pending).find("Gather").attrib["action"], BASE + watch)
        self.assertTrue(self.pilot.run_once())
        [send] = sends
        _, continued = self.request(watch, application=app)
        self.assertIn("couldn't verify", ElementTree.fromstring(continued).findtext("Gather/Say"))
        self.assertNotIn("handoff=1", continued)
        self.assertEqual(self.model.contexts, [])
        status, _ = self.request(
            send["status_callback"].removeprefix(BASE),
            direction="outbound-api",
            fields={"MessageSid": "SM" + "0" * 31 + "1", "MessageStatus": "delivered"},
            application=app,
        )
        self.assertEqual(status, "204 No Content")
        self.assertEqual(self.tasks()[0]["state"], "delivered")
        for duplicate in (watch, result):
            self.assertEqual(self.request(duplicate, application=app), ("200 OK", continued))
        self.turn("123 + 456", sequence=2)
        self.assertEqual(self.wait_turn(sequence=2), "ready")
        _, reply = self.request(f"/voice/result?call={CALL}&turn=2", application=app)
        self.assertIn("579", reply)
        self.assertEqual(len(sends), 1)

    def test_repeated_voice_handoff_on_the_signed_call_watches_the_original_text(self):
        sends, app = self.fixture_mailbox()
        self.authenticate()
        self.turn("Text me instead.")
        self.assertEqual(self.wait_turn(), "ready")
        _, queued = self.request(f"/voice/result?call={CALL}&turn=1", application=app)
        watch = ElementTree.fromstring(queued).find("Gather").attrib["action"].removeprefix(BASE)
        self.assertTrue(self.pilot.run_once())
        [send] = sends

        self.assertEqual(
            self.request(watch, fields={"SpeechResult": "Text me instead."}, application=app)[0], "200 OK"
        )
        self.assertEqual(self.wait_turn(sequence=2), "ready")
        _, waiting = self.request(f"/voice/result?call={CALL}&turn=2", application=app)
        gather = ElementTree.fromstring(waiting).find("Gather")
        self.assertIn("awaiting delivery", gather.findtext("Say"))
        next_watch = gather.attrib["action"].removeprefix(BASE)
        self.assertTrue(next_watch.endswith("turn=3&handoff=1"))
        self.assertEqual(len(self.tasks()), 1)
        self.assertFalse(self.pilot.run_once())

        status, _ = self.request(
            send["status_callback"].removeprefix(BASE),
            direction="outbound-api",
            fields={"MessageSid": "SM" + "0" * 31 + "1", "MessageStatus": "delivered"},
            application=app,
        )
        self.assertEqual(status, "204 No Content")
        _, done = self.request(next_watch, application=app)
        self.assertEqual([node.tag for node in ElementTree.fromstring(done)], ["Say", "Hangup"])
        self.assertIn("delivered", done)
        self.assertEqual(len(sends), 1)
        self.assertEqual(self.model.contexts, [])

    def test_trial_handoff_saves_the_last_hop_for_speech(self):
        sends, app = self.fixture_mailbox()
        self.runtime.adapter.trial_mode = True
        self.authenticate()
        with self.runtime.adapter._db() as db:
            for index in range(5):
                self.assertEqual(self.runtime.adapter._reserve_link(db, CALL, f"used:{index}"), 0)
        status, body = self.ready_trial_turn("Text me instead.")
        self.assertEqual(status, "200 OK")
        gather = ElementTree.fromstring(body).find("Gather")
        self.assertIsNotNone(gather)
        self.assertIn("couldn't verify", gather.findtext("Say"))
        self.assertTrue(gather.attrib["action"].endswith("&turn=2"))
        with self.runtime.adapter._db(read_only=True) as db:
            self.assertEqual(self.runtime.adapter._links_left(db, CALL), 0)
        watch = f"/voice/turn?call={CALL}&turn=2&handoff=1"
        self.assertEqual(self.request(watch, application=app)[0], "403 Forbidden")
        self.assertTrue(self.pilot.run_once())
        self.assertEqual(len(sends), 1)

    def test_cross_channel_mail_recipient_answer_on_signed_phone_uses_delivered_text(self):
        sends, app = self.fixture_mailbox()
        self.pilot.capabilities.update(GOOGLE_CAPABILITIES)
        self.pilot.daily_model_calls = 0
        contacts.save(self.store, "owner", "Alex Chen", "first@example.test")
        contacts.save(self.store, "owner", "Alex Rivera", "second@example.test")
        status, _ = self.request(
            "/sms/owner/inbound",
            fields={
                "Body": 'Draft an email to Alex with subject "Arrival" and body "Ten minutes late."',
                "NumMedia": "0",
                "MessageSid": "SM" + "a" * 32,
            },
            application=app,
        )
        self.assertEqual(status, "200 OK")
        self.assertTrue(self.pilot.run_once())
        self.assertTrue(self.pilot.run_once())
        [question] = sends
        self.assertIn("Alex Rivera", question["body"])
        self.assertEqual(
            self.request(
                question["status_callback"].removeprefix(BASE),
                direction="outbound-api",
                fields={"MessageSid": "SM" + f"{1:032x}", "MessageStatus": "delivered"},
                application=app,
            )[0],
            "204 No Content",
        )
        self.now += 1
        self.authenticate()
        self.assertEqual(self.turn("Alex Rivera")[0], "200 OK")
        self.assertEqual(self.wait_turn(), "ready")
        status, body = self.request(f"/voice/result?call={CALL}&turn=1", application=app)
        self.assertEqual(status, "200 OK")
        self.assertIn("Approve the exact action by SMS", body)
        [action] = [item for item in self.tasks() if item["kind"] == "action"]
        self.assertEqual((action["state"], action["approved_until"]), ("proposed", None))
        self.assertEqual(self.store.task(action["id"])["args"]["arguments"]["to"], "second@example.test")
        self.assertFalse(self.model.contexts)

    def test_signed_call_continues_a_clock_question_as_an_exact_calendar_review(self):
        self.now = datetime.fromisoformat("2026-12-08T18:00:00+00:00").timestamp()
        self.store.grant("owner", "voice.inbound", {}, self.now + 3600)
        sends, app = self.fixture_mailbox()
        self.pilot.capabilities.update(GOOGLE_CAPABILITIES)
        self.pilot.daily_model_calls = 0
        self.model.plan = {
            "action": {
                "name": "calendar.plan",
                "arguments": {
                    "operation": "calendar.availability",
                    "day": {"kind": "today"},
                    "start_time": "10:00",
                    "end_time": "11:00",
                },
            },
            "reply": "",
        }
        self.authenticate()
        for sequence, text in enumerate(
            (
                "Check my primary calendar this Thursday from ten am to eleven am actually Friday at for.",
                "between two p m and two thirty p m",
            ),
            1,
        ):
            self.assertEqual(self.turn(text, sequence=sequence)[0], "200 OK")
            self.assertEqual(self.wait_turn(sequence=sequence), "ready")
            status, body = self.request(f"/voice/result?call={CALL}&turn={sequence}", application=app)
            self.assertEqual(status, "200 OK")
            if sequence == 1:
                self.assertIn("final start and end times", body)
                self.assertFalse(any(task["kind"] == "action" for task in self.tasks()))
            else:
                self.assertIn("Approve the exact action by SMS", body)
        self.assertEqual(self.model.contexts, [])
        [action] = [task for task in self.tasks() if task["kind"] == "action"]
        self.assertEqual((action["state"], action["approved_until"]), ("proposed", None))
        self.assertTrue(self.pilot.run_once())
        self.assertEqual(len(sends), 1)
        self.assertEqual(
            self.store.task(action["id"])["args"]["arguments"],
            {
                "calendar_ids": ["primary"],
                "time_min": "2026-12-11T14:00:00-06:00",
                "time_max": "2026-12-11T14:30:00-06:00",
            },
        )
        self.assertIn('Calendars: "primary"', sends[0]["body"].splitlines())
        self.assertIn('From: "2026-12-11T14:00:00-06:00"', sends[0]["body"].splitlines())
        self.assertIn('Until: "2026-12-11T14:30:00-06:00"', sends[0]["body"].splitlines())

    def test_signed_call_correction_tool_wait_and_verified_calendar_followup(self):
        self.signed_call_correction(trial=False)

    def test_trial_signed_call_correction_tool_wait_and_verified_calendar_followup(self):
        self.signed_call_correction(trial=True)

    def signed_call_correction(self, *, trial):
        sends, app = self.fixture_mailbox()
        http = GoogleHTTP()
        tokens = EncryptedTokenStore(Path(self.temp.name) / "google-fixture", Fernet.generate_key())
        tokens.save(
            "owner",
            {
                "access_token": "fixture-access",
                "refresh_token": "fixture-refresh",
                "expires_at": self.now + 3600,
                "scopes": list(SCOPES),
                "email": "owner@example.test",
                "subject": "fixture-owner",
            },
        )
        self.pilot.capabilities.update(GOOGLE_CAPABILITIES)
        self.pilot.connector = lambda account: GoogleConnector(
            account, tokens, session=http, clock=lambda: self.now
        )

        def speak(sequence, text):
            slow_trial = trial and sequence == 1
            if slow_trial:
                self.model.block = True
            began = self.now
            turn = self.ready_trial_turn if trial and not slow_trial else self.turn
            status, body = turn(text, sequence=sequence)
            self.assertEqual(status, "200 OK")
            if trial:
                pauses = []
                while (redirect := ElementTree.fromstring(body).find("Redirect")) is not None:
                    pause = int(ElementTree.fromstring(body).find("Pause").attrib["length"])
                    pauses.append(pause)
                    self.assertLessEqual(len(pauses), 2)
                    due = self.now + pause
                    if slow_trial and due >= began + 18 and not self.model.release.is_set():
                        self.now = began + 18
                        self.model.release.set()
                        self.assertEqual(self.wait_turn(sequence=sequence), "ready")
                    self.now = due
                    target = urlsplit(redirect.text)
                    status, body = self.request(target.path + "?" + target.query, application=app)
                    self.assertEqual(status, "200 OK")
                self.assertEqual(pauses, [6, 26] if slow_trial else [])
                self.model.block = False
                return ElementTree.fromstring(body).findtext(".//Say")
            self.assertEqual(self.wait_turn(sequence=sequence), "ready")
            status, body = self.request(f"/voice/result?call={CALL}&turn={sequence}", application=app)
            self.assertEqual(status, "200 OK")
            return ElementTree.fromstring(body).findtext("Gather/Say")

        def sms(number, body):
            receipt = "SM" + f"{number:032x}"
            status, _ = self.request(
                "/sms/owner/inbound",
                fields={"Body": body, "NumMedia": "0", "MessageSid": receipt},
                application=app,
            )
            self.assertEqual(status, "200 OK")
            return receipt

        def advance(task_id, state):
            for _ in range(12):
                if self.store.task(task_id)["state"] == state:
                    return
                self.assertTrue(self.pilot.run_once())
            self.fail(f"The fixture task did not reach {state}.")

        def deliver(send):
            index = next(index for index, item in enumerate(sends, 1) if item is send)
            status, _ = self.request(
                send["status_callback"].removeprefix(BASE),
                direction="outbound-api",
                fields={"MessageSid": "SM" + f"{index:032x}", "MessageStatus": "delivered"},
                application=app,
            )
            self.assertEqual(status, "204 No Content")

        self.runtime.adapter.trial_mode = trial
        self.authenticate()
        self.model.plan = {
            "action": {
                "name": "calendar.plan",
                "arguments": {
                    "operation": "calendar.create",
                    "day": {"kind": "date", "value": "2026-12-02"},
                    "start_time": "13:00",
                    "end_time": "13:30",
                    "timezone": "America/Chicago",
                    "calendar_id": "primary",
                    "summary": "Radio practice",
                    "send_updates": "none",
                },
            },
            "reply": "",
        }
        initial = speak(
            1,
            "Create Radio practice on Wednesday December 2, 2026, actually Thursday December 3, 2026, "
            "from 2 PM to 2:30 PM America/Chicago on my primary calendar.",
        )
        self.assertIn("Approve the exact action by SMS", initial)
        [old] = [row for row in self.tasks() if row["kind"] == "action"]
        self.assertTrue(self.pilot.run_once())
        first_review = sends[-1]
        self.assertIn("APPROVE " + old["id"], first_review["body"])
        self.assertIn('Starts: "2026-12-03T14:00:00-06:00"', first_review["body"].splitlines())
        self.assertEqual(
            self.store.task(old["id"])["args"]["calendar_plan"]["proposal"], self.model.plan["action"]
        )
        deliver(first_review)
        old_approval = sms(100, "APPROVE " + old["id"])
        advance(old["id"], "waiting")
        self.assertEqual(http.calls, [])
        approval_turn = identity("owner", "conversation", old_approval)
        old_ack = identity("owner", "sms", approval_turn + ":reply:0")
        self.assertEqual(self.store.task(old_ack)["state"], "waiting")
        legacy_ack = self.store.enqueue(
            "owner",
            "sms",
            {"body": "Approved. I'll check current permissions and run it."},
            "legacy-approval-notice",
            parent=approval_turn,
        )

        repaired = speak(2, "Actually, Friday December 4, 2026, same time.")
        self.assertIn("old approval doesn't apply", repaired)
        retired = self.store.task(old["id"])
        self.assertEqual((retired["state"], retired["approved_until"]), ("cancelled", None))
        _, replacement = [row for row in self.tasks() if row["kind"] == "action"]
        self.assertEqual((replacement["state"], replacement["approved_until"]), ("proposed", None))
        self.assertEqual(len(self.model.contexts), 1)
        (review_task,) = [
            row for row in self.tasks() if row["parent"] == replacement["id"] and row["kind"] == "sms"
        ]
        advance(review_task["id"], "submitted")
        for obsolete in (old_ack, legacy_ack):
            self.assertEqual(self.store.task(obsolete)["state"], "failed")
        self.assertFalse(any("recorded your approval" in item["body"] for item in sends))
        corrected_review = sends[-1]
        self.assertIn("APPROVE " + replacement["id"], corrected_review["body"])
        expected = self.store.task(replacement["id"])["args"]["arguments"]
        self.assertEqual(expected["start"], "2026-12-04T14:00:00-06:00")
        self.assertEqual(expected["end"], "2026-12-04T14:30:00-06:00")
        self.assertEqual(expected["timezone"], "America/Chicago")
        for label, field in (("Starts", "start"), ("Ends", "end"), ("Time zone", "timezone")):
            self.assertIn(f'{label}: "{expected[field]}"', corrected_review["body"].splitlines())
        deliver(corrected_review)

        sms(100, "APPROVE " + old["id"])  # Replay the previously accepted Thursday approval.
        replacement_approval = sms(101, "APPROVE " + replacement["id"])
        advance(replacement["id"], "waiting")
        replacement_turn = identity("owner", "conversation", replacement_approval)
        replacement_ack = identity("owner", "sms", replacement_turn + ":reply:0")
        advance(replacement_ack, "submitted")
        self.assertIn("recorded your approval", sends[-1]["body"])
        self.assertEqual(self.store.task(replacement["id"])["state"], "waiting")
        self.assertEqual(http.create_count, 0)
        checking, release = threading.Event(), threading.Event()

        def verify_after_write():
            checking.set()
            if not release.wait(8):
                raise AssertionError("fixture verification was not released")

        def before_write():
            http.before = verify_after_write

        def before_lookup():
            http.before = before_write

        http.before = before_lookup
        with ThreadPoolExecutor(1) as pool:
            work = pool.submit(self.pilot.run_once)
            try:
                self.assertTrue(checking.wait(4))
                self.assertEqual(http.create_count, 1)
                staged = self.store.task(replacement["id"])
                self.assertEqual(
                    (staged["state"], staged["stage"], staged["result"]), ("running", "issuing", None)
                )
                self.model.plan = {
                    "action": {"name": "task.status", "arguments": {"family": "calendar"}},
                    "reply": "It is on the calendar.",
                }
                pending = speak(3, "Is the radio practice on my calendar yet?")
                self.assertIn("still working", pending)
                self.assertIn("don't have a verified result", pending)
                self.assertNotIn("Google Calendar last confirmed", pending)
                self.model.plan = {"action": None, "reply": "Start with the batteries and power switch."}
                ordinary = speak(4, "What can I check on the radio while I wait?")
                self.assertIn("batteries", ordinary)
                self.assertFalse(any("Confirmed in Google Calendar" in item["body"] for item in sends))
                self.model.plan = {
                    "action": {"name": "task.status", "arguments": {"family": "calendar"}},
                    "reply": "I'm still waiting.",
                }
                if not trial:
                    self.assertEqual(self.turn("Any update on that calendar event?", sequence=5)[0], "200 OK")
                    self.assertEqual(self.wait_turn(sequence=5), "ready")
            finally:
                release.set()
            self.assertTrue(work.result(timeout=5))

        record = self.store.task(replacement["id"])
        self.assertEqual(record["state"], "verified")
        if trial:
            status, body = self.ready_trial_turn("Any update on that calendar event?", sequence=5)
            self.assertIn("Hangup", body)
            self.assertNotIn("Gather", body)
            with self.runtime.adapter._db() as db:
                self.assertEqual(db.execute("SELECT count(*) FROM voice_trial_links").fetchone()[0], 8)
        model_calls, provider_calls = len(self.model.contexts), len(http.calls)
        if not trial:
            status, body = self.request(f"/voice/result?call={CALL}&turn=5", application=app)
        self.assertEqual(status, "200 OK")
        self.assertIn("Google Calendar last confirmed", body)
        self.assertIn("Friday, December 4th, 2026", body)
        self.assertNotIn("still working", body)
        self.assertEqual((len(self.model.contexts), len(http.calls)), (model_calls, provider_calls))
        [((calendar, event_id), event)] = list(http.events.items())
        self.assertEqual((calendar, event_id), ("primary", record["result"]["external_id"]))
        self.assertEqual(event["summary"], expected["summary"])
        self.assertEqual(event["start"], {"dateTime": expected["start"], "timeZone": expected["timezone"]})
        self.assertEqual(event["end"], {"dateTime": expected["end"], "timeZone": expected["timezone"]})
        self.assertEqual(event["attendees"], [])
        (post,) = [request for request in http.calls if request[0] == "POST"]
        self.assertEqual(post[2]["params"], {"sendUpdates": "none"})
        sms(101, "APPROVE " + replacement["id"])
        for _ in range(12):
            if not self.pilot.run_once():
                break
        else:
            self.fail("The fixture worker did not drain.")
        (followup,) = [item for item in sends if "Confirmed in Google Calendar" in item["body"]]
        self.assertEqual((followup["to"], followup["from_"]), (OWNER, SERVICE))
        self.assertIn("Fri, Dec 4, 2026 at 2:00 PM CST", followup["body"])
        self.assertNotIn("Thu,", followup["body"])
        deliver(followup)
        (receipt_task,) = [
            row
            for row in self.tasks()
            if row["parent"] == replacement["id"] and row["kind"] == "sms" and row["id"] != review_task["id"]
        ]
        self.assertEqual(self.store.task(receipt_task["id"])["state"], "delivered")
        self.assertEqual((http.create_count, len(http.events)), (1, 1))
        read_status = self.runtime.adapter.refresh_reply

        def revoke_after_read(*args):
            reply = read_status(*args)
            self.assertIn("Google Calendar last confirmed", reply)
            self.store.revoke("owner", "google")
            return reply

        with patch.object(self.runtime.adapter, "refresh_reply", side_effect=revoke_after_read):
            if trial:
                status, body = self.turn("Any update on that calendar event?", sequence=5)
            else:
                status, body = self.request(f"/voice/result?call={CALL}&turn=5", application=app)
        self.assertEqual(status, "200 OK")
        self.assertEqual([element.tag for element in ElementTree.fromstring(body)], ["Hangup"])
        self.assertEqual((len(self.model.contexts), len(http.calls)), (model_calls, provider_calls))

    def test_phone_issuing_status_becomes_uncertain_when_worker_lease_expires(self):
        target = self.store.enqueue(
            "owner",
            "action",
            {"name": "calendar.create", "arguments": {"summary": "Practice"}},
            "lease-status",
        )
        task = self.store.claim(lease_seconds=5)
        self.assertEqual(task["id"], target)
        self.assertTrue(self.store.mark_issuing(task))
        self.authenticate()
        self.turn("STATUS " + target)
        self.assertEqual(self.wait_turn(), "ready")
        _, active = self.request(f"/voice/result?call={CALL}&turn=1")
        self.assertIn("still working", active)
        self.now += 5
        _, expired = self.request(f"/voice/result?call={CALL}&turn=1")
        self.assertIn("An attempt may have reached the provider", expired)
        self.assertNotIn("still working", expired)
        self.assertEqual(self.store.task(target)["state"], "running")
        self.assertEqual(self.model.contexts, [])

    def test_phone_reply_replay_drops_a_removed_receipt(self):
        args = {
            "summary": "Private practice label",
            "start": "2026-12-04T14:00:00-06:00",
            "end": "2026-12-04T14:30:00-06:00",
            "timezone": "America/Chicago",
        }
        target = self.store.enqueue(
            "owner", "action", {"name": "calendar.create", "arguments": args}, "removed-phone-receipt"
        )
        receipt = {
            "provider": "google",
            "operation": "calendar.create",
            "external_id": "fixture-calendar-event",
            "verified": True,
            "retrieved_at": utc(self.now),
            "data": {
                "calendar_id": "primary",
                "event_id": "fixture-calendar-event",
                "etag": "fixture-version",
                "summary": args["summary"],
                "start": {"dateTime": args["start"], "timeZone": args["timezone"]},
                "end": {"dateTime": args["end"], "timeZone": args["timezone"]},
                "attendees": [],
                "status": "verified-current-event",
            },
        }
        with self.store.db() as db:
            db.execute("UPDATE tasks SET state='verified',result=? WHERE id=?", (encode(receipt), target))
        self.authenticate()
        self.turn("STATUS " + target)
        self.assertEqual(self.wait_turn(), "ready")
        result = f"/voice/result?call={CALL}&turn=1"
        _, verified = self.request(result)
        self.assertIn(args["summary"], verified)
        self.assertIn("Google Calendar last confirmed", verified)
        with self.store.db() as db:
            db.execute("UPDATE tasks SET state='uncertain',stage='issuing',result=NULL WHERE id=?", (target,))
        _, uncertain = self.request(result)
        self.assertIn("An attempt may have reached the provider", uncertain)
        self.assertNotIn(args["summary"], uncertain)
        self.assertNotIn("Google Calendar last confirmed", uncertain)
        with self.store.db() as db:
            db.execute(
                "DELETE FROM messages WHERE account_id='owner' AND event_id=? AND role='assistant'",
                (voice_event_id(ACCOUNT, CALL, 1),),
            )
        _, missing = self.request(result)
        self.assertIn("That work isn't available in this context", missing)
        self.assertNotIn(args["summary"], missing)
        self.assertEqual(self.model.contexts, [])

    def test_expired_text_handoff_leaves_authenticated_call_open(self):
        self.pilot.sms_adapter.handoff_available = lambda _: True
        self.authenticate()
        self.turn("Text me instead.")
        self.assertEqual(self.wait_turn(), "ready")
        self.now += 121
        status, body = self.request(f"/voice/result?call={CALL}&turn=1")
        self.assertEqual(status, "200 OK")
        document = ElementTree.fromstring(body)
        self.assertIn("couldn't go through", document.findtext("Gather/Say"))
        self.assertNotIn("queued a text", body)
        self.turn("123 + 456", sequence=2)
        self.assertEqual(self.wait_turn(sequence=2), "ready")
        self.assertIn("579", self.request(f"/voice/result?call={CALL}&turn=2")[1])
        self.assertFalse(self.pilot.run_once())
        [handoff] = self.tasks()
        self.assertEqual(handoff["state"], "failed")
        self.assertEqual(handoff["attempts"], 0)

    def test_late_context_check_cannot_replace_closed_handoff_with_a_gather(self):
        sends, app = self.fixture_mailbox()
        self.authenticate()
        self.turn("Text me instead.")
        self.assertEqual(self.wait_turn(), "ready")
        self.assertTrue(self.pilot.run_once())
        [send] = sends
        self.assertEqual(
            self.request(
                send["status_callback"].removeprefix(BASE),
                direction="outbound-api",
                fields={"MessageSid": "SM" + "0" * 31 + "1", "MessageStatus": "delivered"},
                application=app,
            )[0],
            "204 No Content",
        )
        result = f"/voice/result?call={CALL}&turn=1"
        entered, resume = threading.Event(), threading.Event()
        context_current = self.runtime.adapter._context_current
        main = threading.current_thread()

        def delayed(*args):
            if threading.current_thread() is not main:
                entered.set()
                if not resume.wait(5):
                    raise AssertionError("late result was not released")
            return context_current(*args)

        with patch.object(self.runtime.adapter, "_context_current", side_effect=delayed):
            with ThreadPoolExecutor(1) as pool:
                pending = pool.submit(self.request, result)
                try:
                    self.assertTrue(entered.wait(3))
                    _, body = self.request(result)
                    self.assertEqual(
                        [element.tag for element in ElementTree.fromstring(body)], ["Say", "Hangup"]
                    )
                    self.assertEqual(
                        self.store.receive("owner", "late-scope", "Company on private-crew"), "accepted"
                    )
                finally:
                    resume.set()
                status, body = pending.result(timeout=5)
        self.assertEqual(status, "200 OK")
        self.assertEqual([element.tag for element in ElementTree.fromstring(body)], ["Hangup"])
        with self.runtime.adapter._db() as db:
            state = db.execute("SELECT state FROM voice_turns WHERE call_sid=?", (CALL,)).fetchone()[0]
        self.assertEqual(state, "handed-off")

    def test_missing_text_route_keeps_voice_open(self):
        self.authenticate()
        self.turn("Text me instead.")
        self.assertEqual(self.wait_turn(), "ready")
        _, body = self.request(f"/voice/result?call={CALL}&turn=1")
        self.assertIn("couldn't start", ElementTree.fromstring(body).findtext("Gather/Say"))
        self.assertEqual(self.tasks(), [])
        self.assertEqual(self.model.contexts, [])

    def test_phone_keeps_listening_if_sms_contact_is_revoked_before_result(self):
        self.pilot.sms_adapter.handoff_available = lambda _: True
        self.authenticate()
        self.turn("Text me instead.")
        self.assertEqual(self.wait_turn(), "ready")
        self.store.set_preferences("owner", {"preferred_channels": ["voice"]})
        _, body = self.request(f"/voice/result?call={CALL}&turn=1")
        self.assertIn("stay on the call", ElementTree.fromstring(body).findtext("Gather/Say"))
        self.assertTrue(self.pilot.run_once())
        [handoff] = self.tasks()
        self.assertEqual((handoff["state"], handoff["stage"]), ("failed", "ready"))

    def test_signed_phone_claim_is_withheld_and_status_is_host_rendered(self):
        self.model.plan = {"action": None, "reply": "Your appointment was booked."}
        self.authenticate()
        self.turn("Book an appointment.")
        self.assertEqual(self.wait_turn(), "ready")
        _, body = self.request(f"/voice/result?call={CALL}&turn=1")
        self.assertNotIn("Your appointment was booked", body)
        task_id = self.store.enqueue(
            "owner",
            "action",
            {"name": "calendar.create", "arguments": {"summary": "Fixture"}},
            "fixture-appointment",
            state="proposed",
        )
        self.turn("status " + task_id, sequence=2)
        self.assertEqual(self.wait_turn(sequence=2), "ready")
        _, body = self.request(f"/voice/result?call={CALL}&turn=2")
        self.assertIn("waiting for exact approval", body)
        self.assertEqual(len(self.model.contexts), 1)
        self.assertEqual(self.store.task(task_id)["attempts"], 0)
        with self.store.db() as db:
            rows = db.execute(
                "SELECT detail FROM activity WHERE event='voice-presentation' ORDER BY id"
            ).fetchall()
            persisted = db.execute(
                "SELECT content,journal_reply FROM messages WHERE account_id='owner' AND event_id=? AND role='assistant'",
                (voice_event_id(ACCOUNT, CALL, 2),),
            ).fetchone()
        self.assertEqual(len(rows), 2)
        self.assertIn('"decision":"withheld"', rows[0][0])
        self.assertIn(task_id, rows[1][0])
        self.assertNotIn("Your appointment was booked", rows[0][0])
        self.assertIn("waiting for exact approval", persisted["content"])
        self.assertEqual(persisted["journal_reply"], 1)

    def test_signed_phone_short_followup_reads_committed_sms_work_without_model(self):
        from imperium.pilot.contracts import Evidence
        from imperium.pilot.revisions import link_action

        payload = {"to": "crew@example.test", "subject": "Review recap", "body": "The exact note."}
        self.assertEqual(self.store.receive("owner", "sms-work", "Draft a recap."), "accepted")
        self.assertTrue(self.store.finish(self.store.claim(), "verified"))
        action = self.store.enqueue(
            "owner", "action", {"name": "gmail.send", "arguments": payload}, "verified-sms-work"
        )
        receipt = Evidence(
            "google",
            "gmail.send",
            "sent1",
            utc(self.now),
            {
                "status": "verified-in-sent-mailbox",
                "message_id": "sent1",
                "thread_id": "thread1",
                "to": payload["to"],
                "subject": payload["subject"],
            },
        )
        with self.store.db() as db:
            link_action(db, "owner", "sms-work", action)
        self.assertTrue(self.store.finish(self.store.claim(), "verified", result=receipt.as_dict()))
        self.pilot.daily_model_calls = 0
        self.authenticate()
        self.turn("Is that done?")
        self.assertEqual(self.wait_turn(), "ready")
        _, body = self.request(f"/voice/result?call={CALL}&turn=1")
        self.assertIn("Recipient delivery is unconfirmed.", body)
        self.assertIn("crew@example.test", body)
        self.assertEqual(self.model.contexts, [])
        with self.store.db() as db:
            activity = db.execute("SELECT detail FROM activity WHERE event='voice-presentation'").fetchone()
            self.assertEqual(db.execute("SELECT count(*) FROM tasks WHERE kind='action'").fetchone()[0], 1)
        self.assertEqual(json.loads(activity[0])["work_status"]["task_id"], action)

    def test_signed_phone_reads_a_home_draft_from_the_current_company_context(self):
        from imperium.pilot.presence import inspect

        self.authenticate()
        self.assertEqual(
            self.store.receive("owner", "phone-company-habitat", "Company on habitat"), "accepted"
        )
        payload = {"to": "home@example.test", "subject": "Private", "body": "Only for home."}
        self.turn("HOME QUEUE " + json.dumps(payload))
        self.assertEqual(self.wait_turn(), "ready")
        _, queued = self.request(f"/voice/result?call={CALL}&turn=1")
        [draft] = inspect(self.store, "owner", "habitat")["drafts"]
        self.assertIn(draft["id"], queued)
        self.turn("HOME STATUS " + draft["id"], sequence=2)
        self.assertEqual(self.wait_turn(sequence=2), "ready")
        _, body = self.request(f"/voice/result?call={CALL}&turn=2")
        self.assertIn(
            "saved locally and hasn't been submitted for review",
            ElementTree.fromstring(body).findtext(".//Say"),
        )
        self.assertNotIn(payload["body"], body)
        self.assertEqual(self.model.contexts, [])
        self.assertFalse(any(task["kind"] == "action" for task in self.tasks()))

    def test_spoken_calendar_read_reaches_signed_phone_with_partial_coverage(self):
        self.authenticate()
        args = {
            "calendar_id": "primary",
            "time_min": "2026-11-17T14:00:00Z",
            "time_max": "2026-11-18T00:00:00Z",
        }
        target = self.store.enqueue(
            "owner", "action", {"name": "calendar.list", "arguments": args}, "phone-calendar-list"
        )
        receipt = {
            "provider": "google",
            "operation": "calendar.list",
            "external_id": "primary",
            "verified": True,
            "retrieved_at": utc(self.now),
            "data": {
                "events": [
                    {"summary": "Off site", "start": {"date": "2026-11-17"}, "end": {"date": "2026-11-18"}}
                ],
                "coverage": "selected-owned-calendar-only",
                "complete": False,
            },
        }
        with self.store.db() as db:
            db.execute("UPDATE tasks SET state='verified',result=? WHERE id=?", (encode(receipt), target))
        self.turn("status " + target)
        self.assertEqual(self.wait_turn(), "ready")
        status, body = self.request(f"/voice/result?call={CALL}&turn=1")
        self.assertEqual(status, "200 OK")
        spoken = ElementTree.fromstring(body).findtext(".//Say")
        self.assertIn("calendar results I saved", spoken)
        self.assertIn("all day on Tuesday, November 17th, 2026", spoken)
        self.assertNotIn("2026-11-17", spoken)
        self.assertIn("More events may be available", spoken)
        self.assertIn("It doesn't say when you're free", spoken)
        self.assertEqual(self.store.task(target)["result"], receipt)
        self.assertEqual(self.model.contexts, [])
        self.assertEqual(self.calls, [])

    def test_status_lineage_targetless_reply_reaches_signed_phone_result(self):
        self.assertEqual(self.store.receive("owner", "draft-before-call", "Draft an email"), "accepted")
        draft = self.store.claim()
        args = {"to": "sam@example.test", "subject": "Before correction", "body": "Meet Thursday?"}
        self.assertTrue(self.store.propose(draft, "gmail.send", args, False))
        original = self.store.task(draft["id"])["result"]["action"]
        with self.store.db() as db:
            db.execute("UPDATE tasks SET state='delivered' WHERE kind='sms' AND state='waiting'")

        self.authenticate()
        self.model.plan = {"action": {"name": "task.status", "arguments": {}}, "reply": ""}
        self.model.block = True
        self.turn("Where are we with that draft?")
        self.assertTrue(self.model.entered.wait(2))
        self.assertEqual(
            self.store.receive(
                "owner", "concurrent-repair", f'REVISE {original}: subject exactly: "Changed"'
            ),
            "accepted",
        )
        repair = self.store.claim()
        self.assertTrue(
            self.store.propose(
                repair,
                "gmail.send",
                args | {"subject": "Changed"},
                False,
                revision_id=repair["args"]["revision_id"],
            )
        )
        replacement = self.store.task(repair["id"])["result"]["action"]
        self.model.release.set()
        self.assertEqual(self.wait_turn(), "ready")
        status, body = self.request(f"/voice/result?call={CALL}&turn=1")
        self.assertEqual(status, "200 OK")
        spoken = ElementTree.fromstring(body).findtext(".//Say")
        self.assertEqual(spoken, "That request changed. Ask me again for its current status.")
        self.assertIsNone(self.store.task(replacement)["approved_until"])
        self.assertEqual(self.calls, [])

    def test_cached_normal_phone_reply_cannot_emit_after_company_switch(self):
        self.authenticate()
        self.turn("What project did we discuss?")
        self.assertEqual(self.wait_turn(), "ready")
        self.assertEqual(
            self.store.receive("owner", "phone-company-switch", "Company on private-crew"), "accepted"
        )
        status, body = self.request(f"/voice/result?call={CALL}&turn=1")
        self.assertEqual(status, "200 OK")
        self.assertNotIn("The project is called Iris", body)
        self.assertIn("Gather", body)
        with self.runtime.adapter._db() as db:
            turn = db.execute(
                "SELECT state,reply FROM voice_turns WHERE call_sid=? AND sequence=1", (CALL,)
            ).fetchone()
        self.assertEqual((turn["state"], turn["reply"]), ("interrupted", None))
        self.turn("Short game", sequence=2)
        self.assertEqual(self.wait_turn(sequence=2), "ready")
        _, body = self.request(f"/voice/result?call={CALL}&turn=2")
        self.assertIn("word chain", body)

    def test_phone_context_callback_failure_clears_ready_reply(self):
        self.authenticate()
        self.turn("What project did we discuss?")
        self.assertEqual(self.wait_turn(), "ready")

        def unavailable(*_):
            raise RuntimeError("synthetic-context-read-failure")

        self.runtime.adapter.reply_authorized = unavailable
        _, body = self.request(f"/voice/result?call={CALL}&turn=1")
        self.assertNotIn("The project is called Iris", body)
        self.assertIn("Gather", body)
        with self.runtime.adapter._db() as db:
            self.assertIsNone(
                db.execute(
                    "SELECT reply FROM voice_turns WHERE call_sid=? AND sequence=1", (CALL,)
                ).fetchone()[0]
            )

    def test_cached_phone_reply_checks_pending_google_disconnect_at_playback(self):
        tokens = EncryptedTokenStore(
            Path(self.store.path).parent / "cached-reply-google", Fernet.generate_key()
        )
        tokens.save(
            "owner",
            {
                "access_token": "fixture-access",
                "scopes": list(SCOPES),
                "expires_at": self.now + 3600,
                "email": "owner@example.test",
                "subject": "cached-reply-fixture",
            },
        )
        self.pilot.local_token_store = tokens
        self.authenticate()
        self.turn("What project did we discuss?")
        self.assertEqual(self.wait_turn(), "ready")
        epoch = self.store.account("owner")["epoch"]
        tokens.revoke("owner")
        self.assertEqual(self.store.account("owner")["epoch"], epoch)
        _, body = self.request(f"/voice/result?call={CALL}&turn=1")
        self.assertNotIn("The project is called Iris", body)
        with self.runtime.adapter._db() as db:
            row = db.execute("SELECT state,reply FROM voice_turns WHERE call_sid=? AND sequence=1", (CALL,))
            self.assertEqual(tuple(row.fetchone()), ("interrupted", None))

    def test_managed_phone_reply_uses_assistant_journal_and_erases_legacy_copy(self):
        private_text = "The synthetic crew note is ink-arch-849."
        other_text = "This unrelated legacy text is outside the erased scope."
        self.model.plan = {"reply": private_text, "action": None}
        self.assertEqual(self.store.receive("owner", "enable-crew", "Company on habitat"), "accepted")
        self.authenticate()
        self.turn("Can you read my crew note?")
        self.assertEqual(self.wait_turn(), "ready")
        journal = self.runtime.adapter.database
        with self.runtime.adapter._db() as db:
            row = db.execute(
                "SELECT state,reply FROM voice_turns WHERE call_sid=? AND sequence=1", (CALL,)
            ).fetchone()
            self.assertEqual(tuple(row), ("ready", None))
        self.assertNotIn(private_text.encode(), journal.read_bytes())
        self.assertIn(private_text, self.request(f"/voice/result?call={CALL}&turn=1")[1])
        event_id = voice_event_id(ACCOUNT, CALL, 1)
        with self.store.db() as db:
            self.assertEqual(
                db.execute(
                    "SELECT content FROM messages WHERE account_id='owner' AND event_id=? AND role='assistant'",
                    (event_id,),
                ).fetchone()[0],
                private_text,
            )

        # Restore the shape of two carrier rows written before managed replies moved.
        with self.runtime.adapter._db() as db:
            db.execute("UPDATE voice_turns SET reply=? WHERE call_sid=? AND sequence=1", (private_text, CALL))
            db.execute(
                "INSERT INTO voice_turns SELECT call_sid,2,fingerprint,state,worker,epoch,deadline,? "
                "FROM voice_turns WHERE call_sid=? AND sequence=1",
                (other_text, CALL),
            )
        self.assertIn(private_text.encode(), journal.read_bytes())
        with self.runtime.adapter._db(read_only=True) as db:
            self.assertEqual(
                db.execute("SELECT reply FROM voice_turns WHERE sequence=1").fetchone()[0], private_text
            )
            pending = erase_company(self.store, "owner", "habitat")
            self.assertEqual(pending["state"], "storage-cleanup-pending")
            self.assertFalse(pending["local_content_erased"])
            self.assertFalse(self.runtime.reply_authorized(CALL, 1))
        result = erase_company(self.store, "owner", None, resume_job=pending["job_id"])
        self.assertEqual(result["state"], "complete")
        with self.runtime.adapter._db(read_only=True) as db:
            rows = db.execute(
                "SELECT sequence,reply FROM voice_turns WHERE call_sid=? ORDER BY sequence", (CALL,)
            )
            self.assertEqual([tuple(row) for row in rows], [(1, None), (2, other_text)])
        self.assertNotIn(private_text.encode(), journal.read_bytes())
        self.assertNotIn(private_text, self.request(f"/voice/result?call={CALL}&turn=1")[1])
        with self.store.db() as db:
            self.assertIsNone(db.execute("SELECT 1 FROM messages WHERE event_id=?", (event_id,)).fetchone())

    def test_managed_restart_removes_old_cache_and_recovers_ready_reply_from_store(self):
        self.authenticate()
        self.turn("What project did we discuss?")
        self.assertEqual(self.wait_turn(), "ready")
        journal = self.runtime.adapter.database
        old_copy = "Legacy cached text should not be used on restart."
        with self.runtime.adapter._db() as db:
            db.execute("UPDATE voice_turns SET reply=? WHERE call_sid=? AND sequence=1", (old_copy, CALL))
        self.assertIn(old_copy.encode(), journal.read_bytes())

        replacement = VoiceRuntime(
            self.pilot,
            "owner",
            journal,
            public_base_url=BASE,
            validate=self.validator.validate,
            create=lambda **kwargs: self.fail("unexpected outgoing call"),
            fetch=lambda sid: self.fail("unexpected provider read"),
        )
        services = VoiceServices(self.pilot, [replacement])
        self.addCleanup(services.close)
        self.assertNotIn(old_copy.encode(), journal.read_bytes())
        status, body = self.request(f"/voice/result?call={CALL}&turn=1", application=services)
        self.assertEqual(status, "200 OK")
        self.assertIn("The project is called Iris.", body)
        self.assertNotIn(old_copy, body)
        self.assertEqual(len(self.model.contexts), 1)

    def test_spoken_answer_uses_sms_history_memory_and_persists_once_without_sms_echo(self):
        self.store.remember("owner", "project", "Iris", "owner-sms")
        with self.store.db() as db:
            db.execute(
                "INSERT INTO messages(account_id,event_id,role,content,created) VALUES(?,?,?,?,?)",
                ("owner", "SMS-history", "user", "We are working on Iris.", self.now - 10),
            )
        self.authenticate()
        request = "What project did we discuss?"
        self.assertEqual(self.turn(request)[0], "200 OK")
        self.assertEqual(self.wait_turn(), "ready")
        status, body = self.request(f"/voice/result?call={CALL}&turn=1")
        self.assertEqual(status, "200 OK")
        self.assertIn("The project is called Iris.", body)
        self.assertEqual(self.turn(request)[0], "200 OK")
        self.assertEqual(len(self.model.contexts), 1)
        context = self.model.contexts[0]
        self.assertEqual(context["history"][-1]["content"], request)
        self.assertIn("We are working on Iris.", [row["content"] for row in context["history"]])
        self.assertEqual(context["memories"][0]["content"], "Iris")
        self.assertEqual(self.tasks(), [])
        event_id = voice_event_id(ACCOUNT, CALL, 1)
        with self.store.db() as db:
            messages = db.execute(
                "SELECT role FROM messages WHERE event_id=? ORDER BY id", (event_id,)
            ).fetchall()
            provenance = db.execute(
                "SELECT call_sid,sequence FROM voice_events WHERE event_id=?", (event_id,)
            ).fetchone()
        self.assertEqual([row[0] for row in messages], ["user", "assistant"])
        self.assertEqual(tuple(provenance), (CALL, 1))
        self.assertIn("The project is called Iris.", [row["content"] for row in self.store.history("owner")])

    def test_voice_action_requires_exact_sms_approval_even_with_standing_grant(self):
        self.store.grant("owner", "calendar.create", {}, self.now + 86400)
        self.model.plan = {
            "reply": "Done; the meeting was created.",
            "action": {"name": "calendar.create", "arguments": {"summary": "Iris review"}},
        }
        self.authenticate()
        self.turn("Create the Iris review meeting")
        self.assertEqual(self.wait_turn(), "ready")
        status, body = self.request(f"/voice/result?call={CALL}&turn=1")
        self.assertEqual(status, "200 OK")
        self.assertIn("It has not run", body)
        self.assertNotIn("Done", body)
        tasks = self.tasks()
        self.assertEqual([row["kind"] for row in tasks], ["action", "sms"])
        self.assertEqual(tasks[0]["state"], "proposed")
        self.assertIn("Iris review", tasks[1]["args"])
        self.assertIn("APPROVE " + tasks[0]["id"], tasks[1]["args"])
        self.runtime.adapter.close_call(CALL)
        self.assertEqual(self.store.task(tasks[0]["id"])["state"], "proposed")
        self.assertTrue(self.store.approve("owner", tasks[0]["id"]))

    def test_interrupted_and_revoked_turns_never_publish_actions(self):
        for interrupt in ("hangup", "revoke"):
            with self.subTest(interrupt=interrupt):
                sid = CALL if interrupt == "hangup" else CALL2
                self.model.block = True
                self.model.entered.clear()
                self.model.release.clear()
                self.model.plan = {
                    "reply": "Done",
                    "action": {"name": "calendar.create", "arguments": {"summary": "test"}},
                }
                self.authenticate(call_sid=sid)
                self.turn("Create a meeting", call_sid=sid)
                self.assertTrue(self.model.entered.wait(2))
                if interrupt == "hangup":
                    status, _ = self.request(
                        "/voice/status", call_sid=sid, fields={"CallStatus": "completed"}
                    )
                    self.assertEqual(status, "204 No Content")
                else:
                    self.store.revoke("owner", "voice.inbound")
                self.model.release.set()
                self.wait_turn(call_sid=sid)
                # close_call marks the adapter before the bridge worker exits.
                deadline = time.monotonic() + 2
                while self.runtime.adapter._threads and time.monotonic() < deadline:
                    time.sleep(0.005)
                self.assertEqual(self.tasks(), [])
                self.assertNotIn("Done", self.request(f"/voice/result?call={sid}&turn=1", call_sid=sid)[1])

    def test_bridge_durable_replay_does_not_call_model_again(self):
        self.authenticate()
        self.turn("What project?")
        self.wait_turn()
        event_id = voice_event_id(ACCOUNT, CALL, 1)
        reply = self.runtime.handle_turn("What project?", event_id, lambda: True)
        self.assertEqual(reply, "The project is called Iris.")
        self.assertEqual(len(self.model.contexts), 1)
        with self.assertRaisesRegex(ProviderError, "conflict"):
            self.runtime.handle_turn("Different request", event_id, lambda: True)
        event2 = self.runtime.note_turn(CALL, 2)
        with self.store.db() as db:
            import hashlib

            db.execute(
                "INSERT INTO voice_bridge_turns VALUES(?,?,?,'running',NULL,NULL,?)",
                ("owner", event2, hashlib.sha256(b"Interrupted").hexdigest(), self.now),
            )
        with self.assertRaisesRegex(ProviderError, "already-started"):
            self.runtime.handle_turn("Interrupted", event2, lambda: True)
        self.assertEqual(len(self.model.contexts), 1)

    def test_interrupt_at_proposal_transaction_boundary_creates_no_review(self):
        self.model.plan = {
            "reply": "Done",
            "action": {"name": "calendar.create", "arguments": {"summary": "test"}},
        }
        self.authenticate()
        propose = self.store.propose_from_channel

        def interrupt_before_commit(*args, **kwargs):
            self.runtime.adapter.interrupt(CALL)
            return propose(*args, **kwargs)

        with patch.object(self.store, "propose_from_channel", side_effect=interrupt_before_commit):
            self.turn("Create a meeting")
            self.wait_turn()
            for thread in tuple(self.runtime.adapter._threads):
                thread.join(2)
        self.assertEqual(self.tasks(), [])
        self.assertEqual(len(self.model.contexts), 1)

    def test_forget_invalidates_running_and_ready_voice_context(self):
        for stage, sid in (("ready", CALL), ("running", CALL2)):
            with self.subTest(stage=stage):
                self.store.remember("owner", "private", "private account detail", "owner-sms")
                self.model.entered.clear()
                self.model.release.clear()
                self.model.block = stage == "running"
                self.model.plan = {
                    "reply": "private account detail",
                    "action": {"name": "calendar.create", "arguments": {"summary": "test"}}
                    if stage == "running"
                    else None,
                }
                self.authenticate(call_sid=sid)
                self.turn("What do you remember?", call_sid=sid)
                self.assertTrue(self.model.entered.wait(2))
                if stage == "ready":
                    self.assertEqual(self.wait_turn(call_sid=sid), "ready")
                self.store.forget("owner", "private")
                self.model.release.set()
                self.wait_turn(call_sid=sid)
                for thread in tuple(self.runtime.adapter._threads):
                    thread.join(2)
                _, body = self.request(f"/voice/result?call={sid}&turn=1", call_sid=sid)
                self.assertIn("Hangup", body)
                self.assertNotIn("private account detail", body)
                self.assertEqual(self.store.history("owner"), [])
                self.assertEqual(self.tasks(), [])
                with self.store.db() as db:
                    replies = db.execute(
                        "SELECT reply FROM voice_bridge_turns WHERE account_id='owner'"
                    ).fetchall()
                self.assertTrue(all(row[0] is None for row in replies))

    def test_second_account_cannot_use_first_pin_or_read_first_context(self):
        other_owner, other_service = "+13125550103", "+13125550104"
        self.store.register("other", other_owner, other_service, ACCOUNT, "America/Chicago")
        self.store.set_provisioned("other", verified=True)
        with self.store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='other'")
        self.store.grant("other", "voice.inbound", {}, self.now + 86400)
        self.store.remember("owner", "private", "Owner-only memory", "SMS")
        other = VoiceRuntime(
            self.pilot,
            "other",
            Path(self.temp.name) / "other-voice.sqlite3",
            public_base_url=BASE,
            validate=self.validator.validate,
            create=lambda **_: None,
            fetch=lambda _: None,
        )
        self.addCleanup(other.close)
        self.services = VoiceServices(self.pilot, [self.runtime, other])
        pair = {"From": other_owner, "To": other_service}
        first_pin = self.services.issue_pin("owner")
        self.request("/voice/inbound", call_sid=CALL2, fields=pair)
        _, refused = self.request(
            f"/voice/auth?call={CALL2}", call_sid=CALL2, fields=pair | {"Digits": first_pin}
        )
        self.assertIn("couldn't verify", refused)
        self.authenticate(pin=first_pin)
        other_sid = "CA" + "4" * 32
        other_pin = self.services.issue_pin("other")
        self.request("/voice/inbound", call_sid=other_sid, fields=pair)
        self.request(f"/voice/auth?call={other_sid}", call_sid=other_sid, fields=pair | {"Digits": other_pin})
        self.request(
            f"/voice/turn?call={other_sid}&turn=1",
            call_sid=other_sid,
            fields=pair | {"SpeechResult": "What is in my memory?"},
        )
        self.assertEqual(self.wait_turn(call_sid=other_sid, runtime=other), "ready")
        context = self.model.contexts[-1]
        self.assertEqual(context["memories"], [])
        self.assertEqual([row["content"] for row in context["history"]], ["What is in my memory?"])

    def test_pin_is_one_time_call_bound_epoch_bound_and_expiring(self):
        pin = self.services.issue_pin("owner", lifetime=30)
        with self.store.db() as db:
            row = dict(db.execute("SELECT * FROM voice_pins").fetchone())
        self.assertNotIn(pin, row.values())
        self.assertTrue(self.runtime.authorized(CALL, "voice.inbound"))
        self.assertTrue(self.runtime.authorized(CALL2, "voice.inbound"))
        self.assertTrue(self.runtime.verify_pin(CALL, pin))
        self.assertFalse(self.runtime.verify_pin(CALL, pin))
        self.assertFalse(self.runtime.verify_pin(CALL2, pin))
        pin = self.services.issue_pin("owner", call_sid=CALL, lifetime=30)
        self.assertFalse(self.runtime.verify_pin(CALL2, pin))
        self.now += 30
        self.assertFalse(self.runtime.verify_pin(CALL, pin))
        pin = self.services.issue_pin("owner", call_sid=CALL)
        self.store.revoke("owner", "voice.inbound")
        self.store.grant("owner", "voice.inbound", {}, self.now + 86400)
        self.assertFalse(self.runtime.verify_pin(CALL, pin))
        self.assertFalse(self.runtime.authorized(CALL, "voice.turn"))

    def test_pin_attempt_limit_applies_across_calls_and_account_isolation(self):
        pin = self.services.issue_pin("owner")
        wrong = "000000" if pin != "000000" else "999999"
        for index in range(5):
            sid = "CA" + f"{index + 10:032x}"
            self.assertTrue(self.runtime.authorized(sid, "voice.inbound"))
            self.assertFalse(self.runtime.verify_pin(sid, wrong))
        self.assertTrue(self.runtime.authorized(CALL, "voice.inbound"))
        self.assertFalse(self.runtime.verify_pin(CALL, pin))
        self.store.register("other", "+13125550103", "+13125550104", ACCOUNT, "America/Chicago")
        with self.assertRaises(KeyError):
            self.services.issue_pin("other")

    def test_signed_owner_route_pin_and_bounded_form_are_required(self):
        self.assertEqual(self.request("/voice/inbound", fields={"From": "+13125550109"})[0], "403 Forbidden")
        self.assertEqual(
            self.request("/voice/inbound", signed_origin="https://attacker.invalid")[0], "403 Forbidden"
        )
        self.assertEqual(
            self.request("/voice/inbound", overrides={"CONTENT_LENGTH": "24577"})[0], "413 Payload Too Large"
        )
        self.assertEqual(
            self.request("/voice/inbound", raw=b"AccountSid=a&AccountSid=b")[0], "400 Bad Request"
        )
        self.assertEqual(
            self.request("/voice/inbound", overrides={"REQUEST_METHOD": "GET"})[0], "405 Method Not Allowed"
        )
        self.assertEqual(self.request(f"/voice/turn?turn=1&call={CALL}")[0], "404 Not Found")
        self.assertEqual(
            self.request("/voice/inbound", overrides={"HTTP_HOST": "attacker.invalid"})[0], "200 OK"
        )
        self.assertIn("Hangup", self.turn("Read my private memory")[1])
        self.assertEqual(self.model.contexts, [])
        self.assertEqual(self.store.history("owner"), [])

    def test_outbound_grant_policy_budget_and_fixed_destination(self):
        operation = "a" * 32
        with self.assertRaises(ProviderError):
            self.services.dial("owner", operation)
        self.store.grant("owner", "voice.outbound", {"to": OWNER}, self.now + 86400)
        self.store.set_preferences(
            "owner",
            {
                "temporary_restriction": {
                    "until": self.now + 60,
                    "channels": ["voice"],
                    "allow_urgent": False,
                }
            },
        )
        with self.assertRaises(ProviderError):
            self.services.dial("owner", operation)
        self.assertEqual(self.calls, [])
        self.now += 60
        evidence = self.services.dial("owner", operation)
        self.assertFalse(evidence.data["conversation_verified"])
        self.assertEqual(self.calls[0]["to"], OWNER)
        self.assertEqual(self.calls[0]["from_"], SERVICE)
        self.assertEqual(self.calls[0]["time_limit"], 300)
        self.services.dial("owner", operation)
        self.assertEqual(len(self.calls), 1)
        with self.assertRaises(ProviderError):
            self.services.dial("owner", "b" * 32)
        self.runtime.calls_per_24h = 0
        self.now += 86400
        self.store.grant("owner", "voice.outbound", {}, self.now + 86400)
        with self.assertRaises(ProviderError):
            self.services.dial("owner", "c" * 32)
        self.assertEqual(len(self.calls), 1)

    def test_signed_status_remains_reconcilable_after_revoke_without_reopening_call(self):
        self.authenticate()
        self.store.revoke("owner", "voice.inbound")
        for _ in range(2):
            self.assertEqual(
                self.request("/voice/status", fields={"CallStatus": "completed"})[0], "204 No Content"
            )
        with self.store.db() as db:
            count = db.execute(
                "SELECT COUNT(*) FROM activity WHERE event='voice-provider-status'"
            ).fetchone()[0]
        self.assertEqual(count, 1)
        self.assertIn("Hangup", self.request(f"/voice/result?call={CALL}&turn=1")[1])
        self.assertEqual(self.calls, [])

    def test_billing_audit_after_session_expiry_needs_its_own_grant_and_is_idempotent(self):
        self.store.grant("owner", "voice.outbound", {}, self.now + 86400)
        self.services.dial("owner", "a" * 32)
        fetched = []

        def fetch(sid):
            fetched.append(sid)
            return SimpleNamespace(
                sid=CALL,
                account_sid=ACCOUNT,
                from_=SERVICE,
                to=OWNER,
                direction="outbound-api",
                status="completed",
                duration="123",
                price="-0.0123",
                price_unit="USD",
            )

        self.runtime.adapter.fetch = fetch
        self.now += 301
        self.assertFalse(self.runtime.authorized(CALL, "voice.reply"))
        with self.assertRaisesRegex(ProviderError, "permission-denied"):
            self.services.reconcile("owner", "a" * 32)
        self.assertEqual(fetched, [])
        self.store.revoke("owner", "voice.outbound")
        self.store.grant("owner", "voice.audit", {}, self.now + 3600)
        for _ in range(2):
            evidence = self.services.reconcile("owner", "a" * 32)
            self.assertEqual(evidence.data["provider_price"], "-0.0123")
        with self.store.db() as db:
            usage = db.execute("SELECT * FROM usage WHERE provider='twilio-voice'").fetchall()
        self.assertEqual(len(usage), 1)
        self.assertEqual((usage[0]["units"], usage[0]["cost"], usage[0]["currency"]), (123, "-0.0123", "USD"))
        self.assertEqual(len(self.calls), 1)
        self.store.revoke("owner", "voice.audit")
        with self.assertRaisesRegex(ProviderError, "permission-denied"):
            self.services.reconcile("owner", "a" * 32)

    def test_shared_reasoning_allowance_and_controls_make_no_false_success(self):
        self.pilot.daily_model_calls = 1
        self.assertTrue(self.store.reserve_reasoning("owner", "prior-sms", 1))
        self.authenticate()
        self.turn("What project?")
        self.assertEqual(self.wait_turn(), "failed")
        self.assertEqual(self.model.contexts, [])
        self.turn("Remember project: Iris", sequence=2)
        self.assertEqual(self.wait_turn(sequence=2), "ready")
        _, body = self.request(f"/voice/result?call={CALL}&turn=2")
        self.assertIn("send Remember", body)
        self.assertEqual(self.store.memories("owner"), [])

    def test_factory_is_opt_in_reuses_fixed_binding_and_closes_transport(self):
        closed = []
        client = SimpleNamespace(
            calls=SimpleNamespace(create=lambda **_: None),
            http_client=SimpleNamespace(session=SimpleNamespace(close=lambda: closed.append(True))),
        )
        config = {
            "state_directory": self.temp.name,
            "public_base_url": BASE,
            "twilio": {"owner": {"account_sid": ACCOUNT, "auth_token_env": "TEST_VOICE_TOKEN"}},
        }
        with (
            patch("imperium.pilot.config.twilio_client", return_value=client) as make,
            patch("imperium.pilot.config.secret", return_value="synthetic-voice-secret"),
        ):
            empty = build_voice_services(self.pilot, config)
            self.assertEqual(empty.runtimes, {})
            make.assert_not_called()
            config["voice"] = {"accounts": {"owner": {"enabled": True}}}
            service = build_voice_services(self.pilot, config)
            self.assertEqual(service.runtimes["owner"].calls_per_24h, 0)
            service.close()
            self.assertEqual(closed, [True])
            config["twilio"]["owner"]["account_sid"] = "AC" + "f" * 32
            with self.assertRaisesRegex(ValueError, "mismatch"):
                build_voice_services(self.pilot, config)


if __name__ == "__main__":
    unittest.main()
