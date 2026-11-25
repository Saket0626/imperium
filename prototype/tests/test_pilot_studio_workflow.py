"""Real loopback Studio admission and work protocol; Google HTTP is fixture-only."""

from contextlib import contextmanager
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import unittest
from unittest.mock import patch

from cryptography.fernet import Fernet
from websockets.exceptions import ConnectionClosed
from websockets.sync.client import connect
from websockets.sync.server import serve

from imperium.pilot.engine import Pilot
from imperium.pilot.google import CAPABILITIES, SCOPES, EncryptedTokenStore, GoogleConnector
from imperium.pilot.local_voice import BrowserVoiceLab, WORK_PROGRESS_PROTOCOL, WORK_RESULT_PROTOCOL
from imperium.pilot.store import Store
from imperium.pilot.studio_state import PROTOCOL
from test_pilot_google import GoogleHTTP
from test_pilot_local_voice import Model


class StudioWorkflowTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.now = 1794844800.0
        self.store = Store(Path(temp.name) / "pilot.sqlite3", clock=lambda: self.now)
        self.store.register(
            "owner", "+13125550101", "+13125550102", "123456", "America/Chicago", sms_provider="bandwidth"
        )
        self.store.set_provisioned("owner", verified=True)
        with self.store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
        self.tokens = EncryptedTokenStore(temp.name, Fernet.generate_key())
        self.tokens.save(
            "owner",
            {
                "access_token": "fixture-token",
                "refresh_token": "fixture-token",
                "client_id": "fixture-client",
                "client_secret": "fixture-secret",
                "expires_at": self.now + 3600,
                "scopes": list(SCOPES),
                "email": "owner@example.test",
                "subject": "fixture-identity",
            },
        )
        self.http = GoogleHTTP()
        self.model = Model()
        self.pilot = Pilot(
            self.store,
            reasoner=self.model,
            sms_adapter=None,
            connector=lambda account: GoogleConnector(
                account, self.tokens, session=self.http, clock=lambda: self.now
            ),
            capabilities=CAPABILITIES,
            daily_model_calls=20,
            local_token_store=self.tokens,
        )
        self.addCleanup(self.pilot.close)
        self.payload = {
            "to": "recipient@example.test",
            "subject": "Studio check",
            "body": "This stays a fixture.",
        }
        self.request_count = 0

    @contextmanager
    def server(self, *, local_reviews=True, pilot=None):
        lab = BrowserVoiceLab(pilot or self.pilot, "owner", port=0, lifetime=30, local_reviews=local_reviews)
        with (
            patch("requests.Session.send", side_effect=AssertionError("unexpected real provider HTTP")),
            serve(lab.handle, "127.0.0.1", 0, process_request=lab.request, close_timeout=0.2) as server,
        ):
            lab.port = server.socket.getsockname()[1]
            lab.origin = f"http://127.0.0.1:{lab.port}"
            thread = threading.Thread(target=server.serve_forever)
            thread.start()
            try:
                yield lab, f"ws://127.0.0.1:{lab.port}/session"
            finally:
                server.shutdown()
                thread.join(3)
                if lab.local_review_worker:
                    lab.local_review_worker.join(5)
                self.assertTrue(lab.idle.wait(5))
                self.assertFalse(thread.is_alive())

    @staticmethod
    def send(wire, **frame):
        wire.send(json.dumps(frame))

    def recv(self, wire, expected):
        value = json.loads(wire.recv(timeout=5))
        self.assertEqual(value["type"], expected, value)
        return value

    def join(self, wire, lab, *, foreground=False):
        protocols = (
            {
                "work_progress_protocol": WORK_PROGRESS_PROTOCOL,
                "work_result_protocol": WORK_RESULT_PROTOCOL,
            }
            if foreground
            else {}
        )
        self.send(wire, token=lab.token, studio_protocol=PROTOCOL, **protocols)
        return self.recv(wire, "ready")

    def turn(self, wire, text):
        self.request_count += 1
        self.send(wire, type="text", text=text, request=f"{self.request_count:024x}")
        turn = self.recv(wire, "turn")
        reply = self.recv(wire, "reply")
        self.assertEqual(reply["generation"], turn["generation"])
        return reply

    def propose(self, wire):
        self.model.plan = {
            "reply": "Not sent.",
            "action": {"name": "gmail.send", "arguments": dict(self.payload)},
        }
        reply = self.turn(
            wire,
            'Send an email to recipient@example.test with subject "Studio check" and body "This stays a fixture."',
        )
        self.assertIsNotNone(reply["action_id"], reply)
        self.assertEqual(reply["action_state"], "proposed")
        return reply["action_id"]

    def prepare(self, wire, action):
        self.send(wire, type="local-review-prepare", action_id=action)
        frame = self.recv(wire, "local-review")
        self.assertEqual(frame["action_id"], action)
        return frame["review"]

    def command(self, wire, kind, action, digest):
        self.send(wire, type=f"local-review-{kind}", action_id=action, digest=digest)
        frame = self.recv(wire, "local-review-result")
        self.assertEqual(frame["action_id"], action)
        return frame

    def snapshot(self, wire):
        self.send(wire, type="studio-state")
        return self.recv(wire, "studio-state")["studio"]

    def no_sms(self):
        with self.store.read_db() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM tasks WHERE kind='sms'").fetchone()[0], 0)

    def test_authenticated_workflow_checks_exact_provider_state_and_never_sends_sms(self):
        with self.server() as (lab, url):
            with connect(url, origin=lab.origin, proxy=None) as unauthorized:
                self.send(unauthorized, token="wrong-token", studio_protocol=PROTOCOL)
                with self.assertRaises(ConnectionClosed) as rejected:
                    unauthorized.recv(timeout=5)
                self.assertEqual(rejected.exception.rcvd.code, 1008)
            self.assertEqual(self.http.calls, [])

            with connect(url, origin=lab.origin, proxy=None) as wire:
                ready = self.join(wire, lab)
                self.assertTrue(ready["local_review"])
                self.assertTrue(ready["external_execution"])
                self.assertEqual(ready["studio"]["google"]["state"], "connected")
                self.assertFalse(ready["studio"]["channel"]["available"])
                action = self.propose(wire)
                digest = self.store.task(action)["action_digest"]
                self.assertEqual(self.command(wire, "approve", action, digest)["status"], "unavailable")
                review = self.prepare(wire, action)
                self.assertEqual(review["digest"], digest)
                self.assertEqual(review["operation"], "gmail.send")
                self.assertEqual(review["arguments"], self.payload)
                self.assertEqual(review["state"], "proposed")
                wrong = "0" * 64 if digest != "0" * 64 else "1" * 64
                self.assertEqual(self.command(wire, "approve", action, wrong)["status"], "unavailable")
                self.assertEqual(self.http.calls, [])
                snapshot = self.snapshot(wire)
                self.assertEqual(snapshot["tasks"][0]["id"], action)
                self.assertEqual(snapshot["tasks"][0]["state"], "proposed")
                self.assertNotIn(self.payload["body"], json.dumps(snapshot))
                self.assertNotIn(self.payload["to"], json.dumps(snapshot))
                self.assertNotIn(self.payload["subject"], json.dumps(snapshot))
                self.no_sms()

                approved = self.command(wire, "approve", action, digest)
                self.assertEqual(approved["status"], "approved")
                self.assertFalse(approved["activity"]["verified"])
                result = self.recv(wire, "local-review-result")
                self.assertEqual(result["action_id"], action)
                self.assertEqual(result["status"], "verified", result)
                self.assertTrue(result["activity"]["verified"])
                self.assertTrue(result["activity"]["receipt"])
                self.assertEqual(self.http.send_count, 1)
                sent = self.http.parsed("sent1")
                self.assertEqual(str(sent["To"]), self.payload["to"])
                self.assertEqual(str(sent["Subject"]), self.payload["subject"])
                self.assertEqual(sent.get_body().get_content().strip(), self.payload["body"])
                self.assertEqual(self.store.task(action)["state"], "verified")
                self.assertEqual(self.snapshot(wire)["tasks"][0]["state"], "verified")
                calls = list(self.http.calls)
                self.assertEqual(self.command(wire, "approve", action, digest)["status"], "unavailable")
                self.assertEqual(self.command(wire, "status", action, digest)["status"], "verified")
                self.assertEqual(self.http.calls, calls)
                self.no_sms()
            # Admission link is one-use, even after clean disconnect.
            self.assertTrue(lab.idle.wait(5))
            with connect(url, origin=lab.origin, proxy=None) as reused:
                self.send(reused, token=lab.token, studio_protocol=PROTOCOL)
                with self.assertRaises(ConnectionClosed) as rejected:
                    reused.recv(timeout=5)
                self.assertEqual(rejected.exception.rcvd.code, 1008)

    def test_stale_turn_and_private_context_never_execute_or_reveal_old_review(self):
        with self.server() as (lab, url), connect(url, origin=lab.origin, proxy=None) as wire:
            self.join(wire, lab)
            action = self.propose(wire)
            review = self.prepare(wire, action)
            self.model.plan = {"reply": "Taking a moment.", "action": None}
            self.turn(wire, "Let's think about a different topic.")
            self.assertEqual(self.command(wire, "approve", action, review["digest"])["status"], "unavailable")
            self.assertIsNone(self.prepare(wire, action))
            self.turn(wire, "Company on habitat")
            self.assertIsNone(self.prepare(wire, action))
            self.assertIsNone(self.command(wire, "status", action, review["digest"])["activity"])
            self.assertNotIn(action, {item["id"] for item in self.snapshot(wire)["tasks"]})
            self.assertEqual(self.command(wire, "approve", action, review["digest"])["status"], "unavailable")
            self.assertEqual(self.http.calls, [])
            self.no_sms()

    def test_calendar_lookup_and_explicit_cancellation(self):
        with self.server() as (lab, url), connect(url, origin=lab.origin, proxy=None) as wire:
            self.join(wire, lab)
            self.model.plan = {
                "reply": "",
                "action": {
                    "name": "calendar.plan",
                    "arguments": {
                        "operation": "calendar.availability",
                        "day": {"kind": "today"},
                        "start_time": "08:00",
                        "end_time": "12:00",
                    },
                },
            }
            reply = self.turn(wire, "Check when I am free today from 8 AM to 12 PM.")
            action = reply["action_id"]
            self.assertIsNotNone(action, reply)
            review = self.prepare(wire, action)
            self.assertEqual(review["operation"], "calendar.availability")
            self.assertEqual(self.http.calls, [])
            self.assertEqual(self.command(wire, "approve", action, review["digest"])["status"], "approved")
            result = self.recv(wire, "local-review-result")
            self.assertEqual(result["status"], "verified", result)
            self.assertTrue(result["activity"]["verified"])
            checks = [call for call in self.http.calls if call[1].endswith("/freeBusy")]
            self.assertEqual(len(checks), 1)
            method, _, options = checks[0]
            self.assertEqual(method, "POST")
            self.assertEqual(options["json"]["timeMin"], review["arguments"]["time_min"])
            self.assertEqual(options["json"]["timeMax"], review["arguments"]["time_max"])
            self.assertEqual(options["json"]["items"], [{"id": "primary"}])
            calls = list(self.http.calls)

            action = self.propose(wire)
            review = self.prepare(wire, action)
            result = self.command(wire, "cancel", action, review["digest"])
            self.assertEqual(result["status"], "cancelled")
            self.assertEqual(result["activity"]["state"], "cancelled")
            self.assertFalse(result["activity"]["verified"])
            self.assertEqual(self.command(wire, "approve", action, review["digest"])["status"], "unavailable")
            self.assertEqual(self.http.calls, calls)
            self.assertEqual(self.http.send_count, 0)
            self.no_sms()

    def test_uncertain_provider_effect_remains_uncertain_in_wire_receipt(self):
        with self.server() as (lab, url), connect(url, origin=lab.origin, proxy=None) as wire:
            self.join(wire, lab)
            action = self.propose(wire)
            review = self.prepare(wire, action)
            self.http.fail_send = "after"
            self.assertEqual(self.command(wire, "approve", action, review["digest"])["status"], "approved")
            result = self.recv(wire, "local-review-result")
            self.assertEqual(result["status"], "uncertain", result)
            self.assertFalse(result["activity"]["verified"])
            self.assertEqual(self.http.send_count, 1)
            self.assertEqual(str(self.http.parsed("sent1")["To"]), self.payload["to"])
            calls = list(self.http.calls)
            self.assertEqual(self.command(wire, "status", action, review["digest"])["status"], "uncertain")
            self.assertEqual(self.command(wire, "approve", action, review["digest"])["status"], "unavailable")
            self.assertEqual(self.http.calls, calls)
            self.no_sms()

    def test_verified_and_uncertain_foreground_speech_offers_are_generation_bound(self):
        success = (
            "I sent the email. Recipient delivery is unconfirmed. Gmail's Sent folder shows the email "
            'to recipient@example.test with the subject "Studio check".'
        )
        uncertain = (
            "I couldn't verify how it turned out. An attempt may have reached the provider. "
            "Check the activity and reconcile before retrying."
        )
        for timeout, expected_state, expected_text in (
            (False, "verified", success),
            (True, "uncertain", uncertain),
        ):
            with self.subTest(state=expected_state):
                with self.server() as (lab, url), connect(url, origin=lab.origin, proxy=None) as wire:
                    ready = self.join(wire, lab, foreground=True)
                    self.assertTrue(ready["work_results"])
                    action = self.propose(wire)
                    review = self.prepare(wire, action)
                    self.http.fail_send = "after" if timeout else None
                    self.assertEqual(
                        self.command(wire, "approve", action, review["digest"])["status"], "approved"
                    )
                    frames = {}
                    for _ in range(5):
                        frame = json.loads(wire.recv(timeout=5))
                        self.assertIn(
                            frame["type"], {"local-review-result", "work-progress", "work-result"}, frame
                        )
                        frames[frame["type"]] = frame
                        if {"local-review-result", "work-result"} <= frames.keys():
                            break
                    self.assertEqual(frames["local-review-result"]["status"], expected_state)
                    result = frames["work-result"]
                    self.assertEqual(result["message"], expected_text)
                    self.assertEqual(result["action_id"], action)
                    self.assertTrue(result["as_of"])
                    binding = {key: result[key] for key in ("generation", "request", "action_id")}
                    calls, model_calls = list(self.http.calls), len(self.model.contexts)
                    self.send(
                        wire,
                        type="prepare-work-result",
                        **(binding | {"generation": binding["generation"] + 1}),
                    )
                    self.send(wire, type="prepare-work-result", **binding)
                    playback = self.recv(wire, "work-result-playback")
                    self.assertEqual(playback["message"], expected_text)
                    self.assertEqual(playback["as_of"], result["as_of"])
                    self.assertEqual({key: playback[key] for key in binding}, binding)
                    self.send(wire, type="prepare-work-result", **binding)
                    self.snapshot(wire)  # Duplicate speech preparation does not produce another offer.
                    self.assertEqual(len(self.model.contexts), model_calls)
                    self.assertEqual(self.http.calls, calls)
                    self.no_sms()


if __name__ == "__main__":
    unittest.main()
