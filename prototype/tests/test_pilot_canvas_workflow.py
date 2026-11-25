"""Canvas through signed owner intake, real planner schema, durable worker and disposable HTTP."""

from contextlib import contextmanager
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from cryptography.fernet import Fernet
from twilio.request_validator import RequestValidator

from imperium.pilot import canvas_provider as canvas
from imperium.pilot.canvas_connection import CanvasConnectionStore
from imperium.pilot.config import build, configured_canvas_capabilities
from imperium.pilot.contracts import ProviderError
from imperium.pilot.engine import Pilot
from imperium.pilot.google import (
    CAPABILITIES as GOOGLE_CAPABILITIES,
    SCOPES,
    EncryptedTokenStore,
    GoogleConnector,
)
from imperium.pilot.local_voice import LocalVoiceSession
from imperium.pilot.privacy import canvas_reply_current
from imperium.pilot.reasoning import ChatReasoner
from imperium.pilot.store import Store
from imperium.text_channel import TwilioTextAdapter
from test_pilot_canvas_provider import (
    COURSE_PATH,
    ASSIGNMENT_PATH,
    ORIGIN,
    TOKEN,
    ServerFixture,
    course,
    assignment,
    response,
)
from test_pilot_reasoning import Response, Session
from test_pilot_google import GoogleHTTP
from test_pilot_local_voice import Model


class CanvasPilotTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name)
        self.now = 1794844800.0
        self.store = Store(self.path / "pilot.sqlite3", clock=lambda: self.now)
        self.account = "owner"
        self.sid = "AC" + "a" * 32
        self.owner, self.number = "+15555550101", "+15555550202"
        self.store.register(self.account, self.owner, self.number, self.sid, "America/Chicago")
        self.store.set_provisioned(self.account, verified=True)
        with self.store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id=?", (self.account,))
        self.manager = CanvasConnectionStore(
            self.path / "canvas",
            Fernet.generate_key(),
            current_epoch=self.store.canvas_owner_epoch,
            on_change=self.store.apply_canvas_connection_change,
            clock=lambda: self.now,
        )
        self.publish()
        self.sent = []
        self.validator = RequestValidator("disposable-sms-signing-secret")
        self.inbound = "https://sms.example.test/inbound"
        self.adapter = TwilioTextAdapter(
            account=self.sid,
            user_number=self.owner,
            service_number=self.number,
            inbound_url=self.inbound,
            delivery_url="https://sms.example.test/delivery",
            validate=self.validator.validate,
            create=self.create_sms,
            fetch=lambda **_: None,
        )
        self.reasoning = Session(Response())
        self.pilot = Pilot(
            self.store,
            reasoner=ChatReasoner(
                "http://127.0.0.1:1/v1/chat/completions", "fixture", session=self.reasoning
            ),
            sms_adapter=lambda _: self.adapter,
            connector=None,
            capabilities=GOOGLE_CAPABILITIES,
            daily_model_calls=20,
            canvas_manager=self.manager,
            canvas_connector=self.connector,
            canvas_capabilities=canvas.CAPABILITIES,
            stable_model_catalog=True,
        )
        self.addCleanup(self.pilot.close)
        self.sequence = 0
        guard = patch("requests.Session.send", side_effect=AssertionError("unexpected real provider HTTP"))
        guard.start()
        self.addCleanup(guard.stop)

    def publish(self, **changes):
        return self.manager.publish(
            self.account,
            **(
                {
                    "expected_revision": self.manager.revision(self.account),
                    "expected_epoch": self.store.canvas_owner_epoch(self.account),
                    "origin": ORIGIN,
                    "canvas_user_id": "888",
                    "scopes": (canvas.COURSES_SCOPE, canvas.ASSIGNMENTS_SCOPE),
                    "access_token": TOKEN,
                }
                | changes
            ),
        )

    def revoke(self):
        return self.manager.revoke(
            self.account,
            expected_revision=self.manager.revision(self.account),
            expected_epoch=self.store.canvas_owner_epoch(self.account),
        )

    def connector(self, account, grant):
        return canvas.CanvasConnector(
            account, grant.origin, grant.canvas_user_id, self.manager.load, clock=lambda: self.now
        )

    def create_sms(self, **payload):
        self.sent.append(payload)
        return SimpleNamespace(
            sid="SM" + f"{len(self.sent):032x}",
            account_sid=self.sid,
            from_=self.number,
            to=self.owner,
            direction="outbound-api",
        )

    def ingest(self, text, *, signed=True, sender=None):
        self.sequence += 1
        params = {
            "AccountSid": self.sid,
            "From": sender or self.owner,
            "To": self.number,
            "MessageSid": "SM" + f"{10000 + self.sequence:032x}",
            "Body": text,
            "NumMedia": "0",
        }
        signature = self.validator.compute_signature(self.inbound, params) if signed else "invalid"
        return self.pilot.ingest(self.account, (self.inbound, params, signature))

    @contextmanager
    def server(self, responses):
        server = ServerFixture(responses)
        server.thread.start()
        try:
            with patch.object(canvas.http.client, "HTTPSConnection", server.connect):
                yield server
            self.assertFalse(server.unexpected)
            self.assertFalse(server.responses)
            self.assertTrue(
                all(
                    method == "GET" and auth == "Bearer " + TOKEN for method, _, auth, _, _ in server.requests
                )
            )
        finally:
            server.close()

    def plan(self, text, operation=canvas.COURSES, arguments=None):
        self.reasoning.response = Response(
            {"reply": "Not completed.", "action": {"name": operation, "arguments": arguments or {}}}
        )
        self.assertEqual(self.ingest(text), "accepted")
        self.assertTrue(self.pilot.run_once())
        with self.store.read_db() as db:
            row = db.execute(
                "SELECT id FROM tasks WHERE account_id=? AND kind='action' ORDER BY rowid DESC LIMIT 1",
                (self.account,),
            ).fetchone()
        return self.store.task(row[0]) if row else None

    def drain(self, limit=20):
        for _ in range(limit):
            if not self.pilot.run_once():
                return
        self.fail("worker did not drain bounded queue")

    def test_signed_review_and_actual_canvas_get_publishes_verified_receipt(self):
        self.assertEqual(self.ingest("List my Canvas courses", signed=False), "refused")
        self.assertEqual(self.ingest("List my Canvas courses", sender="+15555550999"), "refused")
        self.assertEqual(self.reasoning.calls, [])
        with self.server(
            [response(COURSE_PATH, [course(42, "Physics"), course(77, "Chemistry")])]
        ) as provider:
            task = self.plan("List my Canvas courses")
            self.assertEqual(task["state"], "proposed", task)
            self.assertEqual(task["args"]["name"], canvas.COURSES)
            self.assertEqual(task["args"]["arguments"], {})
            self.assertEqual(task["args"]["canvas_revision"], self.manager.revision(self.account))
            self.assertEqual(provider.requests, [])
            model_request = self.reasoning.calls[-1][1]["json"]
            action_schema = model_request["response_format"]["json_schema"]["schema"]["properties"]["action"][
                "anyOf"
            ]
            self.assertEqual(len(action_schema), 2)
            self.assertEqual(action_schema[1]["properties"]["name"]["const"], canvas.COURSES)
            # Fixed instruction examples may reference existing Google tools;
            # the actual offered/reference catalog contains only this operation.
            prompt = model_request["messages"][0]["content"]
            offered = prompt.split("Available capabilities: ", 1)[1].split("\n", 1)[0]
            self.assertEqual(set(json.loads(offered)), {canvas.COURSES})
            self.drain()  # Fake owner review, still no provider work.
            self.assertEqual(provider.requests, [])
            self.assertEqual(self.ingest("APPROVE " + task["id"], signed=False), "refused")
            self.assertEqual(self.ingest("APPROVE " + task["id"]), "accepted")
            self.drain()
            saved = self.store.task(task["id"])
            self.assertEqual(saved["state"], "verified", saved)
            self.assertEqual(saved["result"]["provider"], "canvas")
            self.assertEqual(
                saved["result"]["data"]["items"],
                [
                    {"id": "42", "name": "Physics", "course_code": "PHYS"},
                    {"id": "77", "name": "Chemistry", "course_code": "PHYS"},
                ],
            )
            self.assertEqual(len(provider.requests), 1)
            self.assertTrue(
                any(
                    'Canvas lists 2 courses. "Physics" (ID 42); "Chemistry" (ID 77).' in item["body"]
                    for item in self.sent
                ),
                self.sent,
            )
            self.assertEqual(self.ingest("APPROVE " + task["id"]), "accepted")
            self.drain()
            self.assertEqual(len(provider.requests), 1)
            self.assertEqual(len(self.reasoning.calls), 1)

    def test_assignment_exact_course_and_granted_read_reconnect_scrubs_local_result(self):
        self.store.grant(self.account, canvas.ASSIGNMENTS, {"course_id": "42"}, self.now + 600)
        self.store.grant(self.account, "gmail.read", {}, self.now + 600)
        with self.server(
            [
                response(COURSE_PATH, [course()]),
                response(ASSIGNMENT_PATH, [assignment(due_at="2026-11-30T15:00:00Z")]),
            ]
        ) as provider:
            action = self.plan(
                "List Canvas assignments for course ID 42", canvas.ASSIGNMENTS, {"course_id": "42"}
            )
            self.assertEqual(action["state"], "waiting", action)
            self.drain()
            action = self.store.task(action["id"])
            self.assertEqual(action["state"], "verified", action)
            self.assertEqual([path for _, path, *_ in provider.requests], [COURSE_PATH, ASSIGNMENT_PATH])
            self.assertTrue(
                any(
                    "Canvas reports due" in item["body"] and "Worksheet" in item["body"] for item in self.sent
                ),
                self.sent,
            )
            self.store.remember(self.account, "fixture-import", "Worksheet secret copy", "canvas:fixture")
            old_id = action["id"]
            self.revoke()
            self.assertFalse(self.manager.status(self.account)["connected"])
            saved = self.store.task(old_id)
            self.assertIsNone(saved["result"])
            self.assertNotIn("arguments", saved["args"])
            self.assertFalse(self.store.permitted(self.account, canvas.ASSIGNMENTS, {"course_id": "42"}))
            self.assertTrue(self.store.permitted(self.account, "gmail.read", {}))
            self.assertNotIn("Worksheet", json.dumps(self.store.history(self.account)))
            self.assertNotIn("Worksheet", json.dumps(self.store.memories(self.account)))
            with self.store.read_db() as db:
                self.assertEqual(
                    db.execute(
                        "SELECT COUNT(*) FROM tasks WHERE account_id=? AND json_extract(args,'$.body') LIKE '%Worksheet%'",
                        (self.account,),
                    ).fetchone()[0],
                    0,
                )
            self.publish()
            self.drain()
            self.assertEqual(len(provider.requests), 2)
            self.assertFalse(self.store.permitted(self.account, canvas.ASSIGNMENTS, {"course_id": "42"}))
            self.assertIsNone(self.store.task(old_id)["result"])

    def test_inflight_revoke_stops_late_publication_and_no_replay(self):
        self.store.grant(self.account, canvas.COURSES, {}, self.now + 600)
        with self.server(
            [response(COURSE_PATH, [course(name="Late private result")], hook=self.revoke)]
        ) as provider:
            task = self.plan("List Canvas courses")
            self.assertEqual(task["state"], "waiting")
            self.drain()
            saved = self.store.task(task["id"])
            self.assertNotEqual(saved["state"], "verified")
            self.assertIsNone(saved["result"])
            self.assertEqual(len(provider.requests), 1)
            self.assertNotIn("Late private result", json.dumps(self.sent))
            self.assertNotIn("Late private result", json.dumps(self.store.history(self.account)))
            self.publish()
            self.drain()
            self.assertEqual(len(provider.requests), 1)

    def test_scope_guard_missing_course_ambiguity_and_disconnected_profile(self):
        with self.server([]):
            self.reasoning.response = Response(
                {"reply": "", "action": {"name": canvas.ASSIGNMENTS, "arguments": {"course_id": "99"}}}
            )
            self.assertIsNone(
                self.plan("List Canvas assignments for course ID 42", canvas.ASSIGNMENTS, {"course_id": "99"})
            )
            self.drain()
            self.assertTrue(any("exact Canvas course ID" in item["body"] for item in self.sent))
            calls = len(self.reasoning.calls)
            self.assertEqual(self.ingest("List Canvas assignments"), "accepted")
            self.drain()
            self.assertEqual(len(self.reasoning.calls), calls)
            for ambiguous in (
                "List Canvas assignments for course ID 42.5",
                "List Canvas assignments for course ID 42 and 77",
                "List Canvas assignments for course 9223372036854775808",
            ):
                self.assertEqual(self.ingest(ambiguous), "accepted")
                self.drain()
            self.assertEqual(len(self.reasoning.calls), calls)
            self.assertEqual(self.ingest("List Canvas assignments and Calendar events"), "accepted")
            self.drain()
            self.assertEqual(len(self.reasoning.calls), calls)
            self.revoke()
            self.assertEqual(self.ingest("List Canvas courses"), "accepted")
            self.drain()
            self.assertEqual(len(self.reasoning.calls), calls)
            self.assertTrue(any("Canvas read isn't available" in item["body"] for item in self.sent))

    def test_pending_revoke_fences_queued_outbound_before_callback_recovers(self):
        self.store.grant(self.account, canvas.COURSES, {}, self.now + 600)
        with self.server([response(COURSE_PATH, [course(name="Staged private course")])]) as provider:
            action = self.plan("List Canvas courses")
            self.assertTrue(self.pilot.run_once())  # Queued acknowledgment.
            self.assertTrue(self.pilot.run_once())  # Read, final text still queued.
            self.assertEqual(self.store.task(action["id"])["state"], "verified")
            self.assertEqual(len(provider.requests), 1)

            with patch.object(self.manager, "_on_change", return_value=None):
                with self.assertRaises(ProviderError):
                    self.revoke()
            self.assertEqual(self.manager.status(self.account)["reason"], "pending-revoke")
            with self.store.read_db() as db:
                self.assertFalse(canvas_reply_current(db, self.manager, self.account))
                self.assertTrue(
                    db.execute(
                        "SELECT COUNT(*) FROM tasks WHERE kind='sms' AND state='waiting' AND json_extract(args,'$.body') LIKE '%Staged private course%'"
                    ).fetchone()[0]
                )
            self.drain()  # Worker recovers the exact pending callback before any stale text.
            self.assertEqual(self.manager.status(self.account)["reason"], "revoked")
            self.assertNotIn("Staged private course", json.dumps(self.sent))
            self.assertIsNone(self.store.task(action["id"])["result"])
            self.publish()
            self.drain()
            self.assertEqual(len(provider.requests), 1)

    def test_unbound_or_private_queued_action_has_no_provider_authority(self):
        self.store.grant(self.account, canvas.COURSES, {}, self.now + 600)
        with self.server([]):
            fabricated = self.store.enqueue(
                self.account,
                "action",
                {
                    "name": canvas.COURSES,
                    "arguments": {},
                    "canvas_revision": self.manager.revision(self.account),
                },
                "unbound-fixture",
            )
            self.drain()
            self.assertNotEqual(self.store.task(fabricated)["state"], "verified")
            queued = self.plan("List Canvas courses")
            self.assertEqual(queued["state"], "waiting")
            self.assertEqual(self.ingest("Company on habitat"), "accepted")
            self.drain()
            self.assertNotEqual(self.store.task(queued["id"])["state"], "verified")

    def test_expired_connection_clears_derived_context_but_keeps_owner_saved_fact_and_google_outcome(self):
        self.publish(expires_at=self.now + 60)
        self.store.remember(self.account, "owner-setting", "Explicit owner preference", "owner-fixture-event")
        self.store.grant(self.account, canvas.COURSES, {}, self.now + 600)
        self.store.grant(self.account, "calendar.availability", {}, self.now + 600)
        google_tokens = EncryptedTokenStore(self.path / "google", Fernet.generate_key())
        google_tokens.save(
            self.account,
            {
                "access_token": "fixture",
                "refresh_token": "fixture",
                "client_id": "fixture",
                "client_secret": "fixture",
                "expires_at": self.now + 3600,
                "scopes": list(SCOPES),
                "email": "owner@example.test",
                "subject": "google-fixture",
            },
        )
        google_http = GoogleHTTP()
        self.pilot.local_token_store = google_tokens
        self.pilot.connector = lambda account: GoogleConnector(
            account, google_tokens, session=google_http, clock=lambda: self.now
        )
        self.reasoning.response = Response(
            {
                "reply": "",
                "action": {
                    "name": "calendar.plan",
                    "arguments": {
                        "operation": "calendar.availability",
                        "day": {"kind": "tomorrow"},
                        "start_time": "08:00",
                        "end_time": "12:00",
                    },
                },
            }
        )
        self.assertEqual(self.ingest("When am I free tomorrow from 8 AM to 12 PM?"), "accepted")
        self.drain()
        with self.store.read_db() as db:
            google_id = db.execute(
                "SELECT id FROM tasks WHERE kind='action' AND json_extract(result,'$.provider')='google'"
            ).fetchone()[0]
        google_saved = self.store.task(google_id)
        self.assertEqual(google_saved["state"], "verified")
        with self.server([response(COURSE_PATH, [course(name="Retired Canvas secret")])]) as provider:
            action = self.plan("List Canvas courses")
            self.drain()
            self.assertEqual(self.store.task(action["id"])["state"], "verified")
            self.reasoning.response = Response(
                {"reply": "The Retired Canvas secret appeared in our discussion.", "action": None}
            )
            self.assertEqual(self.ingest("Can you say that in another way?"), "accepted")
            self.drain()
            voice = LocalVoiceSession(self.pilot, self.account)
            self.addCleanup(voice.close)
            text = "Could you restate the earlier topic?"
            generation, event_id, token = voice.begin(text)
            model = Model()
            model.plan = {"reply": "The Retired Canvas secret appeared in our discussion.", "action": None}
            with patch.object(self.pilot, "reasoner", model):
                self.assertIn(
                    "Retired Canvas secret", voice.generate(text, generation, event_id, token)["text"]
                )
            self.store.remember(self.account, "imported", "Retired Canvas secret", "canvas:fixture")
            self.now += 61
            self.assertEqual(self.ingest("List Canvas courses"), "accepted")
            self.drain()
            self.assertFalse(self.manager.status(self.account)["connected"])
            self.assertFalse(voice.current(generation))
            self.assertIsNone(self.store.task(action["id"])["result"])
            self.assertEqual(self.store.task(google_id)["result"], google_saved["result"])
            self.assertTrue(self.store.permitted(self.account, "calendar.availability", {}))
            self.assertTrue(
                any(
                    memory["content"] == "Explicit owner preference"
                    for memory in self.store.memories(self.account)
                )
            )
            self.assertNotIn("Retired Canvas secret", json.dumps(self.store.history(self.account)))
            self.assertNotIn("Retired Canvas secret", json.dumps(self.store.memories(self.account)))
            with self.store.read_db() as db:
                self.assertEqual(
                    db.execute(
                        "SELECT event FROM canvas_connections WHERE account_id=?", (self.account,)
                    ).fetchone()[0],
                    "retired",
                )
                self.assertIsNone(
                    db.execute(
                        "SELECT reply FROM local_voice_turns WHERE event_id=?", (event_id,)
                    ).fetchone()[0]
                )
                self.assertEqual(
                    db.execute(
                        "SELECT COUNT(*) FROM tasks WHERE json_extract(args,'$.body') LIKE '%Retired Canvas secret%' OR json_extract(result,'$.reply') LIKE '%Retired Canvas secret%'"
                    ).fetchone()[0],
                    0,
                )
                self.assertTrue(
                    db.execute(
                        "SELECT 1 FROM activity WHERE task_id=? AND event='verified'", (google_id,)
                    ).fetchone()
                )
                self.assertTrue(
                    db.execute("SELECT 1 FROM owner_action_links WHERE action_id=?", (google_id,)).fetchone()
                )
            self.assertTrue(any("Canvas read isn't available" in item["body"] for item in self.sent))
            self.assertEqual(len(provider.requests), 1)

    def test_opt_in_config_and_existing_google_reference_remains_identical(self):
        standard = Pilot(
            self.store,
            reasoner=None,
            sms_adapter=None,
            capabilities=GOOGLE_CAPABILITIES,
            stable_model_catalog=True,
        )
        self.assertEqual(self.pilot.reasoning_context(self.account), standard.reasoning_context(self.account))
        self.assertEqual(configured_canvas_capabilities({}), {})
        self.assertEqual(configured_canvas_capabilities({"canvas": {"enabled": False}}), {})
        profile = {
            "state_directory": str(self.path / "config-state"),
            "canvas": {
                "enabled": True,
                "encryption_key_env": "VANCE_CANVAS_TEST_KEY",
                "operations": [canvas.COURSES],
            },
        }
        with patch.dict("os.environ", {"VANCE_CANVAS_TEST_KEY": Fernet.generate_key().decode()}):
            runtime = build(profile, with_reasoning=False)
            self.addCleanup(runtime.close)
            self.assertEqual(set(runtime.canvas_capabilities), {canvas.COURSES})
            self.assertIsNotNone(runtime.canvas_manager)
        with self.assertRaisesRegex(ValueError, "canvas-rbm-profile-not-supported"):
            configured_canvas_capabilities(profile | {"rbm": {}})


if __name__ == "__main__":
    unittest.main()
