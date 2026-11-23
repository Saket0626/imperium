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
from imperium.pilot import contacts
from imperium.pilot.engine import Pilot
from imperium.pilot.company_controls import settings
from imperium.pilot.contracts import ProviderError
from imperium.pilot.google import CAPABILITIES, EncryptedTokenStore, GoogleConnector, SCOPES
from imperium.pilot.local_voice import LocalVoiceSession
from imperium.pilot.messages import MessagesChannel
from imperium.pilot.store import Store
from test_pilot_google import GoogleHTTP


PAYLOAD = {"to": "sam@example.test", "subject": "Practice", "body": "Are you free on Thursday?"}
NATIVE_GUID = "C7FBB45F-AB56-4CE1-8B51-A2967247389E"
OTHER_GUID = "A3AB1EC2-F88D-4359-8ABE-B4808D53B916"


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
        self.send_hook = lambda _: None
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
        self.channel = self.make_channel()
        self.pilot = self.make_pilot()

    def make_channel(self, *, strict=False):
        return MessagesChannel(
            self.route,
            resolve=lambda proof: proof,
            authorized=lambda route: self.grant,
            prepare=self.prepare,
            verify_delivery=lambda proof: proof,
            require_native_receipt=strict,
        )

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
            self.send_hook(identifier)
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

    def proof(self, identifier, text, *, sent_at=None):
        return MessagesIngressProof(
            self.route, identifier, "incoming", "iMessage", True, self.grant, lambda: text, sent_at
        )

    def intake(self, identifier, text, *, sent_at=None):
        self.assertEqual(
            self.pilot.ingest_messages("owner", self.proof(identifier, text, sent_at=sent_at)), "accepted"
        )

    def drain(self):
        for _ in range(12):
            if not self.pilot.run_once():
                return
        self.fail("The shared worker did not drain")

    def delivery(self, identifier, *, route=None, status="delivered", transport="iMessage", guid=None):
        return self.pilot.messages_delivery(
            "owner", MessagesDelivery(route or self.route, identifier, status, transport, guid)
        )

    def test_strict_review_requires_causal_native_id_and_fresh_approval_after_restart(self):
        self.channel = self.make_channel(strict=True)
        self.pilot = self.make_pilot()
        self.plan = {"action": {"name": "gmail.send", "arguments": PAYLOAD}, "reply": ""}
        self.intake("draft", "Prepare the exact message for my approval.")
        self.drain()
        review, _ = self.outbox[-1]
        action = self.store.task(review)["sms_review_action"]
        self.assertEqual(self.store.task(review)["state"], "uncertain")
        self.assertEqual(self.delivery(review, guid=NATIVE_GUID), "refused")

        self.store = Store(self.path, clock=lambda: self.now)
        self.channel = self.make_channel()  # A legacy replacement cannot weaken an issued task.
        self.pilot = self.make_pilot()
        self.assertEqual(self.delivery(review), "refused")
        self.assertEqual(self.delivery(review, status="accepted", guid="bad-id"), "refused")
        self.assertEqual(self.delivery(review, status="accepted", guid=NATIVE_GUID), "reconciled")
        self.assertEqual(self.store.task(review)["state"], "submitted")
        self.assertEqual(self.delivery(review, status="accepted", guid=NATIVE_GUID.lower()), "duplicate")
        self.assertEqual(self.delivery(review, status="accepted", guid=OTHER_GUID), "refused")
        self.assertEqual(self.delivery(review, guid=OTHER_GUID), "refused")
        self.assertEqual(self.delivery(review, transport="SMS", guid=NATIVE_GUID), "refused")
        self.intake("status-after-provider-acceptance", f"STATUS {action}")
        self.drain()
        self.assertIn("can't confirm the full review reached you", self.outbox[-1][1])
        self.assertEqual(self.store.task(action)["state"], "proposed")
        self.assertEqual(self.http.send_count, 0)
        self.now += 1
        before_delivery = self.now
        self.intake("before-delivery", f"APPROVE {action}", sent_at=before_delivery)
        self.now += 1
        self.assertEqual(self.delivery(review, guid=NATIVE_GUID), "reconciled")
        self.assertEqual(self.delivery(review, guid=NATIVE_GUID), "duplicate")
        self.assertEqual(self.store.task(review)["result"]["provider_message_id"], NATIVE_GUID.lower())
        self.drain()
        self.assertEqual(self.http.send_count, 0)
        self.assertIn("send APPROVE again", self.outbox[-1][1])
        self.now += 1
        self.intake("synced-after-delivery", f"APPROVE {action}", sent_at=before_delivery)
        self.intake("untimed-after-delivery", f"APPROVE {action}")
        self.drain()
        self.assertEqual(self.http.send_count, 0)
        self.now += 1
        self.intake("status-after-delivery", f"STATUS {action}", sent_at=self.now)
        self.drain()
        self.assertIn("waiting for exact approval", self.outbox[-1][1])
        self.assertEqual(self.http.send_count, 0)
        self.now += 1
        self.intake("after-delivery", f"APPROVE {action}", sent_at=self.now)
        self.drain()
        self.assertEqual(self.http.send_count, 1)
        sent = self.http.parsed("sent1")
        self.assertEqual(str(sent["To"]), PAYLOAD["to"])
        self.assertEqual(sent.get_body(preferencelist=("plain",)).get_content().rstrip(), PAYLOAD["body"])
        self.assertEqual(self.sms_attempts, [])

    def test_short_mail_recipient_answer_uses_delivered_native_imessage_question(self):
        self.channel = self.make_channel(strict=True)
        self.pilot = self.make_pilot()
        contacts.save(self.store, "owner", "Alex Chen", "first@example.test")
        contacts.save(self.store, "owner", "Alex Rivera", "second@example.test")
        request = 'Draft an email to Alex with subject "Arrival" and body "Ten minutes late."'
        self.intake("question", request, sent_at=self.now)
        self.drain()
        question, _ = self.outbox[-1]
        self.assertEqual(self.delivery(question, status="accepted", guid=NATIVE_GUID), "reconciled")
        self.assertEqual(self.delivery(question, guid=NATIVE_GUID), "reconciled")
        self.now += 1
        self.intake("selection", "Alex Rivera", sent_at=self.now)
        self.drain()
        self.assertFalse(self.model_inputs)
        self.assertFalse(self.http.calls)
        review, _ = self.outbox[-1]
        action = self.store.task(review)["sms_review_action"]
        self.assertEqual(self.store.task(action)["state"], "proposed")
        self.assertEqual(self.delivery(review, status="accepted", guid=OTHER_GUID), "reconciled")
        self.assertEqual(self.delivery(review, guid=OTHER_GUID), "reconciled")
        self.now += 1
        self.intake("approved", f"APPROVE {action}", sent_at=self.now)
        self.drain()
        self.assertEqual(self.http.send_count, 1)
        self.assertEqual(str(self.http.parsed("sent1")["To"]), "second@example.test")
        self.assertEqual(self.store.task(action)["state"], "verified")
        self.assertFalse(self.sms_attempts)

    def test_strict_receipt_survives_a_crash_after_the_provider_accepts(self):
        self.channel = self.make_channel(strict=True)
        self.pilot = self.make_pilot()

        def accepted(operation):
            self.assertEqual(self.delivery(operation, status="accepted", guid=NATIVE_GUID), "reconciled")
            raise SystemExit(7)

        self.send_hook = accepted
        self.intake("end", "bye")
        self.assertTrue(self.pilot.run_once())
        with self.assertRaises(SystemExit):
            self.pilot.run_once()
        operation, _ = self.outbox[0]
        self.assertEqual(self.store.task(operation)["state"], "submitted")
        self.now += 61
        self.store = Store(self.path, clock=lambda: self.now)
        self.pilot = self.make_pilot()
        self.assertEqual(self.delivery(operation, guid=NATIVE_GUID), "reconciled")
        self.drain()
        self.assertEqual(len(self.outbox), 1)
        self.assertEqual(self.store.task(operation)["result"]["delivery"], "delivered")

    def test_strict_delivery_can_arrive_before_the_transport_returns(self):
        self.channel = self.make_channel(strict=True)
        self.pilot = self.make_pilot()

        def early_terminal(operation):
            self.assertEqual(self.delivery(operation, guid=NATIVE_GUID), "refused")
            self.assertEqual(self.delivery(operation, status="accepted", guid=NATIVE_GUID), "reconciled")
            self.now += 1
            self.assertEqual(self.delivery(operation, guid=NATIVE_GUID), "reconciled")

        self.send_hook = early_terminal
        self.intake("end", "bye")
        self.drain()
        ((operation, _),) = self.outbox
        task = self.store.task(operation)
        self.assertEqual(task["state"], "delivered")
        self.assertLess(task["result"]["accepted_at"], task["result"]["retrieved_at"])
        self.assertEqual(self.delivery(operation, status="accepted", guid=NATIVE_GUID), "duplicate")
        self.assertEqual(self.delivery(operation, status="undelivered", guid=NATIVE_GUID), "refused")

    def test_strict_post_dispatch_failure_keeps_uncertainty_and_rejects_id_reuse(self):
        self.channel = self.make_channel(strict=True)
        self.pilot = self.make_pilot()

        def timeout(_):
            raise ProviderError("relay-error", retryable=True)

        self.send_hook = timeout
        self.intake("end", "bye")
        self.drain()
        first, _ = self.outbox[0]
        self.assertEqual(self.store.task(first)["state"], "uncertain")
        self.now += 61
        self.drain()
        self.assertEqual(len(self.outbox), 1)
        self.assertEqual(self.delivery(first, status="accepted", guid=NATIVE_GUID), "reconciled")
        self.intake("other", "goodbye")
        self.drain()
        second, _ = self.outbox[1]
        self.assertEqual(self.delivery(second, status="accepted", guid=NATIVE_GUID), "refused")
        self.assertEqual(self.store.task(second)["state"], "uncertain")
        self.assertEqual(len(self.outbox), 2)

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

        def handoff(session):
            return session.generate(command, *session.begin(command))["text"]

        self.assertIn("queued a text", handoff(session))
        self.drain()
        operation, text = self.outbox[0]
        self.assertEqual(text, "We can pick up here by text.")
        self.assertEqual(self.store.task(operation)["state"], "submitted")
        self.assertEqual(self.delivery(operation), "reconciled")
        self.assertEqual(self.store.task(operation)["state"], "delivered")
        self.assertIn("was delivered", handoff(session))
        self.drain()
        self.assertEqual(len(self.outbox), 1)
        session.close()
        fresh = LocalVoiceSession(self.pilot, "owner")
        self.addCleanup(fresh.close)
        self.assertIn("queued a text", handoff(fresh))
        self.grant = None
        self.drain()
        self.assertIn("couldn't start", handoff(fresh))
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

    def test_a_different_imessage_thread_cannot_approve_the_saved_review(self):
        self.plan = {"action": {"name": "gmail.send", "arguments": PAYLOAD}, "reply": ""}
        self.intake("draft", "Draft a message asking Sam about Thursday.")
        self.drain()
        review, _ = self.outbox[-1]
        action = self.store.task(review)["sms_review_action"]
        original = self.route, self.channel
        self.route = MessagesRoute("vance", "different-thread", "owner-handle")
        self.channel = self.make_channel()
        self.pilot.messages["owner"] = self.channel
        self.now += 1
        self.intake("approval-from-different-thread", f"APPROVE {action}")
        self.drain()
        self.assertEqual(self.store.task(action)["state"], "proposed")
        self.assertEqual(self.http.calls, [])
        self.assertEqual(self.outbox[-1][1], "That approval is unavailable or expired.")

        self.route, self.channel = original
        self.pilot.messages["owner"] = self.channel
        self.assertEqual(self.delivery(review), "reconciled")
        self.now += 1
        self.intake("approval-on-original-thread", f"APPROVE {action}")
        self.drain()
        self.assertEqual(self.http.send_count, 1)
        self.assertEqual(self.store.task(action)["state"], "verified")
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

    def test_model_retry_notice_stays_on_the_native_route_and_respects_revocation(self):
        def deadline(**context):
            self.model_inputs.append(context)
            raise ProviderError("reasoning-deadline-exceeded", retryable=True)

        self.pilot.reasoner = SimpleNamespace(respond=deadline)
        self.pilot.model_slot_idle = lambda: False
        self.intake("deadline-first", "Tell me about sea grass")
        self.drain()
        self.assertEqual(len(self.outbox), 1)
        notice, body = self.outbox[0]
        self.assertIn("queued another try", body)
        self.assertEqual(self.store.task(notice)["args"]["messages_binding"], self.channel.binding())
        self.intake("deadline-revoked", "Tell me about coral reefs")
        self.assertTrue(self.pilot.run_once())
        self.grant = "fixture-grant-replaced"
        self.drain()
        self.now += 5
        self.drain()
        self.assertEqual(len(self.outbox), 1)
        self.assertEqual(len(self.model_inputs), 2)
        self.assertFalse(self.sms_attempts)
        self.assertEqual(self.http.calls, [])

    def test_model_retry_can_prepare_one_native_review_after_the_slot_recovers(self):
        self.plan = {"action": {"name": "gmail.send", "arguments": PAYLOAD}, "reply": ""}
        idle = False

        def first_deadline(**context):
            if not idle:
                raise ProviderError("reasoning-deadline-exceeded", retryable=True)
            return self.model(**context)

        self.pilot.reasoner = SimpleNamespace(respond=first_deadline)
        self.pilot.model_slot_idle = lambda: idle
        self.intake(
            "deadline-draft",
            'Draft an email to sam@example.test with subject "Practice" and body "Are you free on Thursday?".',
        )
        self.drain()
        self.assertEqual(len(self.outbox), 1)
        self.assertIn("queued another try", self.outbox[0][1])
        self.assertEqual(self.http.calls, [])
        self.now += 3
        self.drain()
        self.assertEqual(len(self.outbox), 1)
        self.assertEqual(self.model_inputs, [])
        idle = True
        self.now += 5
        self.drain()
        self.assertEqual(len(self.outbox), 2)
        self.assertEqual(len(self.model_inputs), 1)
        review, _ = self.outbox[-1]
        action_id = self.store.task(review)["sms_review_action"]
        self.assertEqual(self.store.task(action_id)["args"]["arguments"], PAYLOAD)
        self.assertEqual(self.store.task(action_id)["state"], "proposed")
        self.assertEqual(self.http.calls, [])
        self.assertEqual(self.delivery(review), "reconciled")
        self.now += 1
        self.intake("approve-after-deadline", f"APPROVE {action_id}")
        self.drain()
        self.assertEqual(self.store.task(action_id)["state"], "verified")
        self.assertEqual(self.http.send_count, 1)
        message = self.http.parsed("sent1")
        self.assertEqual(str(message["To"]), PAYLOAD["to"])
        self.assertEqual(message.get_content().rstrip("\r\n"), PAYLOAD["body"])
        self.assertFalse(self.sms_attempts)

    def test_native_corrected_review_rechecks_the_original_at_the_send_boundary(self):
        self.pilot.reasoner = SimpleNamespace(respond=lambda **_: self.fail("unexpected model request"))
        original = 'Email sam@example.test with subject "Practice" and body "Are you free on Thursday?".'
        self.intake("original-mail", original)
        self.intake("literal-repair", 'Actually, body exactly: "Are you free on Friday?".')
        self.assertTrue(self.pilot.run_once())
        with self.store.db() as db:
            (action,) = db.execute("SELECT id FROM tasks WHERE kind='action'").fetchone()
        self.assertEqual(self.store.task(action)["state"], "proposed")
        erased = []

        def erase_original():
            with self.store.db() as db:
                removed = db.execute(
                    "DELETE FROM messages WHERE account_id='owner' AND role='user' AND content=?", (original,)
                )
                erased.append(removed.rowcount)

        self.prepare_hook = erase_original
        self.drain()
        self.assertEqual(erased, [1])
        self.assertFalse(self.outbox)
        self.assertFalse(self.sms_attempts)
        self.assertFalse(self.store.approve("owner", action))
        self.assertEqual(self.http.calls, [])

    def preproposal_calendar_voice_review(self):
        self.pilot.reasoner = SimpleNamespace(respond=lambda **_: self.fail("unexpected model request"))
        original = "Schedule Practice for Thursday, November 19, 2026 from 2 PM to 2:30 PM."
        self.intake("original-booking", original)
        session = LocalVoiceSession(self.pilot, "owner")
        self.addCleanup(session.close)
        correction = "Actually, Friday of that week."
        response = session.generate(correction, *session.begin(correction))
        self.assertEqual(response["timing"]["planning_path"], "calendar-date-correction")
        self.assertIn("iMessage thread", response["text"])
        return response["action_id"], original

    def test_one_turn_voice_date_correction_uses_a_fresh_native_calendar_review(self):
        action, _ = self.preproposal_calendar_voice_review()
        self.drain()
        ((review, body),) = self.outbox
        self.assertIn("2026-11-20T14:00:00-06:00", body)
        self.assertFalse(self.store.approve("owner", action))
        self.assertEqual(self.http.calls, [])
        self.assertEqual(self.delivery(review), "reconciled")
        self.now += 1
        self.intake("approve-repaired-calendar", f"APPROVE {action}")
        self.drain()
        self.assertEqual(self.store.task(action)["state"], "verified")
        self.assertEqual(self.http.create_count, 1)
        self.assertFalse(self.sms_attempts)

    def test_native_calendar_repair_review_rechecks_its_original_after_preparing_the_route(self):
        action, original = self.preproposal_calendar_voice_review()
        erased = []

        def erase_original():
            with self.store.db() as db:
                erased.append(
                    db.execute(
                        "DELETE FROM messages WHERE account_id='owner' AND role='user' AND content=?",
                        (original,),
                    ).rowcount
                )

        self.prepare_hook = erase_original
        self.drain()
        self.assertEqual(erased, [1])
        self.assertFalse(self.outbox)
        self.assertFalse(self.store.approve("owner", action))
        self.assertEqual(self.http.calls, [])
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
