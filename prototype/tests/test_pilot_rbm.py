"""Signed Google RCS fixtures through the shared pilot worker and Google connector."""

import base64
from dataclasses import replace
from datetime import datetime
import hmac
import json
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from uuid import UUID
from zoneinfo import ZoneInfo

import requests

from imperium.pilot import contacts
from imperium.pilot.rbm import RbmChannel, RbmTesterGrant, RbmWebhook
from imperium.pilot.company_controls import settings
from imperium.pilot.google import TOKEN_URL
from imperium.pilot.local_voice import LocalVoiceSession
from imperium.pilot.privacy import erase_company
from imperium.pilot.store import Store, identity, utc
from imperium.pilot.voice_conversation import respond as voice_respond
from test_pilot_google import Response
import test_pilot_messages as fixtures

AGENT = "vance-test@rbm.goog"
OWNER = "+13125550101"
TOKEN = "fixture-webhook-key-abcdef"
OTHER = "+13125550109"


class RbmTests(unittest.TestCase):
    make_channel = fixtures.SharedMessagesTests.make_channel
    make_pilot = fixtures.SharedMessagesTests.make_pilot
    model = fixtures.SharedMessagesTests.model
    drain = fixtures.SharedMessagesTests.drain
    prepare = fixtures.SharedMessagesTests.prepare

    def setUp(self):
        fixtures.SharedMessagesTests.setUp(self)
        self.grant = RbmTesterGrant(AGENT, OWNER, "ACCEPTED", "fixture-rbm-1", self.now + 3600)
        self.requests = []
        self.status = 200
        self.acceptance_name = None
        self.before_response = lambda operation: None
        self.channel = RbmChannel(
            AGENT,
            OWNER,
            region="us",
            webhook_token=TOKEN,
            tester_grant=lambda agent, owner: self.grant,
            post=self.post,
            clock=lambda: self.now,
        )
        self.pilot = self.make_pilot()

    def post(self, url, *, params, json, timeout, allow_redirects):
        message_id = UUID(params["messageId"])
        self.assertEqual(message_id.version, 5)
        with self.store.db() as db:
            row = db.execute(
                "SELECT id,stage FROM tasks WHERE native_message_id=?", (str(message_id),)
            ).fetchone()
        self.assertEqual(row["stage"], "issuing")
        self.assertEqual(self.channel.provider_message_id(row["id"]), str(message_id))
        self.assertEqual(params, {"messageId": str(message_id), "agentId": "vance-test"})
        self.assertEqual(
            url, f"https://us-rcsbusinessmessaging.googleapis.com/v1/phones/{OWNER}/agentMessages"
        )
        self.assertEqual(timeout, (5, 15))
        self.assertIs(allow_redirects, False)
        self.assertEqual(json["messageTrafficType"], "SERVICEREQUEST")
        self.requests.append((row["id"], json["contentMessage"]["text"]))
        self.before_response(row["id"])
        if self.status is None:
            raise requests.Timeout()
        name = self.acceptance_name or f"phones/{OWNER}/agentMessages/{message_id}"
        return SimpleNamespace(status_code=self.status, json=lambda: {"name": name}, close=lambda: None)

    @staticmethod
    def signed(fields, *, key=TOKEN):
        raw = json.dumps(fields, ensure_ascii=False).encode("utf-8")
        body = json.dumps({"message": {"data": base64.b64encode(raw).decode("ascii"), "messageId": "outer"}})
        signature = base64.b64encode(hmac.digest(key.encode("ascii"), raw, "sha512")).decode("ascii")
        return RbmWebhook(body.encode("utf-8"), signature)

    def send_event(self, fields, *, key=TOKEN):
        if "text" in fields:
            fields = {"sendTime": utc(self.now)} | fields
        return self.pilot.ingest_messages("owner", self.signed(fields, key=key))

    def incoming(self, identifier, text, **extra):
        return self.send_event(
            {"agentId": AGENT, "senderPhoneNumber": OWNER, "messageId": identifier, "text": text} | extra
        )

    def delivery(self, operation, *, kind="DELIVERED", phone=OWNER, key=TOKEN):
        phone_field = "phoneNumber" if kind.startswith("TTL_") else "senderPhoneNumber"
        return self.pilot.messages_delivery(
            "owner",
            self.signed(
                {
                    "agentId": AGENT,
                    phone_field: phone,
                    "eventType": kind,
                    "eventId": "event-id",
                    "messageId": self.channel.provider_message_id(operation),
                },
                key=key,
            ),
        )

    def approve_schedule(self, text, name, arguments):
        self.plan = {"action": {"name": name, "arguments": arguments}, "reply": ""}
        self.assertEqual(self.incoming("schedule", text), "accepted")
        self.drain()
        review = self.requests[-1][0]
        action = self.store.task(review)["sms_review_action"]
        self.assertEqual(self.delivery(review), "reconciled")
        self.now += 1
        self.assertEqual(self.incoming("approve-schedule", "APPROVE " + action), "accepted")
        self.drain()
        self.assertEqual(self.store.task(action)["state"], "verified")
        self.requests.clear()
        return action

    def schedule_reminder(self):
        due = self.now + 300
        note = "Bring the fixture radio log"
        action = self.approve_schedule(
            "Set a reminder at " + utc(due) + " to bring the radio log.",
            "reminder.create",
            {"at": utc(due), "text": note},
        )
        self.now = due
        self.pilot.store = self.store = Store(self.path, clock=lambda: self.now)
        return action, note

    def test_scheduled_reminder_stays_on_rcs_after_reopening(self):
        action, note = self.schedule_reminder()
        self.drain()
        self.assertEqual(self.sms_attempts, [])
        ((operation, text),) = self.requests
        self.assertEqual(text, "Reminder: " + note)
        saved = self.store.task(operation)
        occurrence = self.store.task(saved["parent"])
        self.assertEqual(occurrence["parent"], action)
        self.assertEqual(
            saved["args"]["messages_binding"], self.store.task(action)["args"]["messages_binding"]
        )
        self.assertEqual(self.delivery(operation), "reconciled")
        self.assertEqual(self.delivery(operation), "duplicate")
        self.drain()
        self.assertEqual(len(self.requests), 1)

    def company_checkin(self):
        self.assertEqual(self.incoming("company", "Company on habitat"), "accepted")
        self.assertEqual(
            self.incoming("checkin", "Company check-ins daily at 09:01 America/Chicago"), "accepted"
        )
        self.drain()
        self.requests.clear()
        saved = settings(self.store, "owner", "habitat")
        self.now = saved["next_at"]
        return saved

    def test_company_checkin_uses_original_rcs_route_after_reopen(self):
        saved = self.company_checkin()
        self.pilot.store = self.store = Store(self.path, clock=lambda: self.now)
        self.drain()
        self.assertEqual(self.sms_attempts, [])
        ((operation, body),) = self.requests
        self.assertEqual(body, "I'm here if you'd like a chat. No need to reply.")
        task = self.store.task(operation)
        self.assertEqual(task["parent"], saved["anchor"])
        self.assertEqual(task["args"]["messages_binding"], self.channel.binding())
        self.assertEqual(task["state"], "submitted")
        self.assertEqual(self.delivery(operation), "reconciled")
        self.assertEqual(self.delivery(operation), "duplicate")
        self.drain()
        self.assertEqual(len(self.requests), 1)

    def test_company_checkin_does_not_follow_a_rotated_native_grant(self):
        self.company_checkin()
        self.pilot.tick_schedules()
        self.grant = replace(self.grant, revision="fixture-new-grant")
        self.drain()
        self.assertEqual(self.sms_attempts, [])
        self.assertEqual(self.requests, [])

    def test_legacy_company_checkin_recovers_route_and_retires_wrong_queued_sms(self):
        saved = self.company_checkin()
        anchor = saved["anchor"]
        slot = self.now
        with self.store.db() as db:
            db.execute("UPDATE tasks SET args=? WHERE id=?", (json.dumps({"context": "habitat"}), anchor))
            legacy = self.store._enqueue(
                db,
                "owner",
                "sms",
                {
                    "body": "Old check-in",
                    "company_checkin": {
                        "context": "habitat",
                        "revision": saved["revision"],
                        "slot": slot,
                        "expires_at": slot + 300,
                    },
                },
                identity("company-checkin-slot", anchor, slot),
                parent=anchor,
            )
            db.execute(
                "UPDATE company_turns SET generation=(SELECT generation FROM company_state WHERE account_id='owner'),"
                "command='checkin' WHERE account_id='owner' AND event_id=?",
                (legacy,),
            )
            db.execute("UPDATE tasks SET expires=? WHERE id=?", (slot + 300, legacy))
            db.execute("UPDATE company_controls SET next_at=? WHERE anchor=?", (slot + 86400, anchor))
        self.pilot.store = self.store = Store(self.path, clock=lambda: self.now)
        self.drain()
        self.assertEqual(self.sms_attempts, [])
        self.assertEqual(self.requests, [])
        self.assertEqual(self.store.task(legacy)["state"], "failed")
        self.assertEqual(self.store.task(anchor)["args"]["messages_binding"], self.channel.binding())

    def test_legacy_company_checkin_with_replaced_provenance_needs_fresh_opt_in(self):
        saved = self.company_checkin()
        self.now -= 30
        self.assertEqual(self.incoming("recall", "Company recall facts"), "accepted")
        self.drain()
        self.requests.clear()
        with self.store.db() as db:
            db.execute(
                "UPDATE tasks SET args=? WHERE id=?", (json.dumps({"context": "habitat"}), saved["anchor"])
            )
        self.pilot.store = self.store = Store(self.path, clock=lambda: self.now)
        self.assertFalse(settings(self.store, "owner", "habitat")["authorization_current"])
        self.now = saved["next_at"]
        self.drain()
        self.assertEqual(self.sms_attempts, [])
        self.assertEqual(self.requests, [])

    def test_revoked_rcs_binding_cannot_send_a_due_reminder_on_another_route(self):
        action, _ = self.schedule_reminder()
        self.assertTrue(self.pilot.run_once())  # The scheduled occurrence saved its outbox.
        self.grant = replace(self.grant, revision="fixture-rcs-removed")
        self.drain()
        self.assertEqual(self.sms_attempts, [])
        self.assertEqual(self.requests, [])
        with self.store.db() as db:
            reply = db.execute(
                "SELECT s.id FROM tasks s JOIN tasks p ON p.id=s.parent WHERE p.parent=? AND s.kind='sms'",
                (action,),
            ).fetchone()[0]
        self.assertEqual(self.store.task(reply)["state"], "failed")

    def test_unsent_legacy_reminder_reply_recovers_the_original_rcs_binding(self):
        action, note = self.schedule_reminder()
        self.assertTrue(self.pilot.run_once())
        with self.store.db() as db:
            occurrence = db.execute(
                "SELECT id FROM tasks WHERE parent=? AND kind='reminder'", (action,)
            ).fetchone()[0]
            legacy = db.execute("SELECT id FROM tasks WHERE parent=?", (occurrence,)).fetchone()[0]
            db.execute(
                "UPDATE tasks SET args=json_remove(args,'$.messages_binding') WHERE id IN (?,?)",
                (occurrence, legacy),
            )
        self.drain()
        self.assertEqual(self.sms_attempts, [])
        self.assertEqual(self.store.task(legacy)["state"], "cancelled")
        ((operation, text),) = self.requests
        self.assertNotEqual(operation, legacy)
        self.assertEqual(text, "Reminder: " + note)
        self.assertEqual(self.delivery(operation), "reconciled")

    def test_legacy_reminder_with_a_submitted_part_never_resends_on_rcs(self):
        action, _ = self.schedule_reminder()
        self.assertTrue(self.pilot.run_once())
        with self.store.db() as db:
            occurrence = db.execute(
                "SELECT id FROM tasks WHERE parent=? AND kind='reminder'", (action,)
            ).fetchone()[0]
            submitted = db.execute("SELECT id FROM tasks WHERE parent=?", (occurrence,)).fetchone()[0]
            db.execute(
                "UPDATE tasks SET args=json_remove(args,'$.messages_binding'),state='submitted',stage='issuing' "
                "WHERE id=?",
                (submitted,),
            )
        tail = self.store.enqueue(
            "owner", "sms", {"body": "Old continuation"}, "legacy-tail", parent=occurrence
        )
        with self.store.db() as db:
            db.execute(
                "UPDATE tasks SET args=json_remove(args,'$.messages_binding'),sms_previous=? WHERE id=?",
                (submitted, tail),
            )
        self.drain()
        self.assertEqual(self.store.task(submitted)["state"], "submitted")
        self.assertEqual(self.store.task(tail)["state"], "cancelled")
        self.assertEqual(self.requests, [])
        self.assertEqual(self.sms_attempts, [])
        with self.store.db() as db:
            self.assertEqual(
                db.execute("SELECT COUNT(*) FROM tasks WHERE parent=?", (occurrence,)).fetchone()[0], 2
            )

    def test_briefing_skips_calendar_when_the_scheduling_rcs_grant_has_changed(self):
        due = self.now + 300
        local_time = datetime.fromtimestamp(due, ZoneInfo("America/Chicago")).strftime("%H:%M")
        self.store.grant("owner", "calendar.list", {"calendar_id": "primary"}, due + 600)
        action = self.approve_schedule(
            f"Schedule a daily briefing for {local_time}.",
            "briefing.schedule",
            {"local_time": local_time},
        )
        self.now = due
        self.grant = replace(self.grant, revision="fixture-rcs-removed")
        connector_reads = []
        self.pilot.connector = lambda owner: connector_reads.append(owner)
        self.drain()
        self.assertEqual(connector_reads, [])
        self.assertEqual(self.requests, [])
        self.assertEqual(self.sms_attempts, [])
        with self.store.db() as db:
            occurrence = db.execute(
                "SELECT id FROM tasks WHERE parent=? AND kind='briefing'", (action,)
            ).fetchone()[0]
        self.assertEqual(self.store.task(occurrence)["error"], "scheduled-route-unavailable")

    def test_signed_review_gates_exact_google_action_and_returns_receipt_over_rcs(self):
        pay = fixtures.PAYLOAD
        self.plan = {"action": {"name": "gmail.send", "arguments": pay}, "reply": "I sent it."}
        self.assertEqual(self.incoming("draft", "Draft an email asking Sam about Thursday."), "accepted")
        self.drain()
        review, body = self.requests[-1]
        action = self.store.task(review)["sms_review_action"]
        self.assertIn(pay["to"], body)
        self.assertIn(pay["body"], body)
        self.assertIn(f"APPROVE {action}", body)
        self.assertEqual(self.store.task(review)["result"]["transport"], "RCS")
        self.assertEqual(self.store.task(review)["state"], "submitted")
        self.assertEqual(self.delivery(review, kind="READ"), "refused")
        self.assertEqual(self.delivery(review, phone=OTHER), "refused")
        self.assertEqual(self.store.delivery("owner", review, review, "delivered"), "refused")
        self.assertEqual(self.incoming("premature", f"APPROVE {action}"), "accepted")
        self.drain()
        self.assertEqual(self.http.send_count, 0)
        self.assertEqual(self.delivery(review), "reconciled")
        self.assertEqual(self.delivery(review), "duplicate")
        self.assertEqual(self.delivery(review, kind="TTL_EXPIRATION_REVOKED"), "refused")
        self.assertEqual(
            self.incoming("stale-approval", f"APPROVE {action}", sendTime=utc(self.now - 301)), "refused"
        )
        self.drain()
        self.assertEqual(self.http.send_count, 0)
        self.assertEqual(self.store.task(action)["state"], "proposed")
        self.now += 1
        self.assertEqual(self.incoming("approval", f"APPROVE {action}"), "accepted")
        self.assertEqual(self.incoming("approval", f"APPROVE {action}"), "duplicate")
        self.drain()
        self.assertEqual(self.http.send_count, 1)
        message = self.http.parsed("sent1")
        self.assertEqual(str(message["To"]), pay["to"])
        self.assertEqual(str(message["Subject"]), pay["subject"])
        self.assertEqual(message.get_body(preferencelist=("plain",)).get_content().rstrip(), pay["body"])
        self.assertEqual(self.store.task(action)["state"], "verified")
        self.assertIn(pay["to"], self.requests[-1][1])
        self.assertEqual(self.store.task(self.requests[-1][0])["result"]["transport"], "RCS")
        self.assertFalse(self.sms_attempts)

    def test_conditional_send_keeps_the_literal_draft_and_needs_delivered_review(self):
        pay = dict(fixtures.PAYLOAD, body='Please use "v2" of the slides.')
        self.store.grant("owner", "gmail.send", {"to": pay["to"]}, self.now + 1200)
        self.plan = {
            "action": {"name": "gmail.send", "arguments": dict(pay, body="Send the slides now.")},
            "reply": "",
        }
        text = (
            f"Send an email to {pay['to']} with exact subject {json.dumps(pay['subject'])} "
            f"and exact body {json.dumps(pay['body'])}. Hold off until I've seen it."
        )
        self.assertEqual(self.incoming("hold-draft", text), "accepted")
        self.drain()
        self.assertEqual(self.http.calls, [])
        review, review_text = self.requests[-1]
        action = self.store.task(review)["sms_review_action"]
        self.assertIn("> " + pay["body"], review_text.splitlines())
        saved = self.store.task(action)
        self.assertEqual(saved["state"], "proposed")
        self.assertEqual(saved["args"]["arguments"], pay)
        self.assertTrue(saved["args"]["approval_required"])
        self.assertEqual(self.incoming("early-approval", f"APPROVE {action}"), "accepted")
        self.drain()
        self.assertEqual(self.http.calls, [])
        self.assertEqual(self.delivery(review), "reconciled")
        self.now += 1
        self.assertEqual(self.incoming("confirmed", f"APPROVE {action}"), "accepted")
        self.assertEqual(self.incoming("confirmed", f"APPROVE {action}"), "duplicate")
        self.drain()
        self.assertEqual(self.http.send_count, 1)
        self.assertEqual(self.store.task(action)["state"], "verified")
        message = self.http.parsed("sent1")
        self.assertEqual(str(message["To"]), pay["to"])
        self.assertEqual(str(message["Subject"]), pay["subject"])
        self.assertEqual(message.get_content().rstrip("\r\n"), pay["body"])
        self.assertFalse(self.sms_attempts)

    def test_ambiguous_mail_recipient_from_an_owner_note_never_becomes_a_draft(self):
        first, second = "alex.chen@example.test", "alex.rivera@example.test"
        self.plan = {
            "action": {
                "name": "gmail.send",
                "arguments": {"to": first, "subject": "Arrival", "body": "I will be late."},
            },
            "reply": "",
        }
        self.store.grant("owner", "gmail.send", {"to": first}, self.now + 1200)
        self.assertEqual(
            self.incoming("remember", f"Remember contacts: Alex Chen: {first}; Alex Rivera: {second}"),
            "accepted",
        )
        self.drain()
        self.assertEqual(self.incoming("ambiguous", "Send Alex an email saying I will be late."), "accepted")
        self.drain()
        _, question = self.requests[-1]
        self.assertIn("Alex", question)
        self.assertNotIn(first, question)
        self.assertNotIn(second, question)
        self.assertIn("?", question)
        self.assertEqual(self.model_inputs, [])
        self.assertEqual(self.http.calls, [])
        with self.store.db() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM tasks WHERE kind='action'").fetchone()[0], 0)

        pay = dict(self.plan["action"]["arguments"], to=second)
        self.plan["action"]["arguments"] = pay
        self.assertEqual(
            self.incoming(
                "specific", f'Draft an email to {second} with subject "Arrival" and body "I will be late."'
            ),
            "accepted",
        )
        self.drain()
        self.assertEqual(self.http.calls, [])
        review = self.requests[-1][0]
        action = self.store.task(review)["sms_review_action"]
        self.assertEqual(self.store.task(action)["args"]["arguments"], pay)
        self.assertEqual(self.delivery(review), "reconciled")
        self.now += 1
        command = "APPROVE " + action
        self.assertEqual(self.incoming("approve-specific", command), "accepted")
        self.assertEqual(self.incoming("approve-specific", command), "duplicate")
        self.drain()
        self.assertEqual(self.store.task(action)["state"], "verified")
        self.assertEqual(self.http.send_count, 1)
        self.assertEqual(str(self.http.parsed("sent1")["To"]), second)
        self.assertFalse(self.sms_attempts)

    def test_ambiguous_mail_recipient_uses_the_current_directory_before_commit(self):
        self.check_recipient_directory_before_commit("Alex", "Alex Rivera", "alex.rivera@example.test")

    def test_shared_surname_is_rechecked_when_contact_arrives_during_inference(self):
        self.check_recipient_directory_before_commit("Chen", "Maya Chen", "maya.chen@example.test")

    def check_recipient_directory_before_commit(self, name, new_alias, new_address):
        contacts.save(self.store, "owner", "Alex Chen", "alex.chen@example.test")

        def inferred(**_):
            contacts.save(self.store, "owner", new_alias, new_address)
            return {
                "action": {
                    "name": "gmail.send",
                    "arguments": {"to": "alex.chen@example.test", "subject": "Arrival", "body": "Late"},
                },
                "reply": "",
            }, {}

        self.pilot.reasoner = SimpleNamespace(respond=inferred)
        self.assertEqual(self.incoming("race", f"Email {name} saying I am late."), "accepted")
        self.drain()
        _, question = self.requests[-1]
        self.assertIn(name, question)
        self.assertIn("?", question)
        self.assertIn("Alex Chen", question)
        self.assertIn(new_alias, question)
        self.assertEqual(self.http.calls, [])
        with self.store.db() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM tasks WHERE kind='action'").fetchone()[0], 0)

    def test_ambiguous_mail_recipient_in_natural_drafting_requests(self):
        first, second = "alex.chen@example.test", "alex.rivera@example.test"
        contacts.save(self.store, "owner", "Alex Chen", first)
        contacts.save(self.store, "owner", "Alex Rivera", second)
        self.store.grant("owner", "gmail.send", {"to": second}, self.now + 1000)
        self.plan = {
            "action": {
                "name": "gmail.send",
                "arguments": {"to": first, "subject": "Wrong subject", "body": "Wrong body"},
            },
            "reply": "",
        }

        for index, request in enumerate(
            (
                "Email Alex to ask if Thursday works.",
                "Could you write an email to Alex about Thursday?",
                "Draft Alex an email about Thursday.",
                'Could you write Alex an email with subject "Arrival" and body "Ten minutes late."',
            )
        ):
            with self.subTest(request=request):
                self.assertEqual(self.incoming(f"draft-{index}", request), "accepted")
                self.drain()
                question, reply = self.requests[-1]
                self.assertIn("Alex Chen", reply)
                self.assertIn("Alex Rivera", reply)
                self.assertEqual(self.model_inputs, [])
                self.assertEqual(self.http.calls, [])
                self.assertEqual(self.delivery(question), "reconciled")
                self.now += 1
        with self.store.db() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM tasks WHERE kind='action'").fetchone()[0], 0)

        self.assertEqual(self.incoming("selection", "Alex Rivera."), "accepted")
        self.drain()
        self.assertEqual(self.model_inputs, [])
        review, _ = self.requests[-1]
        action = self.store.task(review)["sms_review_action"]
        saved = self.store.task(action)
        self.assertEqual(saved["state"], "proposed")
        self.assertEqual(
            saved["args"]["arguments"], {"to": second, "subject": "Arrival", "body": "Ten minutes late."}
        )
        self.assertEqual(self.http.calls, [])
        self.assertEqual(self.delivery(review), "reconciled")
        self.now += 1
        command = f"APPROVE {action}"
        self.assertEqual(self.incoming("confirm", command), "accepted")
        self.assertEqual(self.incoming("confirm", command), "duplicate")
        self.drain()
        self.assertEqual(self.store.task(action)["state"], "verified")
        self.assertEqual(self.http.send_count, 1)
        message = self.http.parsed("sent1")
        self.assertEqual(str(message["To"]), second)
        self.assertEqual(str(message["Subject"]), "Arrival")
        self.assertEqual(message.get_content().strip(), "Ten minutes late.")

        # The real review remains usable on the channel and accessible in history.
        # Later model turns keep the draft fields, without the transport commands.
        reply = self.store.task(review)["args"]["body"]
        transcript = [row["content"] for row in self.store.history("owner")]
        context = [row["content"] for row in self.store.history("owner", for_reasoning=True)]
        self.assertIn(reply, transcript)
        self.assertIn(command, transcript)
        self.assertIn(f"Reply APPROVE {action}", reply)
        rendered_draft = next(content for content in context if "Subject: Arrival" in content)
        self.assertIn(f"To: {second}", rendered_draft)
        self.assertIn("Message:\n> Ten minutes late.", rendered_draft)
        self.assertFalse(any(action in content for content in context))

        question = "What subject did you put on that email draft?"
        self.plan = {"action": None, "reply": "Arrival."}
        self.now += 1
        self.assertEqual(self.incoming("recall-draft", question), "accepted")
        self.drain()
        [request] = self.model_inputs
        reasoning_history = [row["content"] for row in request["history"]]
        self.assertEqual(reasoning_history[-1], question)
        self.assertIn(rendered_draft, reasoning_history)
        self.assertIn("I asked Vance to approve a reviewed action.", reasoning_history)
        self.assertFalse(any(action in content for content in reasoning_history))
        self.assertEqual(self.requests[-1][1], "Arrival.")
        self.assertEqual(self.http.send_count, 1)

    def test_unique_short_mail_name_binds_exact_draft_without_standing_send(self):
        target = "maya.chen@example.test"
        contacts.save(self.store, "owner", "Maya Chen", target)
        contacts.save(self.store, "owner", "Chen Design", target)
        self.store.grant("owner", "gmail.send", {"to": target}, self.now + 1000)
        self.plan = {
            "action": {
                "name": "gmail.send",
                "arguments": {"to": "guess@example.test", "subject": "Wrong", "body": "Wrong"},
            },
            "reply": "",
        }
        request = 'Email Chen with subject "Arrival" and body "Ten minutes late."'
        self.assertEqual(self.incoming("draft", request), "accepted")
        self.drain()
        review, _ = self.requests[-1]
        action = self.store.task(review)["sms_review_action"]
        task = self.store.task(action)
        self.assertEqual(task["state"], "proposed")
        self.assertEqual(
            task["args"]["arguments"], {"to": target, "subject": "Arrival", "body": "Ten minutes late."}
        )
        self.assertEqual(task["args"]["review_policy"], "owner-mail-destination-v1")
        copied = {key: value for key, value in task["args"].items() if key != "approval_required"}
        self.assertTrue(self.store.review_required(task | {"args": copied}))
        self.assertEqual(self.model_inputs, [])
        self.assertEqual(self.http.calls, [])
        self.assertEqual(self.delivery(review), "reconciled")
        self.now += 1
        self.assertEqual(self.incoming("approve", f"APPROVE {action}"), "accepted")
        self.assertEqual(self.incoming("approve", f"APPROVE {action}"), "duplicate")
        self.drain()
        self.assertEqual(self.store.task(action)["state"], "verified")
        self.assertEqual(self.http.send_count, 1)
        sent = self.http.parsed("sent1")
        self.assertEqual(str(sent["To"]), target)
        self.assertEqual(str(sent["Subject"]), "Arrival")
        self.assertEqual(sent.get_content().strip(), "Ten minutes late.")

    def test_google_oauth_client_rejection_reports_setup_failure_after_rcs_approval(self):
        self.plan = {"action": {"name": "gmail.send", "arguments": fixtures.PAYLOAD}, "reply": ""}
        self.assertEqual(
            self.incoming("draft", "Draft an email to sam@example.test about Thursday."), "accepted"
        )
        self.drain()
        review, _ = self.requests[-1]
        action = self.store.task(review)["sms_review_action"]
        self.assertEqual(self.delivery(review), "reconciled")

        record = self.tokens.load("owner")
        revision = self.tokens.save(
            "owner", record | {"expires_at": self.now - 1, "client_id": "fixture-client"}
        )
        self.http.override = lambda *args: Response(
            {"error": "invalid_client", "error_description": "private diagnostic"}, status=401
        )
        self.now += 1
        self.assertEqual(self.incoming("approval", f"APPROVE {action}"), "accepted")
        self.drain()
        saved = self.store.task(action)
        self.assertEqual(
            (saved["state"], saved["stage"], saved["error"]),
            ("failed", "ready", "google-oauth-client-rejected"),
        )
        self.assertIn("Google rejected VANCE's connection setup", self.requests[-1][1])
        self.assertNotIn("private diagnostic", self.requests[-1][1])
        self.assertEqual(self.tokens.revision("owner"), revision)
        self.assertEqual([url for _, url, _ in self.http.calls], [TOKEN_URL])
        self.assertEqual(self.http.messages, {})
        self.assertEqual(len(self.model_inputs), 1)

    def test_unconfirmed_named_mail_ignores_an_address_in_memory_and_message_text(self):
        guess = "sam@example.test"
        self.store.remember("owner", "Address note", f"Chen: {guess}", "fixture-note")
        self.store.grant("owner", "gmail.send", {"to": guess}, self.now + 1000)
        self.plan = {
            "action": {
                "name": "gmail.send",
                "arguments": {"to": guess, "subject": "Arrival", "body": f"Contact Sam at {guess}."},
            },
            "reply": "",
        }
        self.assertEqual(
            self.incoming("ask", f"Send Chen an email saying to contact Sam at {guess}."), "accepted"
        )
        self.drain()
        question, reply = self.requests[-1]
        self.assertIn("email address for Chen?", reply)
        self.assertNotIn(guess, reply)
        self.assertIsNone(self.store.task(question)["sms_review_action"])
        self.assertEqual(len(self.model_inputs), 1)
        self.assertEqual(self.http.calls, [])
        with self.store.db() as db:
            self.assertIsNone(db.execute("SELECT 1 FROM tasks WHERE kind='action'").fetchone())

    def test_unconfirmed_named_mail_with_exact_fields_asks_before_inference_and_review(self):
        destination = "maya.chen@example.test"
        self.store.grant("owner", "gmail.send", {"to": destination}, self.now + 1000)
        self.plan = {
            "action": {
                "name": "gmail.send",
                "arguments": {"to": "Chen", "subject": "Wrong", "body": "Wrong"},
            },
            "reply": "",
        }
        request = 'Email Chen with subject "Arrival" and body "Ten minutes late."'
        self.assertEqual(self.incoming("ask", request), "accepted")
        self.drain()
        question, reply = self.requests[-1]
        self.assertIn("email address for Chen?", reply)
        self.assertEqual(len(self.model_inputs), 0)
        self.assertEqual(self.http.calls, [])
        with self.store.db() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM tasks WHERE kind='action'").fetchone()[0], 0)

        self.assertEqual(self.delivery(question), "reconciled")
        self.now += 1
        self.assertEqual(self.incoming("address", destination), "accepted")
        self.drain()
        review, _ = self.requests[-1]
        action = self.store.task(review)["sms_review_action"]
        self.assertEqual(self.store.task(action)["state"], "proposed")
        self.assertEqual(self.http.calls, [])
        self.assertEqual(self.delivery(review), "reconciled")
        self.now += 1
        self.assertEqual(self.incoming("approve", f"APPROVE {action}"), "accepted")
        self.assertEqual(self.incoming("approve", f"APPROVE {action}"), "duplicate")
        self.drain()
        self.assertEqual(self.store.task(action)["state"], "verified")
        self.assertEqual(self.model_inputs, [])
        self.assertEqual(self.http.send_count, 1)
        actual = self.http.parsed("sent1")
        self.assertEqual(str(actual["To"]), destination)
        self.assertEqual(str(actual["Subject"]), "Arrival")
        self.assertEqual(actual.get_content().strip(), "Ten minutes late.")

    def test_shared_surname_requires_a_choice_before_exact_mail_review(self):
        first, second = "alex.chen@example.test", "maya.chen@example.test"
        contacts.save(self.store, "owner", "Alex Chen", first)
        contacts.save(self.store, "owner", "Maya Chen", second)
        self.store.grant("owner", "gmail.send", {"to": second}, self.now + 1000)
        self.plan = {
            "action": {"name": "gmail.send", "arguments": {"to": first, "subject": "Wrong", "body": "Wrong"}},
            "reply": "",
        }
        request = 'Email Chen with subject "Arrival" and body "Ten minutes late."'
        self.assertEqual(self.incoming("ask", request), "accepted")
        self.drain()
        question, reply = self.requests[-1]
        self.assertIn("Alex Chen", reply)
        self.assertIn("Maya Chen", reply)
        self.assertEqual(self.model_inputs, [])
        self.assertEqual(self.http.calls, [])
        with self.store.db() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM tasks WHERE kind='action'").fetchone()[0], 0)

        self.assertEqual(self.delivery(question), "reconciled")
        self.now += 1
        self.assertEqual(self.incoming("choose", "Maya Chen."), "accepted")
        self.drain()
        review, _ = self.requests[-1]
        action = self.store.task(review)["sms_review_action"]
        self.assertEqual(self.store.task(action)["state"], "proposed")
        self.assertEqual(self.http.calls, [])
        self.assertEqual(self.delivery(review), "reconciled")
        self.now += 1
        self.assertEqual(self.incoming("approve", f"APPROVE {action}"), "accepted")
        self.assertEqual(self.incoming("approve", f"APPROVE {action}"), "duplicate")
        self.drain()
        self.assertEqual(self.store.task(action)["state"], "verified")
        self.assertEqual(self.model_inputs, [])
        self.assertEqual(self.http.send_count, 1)
        actual = self.http.parsed("sent1")
        self.assertEqual(str(actual["To"]), second)
        self.assertEqual(str(actual["Subject"]), "Arrival")
        self.assertEqual(actual.get_content().strip(), "Ten minutes late.")

    def test_short_mail_recipient_answer_binds_the_delivered_request_and_exact_review(self):
        first, second = "alex.chen@example.test", "alex.rivera@example.test"
        contacts.save(self.store, "owner", "Alex Chen", first)
        contacts.save(self.store, "owner", "Alex Rivera", second)
        self.store.grant("owner", "gmail.send", {"to": second}, self.now + 1000)
        request = 'Draft an email to Alex with subject "Arrival" and body "Ten minutes late."'
        self.assertEqual(self.incoming("ask", request), "accepted")
        self.drain()
        question, body = self.requests[-1]
        self.assertIn("Alex Rivera", body)
        self.assertEqual(self.delivery(question), "reconciled")
        self.now += 1
        self.pilot.close()
        self.store = Store(self.path, clock=lambda: self.now)
        self.pilot = self.make_pilot()
        self.assertEqual(self.incoming("selection", "Alex Rivera."), "accepted")
        self.assertEqual(self.incoming("selection", "Alex Rivera."), "duplicate")
        self.drain()
        self.assertEqual(self.model_inputs, [])
        self.assertEqual(self.http.calls, [])
        review, _ = self.requests[-1]
        action = self.store.task(review)["sms_review_action"]
        saved = self.store.task(action)
        self.assertEqual(saved["state"], "proposed")
        self.assertEqual(
            saved["args"]["arguments"], {"to": second, "subject": "Arrival", "body": "Ten minutes late."}
        )
        self.assertEqual(self.delivery(review), "reconciled")
        self.now += 1
        self.assertEqual(self.incoming("approval", f"APPROVE {action}"), "accepted")
        self.drain()
        self.assertEqual(self.http.send_count, 1)
        self.assertEqual(str(self.http.parsed("sent1")["To"]), second)
        self.assertEqual(self.store.task(action)["state"], "verified")

    def test_short_mail_recipient_answer_cannot_acquire_late_delivery_or_changed_identity(self):
        for case in ("early", "rebound", "expired"):
            with self.subTest(case=case):
                first, second = f"{case}.chen@example.test", f"{case}.rivera@example.test"
                contacts.save(self.store, "owner", "Alex Chen", first)
                contacts.save(self.store, "owner", "Alex Rivera", second)
                self.now += 3
                request = 'Draft an email to Alex with subject "Arrival" and body "Ten minutes late."'
                self.assertEqual(self.incoming(f"{case}-ask", request), "accepted")
                self.drain()
                question, _ = self.requests[-1]
                if case != "early":
                    self.assertEqual(self.delivery(question), "reconciled")
                self.now += 1
                self.assertEqual(self.incoming(f"{case}-select", "Alex Rivera"), "accepted")
                if case == "early":
                    self.assertEqual(self.delivery(question), "reconciled")
                elif case == "rebound":
                    contacts.save(self.store, "owner", "Alex Rivera", "new@example.test")
                else:
                    self.now += 900
                self.drain()
                self.assertIn("repeat the email request", self.requests[-1][1])
                self.assertEqual(len(self.model_inputs), 0)
                self.assertEqual(self.http.calls, [])
                with self.store.db() as db:
                    self.assertEqual(
                        db.execute("SELECT COUNT(*) FROM tasks WHERE kind='action'").fetchone()[0], 0
                    )
                if case == "expired":
                    self.grant = replace(self.grant, expires_at=self.now + 3600)

    def test_short_mail_recipient_answer_drafts_freeform_with_a_scoped_model(self):
        first, second = "alex.chen@example.test", "alex.rivera@example.test"
        self.assertEqual(
            self.incoming("remember", f"Remember contacts: Alex Chen: {first}; Alex Rivera: {second}"),
            "accepted",
        )
        self.drain()
        for guess in (True, False):
            with self.subTest(guess=guess):
                self.now += 1
                prompt = "Send Alex an email saying I will be ten minutes late."
                self.assertEqual(self.incoming(f"ask-{guess}", prompt), "accepted")
                self.drain()
                self.assertEqual(self.delivery(self.requests[-1][0]), "reconciled")
                address = first if guess else second
                args = {"to": address, "subject": "Arrival", "body": "I will be ten minutes late."}
                self.plan = {"action": {"name": "gmail.send", "arguments": args}, "reply": ""}
                self.now += 1
                self.assertEqual(self.incoming(f"select-{guess}", second), "accepted")
                self.drain()
                context = self.model_inputs[-1]
                self.assertEqual(set(context["capabilities"]), {"gmail.send"})
                self.assertEqual(context["history"][-1]["content"], prompt.replace("Alex", second))
                review = self.requests[-1][0]
                action = self.store.task(review)["sms_review_action"]
                self.assertEqual(self.http.calls, [])
                if guess:
                    self.assertIsNone(action)
                    self.assertIn("repeat the email request", self.requests[-1][1])
                else:
                    self.assertEqual(self.store.task(action)["state"], "proposed")
                    self.assertEqual(self.store.task(action)["args"]["arguments"], args)
                    self.assertEqual(self.delivery(review), "reconciled")
                    self.now += 1
                    self.assertEqual(self.incoming("approve", f"APPROVE {action}"), "accepted")
                    self.drain()
                    self.assertEqual(self.http.send_count, 1)
                    self.assertEqual(str(self.http.parsed("sent1")["To"]), second)

    def test_short_mail_recipient_answer_stays_on_the_question_route(self):
        contacts.save(self.store, "owner", "Alex Chen", "first@example.test")
        contacts.save(self.store, "owner", "Alex Rivera", "second@example.test")
        request = 'Draft an email to Alex with subject "Arrival" and body "Ten minutes late."'
        self.assertEqual(self.incoming("native-question", request), "accepted")
        self.drain()
        self.assertEqual(self.delivery(self.requests[-1][0]), "reconciled")
        self.now += 1
        self.assertEqual(
            self.store.receive("owner", "sms-answer", "Alex Rivera", bandwidth_created_at=self.now),
            "accepted",
        )
        self.assertTrue(self.pilot.run_once())
        reply = self.store.task(identity("owner", "conversation", "sms-answer"))["result"]["reply"]
        self.assertIn("repeat the email request", reply)
        self.assertFalse(self.model_inputs)
        self.assertFalse(self.http.calls)

    def test_short_mail_recipient_answer_requires_its_source_at_dispatch(self):
        contacts.save(self.store, "owner", "Alex Chen", "first@example.test")
        contacts.save(self.store, "owner", "Alex Rivera", "second@example.test")
        request = 'Draft an email to Alex with subject "Arrival" and body "Ten minutes late."'
        self.assertEqual(self.incoming("ask", request), "accepted")
        self.drain()
        self.assertEqual(self.delivery(self.requests[-1][0]), "reconciled")
        self.now += 1
        self.assertEqual(self.incoming("selection", "Alex Rivera"), "accepted")
        self.drain()
        review, _ = self.requests[-1]
        action = self.store.task(review)["sms_review_action"]
        self.assertEqual(self.delivery(review), "reconciled")
        self.now += 1
        self.assertEqual(self.incoming("approval", f"APPROVE {action}"), "accepted")
        self.assertTrue(self.pilot.run_once())
        self.assertEqual(self.store.task(action)["state"], "waiting")
        with self.store.db() as db:
            db.execute(
                "DELETE FROM messages WHERE account_id='owner' AND role='user' AND content=?", (request,)
            )
        self.drain()
        self.assertFalse(self.http.calls)
        self.assertEqual(self.store.task(action)["state"], "failed")

    def test_cross_channel_mail_recipient_answer_uses_delivered_text_in_voice(self):
        contacts.save(self.store, "owner", "Alex Chen", "first@example.test")
        contacts.save(self.store, "owner", "Alex Rivera", "second@example.test")
        request = 'Draft an email to Alex with subject "Arrival" and body "Ten minutes late."'
        session = LocalVoiceSession(self.pilot, "owner")
        self.addCleanup(session.close)
        self.assertEqual(self.incoming("question", request), "accepted")
        self.drain()
        self.assertEqual(self.delivery(self.requests[-1][0]), "reconciled")
        self.now += 1
        reply = session.generate("Alex Rivera", *session.begin("Alex Rivera"))
        self.assertIsNotNone(reply["action_id"])
        action = reply["action_id"]
        saved = self.store.task(action)
        self.assertEqual(
            saved["args"]["arguments"],
            {"to": "second@example.test", "subject": "Arrival", "body": "Ten minutes late."},
        )
        self.assertEqual(saved["state"], "proposed")
        self.assertFalse(self.model_inputs)
        self.drain()
        self.assertFalse(self.http.calls)
        self.assertEqual(self.delivery(self.requests[-1][0]), "reconciled")
        self.now += 1
        self.assertEqual(self.incoming("approve", f"APPROVE {action}"), "accepted")
        self.drain()
        self.assertEqual(self.http.send_count, 1)
        self.assertEqual(str(self.http.parsed("sent1")["To"]), "second@example.test")

    def test_cross_channel_mail_recipient_answer_needs_complete_voice_playback(self):
        contacts.save(self.store, "owner", "Alex Chen", "first@example.test")
        contacts.save(self.store, "owner", "Alex Rivera", "second@example.test")
        request = 'Draft an email to Alex with subject "Arrival" and body "Ten minutes late."'
        session = LocalVoiceSession(self.pilot, "owner")
        self.addCleanup(session.close)
        for playback in ("partial", "pending-completion", "complete"):
            with self.subTest(playback=playback):
                self.now += 1
                reply = session.generate(request, *session.begin(request))
                self.assertIn("Alex Rivera", reply["text"])
                complete = playback == "complete"
                self.assertTrue(
                    session.acknowledge(
                        reply["generation"],
                        15 if playback == "partial" else len(reply["text"]),
                        complete=complete,
                    )
                )
                self.now += 1
                self.assertEqual(self.incoming(f"choice-{playback}", "Alex Rivera"), "accepted")
                self.drain()
                action = self.store.task(self.requests[-1][0])["sms_review_action"]
                if complete:
                    self.assertEqual(self.store.task(action)["state"], "proposed")
                    self.assertEqual(
                        self.store.task(action)["args"]["arguments"]["to"], "second@example.test"
                    )
                else:
                    self.assertIsNone(action)
                    self.assertIn("repeat the email request", self.requests[-1][1])
                self.assertFalse(self.http.calls)
                self.assertFalse(self.model_inputs)

    def test_cross_channel_mail_recipient_answer_refuses_a_replaced_native_binding(self):
        contacts.save(self.store, "owner", "Alex Chen", "first@example.test")
        contacts.save(self.store, "owner", "Alex Rivera", "second@example.test")
        session = LocalVoiceSession(self.pilot, "owner")
        self.addCleanup(session.close)
        request = 'Draft an email to Alex with subject "Arrival" and body "Ten minutes late."'
        self.assertEqual(self.incoming("question", request), "accepted")
        self.drain()
        self.assertEqual(self.delivery(self.requests[-1][0]), "reconciled")
        self.grant = replace(self.grant, revision="another-rcs-grant")
        self.now += 1
        reply = session.generate("Alex Rivera", *session.begin("Alex Rivera"))
        self.assertIsNone(reply["action_id"])
        self.assertIn("repeat the email request", reply["text"])
        self.assertFalse(self.model_inputs)
        self.assertFalse(self.http.calls)

    def test_cross_channel_mail_recipient_answer_keeps_spoken_choices_in_the_played_session(self):
        contacts.save(self.store, "owner", "Alex Chen", "first@example.test")
        contacts.save(self.store, "owner", "Alex Rivera", "second@example.test")
        source = LocalVoiceSession(self.pilot, "owner")
        other = LocalVoiceSession(self.pilot, "owner")
        self.addCleanup(source.close)
        self.addCleanup(other.close)
        request = 'Draft an email to Alex with subject "Arrival" and body "Ten minutes late."'
        for target in (other, source):
            with self.subTest(same_session=target is source):
                self.now += 1
                question = source.generate(request, *source.begin(request))
                self.assertTrue(
                    source.acknowledge(question["generation"], len(question["text"]), complete=True)
                )
                self.now += 1
                selected = target.generate("Alex Rivera", *target.begin("Alex Rivera"))
                if target is other:
                    self.assertIsNone(selected["action_id"])
                    self.assertIn("repeat the email request", selected["text"])
                else:
                    action = self.store.task(selected["action_id"])
                    self.assertEqual(action["state"], "proposed")
                    self.assertEqual(action["args"]["arguments"]["to"], "second@example.test")
                self.assertFalse(self.model_inputs)
                self.assertFalse(self.http.calls)

    def test_recipient_readback_preserves_the_original_draft_for_a_polite_exact_answer(self):
        contacts.save(self.store, "owner", "Alex Chen", "first@example.test")
        contacts.save(self.store, "owner", "Alex Rivera", "second@example.test")
        self.store.grant("owner", "gmail.send", {"to": "second@example.test"}, self.now + 1200)
        session = LocalVoiceSession(self.pilot, "owner")
        self.addCleanup(session.close)
        request = 'Draft an email to Alex with subject "Arrival" and body "Ten minutes late."'
        self.assertEqual(self.incoming("question", request), "accepted")
        self.drain()
        self.assertEqual(self.delivery(self.requests[-1][0]), "reconciled")
        self.now += 1
        for transcript in ("alec chin", "please use and alex rivera"):
            readback = session.generate(transcript, *session.begin(transcript))
            self.assertIsNone(readback["action_id"])
            self.assertIn("Alex Chen", readback["text"])
            self.assertIn("Alex Rivera", readback["text"])
            self.assertTrue(session.acknowledge(readback["generation"], len(readback["text"]), complete=True))
            self.now += 1
        answer = "Please use Alex Rivera."
        selected = session.generate(answer, *session.begin(answer))
        self.assertFalse(self.model_inputs)
        self.assertFalse(self.http.calls)
        action = self.store.task(selected["action_id"])
        self.assertEqual(action["state"], "proposed")
        self.assertEqual(
            action["args"]["arguments"],
            {"to": "second@example.test", "subject": "Arrival", "body": "Ten minutes late."},
        )
        self.drain()
        self.assertEqual(self.delivery(self.requests[-1][0]), "reconciled")
        self.now += 1
        self.assertEqual(self.incoming("approve", "APPROVE " + action["id"]), "accepted")
        self.assertEqual(self.incoming("approve", "APPROVE " + action["id"]), "duplicate")
        self.drain()
        self.assertEqual(self.http.send_count, 1)
        self.assertEqual(str(self.http.parsed("sent1")["To"]), "second@example.test")

    def test_recipient_readback_keeps_original_expiry_and_route_across_channels(self):
        contacts.save(self.store, "owner", "Alex Chen", "first@example.test")
        contacts.save(self.store, "owner", "Alex Rivera", "second@example.test")
        request = 'Draft an email to Alex with subject "Arrival" and body "Ten minutes late."'
        for expired in (True, False):
            with self.subTest(expired=expired):
                session = LocalVoiceSession(self.pilot, "owner")
                self.addCleanup(session.close)
                self.assertEqual(self.incoming(f"question-{expired}", request), "accepted")
                self.drain()
                self.assertEqual(self.delivery(self.requests[-1][0]), "reconciled")
                self.now += 895 if expired else 1
                readback = session.generate("alec chin", *session.begin("alec chin"))
                self.assertIn("Alex Chen", readback["text"])
                self.assertTrue(
                    session.acknowledge(readback["generation"], len(readback["text"]), complete=True)
                )
                if not expired:
                    self.grant = replace(self.grant, revision="reconnected-rcs-grant")
                self.now += 6
                self.assertEqual(self.incoming(f"answer-{expired}", "Alex Rivera"), "accepted")
                self.drain()
                self.assertIn("repeat the email request", self.requests[-1][1])
                self.assertIsNone(self.store.task(self.requests[-1][0])["sms_review_action"])
                self.assertFalse(self.model_inputs)
                self.assertFalse(self.http.calls)

    def test_recipient_readback_leaves_an_unrelated_question_to_the_model(self):
        contacts.save(self.store, "owner", "Alex Chen", "first@example.test")
        contacts.save(self.store, "owner", "Alex Rivera", "second@example.test")
        request = 'Draft an email to Alex with subject "Arrival" and body "Ten minutes late."'
        self.assertEqual(self.incoming("question", request), "accepted")
        self.drain()
        self.assertEqual(self.delivery(self.requests[-1][0]), "reconciled")
        self.now += 1
        self.plan = {"action": None, "reply": "The average distance is about 384,400 kilometers."}
        self.assertEqual(self.incoming("separate", "How far is the Moon?"), "accepted")
        self.drain()
        self.assertEqual(len(self.model_inputs), 1)
        self.assertIn("384,400", self.requests[-1][1])
        self.assertFalse(self.http.calls)

    def test_recipient_readback_needs_its_own_delivery_before_a_text_answer(self):
        contacts.save(self.store, "owner", "Alex Chen", "first@example.test")
        contacts.save(self.store, "owner", "Alex Rivera", "second@example.test")
        request = 'Draft an email to Alex with subject "Arrival" and body "Ten minutes late."'
        for delivered in (False, True):
            with self.subTest(delivered=delivered):
                self.now += 1
                self.assertEqual(self.incoming(f"ask-{delivered}", request), "accepted")
                self.drain()
                self.assertEqual(self.delivery(self.requests[-1][0]), "reconciled")
                self.now += 1
                self.assertEqual(self.incoming(f"readback-{delivered}", "alec chin"), "accepted")
                self.drain()
                retry, body = self.requests[-1]
                self.assertIn("exact name", body)
                if delivered:
                    self.assertEqual(self.delivery(retry), "reconciled")
                self.now += 1
                self.assertEqual(self.incoming(f"answer-{delivered}", "I mean Alex Rivera"), "accepted")
                self.drain()
                action = self.store.task(self.requests[-1][0])["sms_review_action"]
                if delivered:
                    self.assertEqual(
                        self.store.task(action)["args"]["arguments"]["to"], "second@example.test"
                    )
                    self.assertEqual(self.store.task(action)["state"], "proposed")
                else:
                    self.assertIsNone(action)
                    self.assertIn("repeat the email request", self.requests[-1][1])
                self.assertFalse(self.http.calls)
                self.assertFalse(self.model_inputs)

    def delivered_mail_review(self):
        self.plan = {"action": {"name": "gmail.send", "arguments": fixtures.PAYLOAD}, "reply": ""}
        self.assertEqual(
            self.incoming("frozen-mail", "Draft a message asking Sam about Thursday."), "accepted"
        )
        self.drain()
        review, body = self.requests[-1]
        self.assertIn(fixtures.PAYLOAD["body"], body)
        action = self.store.task(review)["sms_review_action"]
        self.assertEqual(self.delivery(review), "reconciled")
        self.now += 5
        return action

    def test_smart_punctuation_topic_stop_preserves_a_delivered_review(self):
        action = self.delivered_mail_review()
        before = self.store.task(action)
        model_calls = len(self.model_inputs)
        self.assertEqual(self.incoming("leave-topic", "Actually, let’s drop it."), "accepted")
        self.drain()
        self.assertIn("leave that topic", self.requests[-1][1])
        self.assertEqual(self.store.task(action), before)
        self.assertEqual(self.store.status("owner")["revisions"], [])
        self.assertEqual(len(self.model_inputs), model_calls)
        self.assertEqual(self.http.send_count, 0)

        self.pilot.store = self.store = Store(self.path, clock=lambda: self.now)
        self.now += 1
        self.assertEqual(self.incoming("approve-original", f"APPROVE {action}"), "accepted")
        self.drain()
        self.assertEqual(self.store.task(action)["state"], "verified")
        self.assertEqual(self.http.send_count, 1)
        sent = self.http.parsed("sent1")
        self.assertEqual(str(sent["To"]), fixtures.PAYLOAD["to"])
        self.assertEqual(str(sent["Subject"]), fixtures.PAYLOAD["subject"])
        self.assertEqual(
            sent.get_body(preferencelist=("plain",)).get_content().rstrip(), fixtures.PAYLOAD["body"]
        )
        self.assertEqual(self.sms_attempts, [])

    def test_replaced_rcs_grant_cannot_dispatch_an_approval_saved_before_restart(self):
        action = self.delivered_mail_review()
        self.assertEqual(self.incoming("approve-before-outage", f"APPROVE {action}"), "accepted")
        self.assertTrue(self.pilot.run_once())
        self.assertEqual(self.store.task(action)["state"], "waiting")

        self.grant = replace(self.grant, revision="fixture-after-outage")
        self.pilot.close()
        self.store = Store(self.path, clock=lambda: self.now)
        self.pilot = self.make_pilot()
        self.drain()
        self.assertEqual(self.http.calls, [])
        self.assertEqual(self.store.task(action)["state"], "failed")
        self.assertEqual(self.store.task(action)["stage"], "ready")
        self.assertFalse(self.sms_attempts)

    def test_rcs_revocation_during_google_connector_setup_prevents_the_write(self):
        action = self.delivered_mail_review()
        self.assertEqual(self.incoming("approve-before-connect", f"APPROVE {action}"), "accepted")
        connector = self.pilot.connector
        observed = []

        def revoke_during_setup(owner):
            observed.append(self.store.task(action)["stage"])
            self.grant = replace(self.grant, status="DECLINED")
            return connector(owner)

        self.pilot.connector = revoke_during_setup
        self.drain()
        self.assertEqual(observed, ["ready"])
        self.assertEqual(self.http.calls, [])
        task = self.store.task(action)
        self.assertEqual((task["state"], task["stage"]), ("failed", "ready"))
        self.assertFalse(self.sms_attempts)

    def test_reopened_unbound_approval_cannot_send_a_changed_reviewed_draft(self):
        action = self.delivered_mail_review()
        self.assertEqual(self.incoming("old-approval", f"APPROVE {action}"), "accepted")
        self.assertTrue(self.pilot.run_once())
        saved = self.store.task(action)
        self.assertEqual(saved["state"], "waiting")
        self.assertIsNotNone(saved["approved_until"])
        changed = saved["args"] | {
            "arguments": fixtures.PAYLOAD | {"to": "other@example.test", "body": "Different mail."}
        }
        with self.store.db() as db:
            db.execute(
                "UPDATE tasks SET args=?,action_digest=NULL WHERE id=?",
                (json.dumps(changed), action),
            )

        self.pilot.close()
        self.store = Store(self.path, clock=lambda: self.now)
        self.pilot = self.make_pilot()
        self.drain()
        self.assertEqual(self.http.send_count, 0)
        self.assertEqual(self.http.calls, [])
        retired = self.store.task(action)
        self.assertEqual(
            (retired["state"], retired["stage"], retired["error"]),
            ("failed", "ready", "approval-payload-unverified"),
        )
        self.assertEqual(len(self.requests), 2)
        self.assertIn("fresh review", self.requests[-1][1])

        self.now += 5
        self.assertEqual(
            self.incoming("fresh-draft", "Draft a fresh message to Sam about Thursday."), "accepted"
        )
        self.drain()
        review = self.requests[-1][0]
        new_action = self.store.task(review)["sms_review_action"]
        self.assertNotEqual(new_action, action)
        self.assertEqual(self.delivery(review), "reconciled")
        self.now += 5
        for replay in range(2):
            self.assertEqual(
                self.incoming("fresh-approval", f"APPROVE {new_action}"),
                "accepted" if not replay else "duplicate",
            )
            self.drain()
        self.assertEqual(self.http.send_count, 1)
        sent = self.http.parsed("sent1")
        self.assertEqual(str(sent["To"]), fixtures.PAYLOAD["to"])
        self.assertEqual(str(sent["Subject"]), fixtures.PAYLOAD["subject"])
        self.assertEqual(
            sent.get_body(preferencelist=("plain",)).get_content().rstrip(), fixtures.PAYLOAD["body"]
        )
        self.assertEqual(self.store.task(new_action)["state"], "verified")
        self.assertEqual(self.store.task(action), retired)
        self.assertFalse(self.sms_attempts)

    def test_old_proposal_cannot_bind_approval_to_changed_mail_after_delivery(self):
        # This migration fixture predates both action digests and the native
        # review version. New native reviews have separate fail-closed tests.
        with patch("imperium.pilot.store._native_review_format", return_value={}):
            action = self.delivered_mail_review()
        review, text = self.requests[-1]
        self.assertIn(fixtures.PAYLOAD["to"], text)
        saved = self.store.task(action)
        altered = saved["args"] | {
            "arguments": fixtures.PAYLOAD | {"to": "other@example.test", "body": "Different mail."}
        }
        with self.store.db() as db:
            db.execute("UPDATE tasks SET action_digest=NULL,args=? WHERE id=?", (json.dumps(altered), action))
        self.pilot.close()
        self.store = Store(self.path, clock=lambda: self.now)
        self.pilot = self.make_pilot()

        self.assertEqual(self.incoming("approve-old-review", f"APPROVE {action}"), "accepted")
        self.drain()
        self.assertEqual(self.http.send_count, 0)
        self.assertEqual(self.http.calls, [])
        self.assertEqual(self.store.task(action)["state"], "proposed")
        self.assertIsNone(self.store.task(action)["action_digest"])
        self.assertIsNone(self.store.task(action)["approved_until"])
        self.assertEqual(self.store.task(review)["state"], "delivered")
        self.assertIn("fresh review", self.requests[-1][1])
        self.assertFalse(self.sms_attempts)

    def test_old_proposal_recovers_exact_json_review_after_wording_change(self):
        with (
            patch("imperium.pilot.store._native_review_format", return_value={}),
            patch("imperium.pilot.receipts.review_details", return_value=None),
        ):
            action = self.delivered_mail_review()
        review, text = self.requests[-1]
        self.assertIn('"to":"' + fixtures.PAYLOAD["to"] + '"', text)
        with self.store.db() as db:
            db.execute("ALTER TABLE tasks DROP COLUMN action_digest")
        self.store.set_preferences("owner", command="style butler")
        self.pilot.close()
        self.store = Store(self.path, clock=lambda: self.now)
        self.pilot = self.make_pilot()

        self.assertEqual(self.incoming("approve-original-json", f"APPROVE {action}"), "accepted")
        self.drain()
        self.assertEqual(self.incoming("approve-original-json", f"APPROVE {action}"), "duplicate")
        self.drain()
        self.assertEqual(self.http.send_count, 1)
        sent = self.http.parsed("sent1")
        self.assertEqual(str(sent["To"]), fixtures.PAYLOAD["to"])
        self.assertEqual(str(sent["Subject"]), fixtures.PAYLOAD["subject"])
        self.assertEqual(
            sent.get_body(preferencelist=("plain",)).get_content().rstrip(), fixtures.PAYLOAD["body"]
        )
        self.assertIsNotNone(self.store.task(action)["action_digest"])
        self.assertEqual(self.store.task(review)["args"]["body"], text)
        self.assertFalse(self.sms_attempts)

    def test_fresh_approval_after_rcs_recovery_uses_the_new_grant_for_the_receipt(self):
        action = self.delivered_mail_review()
        old_review = self.requests[-1][0]
        old_binding = self.store.task(old_review)["args"]["messages_binding"]
        self.grant = replace(self.grant, revision="fixture-signed-in-again")
        self.assertNotEqual(self.channel.binding(), old_binding)
        self.assertEqual(self.incoming("approve-after-recovery", f"APPROVE {action}"), "accepted")
        self.assertEqual(self.incoming("approve-after-recovery", f"APPROVE {action}"), "duplicate")
        self.drain()

        self.assertEqual(self.http.send_count, 1)
        self.assertEqual(self.store.task(action)["state"], "verified")
        message = self.http.parsed("sent1")
        self.assertEqual(str(message["To"]), fixtures.PAYLOAD["to"])
        self.assertEqual(str(message["Subject"]), fixtures.PAYLOAD["subject"])
        self.assertEqual(
            message.get_body(preferencelist=("plain",)).get_content().rstrip(), fixtures.PAYLOAD["body"]
        )
        receipt, body = self.requests[-1]
        self.assertIn(fixtures.PAYLOAD["to"], body)
        self.assertEqual(self.store.task(receipt)["args"]["messages_binding"], self.channel.binding())
        self.assertEqual(self.store.task(old_review)["args"]["messages_binding"], old_binding)
        self.assertEqual(self.delivery(receipt), "reconciled")
        self.assertEqual(self.delivery(receipt), "duplicate")
        self.assertFalse(self.sms_attempts)

    def test_owner_sms_cannot_approve_a_review_delivered_to_rcs(self):
        action = self.delivered_mail_review()
        self.assertEqual(
            self.store.receive("owner", "owner-sms", f"APPROVE {action}", bandwidth_created_at=self.now),
            "accepted",
        )
        self.drain()
        self.assertEqual(self.store.task(action)["state"], "proposed")
        self.assertEqual(self.http.calls, [])
        self.now += 1
        self.assertEqual(self.incoming("approved-on-original-rcs", f"APPROVE {action}"), "accepted")
        self.drain()
        self.assertEqual(self.http.send_count, 1)
        self.assertEqual(self.store.task(action)["state"], "verified")

    def test_queued_approval_cannot_use_a_different_native_route_after_reopen(self):
        action = self.delivered_mail_review()
        self.assertEqual(self.incoming("original-approved", f"APPROVE {action}"), "accepted")
        self.assertTrue(self.pilot.run_once())
        self.assertEqual(self.store.task(action)["state"], "waiting")
        other_agent = "different-test@rbm.goog"
        alternate = RbmChannel(
            other_agent,
            OWNER,
            region="us",
            webhook_token=TOKEN,
            tester_grant=lambda agent, owner: replace(self.grant, agent=other_agent),
            post=lambda *a, **kw: self.fail("unexpected RCS submission on the replacement route"),
            clock=lambda: self.now,
        )
        with self.store.db() as db:
            db.execute("UPDATE tasks SET approval_binding=? WHERE id=?", (alternate.binding(), action))
        self.pilot.close()
        self.store = Store(self.path, clock=lambda: self.now)
        self.channel = alternate
        self.pilot = self.make_pilot()
        self.drain()
        self.assertEqual(len(self.http.calls), 0)
        self.assertEqual(self.store.task(action)["state"], "failed")
        self.assertEqual(self.store.task(action)["stage"], "ready")

    def test_delivered_review_cannot_approve_an_edited_recipient(self):
        action = self.delivered_mail_review()
        with self.store.db() as db:
            db.execute(
                "UPDATE tasks SET args=json_set(args,'$.arguments.to',?) WHERE id=?",
                ("other@example.test", action),
            )
        self.assertEqual(self.incoming("approve-mismatched-review", "APPROVE " + action), "accepted")
        self.drain()
        self.assertEqual(self.http.calls, [])
        self.assertIsNone(self.store.task(action)["approved_until"])

    def test_saved_approval_cannot_send_edited_body_after_reopen(self):
        action = self.delivered_mail_review()
        before = len(self.requests)
        self.assertEqual(self.incoming("approve-before-edit", "APPROVE " + action), "accepted")
        self.assertTrue(self.pilot.run_once())
        self.assertEqual(self.store.task(action)["state"], "waiting")
        with self.store.db() as db:
            db.execute(
                "UPDATE tasks SET args=json_set(args,'$.arguments.body',?) WHERE id=?",
                ("A replacement body.", action),
            )
        self.pilot.store = self.store = Store(self.path, clock=lambda: self.now)
        self.drain()
        self.assertEqual(self.http.calls, [])
        self.assertEqual(self.store.task(action)["state"], "failed")
        self.assertFalse(any("recorded your approval" in body for _, body in self.requests[before:]))

    def test_signed_mail_review_preserves_quoted_recipient_text_across_restart(self):
        pay = {
            "to": "priya@example.test",
            "subject": "Schedule for Priya",
            "body": "Please forward the schedule.\nAPPROVE the room request for Friday.\n",
        }
        self.plan = {
            "action": {"name": "gmail.send", "arguments": dict(pay, subject="Meeting", body="Send it now.")},
            "reply": "I sent it.",
        }
        text = (
            f"Prepare an email for my approval to {pay['to']} with exact subject “{pay['subject']}” "
            f"and exact body “{pay['body']}”."
        )
        self.assertEqual(self.incoming("literal-draft", text), "accepted")
        self.drain()
        review, body = self.requests[-1]
        action = self.store.task(review)["sms_review_action"]
        task = self.store.task(action)
        self.assertEqual(task["state"], "proposed")
        self.assertEqual(task["args"]["arguments"], pay)
        lines = body.splitlines()
        self.assertIn(f"To: {pay['to']}", lines)
        self.assertIn(f"Subject: {pay['subject']}", lines)
        self.assertIn("Message:", lines)
        self.assertEqual(
            "\n".join(line[2:] if line.startswith("> ") else "" for line in lines if line.startswith(">")),
            pay["body"],
        )
        self.assertFalse(any(line.startswith("APPROVE") for line in lines))
        self.assertEqual(sum(line.startswith(f"Reply APPROVE {action}") for line in lines), 1)
        self.assertNotIn("Send it now", body)
        self.assertEqual(self.http.calls, [])
        self.assertEqual(self.delivery(review), "reconciled")
        self.pilot.store = self.store = Store(self.path, clock=lambda: self.now)
        self.now += 5
        self.assertEqual(self.incoming("literal-approval", "APPROVE " + action), "accepted")
        self.assertEqual(self.incoming("literal-approval", "APPROVE " + action), "duplicate")
        self.drain()
        self.assertEqual(self.http.send_count, 1)
        message = self.http.parsed("sent1")
        self.assertEqual(str(message["To"]), pay["to"])
        self.assertEqual(str(message["Subject"]), pay["subject"])
        self.assertEqual(message.get_content().replace("\r\n", "\n"), pay["body"])
        self.assertEqual(self.store.task(action)["state"], "verified")
        self.assertFalse(self.sms_attempts)

    def test_rcs_approval_time_and_arrival_must_follow_review_proof(self):
        self.plan = {"action": {"name": "gmail.send", "arguments": fixtures.PAYLOAD}, "reply": ""}
        self.assertEqual(self.incoming("draft", "Draft a message to sam@example.test."), "accepted")
        self.drain()
        review = self.requests[-1][0]
        action = self.store.task(review)["sms_review_action"]
        self.assertEqual(self.delivery(review, kind="TTL_EXPIRATION_REVOKE_FAILED"), "reconciled")
        self.assertEqual(self.store.task(review)["state"], "uncertain")
        self.assertFalse(self.store.approve("owner", action))
        self.now += 1
        early = self.now
        self.assertEqual(self.incoming("queued-early", f"APPROVE {action}"), "accepted")
        self.now += 2
        self.assertEqual(self.delivery(review), "reconciled")
        self.pilot.store = self.store = Store(self.path, clock=lambda: self.now)
        self.drain()
        self.assertEqual(self.http.send_count, 0)
        self.assertEqual(self.store.task(action)["state"], "proposed")
        self.assertIn("send APPROVE again", self.requests[-1][1])
        self.now += 1
        self.assertEqual(
            self.incoming("routed-late", f"APPROVE {action}", sendTime=utc(early + 1)), "accepted"
        )
        self.drain()
        self.assertEqual(self.http.send_count, 0)
        self.assertEqual(self.store.task(action)["state"], "proposed")
        self.assertIn("send APPROVE again", self.requests[-1][1])
        self.now += 1
        self.assertEqual(self.incoming("stalled-worker", f"APPROVE {action}"), "accepted")
        self.now += 301
        self.drain()
        self.assertEqual(self.http.send_count, 0)
        self.assertEqual(self.incoming("after-review", f"APPROVE {action}"), "accepted")
        self.assertEqual(self.incoming("after-review", f"APPROVE {action}"), "duplicate")
        self.drain()
        self.assertEqual(self.http.send_count, 1)
        self.assertEqual(self.store.task(action)["state"], "verified")
        self.assertFalse(self.sms_attempts)

    def test_rcs_approval_without_delivery_gives_safe_recovery_in_each_profile(self):
        statements = {
            "butler": "I could not confirm delivery of the full review",
            "robotic": "Full review delivery unconfirmed",
            "friend": "I couldn't confirm the full review got through",
        }
        for profile, statement in statements.items():
            with self.subTest(profile=profile):
                self.assertEqual(self.incoming(profile, "STYLE " + profile), "accepted")
                self.drain()
                self.plan = {"action": {"name": "gmail.send", "arguments": fixtures.PAYLOAD}, "reply": ""}
                self.assertEqual(
                    self.incoming(profile + "-draft", "Draft a message to sam@example.test."), "accepted"
                )
                self.drain()
                review = self.requests[-1][0]
                action = self.store.task(review)["sms_review_action"]
                self.assertIsNotNone(action)
                self.now += 1
                proposed = "APPROVE " + action
                self.assertEqual(self.incoming(profile + "-early", proposed), "accepted")
                self.drain()
                self.assertEqual(self.store.task(action)["state"], "proposed")
                reply = self.requests[-1][1]
                self.assertIn(statement, reply)
                self.assertNotIn(fixtures.PAYLOAD["to"], reply)
                self.assertTrue(self.store.cancel("owner", action))
                self.now += 1
                self.assertEqual(self.incoming(profile + "-cancelled", proposed), "accepted")
                self.drain()
                self.assertEqual(self.requests[-1][1], "That approval is unavailable or expired.")
                self.now += 1
        self.assertEqual(self.http.send_count, 0)
        self.assertFalse(self.sms_attempts)

    def test_rcs_superseded_text_cannot_cancel_a_pending_review_after_reopen(self):
        self.plan = {"action": {"name": "gmail.send", "arguments": fixtures.PAYLOAD}, "reply": ""}
        self.assertEqual(self.incoming("draft", "Draft a message to sam@example.test."), "accepted")
        self.drain()
        action = self.store.task(self.requests[-1][0])["sms_review_action"]
        self.now += 3
        self.assertEqual(self.incoming("newer", "HELP"), "accepted")
        self.pilot.store = self.store = Store(self.path, clock=lambda: self.now)
        stale = f"CANCEL {action}"
        self.assertEqual(self.incoming("earlier", stale, sendTime=utc(self.now - 1)), "stale-inbound")
        self.assertEqual(self.incoming("earlier", stale), "duplicate")
        self.assertEqual(self.store.task(action)["state"], "proposed")
        self.assertEqual(self.http.send_count, 0)
        with self.store.db() as db:
            self.assertEqual(
                db.execute("SELECT COUNT(*) FROM messages WHERE content=?", (stale,)).fetchone()[0], 0
            )

    def test_signed_midnight_delay_requires_date_then_exact_calendar_review(self):
        self.now = datetime.fromisoformat("2026-11-19T06:00:12+00:00").timestamp()
        self.plan = {
            "action": {
                "name": "calendar.plan",
                "arguments": {
                    "operation": "calendar.create",
                    "day": {"kind": "tomorrow"},
                    "start_time": "09:00",
                    "end_time": "10:00",
                    "summary": "Workshop prep",
                },
            },
            "reply": "The event is set.",
        }
        delayed = {"sendTime": utc(self.now - 24)}
        text = "Schedule Workshop prep tomorrow from 9 AM to 10 AM."
        self.pilot.reasoner.ready = lambda: False
        self.assertEqual(self.incoming("midnight", text, **delayed), "accepted")
        self.pilot.store = self.store = Store(self.path, clock=lambda: self.now)
        self.assertEqual(self.incoming("midnight", text, **delayed), "duplicate")
        self.drain()
        self.assertIn("Which exact calendar date should I use?", self.requests[-1][1])
        self.assertEqual(self.model_inputs, [])
        self.assertEqual(self.http.create_count, 0)
        with self.store.db() as db:
            self.assertIsNone(db.execute("SELECT 1 FROM tasks WHERE kind='action'").fetchone())

        exact = "Use November 19, 2026."
        self.assertEqual(self.delivery(self.requests[-1][0]), "reconciled")
        self.now += 1
        self.assertEqual(self.incoming("absolute", exact), "accepted")
        self.drain()
        self.assertEqual(self.model_inputs, [])
        review = self.requests[-1][0]
        action = self.store.task(review)["sms_review_action"]
        self.assertIsNotNone(action, self.requests[-1][1])
        before = self.store.task(action)
        self.assertEqual(before["args"]["arguments"]["start"], "2026-11-19T09:00:00-06:00")
        self.assertEqual(before["state"], "proposed")
        self.assertEqual(self.http.create_count, 0)
        self.assertEqual(self.delivery(review), "reconciled")
        self.now += 2
        self.assertEqual(self.incoming("approval", "APPROVE " + action), "accepted")
        self.drain()
        self.assertEqual(self.http.create_count, 1)
        after = self.store.task(action)
        self.assertEqual(after["state"], "verified")
        self.assertEqual(after["args"], before["args"])
        event = next(iter(self.http.events.values()))
        self.assertEqual(event["start"]["dateTime"], "2026-11-19T09:00:00-06:00")
        self.assertEqual(event["summary"], "Workshop prep")
        self.assertFalse(self.sms_attempts)

    def test_signed_date_answer_rechecks_prompt_proof_at_calendar_dispatch(self):
        self.now = datetime.fromisoformat("2026-11-19T06:00:12+00:00").timestamp()
        self.pilot.reasoner.ready = lambda: False
        self.store.grant("owner", "calendar.availability", {}, self.now + 3600)
        request = "Check when I am free tomorrow from 9 AM to noon."
        self.assertEqual(
            self.incoming("calendar-check-date", request, sendTime=utc(self.now - 24)), "accepted"
        )
        self.drain()
        question = self.requests[-1][0]
        self.assertIn("Which exact calendar date should I use?", self.requests[-1][1])
        self.assertEqual(self.delivery(question), "reconciled")
        self.now += 1
        self.assertEqual(self.incoming("choose-date", "Use 2026-11-20."), "accepted")
        self.drain()
        review = self.requests[-1][0]
        action = self.store.task(review)["sms_review_action"]
        self.assertIsNotNone(action, self.requests[-1][1])
        task = self.store.task(action)
        self.assertEqual(task["state"], "proposed")
        self.assertEqual(task["args"]["arguments"]["time_min"], "2026-11-20T09:00:00-06:00")
        self.assertEqual(task["args"]["arguments"]["time_max"], "2026-11-20T12:00:00-06:00")
        self.assertEqual(self.model_inputs, [])
        self.assertEqual(self.http.calls, [])
        self.assertEqual(self.delivery(review), "reconciled")
        self.now += 1
        self.assertEqual(self.incoming("approve-dated-read", "APPROVE " + action), "accepted")
        self.assertTrue(self.pilot.run_once())
        self.assertEqual(self.store.task(action)["state"], "waiting")
        with self.store.db() as db:
            db.execute("DELETE FROM tasks WHERE id=?", (question,))
        self.pilot.store = self.store = Store(self.path, clock=lambda: self.now)
        self.drain()
        self.assertEqual(self.store.task(action)["state"], "failed")
        self.assertEqual(self.store.task(action)["error"], "calendar-plan-needs-fresh-review")
        self.assertEqual(self.http.calls, [])

    def test_voice_date_answer_resolves_a_delivered_rcs_question_without_a_model(self):
        self.now = datetime.fromisoformat("2026-11-19T06:00:12+00:00").timestamp()
        self.pilot.reasoner.ready = lambda: False
        request = "Check my primary calendar tomorrow between 9 AM to 10 AM."
        self.assertEqual(self.incoming("voice-date-source", request, sendTime=utc(self.now - 24)), "accepted")
        self.drain()
        self.assertEqual(self.delivery(self.requests[-1][0]), "reconciled")
        self.now += 1
        voice = LocalVoiceSession(self.pilot, "owner")
        self.addCleanup(voice.close)
        answer = "Use November 19, 2026."
        reply = voice.generate(answer, *voice.begin(answer))
        self.assertEqual(reply["timing"]["planning_path"], "calendar-date-answer")
        task = self.store.task(reply["action_id"])
        self.assertEqual(task["state"], "proposed")
        self.assertEqual(task["args"]["arguments"]["time_min"], "2026-11-19T09:00:00-06:00")
        self.assertEqual(self.http.calls, [])
        self.assertEqual(self.model_inputs, [])

    def test_date_answer_to_a_day_only_question_requests_a_complete_window(self):
        self.now = datetime.fromisoformat("2026-11-19T06:00:12+00:00").timestamp()
        self.pilot.reasoner.ready = lambda: False
        self.assertEqual(
            self.incoming("day-only-request", "Check my calendar tomorrow.", sendTime=utc(self.now - 24)),
            "accepted",
        )
        self.drain()
        self.assertIn("Which exact calendar date should I use?", self.requests[-1][1])
        self.assertEqual(self.delivery(self.requests[-1][0]), "reconciled")
        self.now += 1
        self.assertEqual(self.incoming("day-only-answer", "Use 2026-11-20."), "accepted")
        self.drain()
        self.assertIn("the exact date and the start and end times together", self.requests[-1][1])
        self.assertFalse(any(task["kind"] == "action" for task in self.store.status("owner")["tasks"]))
        self.assertEqual(self.model_inputs, [])
        self.assertEqual(self.http.calls, [])

    def test_signed_am_answer_requires_exact_calendar_review_even_with_a_grant(self):
        self.store.grant("owner", "calendar.availability", {}, self.now + 3600)
        original = "Check my primary calendar tomorrow from 9 to 10."
        self.assertEqual(self.incoming("period-question", original), "accepted")
        self.drain()
        self.assertIn("Did you mean AM or PM", self.requests[-1][1])
        self.assertEqual(self.delivery(self.requests[-1][0]), "reconciled")
        self.pilot.store = self.store = Store(self.path, clock=lambda: self.now)
        self.now += 5
        self.assertEqual(self.incoming("period-answer", "AM"), "accepted")
        self.assertEqual(self.incoming("period-answer", "AM"), "duplicate")
        self.drain()
        review = self.requests[-1][0]
        action = self.store.task(review)["sms_review_action"]
        task = self.store.task(action)
        self.assertEqual(task["state"], "proposed")
        self.assertTrue(task["args"]["approval_required"])
        self.assertEqual(
            task["args"]["arguments"],
            {
                "calendar_ids": ["primary"],
                "time_min": "2026-11-20T09:00:00-06:00",
                "time_max": "2026-11-20T10:00:00-06:00",
            },
        )
        self.assertEqual(self.http.calls, [])
        self.assertEqual(self.delivery(review), "reconciled")
        self.now += 5
        self.assertEqual(self.incoming("period-approval", "APPROVE " + action), "accepted")
        self.drain()
        self.assertEqual(self.store.task(action)["state"], "verified")
        self.assertEqual(sum(url.endswith("/freeBusy") for _, url, _ in self.http.calls), 1)
        self.assertEqual(self.model_inputs, [])
        self.assertFalse(self.sms_attempts)

    def test_signed_period_answer_sent_before_question_is_not_reused(self):
        original = "Check my primary calendar tomorrow from 9 to 10."
        self.assertEqual(self.incoming("late-period-question", original), "accepted")
        early_stamp = utc(self.now + 5)
        self.now += 10
        self.drain()
        self.assertIn("Did you mean AM or PM", self.requests[-1][1])
        self.assertEqual(self.delivery(self.requests[-1][0]), "reconciled")
        self.assertEqual(self.incoming("early-period-answer", "PM", sendTime=early_stamp), "accepted")
        self.drain()
        self.assertIn("Please send your answer again", self.requests[-1][1])
        with self.store.db() as db:
            self.assertIsNone(db.execute("SELECT id FROM tasks WHERE kind='action'").fetchone())
        self.assertEqual(self.model_inputs, [])
        self.assertEqual(self.http.calls, [])

    def test_signed_clock_range_sent_before_question_is_not_reused(self):
        original = "Check my primary calendar this Thursday from 10 AM to 11 AM, actually Friday at four."
        self.assertEqual(self.incoming("range-question-source", original), "accepted")
        early_stamp = utc(self.now + 2)
        self.now += 4
        self.drain()
        self.assertIn("final start and end times", self.requests[-1][1])
        self.assertEqual(self.delivery(self.requests[-1][0]), "reconciled")
        self.now += 4
        self.assertEqual(
            self.incoming("late-range", "Between 2 PM and 2:30 PM.", sendTime=early_stamp), "accepted"
        )
        self.drain()
        self.assertIn("Please send your answer again", self.requests[-1][1])
        self.assertFalse(any(task["kind"] == "action" for task in self.store.status("owner")["tasks"]))
        self.assertEqual(self.model_inputs, [])
        self.assertEqual(self.http.calls, [])
        self.now += 1
        self.assertEqual(self.incoming("fresh-range", "From 3 PM to 3:30 PM."), "accepted")
        self.drain()
        review = self.requests[-1][0]
        task = self.store.task(self.store.task(review)["sms_review_action"])
        self.assertEqual(task["state"], "proposed")
        self.assertEqual(task["args"]["arguments"]["time_min"], "2026-11-20T15:00:00-06:00")
        self.assertEqual(task["args"]["arguments"]["time_max"], "2026-11-20T15:30:00-06:00")
        self.assertEqual(self.http.calls, [])

    def test_signed_period_answer_sent_before_delivery_can_be_repeated_fresh(self):
        request = "Check my primary calendar tomorrow from 9 to 10."
        self.assertEqual(self.incoming("period-before-delivery-source", request), "accepted")
        self.drain()
        question, message = self.requests[-1]
        self.assertIn("Did you mean AM or PM", message)
        self.assertEqual(self.store.task(question)["state"], "submitted")
        self.now += 2
        early_stamp = utc(self.now)
        self.assertEqual(self.incoming("sent-before-delivery", "PM"), "accepted")
        self.pilot.store = self.store = Store(self.path, clock=lambda: self.now)
        self.now += 1
        self.assertEqual(self.delivery(question), "reconciled")
        self.drain()
        self.assertIn("Please send your answer again", self.requests[-1][1])
        self.assertEqual(self.incoming("sent-before-delivery", "PM"), "duplicate")
        self.assertFalse(any(task["kind"] == "action" for task in self.store.status("owner")["tasks"]))
        self.assertEqual(self.http.calls, [])

        self.pilot.store = self.store = Store(self.path, clock=lambda: self.now)
        self.assertEqual(self.incoming("another-early-answer", "PM", sendTime=early_stamp), "accepted")
        self.drain()
        self.assertFalse(any(task["kind"] == "action" for task in self.store.status("owner")["tasks"]))
        self.now += 1
        self.assertEqual(self.incoming("new-period-answer", "In the morning."), "accepted")
        self.drain()
        review = self.requests[-1][0]
        action = self.store.task(review)["sms_review_action"]
        self.assertEqual(self.store.task(action)["state"], "proposed")
        self.assertEqual(self.http.calls, [])
        self.assertEqual(self.delivery(review), "reconciled")
        self.now += 1
        self.assertEqual(self.incoming("new-period-approval", "APPROVE " + action), "accepted")
        self.drain()
        self.assertEqual(self.store.task(action)["state"], "verified")
        [result] = [body for _, url, body in self.http.calls if url.endswith("/freeBusy")]
        self.assertEqual(result["json"]["timeMin"], "2026-11-20T09:00:00-06:00")
        self.assertEqual(result["json"]["timeMax"], "2026-11-20T10:00:00-06:00")
        self.assertEqual(self.model_inputs, [])
        self.assertFalse(self.sms_attempts)

    def test_clock_answer_retry_does_not_survive_an_intervening_turn(self):
        request = "Check my primary calendar tomorrow from 9 to 10."
        self.assertEqual(self.incoming("intervening-period-source", request), "accepted")
        self.drain()
        question = self.requests[-1][0]
        self.now += 1
        self.assertEqual(self.incoming("intervening-early-answer", "AM"), "accepted")
        self.now += 1
        self.assertEqual(self.delivery(question), "reconciled")
        self.drain()
        self.assertIn("Please send your answer again", self.requests[-1][1])
        self.now += 1
        self.assertEqual(self.incoming("other-topic", "Tell me about the workshop."), "accepted")
        self.drain()
        self.now += 1
        self.assertEqual(self.incoming("old-question-answer", "PM"), "accepted")
        self.drain()
        self.assertIn("day and full time", self.requests[-1][1])
        self.assertFalse(any(task["kind"] == "action" for task in self.store.status("owner")["tasks"]))
        self.assertEqual(self.http.calls, [])

    def test_signed_date_answer_before_delivery_cannot_start_a_booking_review(self):
        self.now = datetime.fromisoformat("2026-11-19T06:00:12+00:00").timestamp()
        text = "Schedule Workshop prep tomorrow from 9 AM to 10 AM."
        self.assertEqual(self.incoming("date-question-source", text, sendTime=utc(self.now - 24)), "accepted")
        self.drain()
        question, message = self.requests[-1]
        self.assertIn("Which exact calendar date should I use?", message)
        self.plan = {
            "action": {
                "name": "calendar.plan",
                "arguments": {
                    "operation": "calendar.create",
                    "day": {"kind": "date", "value": "2026-11-19"},
                    "start_time": "09:00",
                    "end_time": "10:00",
                    "summary": "Workshop prep",
                },
            },
            "reply": "",
        }
        self.now += 1
        self.assertEqual(self.incoming("date-before-delivery", "Use November 19, 2026."), "accepted")
        self.now += 1
        self.assertEqual(self.delivery(question), "reconciled")
        self.drain()
        self.assertFalse(any(task["kind"] == "action" for task in self.store.status("owner")["tasks"]))
        self.assertEqual(self.http.create_count, 0)
        self.assertEqual(self.model_inputs, [])

    def test_calendar_date_question_bypasses_cold_model_only_for_a_clear_request(self):
        self.now = datetime.fromisoformat("2026-11-19T06:00:12+00:00").timestamp()
        delayed = {"sendTime": utc(self.now - 24)}
        for message in (
            "Could you check my calendar tomorrow?",
            "Book Workshop prep tomorrow between 9 AM and 10 AM, no invitees.",
            "Please check the primary calendar tomorrow from 09:00 to 10:00 America/Chicago.",
        ):
            with self.subTest(message=message):
                before = len(self.requests)
                self.pilot.reasoner.ready = lambda: False
                self.assertEqual(self.incoming(str(before), message, **delayed), "accepted")
                self.drain()
                self.assertEqual(len(self.requests), before + 1)
                self.assertIn("Which exact calendar date should I use?", self.requests[-1][1])
                self.assertEqual(self.model_inputs, [])

        # The same delayed receipt can name one exact window in the stated zone.
        self.assertEqual(
            self.incoming(
                "same-local-date",
                "Check my calendar tomorrow from 9 AM to 10 AM America/Los_Angeles.",
                **delayed,
            ),
            "accepted",
        )
        self.drain()
        action = self.store.task(self.requests[-1][0])["sms_review_action"]
        task = self.store.task(action)
        self.assertEqual(task["state"], "proposed")
        self.assertEqual(task["args"]["arguments"]["time_min"], "2026-11-19T09:00:00-08:00")
        self.assertEqual(task["args"]["arguments"]["time_max"], "2026-11-19T10:00:00-08:00")
        self.assertEqual(self.model_inputs, [])

        self.pilot.reasoner.ready = lambda: True
        for index, message in enumerate(
            (
                'What does "check my calendar tomorrow" mean?',
                "Schedule a reminder tomorrow from 9 AM to 10 AM.",
                "Check my calendar tomorrow, then tell Riley what you found.",
                "Check my calendar this Friday.",
                "Check my calendar tomorrow Central time.",
                "Schedule tomorrow's email tomorrow from 9 AM to 10 AM.",
            ),
            1,
        ):
            with self.subTest(message=message):
                self.assertEqual(self.incoming(f"other-{index}", message, **delayed), "accepted")
                self.drain()
                self.assertEqual(len(self.model_inputs), index)
        self.assertEqual(self.http.calls, [])

    def test_delayed_clock_repair_needs_the_date_before_remembering_a_clock_question(self):
        self.now = datetime.fromisoformat("2026-11-19T06:00:12+00:00").timestamp()
        text = "Check my primary calendar today from 10 AM to 11 AM, actually tomorrow at four."
        self.assertEqual(self.incoming("repair", text, sendTime=utc(self.now - 24)), "accepted")
        self.drain()
        self.assertIn("Which exact calendar date should I use?", self.requests[-1][1])
        self.now += 2
        self.assertEqual(self.incoming("time-only", "4 to 4:30 PM."), "accepted")
        self.drain()
        self.assertIn("Which exact calendar date should I use?", self.requests[-1][1])
        self.assertEqual(self.model_inputs, [])
        with self.store.db() as db:
            self.assertIsNone(db.execute("SELECT 1 FROM tasks WHERE kind='action'").fetchone())
            self.assertIsNone(
                db.execute("SELECT 1 FROM activity WHERE event='calendar-clock-question'").fetchone()
            )
        self.assertEqual(self.http.calls, [])

    def test_voice_continues_context_and_handoff_delivers_to_rcs(self):
        self.assertEqual(self.incoming("chat", "Tell me about the workshop."), "accepted")
        self.drain()
        voice = LocalVoiceSession(self.pilot, "owner")
        self.addCleanup(voice.close)
        followup = "Tell me a little more about that."
        voice.generate(followup, *voice.begin(followup))
        self.assertIn("Tell me about the workshop.", [m["content"] for m in self.model_inputs[-1]["history"]])
        handoff = "Text me instead."
        turn = voice.begin(handoff)
        reply = voice.generate(handoff, *turn)["text"]
        self.assertIn("queued a text", reply)
        self.drain()
        operation, body = self.requests[-1]
        self.assertEqual(body, "We can pick up here by text.")
        self.assertEqual(self.delivery(operation, kind="TTL_EXPIRATION_REVOKE_FAILED"), "reconciled")
        status, _ = voice_respond(
            self.pilot, "owner", handoff, turn[1], self.store.account("owner"), lambda: voice.current(turn[0])
        )
        self.assertIn("couldn't confirm", status)
        self.drain()
        self.assertEqual([item[0] for item in self.requests].count(operation), 1)
        self.assertEqual(self.delivery(operation), "reconciled")
        self.assertEqual(self.store.task(operation)["result"]["transport"], "RCS")
        self.grant = None
        for remove_route in (False, True):
            with self.subTest(remove_route=remove_route):
                if remove_route:
                    self.pilot.messages.pop("owner")
                    self.pilot.sms_adapter = SimpleNamespace(handoff_available=lambda _: True)
                status, _ = voice_respond(
                    self.pilot,
                    "owner",
                    handoff,
                    turn[1],
                    self.store.account("owner"),
                    lambda: voice.current(turn[0]),
                )
                self.assertIn("The text was delivered.", status)
                self.assertIn("thread is unavailable", status)
        self.assertEqual([item[0] for item in self.requests].count(operation), 1)
        self.assertFalse(self.sms_attempts)

    def voice_work_status_handoff(self):
        earlier = fixtures.PAYLOAD | {"subject": "Earlier text work"}
        self.plan = {"action": {"name": "gmail.send", "arguments": earlier}, "reply": "Draft prepared."}
        self.assertEqual(self.incoming("earlier-work", "Draft that earlier email for me."), "accepted")
        self.drain()
        other = self.store.task(self.requests[-1][0])["sms_review_action"]
        self.assertIsNotNone(other)

        self.now += 1
        voice = LocalVoiceSession(self.pilot, "owner")
        self.addCleanup(voice.close)
        spoken = 'Draft an email to voice@example.test with subject "Radio check" and body "I am ready."'
        action = voice.generate(spoken, *voice.begin(spoken))["action_id"]
        self.assertIsNotNone(action)
        self.assertNotEqual(action, other)
        self.now += 1
        command = "Text me instead."
        self.assertIn("queued a text", voice.generate(command, *voice.begin(command))["text"])
        self.drain()
        [(handoff, note)] = [
            (op, text) for op, text in self.requests if text == "We can pick up here by text."
        ]
        self.assertEqual(note, "We can pick up here by text.")
        return voice, action, other, handoff

    def signed_conversation(self, identifier):
        return self.store.task(
            identity("owner", "conversation", self.channel._receipt_id(identity(identifier)))
        )

    def test_private_home_recheck_uses_a_fresh_rcs_grant_and_link_confirmation(self):
        from imperium.pilot import presence

        def text(event, body):
            self.now += 1
            self.assertEqual(self.incoming(event, body), "accepted")
            self.drain()

        text("home-habitat", "Company on habitat")
        text("home-online", "Company online")
        text("home-queue", "HOME QUEUE " + json.dumps(fixtures.PAYLOAD))
        [draft] = presence.inspect(self.store, "owner", "habitat")["drafts"]
        draft_id = draft["id"]
        text("home-review", "HOME REVIEW " + draft_id)
        action = self.signed_conversation("home-review")["result"]["action"]
        for operation, _ in self.requests:
            if self.store.task(operation)["sms_review_action"] == action:
                self.assertEqual(self.delivery(operation), "reconciled")
        self.http.fail_send = "after"
        text("home-approve", "APPROVE " + action)
        self.assertEqual(self.store.task(action)["state"], "uncertain")
        self.assertEqual(self.http.send_count, 1)
        text("home-offline", "Company offline")
        self.pilot.store = self.store = Store(self.path, clock=lambda: self.now)
        presence.recover_home_link(self.store, token_store=self.pilot.local_token_store)
        text("home-confirmed", "Company online")
        confirmed_at = self.now
        after_send = len(self.http.calls)
        command = "HOME RECHECK " + draft_id

        self.now += 1
        self.assertEqual(
            self.incoming("home-at-link-boundary", command, sendTime=utc(confirmed_at)), "accepted"
        )
        self.assertNotIn("recheck_target", self.signed_conversation("home-at-link-boundary")["args"])
        self.drain()

        self.now += 1
        self.assertEqual(self.incoming("home-grant-revoked", command), "accepted")
        self.assertEqual(self.signed_conversation("home-grant-revoked")["args"]["recheck_target"], action)
        grant = self.grant
        self.grant = None
        self.drain()
        self.assertEqual(len(self.http.calls), after_send)
        self.assertEqual(self.store.task(action)["state"], "uncertain")

        self.grant = grant
        text("home-recheck", command)
        check = self.signed_conversation("home-recheck")
        self.assertIn("Gmail's Sent folder", check["result"]["reply"])
        self.assertEqual(check["result"]["presentation"]["work_status"]["task_id"], action)
        self.assertEqual([method for method, _, _ in self.http.calls[after_send:]], ["GET", "GET"])
        [reply] = [
            operation for operation, _ in self.requests if self.store.task(operation)["parent"] == check["id"]
        ]
        self.assertEqual(self.delivery(reply), "reconciled")
        self.assertEqual(self.http.send_count, 1)
        self.assertEqual(self.model_inputs, [])

    def test_first_status_after_delivered_voice_handoff_uses_the_spoken_action(self):
        voice, action, other, handoff = self.voice_work_status_handoff()
        self.now += 1
        self.assertEqual(self.delivery(handoff), "reconciled")
        for operation, _ in self.requests:
            if self.store.task(operation)["sms_review_action"] == action:
                self.assertEqual(self.delivery(operation), "reconciled")
        self.now += 1
        command = "Text me instead."
        self.assertIn("was delivered", voice.generate(command, *voice.begin(command))["text"])
        self.drain()
        self.assertEqual(sum(text == "We can pick up here by text." for _, text in self.requests), 1)
        self.now += 1
        self.assertEqual(self.incoming("work-status", "Did it go through?"), "accepted")
        captured = self.signed_conversation("work-status")
        self.assertEqual(captured["args"].get("status_target"), action)
        model_calls = len(self.model_inputs)
        self.drain()
        result = self.store.task(captured["id"])["result"]
        self.assertIn("waiting for exact approval", result["reply"])
        self.assertEqual(result["presentation"]["work_status"]["task_id"], action)
        self.assertEqual(len(self.model_inputs), model_calls)
        self.assertEqual(self.http.calls, [])

        self.now += 1
        self.assertEqual(self.incoming("approve-spoken", "APPROVE " + action), "accepted")
        self.drain()
        self.assertEqual(self.store.task(action)["state"], "verified")
        self.assertEqual(self.store.task(other)["state"], "proposed")
        self.assertEqual(self.http.send_count, 1)
        message = self.http.parsed("sent1")
        self.assertEqual(str(message["To"]), "voice@example.test")
        self.assertEqual(str(message["Subject"]), "Radio check")
        self.assertEqual(message.get_content().rstrip("\r\n"), "I am ready.")
        self.assertEqual(self.incoming("verified-status", "STATUS " + action), "accepted")
        self.drain()
        reported = self.signed_conversation("verified-status")["result"]
        self.assertIn("Sent folder", reported["reply"])
        self.assertEqual(self.http.send_count, 1)

    def test_voice_handoff_focus_requires_delivery_before_the_signed_status_was_sent(self):
        _, _, _, handoff = self.voice_work_status_handoff()
        sent_before_delivery = self.now
        self.now += 1
        self.assertEqual(self.delivery(handoff), "reconciled")
        self.now += 1
        self.assertEqual(
            self.incoming("early-status", "Any update?", sendTime=utc(sent_before_delivery)), "accepted"
        )
        captured = self.signed_conversation("early-status")
        self.assertEqual(captured["args"].get("status_followup"), "ambiguous")
        self.assertNotIn("status_target", captured["args"])
        self.drain()
        self.assertEqual(self.http.calls, [])

    def test_voice_handoff_focus_requires_the_text_thread_that_got_the_note(self):
        _, _, _, handoff = self.voice_work_status_handoff()
        self.now += 1
        self.assertEqual(self.delivery(handoff), "reconciled")
        self.now += 1
        self.assertEqual(
            self.store.receive("owner", "sms-on-other-route", "Any update?", bandwidth_created_at=self.now),
            "accepted",
        )
        captured = self.store.task(identity("owner", "conversation", "sms-on-other-route"))
        self.assertEqual(captured["args"].get("status_followup"), "ambiguous")
        self.assertNotIn("status_target", captured["args"])
        self.assertEqual(self.http.calls, [])

    def test_voice_handoff_recheck_keeps_an_unapproved_action_pending(self):
        _, action, other, handoff = self.voice_work_status_handoff()
        self.now += 1
        self.assertEqual(self.delivery(handoff), "reconciled")
        for operation, _ in self.requests:
            if self.store.task(operation)["sms_review_action"] == action:
                self.assertEqual(self.delivery(operation), "reconciled")
        self.now += 1
        self.assertEqual(self.incoming("native-recheck", "Check Google again."), "accepted")
        turn = self.signed_conversation("native-recheck")
        self.assertEqual(turn["args"].get("recheck_target"), action)
        model_calls = len(self.model_inputs)
        self.drain()
        result = self.signed_conversation("native-recheck")["result"]
        self.assertIn("waiting for exact approval", result["reply"])
        self.assertEqual(result["presentation"]["work_status"]["task_id"], action)
        self.assertEqual(self.store.task(action)["state"], "proposed")
        self.assertEqual(self.store.task(other)["state"], "proposed")
        self.assertEqual(self.http.calls, [])
        self.assertEqual(len(self.model_inputs), model_calls)

    def test_voice_handoff_recheck_rejects_text_sent_before_delivery(self):
        _, _, _, handoff = self.voice_work_status_handoff()
        sent_before_delivery = self.now
        self.now += 1
        self.assertEqual(self.delivery(handoff), "reconciled")
        self.now += 1
        self.assertEqual(
            self.incoming("early-recheck", "Check Google again.", sendTime=utc(sent_before_delivery)),
            "accepted",
        )
        turn = self.signed_conversation("early-recheck")
        self.assertNotIn("recheck_target", turn["args"])
        self.assertEqual(turn["args"].get("recheck_followup"), "handoff-unconfirmed")
        self.drain()
        self.assertEqual(self.http.calls, [])

    def test_voice_handoff_recheck_requires_the_delivered_text_route(self):
        _, _, _, handoff = self.voice_work_status_handoff()
        self.now += 1
        self.assertEqual(self.delivery(handoff), "reconciled")
        self.now += 1
        self.assertEqual(
            self.store.receive("owner", "sms-recheck", "Check Google again.", bandwidth_created_at=self.now),
            "accepted",
        )
        turn = self.store.task(identity("owner", "conversation", "sms-recheck"))
        self.assertNotIn("recheck_target", turn["args"])
        self.assertEqual(turn["args"].get("recheck_followup"), "handoff-unconfirmed")
        self.drain()
        self.assertEqual(self.http.calls, [])

    def test_voice_handoff_recovers_played_prefix_after_writer_contention(self):
        proposal = self.store.enqueue(
            "owner", "action", {"name": "gmail.send", "arguments": {}}, "independent-review", state="proposed"
        )
        original = self.store.task(proposal)
        voice = LocalVoiceSession(self.pilot, "owner")
        self.addCleanup(voice.close)
        self.plan = {"action": None, "reply": "The notebook is blue. Its contents remain in the drawer."}
        request = "Tell me about the notebook."
        generation, event, token = voice.begin(request)
        reply = voice.generate(request, generation, event, token)
        prefix = "The notebook is blue."
        self.assertTrue(reply["text"].startswith(prefix))
        with self.store.db() as writer:
            writer.execute("BEGIN IMMEDIATE")
            self.assertFalse(voice.acknowledge(generation, len(prefix)))
            voice.interrupt()
            self.assertIsNone(voice.reply)
            self.assertFalse(voice.current(generation))
        self.assertFalse(voice.acknowledge(generation, len(reply["text"]), complete=True))

        handoff = "Text me instead."
        self.assertIn("queued a text", voice.generate(handoff, *voice.begin(handoff))["text"])
        self.drain()
        [(operation, note)] = self.requests
        self.assertEqual(note, "We can pick up here by text.")
        self.assertEqual(self.delivery(operation), "reconciled")
        self.assertEqual(self.incoming("next-from-voice", "What were we just talking about?"), "accepted")
        self.drain()
        history = self.model_inputs[-1]["history"]
        self.assertIn(prefix, [entry["content"] for entry in history])
        self.assertNotIn("Its contents", json.dumps(history))
        self.assertEqual(self.store.task(proposal), original)
        with self.store.read_db() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM tasks WHERE kind='action'").fetchone()[0], 1)
            heard = db.execute(
                "SELECT state,heard FROM local_voice_turns WHERE event_id=?", (event,)
            ).fetchone()
            self.assertEqual(tuple(heard), ("interrupted", len(prefix)))

    def test_repeated_voice_handoff_keeps_the_native_receipt_after_route_removal(self):
        voice = LocalVoiceSession(self.pilot, "owner")
        self.addCleanup(voice.close)
        command = "Text me instead."
        first = voice.begin(command)
        self.assertIn("queued a text", voice.generate(command, *first)["text"])
        self.drain()
        [(operation, _)] = self.requests
        self.assertEqual(self.delivery(operation), "reconciled")
        self.assertEqual(self.store.task(operation)["result"]["transport"], "RCS")

        self.grant = None
        self.pilot.messages.pop("owner")
        self.pilot.sms_adapter = SimpleNamespace(handoff_available=lambda _: True)
        second = voice.begin(command)
        reply = voice.generate(command, *second)["text"]
        self.assertIn("The text was delivered.", reply)
        self.assertIn("thread is unavailable", reply)
        self.assertFalse(self.pilot.run_once())
        self.assertEqual(len(self.requests), 1)
        self.assertEqual(self.sms_attempts, [])

    def test_signed_event_fences_owner_agent_content_kind_and_replay(self):
        fields = {
            "agentId": AGENT,
            "senderPhoneNumber": OWNER,
            "messageId": "native-id",
            "text": "style butler",
        }
        for changed in (
            {"senderPhoneNumber": OTHER},
            {"agentId": "other@rbm.goog"},
            {"eventType": "SUBSCRIBE"},
            {"suggestionResponse": {"postbackData": "APPROVE whatever"}},
        ):
            self.assertEqual(self.send_event(fields | changed), "refused")
        self.assertEqual(self.send_event(fields, key="wrong"), "refused")
        self.store.register(
            "other", OTHER, "+13125550110", "1234567", "America/Chicago", sms_provider="bandwidth"
        )
        self.assertEqual(self.channel.receive(self.store, "other", self.signed(fields)), "refused")
        self.assertEqual(self.send_event(fields), "accepted")
        self.assertEqual(self.send_event(fields), "duplicate")
        self.assertEqual(self.send_event(fields | {"text": "style robotic"}), "refused")
        self.assertEqual(self.incoming("chat", "Tell me about woodworking."), "accepted")
        self.drain()
        self.assertEqual(self.model_inputs[-1]["wording_profile"], "butler")
        self.assertEqual(len(self.requests), 2)
        self.assertFalse(self.sms_attempts)

    def test_tester_expiry_and_revision_change_block_queued_replies(self):
        self.assertEqual(self.incoming("accepted", "bye"), "accepted")
        self.assertTrue(self.pilot.run_once())
        self.grant = replace(self.grant, revision="fixture-rbm-2")
        self.drain()
        self.assertFalse(self.requests)
        self.grant = replace(self.grant, expires_at=self.now)
        self.assertEqual(self.incoming("expired", "bye"), "refused")
        self.grant = replace(self.grant, expires_at=self.now + 3600, status="PENDING")
        self.assertEqual(self.incoming("pending", "bye"), "refused")
        self.assertFalse(self.sms_attempts)

    def test_timeout_reconciles_after_reopen_and_never_falls_back(self):
        self.status = None
        self.assertEqual(self.incoming("timeout", "bye"), "accepted")
        self.drain()
        operation = self.requests[-1][0]
        self.assertEqual(self.store.task(operation)["state"], "uncertain")
        self.store = Store(self.path, clock=lambda: self.now)
        self.pilot = self.make_pilot()
        self.drain()
        self.assertEqual(len(self.requests), 1)
        self.assertEqual(self.delivery(operation, key="wrong"), "refused")
        self.assertEqual(self.delivery(operation), "reconciled")
        self.assertEqual(self.store.task(operation)["result"]["transport"], "RCS")
        self.assertEqual(self.store.task(operation)["state"], "delivered")
        self.assertFalse(self.sms_attempts)

    def test_callback_before_post_returns_preserves_terminal_receipt(self):
        self.before_response = lambda operation: self.assertEqual(self.delivery(operation), "reconciled")
        self.assertEqual(self.incoming("early", "bye"), "accepted")
        self.drain()
        operation = self.requests[-1][0]
        task = self.store.task(operation)
        self.assertEqual(task["state"], "delivered")
        self.assertEqual(task["result"]["dispatch_id"], operation)
        self.assertEqual(task["result"]["provider_message_id"], self.channel.provider_message_id(operation))
        self.assertEqual(self.delivery(operation), "duplicate")
        self.assertEqual(len(self.requests), 1)
        self.assertFalse(self.sms_attempts)

    def test_expiration_requires_confirmed_revocation_and_rejection_stays_terminal(self):
        self.status = 403
        self.assertEqual(self.incoming("reject", "bye"), "accepted")
        self.drain()
        rejected = self.requests[-1][0]
        self.assertEqual(self.store.task(rejected)["state"], "failed")
        self.assertEqual(self.delivery(rejected), "refused")
        self.status = 200
        self.acceptance_name = f"phones/{OTHER}/agentMessages/invalid"
        self.assertEqual(self.incoming("mismatch", "bye"), "accepted")
        self.drain()
        unverified = self.requests[-1][0]
        self.assertEqual(self.store.task(unverified)["state"], "uncertain")
        self.assertEqual(self.delivery(unverified, kind="TTL_EXPIRATION_REVOKE_FAILED"), "reconciled")
        self.assertEqual(self.store.task(unverified)["state"], "uncertain")
        self.assertEqual(self.delivery(unverified, kind="TTL_EXPIRATION_REVOKED"), "reconciled")
        self.assertEqual(self.store.task(unverified)["state"], "undelivered")
        revoked_at = self.store.task(unverified)["result"]["retrieved_at"]
        self.now += 1
        self.assertEqual(self.delivery(unverified), "reconciled")
        delivered = self.store.task(unverified)
        self.assertEqual(delivered["state"], "delivered")
        self.assertEqual(delivered["result"]["revocation_received_at"], revoked_at)
        self.assertNotEqual(delivered["result"]["retrieved_at"], revoked_at)
        self.assertEqual(self.delivery(unverified), "duplicate")
        self.assertEqual(self.delivery(unverified, kind="TTL_EXPIRATION_REVOKED"), "refused")
        self.assertFalse(self.sms_attempts)

    def test_early_revocation_failure_is_held_without_replacing_a_definite_rejection(self):
        def before_response(operation):
            result = self.delivery(operation, kind="TTL_EXPIRATION_REVOKE_FAILED")
            self.assertEqual(result, "held")
            self.assertEqual(self.store.task(operation)["state"], "running")

        self.before_response = before_response
        for status, expected in ((200, "uncertain"), (403, "failed")):
            with self.subTest(status=status):
                self.status = status
                self.assertEqual(self.incoming(f"expiry-race-{status}", "bye"), "accepted")
                self.drain()
                operation = self.requests[-1][0]
                saved = self.store.task(operation)
                self.assertEqual(saved["state"], expected)
                if expected == "uncertain":
                    self.assertEqual(saved["result"]["delivery"], "unknown")
                    self.assertEqual(saved["result"]["rcs_revocation_unconfirmed_at"], utc(self.now))
                    self.assertEqual(self.delivery(operation), "reconciled")
                    self.assertEqual(self.store.task(operation)["state"], "delivered")
        self.assertEqual(len(self.requests), 2)
        self.assertFalse(self.sms_attempts)

    def test_held_rcs_revocation_failure_survives_lost_worker_lease(self):
        def interrupt_after_callback(operation):
            self.assertEqual(self.delivery(operation, kind="TTL_EXPIRATION_REVOKE_FAILED"), "held")
            raise SystemExit(23)

        self.before_response = interrupt_after_callback
        self.assertEqual(self.incoming("expiry-crash", "bye"), "accepted")
        with self.assertRaises(SystemExit):
            self.drain()
        operation = self.requests[-1][0]
        held = self.store.task(operation)
        self.assertEqual(held["state"], "running")
        self.store = Store(self.path, clock=lambda: self.now)
        self.pilot = self.make_pilot()
        self.now += 121
        self.drain()
        retired = self.store.task(operation)
        self.assertEqual(retired["state"], "uncertain")
        self.assertEqual(retired["result"], held["result"])
        self.assertEqual(self.delivery(operation, kind="TTL_EXPIRATION_REVOKE_FAILED"), "duplicate")
        self.assertEqual(self.delivery(operation, kind="TTL_EXPIRATION_REVOKED"), "reconciled")
        self.assertEqual(self.store.task(operation)["state"], "undelivered")
        self.assertEqual(len(self.requests), 1)
        self.assertEqual(self.sms_attempts, [])

    def test_signed_unsubscribe_reuses_owner_stop(self):
        payload = {
            "agentId": AGENT,
            "senderPhoneNumber": OWNER,
            "eventId": "unsub",
            "eventType": "UNSUBSCRIBE",
        }
        self.assertEqual(self.send_event(payload, key="wrong"), "refused")
        self.assertTrue(self.store.account("owner")["enabled"])
        self.assertEqual(self.incoming("queued", "bye"), "accepted")
        self.grant = replace(self.grant, expires_at=self.now)
        self.assertEqual(self.send_event(payload), "opted-out")
        self.assertEqual(self.send_event(payload), "duplicate")
        self.assertFalse(self.store.account("owner")["enabled"])
        self.assertEqual(self.send_event(payload | {"eventType": "SUBSCRIBE"}), "refused")
        self.drain()
        self.assertFalse(self.requests)
        self.assertFalse(self.sms_attempts)

    def test_erasure_keeps_only_unresolved_rbm_correlation_until_delivery(self):
        self.assertEqual(self.incoming("company", "Company on personal"), "accepted")
        self.drain()
        for operation, _ in self.requests:
            self.assertEqual(self.delivery(operation), "reconciled")
        self.status = None
        self.assertEqual(self.incoming("private", "Could you stay a little while?"), "accepted")
        self.drain()
        operation = self.requests[-1][0]
        message_id = self.channel.provider_message_id(operation)
        self.assertEqual(self.store.task(operation)["state"], "uncertain")
        self.assertEqual(self.delivery(operation, kind="TTL_EXPIRATION_REVOKE_FAILED"), "reconciled")
        erase_company(self.store, "owner", "personal")
        self.assertEqual(self.store.task(operation)["native_message_id"], message_id)
        self.assertEqual(self.delivery(operation), "reconciled")
        erase_company(self.store, "owner", "personal")
        self.assertIsNone(self.store.task(operation)["native_message_id"])
        self.assertNotIn("rcs_revocation_unconfirmed_at", self.store.task(operation)["result"])
        self.assertEqual(self.delivery(operation), "refused")
