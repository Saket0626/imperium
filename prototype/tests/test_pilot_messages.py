"""Shared assistant and real Google connector with synthetic transport evidence."""

from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from cryptography.fernet import Fernet

from imperium.messages_conversation import (
    MessagesDelivery,
    MessagesIngressProof,
    MessagesOutboundRoute,
    MessagesRoute,
)
from imperium.pilot.engine import Pilot
from imperium.pilot.company_controls import settings
from imperium.pilot.google import CAPABILITIES, EncryptedTokenStore, GoogleConnector, SCOPES
from imperium.pilot.local_voice import LocalVoiceSession
from imperium.pilot.messages import MessagesChannel
from imperium.pilot.store import Store
from test_pilot_google import GoogleHTTP


PAYLOAD = {"to": "sam@example.test", "subject": "Practice", "body": "Are you free on Thursday?"}


class SharedMessagesTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        directory = Path(temp.name)
        self.now = datetime(2026, 11, 19, 15, tzinfo=timezone.utc).timestamp()
        self.path = directory / "pilot.sqlite3"
        self.store = Store(self.path, clock=lambda: self.now)
        self.store.register(
            "owner", "+13125550101", "+13125550102", "1234567", "America/Chicago", sms_provider="bandwidth"
        )
        self.store.set_provisioned("owner", verified=True)
        with self.store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
        self.route = MessagesRoute("vance", "thread-1", "owner-handle")
        self.grant = "fixture-grant-1"
        self.prepare_hook = lambda: None
        self.fallback = False
        self.send_result = True
        self.outbox = []
        self.sms_attempts = []
        self.model_inputs = []
        self.plan = {"action": None, "reply": "We can talk about the workshop."}
        self.http = GoogleHTTP()
        self.tokens = EncryptedTokenStore(directory / "tokens", Fernet.generate_key())
        self.tokens.save(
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
        self.channel = MessagesChannel(
            self.route,
            resolve=lambda proof: proof,
            authorized=lambda route: self.grant,
            prepare=self.prepare,
            verify_delivery=lambda proof: proof,
        )
        self.pilot = self.make_pilot()

    def make_pilot(self, *, enabled=True):
        return Pilot(
            self.store,
            reasoner=SimpleNamespace(respond=self.model),
            sms_adapter=lambda owner: self.sms_attempts.append(owner),
            connector=lambda owner: GoogleConnector(
                owner, self.tokens, session=self.http, clock=lambda: self.now
            ),
            daily_model_calls=20,
            capabilities=CAPABILITIES,
            local_token_store=self.tokens,
            messages={"owner": self.channel} if enabled else {},
        )

    def model(self, **kwargs):
        self.model_inputs.append(kwargs)
        return self.plan.copy(), {}

    def prepare(self, route, grant):
        self.prepare_hook()

        def submit(identifier, reply):
            self.assertEqual(self.store.task(identifier)["stage"], "issuing")
            self.outbox.append((identifier, reply))
            return self.send_result

        return MessagesOutboundRoute(route, "iMessage", True, self.fallback, submit)

    def test_disconnect_during_endpoint_preparation_retires_pending_message(self):
        self.intake("pre-disconnect", "Tell me about the workshop")
        self.assertTrue(self.pilot.run_once())
        with self.store.db() as db:
            reply_id = db.execute("SELECT id FROM tasks WHERE kind='sms'").fetchone()[0]
        self.assertIn("workshop", self.store.task(reply_id)["args"]["body"])
        epoch = self.store.account("owner")["epoch"]

        def disconnect():
            self.assertTrue(self.tokens.revoke("owner"))
            self.assertEqual(self.store.account("owner")["epoch"], epoch)

        self.prepare_hook = disconnect
        self.assertTrue(self.pilot.run_once())
        self.assertEqual(len(self.outbox), 0)
        self.assertEqual(self.store.task(reply_id)["state"], "cancelled")
        self.assertEqual(self.sms_attempts, [])

    def proof(self, identifier, text):
        return MessagesIngressProof(
            self.route, identifier, "incoming", "iMessage", True, self.grant, lambda: text
        )

    def intake(self, identifier, text):
        self.assertEqual(self.pilot.ingest_messages("owner", self.proof(identifier, text)), "accepted")

    def drain(self):
        for _ in range(12):
            if not self.pilot.run_once():
                return
        self.fail("The shared worker did not drain")

    def delivery(self, identifier, *, route=None, status="delivered", transport="iMessage"):
        return self.pilot.messages_delivery(
            "owner", MessagesDelivery(route or self.route, identifier, status, transport)
        )

    def test_thread_and_text_style_continue_in_authenticated_voice(self):
        self.intake("style", "style butler")
        self.intake("context", "Tell me something about a workshop.")
        self.drain()
        self.assertEqual(self.model_inputs[-1]["wording_profile"], "butler")
        self.assertIn("workshop", self.outbox[-1][1])
        session = LocalVoiceSession(self.pilot, "owner")
        self.addCleanup(session.close)
        followup = "Could we talk a little more about that?"
        session.generate(followup, *session.begin(followup))
        history = [item["content"] for item in self.model_inputs[-1]["history"]]
        self.assertIn("Tell me something about a workshop.", history)
        self.assertTrue(any("We can talk about the workshop." in line for line in history))
        self.assertFalse(self.sms_attempts)

    def test_voice_handoff_prefers_bound_messages_and_never_falls_back_on_revocation(self):
        session = LocalVoiceSession(self.pilot, "owner")
        self.addCleanup(session.close)
        self.pilot.sms_adapter.handoff_available = lambda account: True
        command = "Text me instead."

        def handoff():
            return session.generate(command, *session.begin(command))["text"]

        self.assertIn("queued a text", handoff())
        self.drain()
        operation, text = self.outbox[0]
        self.assertEqual(text, "We can pick up here by text.")
        self.assertEqual(self.store.task(operation)["state"], "submitted")
        self.assertEqual(self.delivery(operation), "reconciled")
        self.assertEqual(self.store.task(operation)["state"], "delivered")
        self.assertIn("queued a text", handoff())
        self.grant = None
        self.drain()
        self.assertIn("couldn't start", handoff())
        self.assertEqual(len(self.outbox), 1)
        self.assertFalse(self.sms_attempts)
        self.assertEqual(self.model_inputs, [])

    def test_company_checkin_returns_to_the_authorized_imessage_thread(self):
        self.intake("company", "Company on personal")
        self.intake("checkin", "Company check-ins daily at 09:01 America/Chicago")
        self.drain()
        self.outbox.clear()
        self.now = settings(self.store, "owner", "personal")["next_at"]
        self.drain()
        self.assertEqual(self.sms_attempts, [])
        ((operation, body),) = self.outbox
        self.assertEqual(body, "I'm here if you'd like a chat. No need to reply.")
        self.assertEqual(self.store.task(operation)["args"]["messages_binding"], self.channel.binding())
        self.assertEqual(self.delivery(operation), "reconciled")
        self.assertEqual(self.store.task(operation)["state"], "delivered")

    def test_voice_gmail_review_and_verified_result_use_the_bound_imessage_thread(self):
        self.plan = {"action": {"name": "gmail.send", "arguments": PAYLOAD}, "reply": "I sent it."}
        session = LocalVoiceSession(self.pilot, "owner")
        self.addCleanup(session.close)
        request = "Draft an email to sam@example.test. Subject Practice. Body Are you free on Thursday?"
        spoken = session.generate(request, *session.begin(request))
        self.assertIn("Approve the exact action in your iMessage thread", spoken["text"])
        self.drain()
        ((review, body),) = self.outbox
        action = spoken["action_id"]
        self.assertIn("APPROVE " + action, body)
        self.assertEqual(self.delivery(review), "reconciled")
        self.now += 1
        self.intake("approved-by-imessage", "APPROVE " + action)
        self.drain()
        self.assertEqual(self.store.task(action)["state"], "verified")
        self.assertEqual(self.http.send_count, 1)
        self.assertEqual(self.sms_attempts, [])
        self.assertIn("sam@example.test", self.outbox[-1][1])

    def test_native_exact_review_requires_delivered_evidence_and_executes_once(self):
        self.plan = {"action": {"name": "gmail.send", "arguments": PAYLOAD}, "reply": "I sent it."}
        self.intake("draft", "Draft a message for my approval asking Sam about Thursday.")
        self.drain()
        review, body = self.outbox[-1]
        lines = body.splitlines()
        self.assertIn(f'To: "{PAYLOAD["to"]}"', lines)
        self.assertIn(f'Subject: "{PAYLOAD["subject"]}"', lines)
        self.assertIn(f'Message: "{PAYLOAD["body"]}"', lines)
        self.assertEqual(self.store.task(review)["state"], "submitted")
        action = self.store.task(review)["sms_review_action"]
        self.assertIn(f"APPROVE {action}", body)
        self.assertEqual(self.store.task(action)["state"], "proposed")
        self.assertEqual(self.store.delivery("owner", review, "SMS-fixture", "delivered"), "refused")
        self.assertEqual(self.delivery(review, transport="SMS"), "refused")
        self.assertEqual(
            self.delivery(review, route=MessagesRoute("vance", "other", "owner-handle")), "refused"
        )
        self.intake("premature", f"APPROVE {action}")
        self.drain()
        self.assertEqual(self.http.send_count, 0)
        self.assertEqual(self.store.task(action)["state"], "proposed")

        self.now += 1
        self.intake("queued-before-delivery", f"APPROVE {action}")
        self.now += 1
        self.assertEqual(self.delivery(review), "reconciled")
        self.assertEqual(self.delivery(review), "duplicate")
        self.assertEqual(self.delivery(review, status="undelivered"), "refused")
        self.drain()
        self.assertEqual(self.http.send_count, 0)
        self.assertEqual(self.store.task(action)["state"], "proposed")
        self.now += 1
        self.intake("approved", f"APPROVE {action}")
        self.drain()
        self.assertEqual(self.http.send_count, 1)
        parsed = self.http.parsed("sent1")
        self.assertEqual(str(parsed["To"]), PAYLOAD["to"])
        self.assertEqual(str(parsed["Subject"]), PAYLOAD["subject"])
        self.assertEqual(parsed.get_body(preferencelist=("plain",)).get_content().rstrip(), PAYLOAD["body"])
        self.assertEqual(self.store.task(action)["state"], "verified")
        self.assertTrue(any("Sent" in body and "sam@example.test" in body for _, body in self.outbox))
        self.assertEqual(
            self.pilot.ingest_messages("owner", self.proof("approved", f"APPROVE {action}")), "duplicate"
        )
        self.drain()
        self.assertEqual(self.http.send_count, 1)
        self.assertFalse(self.sms_attempts)

    def test_native_grant_change_or_fallback_endpoint_blocks_dispatch(self):
        self.intake("fallback", "bye")
        self.fallback = True
        self.drain()
        self.assertFalse(self.outbox)
        self.fallback = False
        self.intake("rotated", "bye")
        self.prepare_hook = lambda: setattr(self, "grant", "fixture-grant-2")
        self.drain()
        self.assertFalse(self.outbox)
        self.intake("current", "bye")
        self.drain()
        self.assertEqual(len(self.outbox), 1)
        self.assertFalse(self.sms_attempts)

    def test_calendar_lookup_preserves_exact_window_and_native_receipt(self):
        self.plan = {
            "action": {
                "name": "calendar.plan",
                "arguments": {
                    "operation": "calendar.availability",
                    "day": {"kind": "tomorrow"},
                    "start_time": "09:00",
                    "end_time": "10:00",
                },
            },
            "reply": "Your schedule is clear.",
        }
        self.intake("availability", "Check my calendar tomorrow from 9 AM to 10 AM.")
        self.drain()
        review, _ = self.outbox[-1]
        task = self.store.task(review)
        action = task["sms_review_action"]
        self.assertEqual(task["args"]["calendar_review_action"], action)
        self.assertEqual(self.http.calls, [])
        self.assertEqual(self.delivery(review), "reconciled")
        self.now += 1
        self.intake("read-approved", f"APPROVE {action}")
        self.drain()
        self.assertEqual(self.store.task(action)["state"], "verified")
        self.assertEqual(len(self.http.calls), 1)
        self.assertEqual(
            self.http.calls[0][2]["json"],
            {
                "timeMin": "2026-11-20T09:00:00-06:00",
                "timeMax": "2026-11-20T10:00:00-06:00",
                "items": [{"id": "primary"}],
                "calendarExpansionMax": 10,
            },
        )
        self.assertIn("No busy time was returned for that window", self.outbox[-1][1])
        self.assertIn("This covers only the selected calendars", self.outbox[-1][1])
        self.assertFalse(self.sms_attempts)

    def test_correction_retires_delivered_review_and_reports_uncertain_google_outcome(self):
        self.plan = {"action": {"name": "gmail.send", "arguments": PAYLOAD}, "reply": "Draft."}
        self.intake("before", "Draft the Practice email to sam@example.test")
        self.drain()
        original_review, _ = self.outbox[-1]
        original = self.store.task(original_review)["sms_review_action"]
        self.assertEqual(self.delivery(original_review), "reconciled")

        literal = "Are you free on Friday instead?"
        self.plan["action"] = {"name": "gmail.send", "arguments": {"body": "Friday"}}
        self.intake(
            "corrected",
            f'Actually change body to the exact JSON string "{literal}". Keep the recipient and subject.',
        )
        self.drain()
        review, body = self.outbox[-1]
        replacement = self.store.task(review)["sms_review_action"]
        self.assertNotEqual(original, replacement)
        self.assertEqual(self.store.task(original)["state"], "cancelled")
        self.assertIn(literal, body)
        self.assertFalse(self.store.approve("owner", original))
        self.assertFalse(self.store.approve("owner", replacement))
        self.assertEqual(self.delivery(review), "reconciled")

        self.http.fail_verify = True
        self.now += 1
        self.intake("confirm-correction", f"APPROVE {replacement}")
        self.drain()
        self.assertEqual(self.store.task(replacement)["state"], "uncertain")
        self.assertIn("couldn't verify", self.outbox[-1][1])
        parsed = self.http.parsed("sent1")
        self.assertEqual(str(parsed["To"]), PAYLOAD["to"])
        self.assertEqual(parsed.get_body(preferencelist=("plain",)).get_content().rstrip(), literal)
        self.assertEqual(self.http.send_count, 1)
        self.assertFalse(self.store.approve("owner", replacement))
        self.drain()
        self.assertEqual(self.http.send_count, 1)
        self.assertFalse(self.sms_attempts)

    def test_missing_binding_after_worker_reopen_does_not_use_sms(self):
        self.intake("queued", "bye")
        self.assertTrue(self.pilot.run_once())
        self.store = Store(self.path, clock=lambda: self.now)
        self.pilot = self.make_pilot(enabled=False)
        self.drain()
        self.assertFalse(self.outbox)
        self.assertFalse(self.sms_attempts)
        native = next(task for task in self.store.status("owner")["tasks"] if task["kind"] == "sms")
        self.assertEqual(native["state"], "failed")
        self.assertEqual(native["error"], "imessage-binding-unavailable")

    def test_native_status_refreshes_if_task_changes_during_endpoint_resolution(self):
        target = self.store.enqueue(
            "owner", "action", {"name": "gmail.send", "arguments": PAYLOAD}, "status-target", state="proposed"
        )
        self.intake("status", "STATUS " + target)
        self.assertTrue(self.pilot.run_once())

        def cancel_before_authorize():
            self.prepare_hook = lambda: None
            self.assertTrue(self.store.cancel("owner", target))

        self.prepare_hook = cancel_before_authorize
        self.assertTrue(self.pilot.run_once())
        self.assertEqual(self.outbox, [])
        self.drain()
        ((operation, text),) = self.outbox
        self.assertIn("cancelled before dispatch", text)
        self.assertNotIn("waiting for exact approval", text)
        self.assertEqual(self.delivery(operation), "reconciled")
        self.assertEqual(self.store.task(operation)["state"], "delivered")

        other = self.store.enqueue(
            "owner",
            "action",
            {"name": "gmail.send", "arguments": PAYLOAD},
            "other-status-target",
            state="proposed",
        )
        self.intake("status-parent-binding-lost", "STATUS " + other)
        self.assertTrue(self.pilot.run_once())
        with self.store.db() as db:
            db.execute(
                "UPDATE tasks SET args=json_remove(args,'$.messages_binding') WHERE account_id='owner' "
                "AND kind='conversation' AND json_extract(args,'$.text')=?",
                ("STATUS " + other,),
            )
        self.assertTrue(self.store.cancel("owner", other))
        self.drain()
        self.assertEqual(len(self.outbox), 1)
        self.assertEqual(self.model_inputs, [])
        self.assertEqual(self.http.calls, [])
        self.assertEqual(self.sms_attempts, [])

    def test_ambiguous_native_submission_reopens_without_resending(self):
        self.send_result = None
        self.intake("end", "bye")
        self.drain()
        operation, _ = self.outbox[0]
        self.assertEqual(self.store.task(operation)["state"], "uncertain")
        self.store = Store(self.path, clock=lambda: self.now)
        self.pilot = self.make_pilot()
        self.assertEqual(self.pilot.ingest_messages("owner", self.proof("end", "bye")), "duplicate")
        self.assertEqual(self.delivery(operation), "reconciled")
        self.drain()
        self.assertEqual(len(self.outbox), 1)
        outcome = self.store.task(operation)["result"]
        self.assertEqual(outcome["dispatch_id"], operation)
        self.assertEqual(outcome["transport"], "iMessage")
        self.assertNotIn("external_id", outcome)
        self.assertFalse(self.sms_attempts)

    def test_wrong_ingress_transport_does_not_read_text_or_start_a_turn(self):
        def denied_text():
            self.fail("A rejected route must not read the body")

        for route, transport, individual, grant in (
            (self.route, "SMS", True, self.grant),
            (self.route, "RCS", True, self.grant),
            (self.route, "iMessage", False, self.grant),
            (self.route, "iMessage", True, "revoked"),
            (MessagesRoute("vance", "other", "owner-handle"), "iMessage", True, self.grant),
        ):
            proof = MessagesIngressProof(
                route, "invalid", "incoming", transport, individual, grant, denied_text
            )
            self.assertEqual(self.pilot.ingest_messages("owner", proof), "refused")
        self.assertFalse(self.pilot.run_once())
        self.assertFalse(self.model_inputs)
        self.assertFalse(self.outbox)


if __name__ == "__main__":
    unittest.main()
