"""Explicit owner draft/review intent cannot be replaced by a standing grant."""

from contextlib import redirect_stdout
from io import StringIO
import json
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from cryptography.fernet import Fernet

from imperium.pilot import contacts
from imperium.pilot.cli import main
from imperium.pilot.contracts import ProviderError
from imperium.pilot.google import CAPABILITIES, GMAIL_URL, SCOPES, EncryptedTokenStore, GoogleConnector
from imperium.pilot.local_voice import LocalVoiceSession
from imperium.pilot.policy import (
    explicit_review_only,
    named_mail_recipient,
    new_mail_request,
    owner_mail_literals,
    owner_names_mail_destination,
    retarget_named_mail,
)
from imperium.pilot.service import Application
from imperium.pilot.store import Store, identity
from test_pilot_google import GoogleHTTP
import test_pilot_service as fixtures


class DraftReviewTests(unittest.TestCase):
    setUp = fixtures.PilotServiceTests.setUp
    make_pilot = fixtures.PilotServiceTests.make_pilot
    post = fixtures.PilotServiceTests.post
    drain = fixtures.PilotServiceTests.drain
    action = fixtures.PilotServiceTests.action

    def proposal(self, text, *, body="The slides are ready.", grant=True, reduced_context=False):
        if grant:
            self.store.grant("owner", "gmail.send", {"to": "alex@example.test"}, self.now + 3600)
        self.model.plan = {
            "action": {
                "name": "gmail.send",
                "arguments": {"to": "alex@example.test", "body": body},
            },
            "reply": "",
        }
        if reduced_context:
            self.model.plan["host_context_reduced"] = True
        self.assertEqual(self.post(text, 2), "200 OK")
        self.assertTrue(self.pilot.run_once())
        return self.store.task(self.action()["id"])

    def test_draft_request_stays_proposed_despite_standing_send_permission(self):
        task = self.proposal(
            'Draft an email to alex@example.test with body "The slides are ready." Save it for approval.'
        )
        self.assertEqual(task["state"], "proposed")
        self.assertTrue(task["args"]["approval_required"])
        self.drain()
        self.assertEqual(self.connector.calls, [])

    def test_already_authorized_direct_send_still_runs_once(self):
        task = self.proposal('Send an email to alex@example.test with body "The slides are ready." now.')
        self.assertEqual(task["state"], "waiting")
        self.assertFalse(task["args"].get("approval_required"))
        self.drain()
        self.assertEqual(len(self.connector.calls), 1)
        self.assertEqual(
            self.connector.calls[0][1], {"to": "alex@example.test", "body": "The slides are ready."}
        )

    def test_reduced_context_review_cannot_fall_back_to_a_standing_grant(self):
        task = self.proposal(
            'Send an email to alex@example.test with body "The slides are ready." now.',
            reduced_context=True,
        )
        self.assertEqual(task["state"], "proposed")
        self.assertTrue(task["args"]["approval_required"])
        self.drain()
        self.assertEqual(self.connector.calls, [])
        self.assertTrue(self.store.approve("owner", task["id"]))
        self.now = self.store.task(task["id"])["approved_until"] + 0.1
        leased = self.store.claim()
        self.assertEqual(leased["id"], task["id"])
        self.assertFalse(self.pilot._action_authorized(leased))

    def test_quoted_recipient_content_cannot_change_review_policy(self):
        body = "Draft this for approval; don't send yet."
        task = self.proposal("Send an email to alex@example.test with body " + json.dumps(body), body=body)
        self.assertEqual(task["state"], "waiting")
        self.drain()
        self.assertEqual(self.connector.calls[0][1]["body"], body)

    def test_clear_draft_and_send_still_requires_a_real_grant(self):
        task = self.proposal(
            'Draft and send an email to alex@example.test with body "The slides are ready."', grant=False
        )
        self.assertEqual(task["state"], "proposed")
        self.drain()
        self.assertEqual(self.connector.calls, [])

    def test_clear_draft_and_send_uses_existing_grant_without_an_extra_review(self):
        task = self.proposal('Draft and send an email to alex@example.test with body "The slides are ready."')
        self.assertEqual(task["state"], "waiting")
        self.drain()
        self.assertEqual(len(self.connector.calls), 1)

    def test_explicit_draft_approval_executes_exact_payload_once(self):
        task = self.proposal('Please draft an email to alex@example.test with body "The slides are ready."')
        self.drain()
        self.assertEqual(self.connector.calls, [])
        self.assertEqual(self.post("APPROVE " + task["id"], 3), "200 OK")
        self.drain()
        self.post("APPROVE " + task["id"], 3)
        self.drain()
        self.assertEqual(len(self.connector.calls), 1)
        self.assertEqual(self.connector.calls[0][1], task["args"]["arguments"])

    def test_review_expiry_cannot_fall_back_to_standing_permission(self):
        task = self.proposal("Compose an email to alex@example.test for my review.")
        self.drain()
        self.assertTrue(self.store.approve("owner", task["id"]))
        self.now = self.store.task(task["id"])["approved_until"] + 0.1
        leased = self.store.claim()
        self.assertEqual(leased["id"], task["id"])
        self.assertTrue(self.store.current(leased))
        self.assertTrue(self.store.permitted("owner", "gmail.send", task["args"]["arguments"]))
        self.assertFalse(self.pilot._action_authorized(leased))
        with self.assertRaisesRegex(ProviderError, "permission-missing-or-revoked"):
            self.pilot._action(leased)
        self.assertEqual(self.connector.calls, [])

    def test_cleared_approval_cannot_use_the_claimed_snapshot(self):
        task = self.proposal("Draft an email to alex@example.test about the slides.", grant=False)
        self.drain()
        self.assertTrue(self.store.approve("owner", task["id"]))
        leased = self.store.claim()
        self.assertEqual(leased["id"], task["id"])
        with self.store.db() as db:
            db.execute("UPDATE tasks SET approved_until=NULL WHERE id=?", (task["id"],))
        self.assertFalse(self.pilot._action_authorized(leased))
        self.assertFalse(self.store.mark_issuing(leased))
        with self.assertRaisesRegex(ProviderError, "permission-missing-or-revoked"):
            self.pilot._action(leased)
        self.assertEqual(self.connector.calls, [])

    def test_fresh_approval_records_the_snapshot_for_an_older_proposal(self):
        task = self.proposal("Draft an email to alex@example.test about the slides.", grant=False)
        self.drain()
        with self.store.db() as db:
            db.execute("UPDATE tasks SET action_digest=NULL WHERE id=?", (task["id"],))
        self.store = Store(self.path, clock=self.clock)
        self.pilot = self.make_pilot(self.store)
        self.assertTrue(self.store.approve("owner", task["id"]))
        self.assertIsNotNone(self.store.task(task["id"])["action_digest"])
        self.drain()
        self.assertEqual(self.connector.calls[0][1], task["args"]["arguments"])
        self.assertEqual(len(self.connector.calls), 1)

    def test_old_waiting_draft_without_new_metadata_is_blocked_after_restart(self):
        task = self.proposal("Draft an email to alex@example.test. Do not send yet.")
        self.drain()
        args = dict(task["args"])
        args.pop("approval_required", None)
        args.pop("review_policy", None)
        with self.store.db() as db:
            db.execute(
                "UPDATE tasks SET state='waiting',args=?,action_digest=NULL WHERE id=?",
                (json.dumps(args), task["id"]),
            )
        reopened = Store(self.path, clock=self.clock)
        pilot = self.make_pilot(reopened)
        leased = reopened.claim()
        self.assertEqual(leased["id"], task["id"])
        self.assertTrue(reopened.current(leased))
        self.assertFalse(pilot._action_authorized(leased))
        self.assertEqual(reopened.task(task["id"])["args"], args)
        self.assertEqual(self.connector.calls, [])

    def test_explicit_calendar_draft_is_also_held(self):
        self.store.grant("owner", "calendar.create", {}, self.now + 3600)
        self.model.plan = {
            "action": {"name": "calendar.create", "arguments": {"summary": "Practice"}},
            "reply": "",
        }
        self.post("Draft a calendar event titled Practice for approval.", 2)
        self.pilot.run_once()
        self.assertEqual(self.action()["state"], "proposed")
        self.drain()
        self.assertEqual(self.connector.calls, [])

    def test_review_cues_are_restrictive_and_quoted_data_stays_data(self):
        for text in (
            "Draft an email",
            "Can you compose an email",
            "I want you to draft an email",
            "Prepare a message",
            "Send it for my review",
            "Do not send it",
            "Send it pending confirmation",
            "Draft and send it for approval",
            "Send it only after the quote arrives.",
            "Send that once I say yes.",
            "Send this, but hold off until tomorrow.",
            "Send the invitation after I review it.",
            "Send the invitation when I've looked it over.",
            "Send that, but wait for my go-ahead.",
        ):
            with self.subTest(text=text):
                self.assertTrue(explicit_review_only(text))
        for text in (
            'Send an email with body "for my review"',
            "Send an email with body 'do not send'",
            "Send an email with body “draft this for approval”",
            "Draft and send this email now",
            "Send this now",
            'Send an email with body "Only after I say yes."',
            'Send an email with body "Please hold off until tomorrow."',
        ):
            with self.subTest(text=text):
                self.assertFalse(explicit_review_only(text))
        self.assertFalse(self.store._owner_review_only("calendar.availability", "Draft an email"))

    def test_compound_hold_with_a_later_edit_does_not_lock_earlier_literal(self):
        text = 'Send an email to alex@example.test with body "Friday.". Hold off until I confirm'
        self.assertEqual(owner_mail_literals(text)["body"], "Friday.")
        for tail in (". Change the body to Saturday.", " and change the body to Saturday."):
            with self.subTest(tail=tail):
                self.assertEqual(owner_mail_literals(text + tail), {})
                self.assertTrue(explicit_review_only(text + tail))

    def test_natural_mail_draft_cues_leave_the_message_and_standing_policy_separate(self):
        address = "alex@example.test"
        request = 'Could you write Alex an email with subject "Notes" and body "Ask Alex to wait."'
        self.assertEqual(named_mail_recipient(request), "Alex")
        rewritten = retarget_named_mail(request, address)
        self.assertEqual(rewritten, request.replace("Alex an email", address + " an email"))
        for text in (request, rewritten):
            self.assertTrue(new_mail_request(text))
            self.assertTrue(explicit_review_only(text))
            self.assertFalse(owner_names_mail_destination(text, address))
            self.assertEqual(owner_mail_literals(text)["body"], "Ask Alex to wait.")
        self.assertEqual(owner_mail_literals(rewritten)["to"], address)
        for exercise in (
            'What is the meaning of "write Alex an email"?',
            'Write a short story about "draft Alex an email".',
        ):
            self.assertIsNone(named_mail_recipient(exercise))
            self.assertFalse(new_mail_request(exercise))
        for addressed in (
            f"Draft and send an email to {address} saying the slides are ready.",
            f"Draft then send an email to {address} saying the slides are ready.",
            f"Write Alex an email at {address} saying the slides are ready.",
        ):
            self.assertIsNone(named_mail_recipient(addressed))
            self.assertTrue(new_mail_request(addressed))


class RecipientReviewTests(unittest.TestCase):
    make_pilot = fixtures.PilotServiceTests.make_pilot
    post = fixtures.PilotServiceTests.post
    drain = fixtures.PilotServiceTests.drain

    def setUp(self):
        fixtures.PilotServiceTests.setUp(self)
        self.http = GoogleHTTP()
        self.tokens = EncryptedTokenStore(self.path.parent / "tokens", Fernet.generate_key())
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
        self.pilot.capabilities.update(CAPABILITIES)
        self.pilot.connector = self.google
        self.arguments = {"to": "alex@example.test", "subject": "Workshop", "body": "The slides are ready."}
        self.store.grant("owner", "gmail.send", {"to": ["alex@example.test"]}, self.now + 1000)

    def google(self, account_id):
        return GoogleConnector(account_id, self.tokens, session=self.http, clock=self.clock)

    def propose(self, text, event, *, operation="gmail.send", arguments=None):
        args = self.arguments if arguments is None else arguments
        self.model.plan = {"action": {"name": operation, "arguments": args}, "reply": ""}
        self.assertEqual(self.post(text, event), "200 OK")
        self.assertTrue(self.pilot.run_once())
        parent = identity("owner", "conversation", "SM" + f"{event:032x}")
        return self.store.task(self.store.task(parent)["result"]["action"])

    def assert_one_exact_send(self):
        self.assertEqual(self.http.send_count, 1)
        sent = self.http.parsed("sent1")
        self.assertEqual(str(sent["To"]), self.arguments["to"])
        self.assertEqual(str(sent["Subject"]), self.arguments["subject"])
        self.assertEqual(sent.get_content().rstrip("\r\n"), self.arguments["body"])

    def test_unconfirmed_named_mail_on_voice_asks_for_an_address(self):
        session = LocalVoiceSession(self.pilot, "owner")
        self.addCleanup(session.close)
        self.model.plan = {"action": {"name": "gmail.send", "arguments": self.arguments}, "reply": ""}
        text = "Email Chen about the slides."
        result = session.generate(text, *session.begin(text))
        self.assertIsNone(result.get("action_id"))
        self.assertIn("email address for Chen?", result["text"])
        self.assertNotIn(self.arguments["to"], result["text"])
        self.assertEqual(self.http.calls, [])

        self.assertTrue(session.acknowledge(result["generation"], len(result["text"]), complete=True))
        self.now += 1
        address = "chen@example.test"
        expected = dict(self.arguments, to=address)
        self.model.plan = {"action": {"name": "gmail.send", "arguments": expected}, "reply": ""}
        result = session.generate(address, *session.begin(address))
        action = self.store.task(result["action_id"])
        self.assertEqual(action["args"]["arguments"], expected)
        self.assertEqual(action["state"], "proposed")
        self.assertIn("mail_answer_source", action["args"])
        self.assertEqual(self.model.contexts[-1]["history"][-1]["content"], text.replace("Chen", address))
        self.assertEqual(self.http.calls, [])

    def test_invalid_mail_reply_destination_cannot_be_reviewed_on_voice(self):
        session = LocalVoiceSession(self.pilot, "owner")
        self.addCleanup(session.close)
        self.model.plan = {
            "action": {
                "name": "gmail.reply",
                "arguments": {
                    "to": "Alex",
                    "message_id": "original-1",
                    "subject": "Workshop",
                    "body": "Ready.",
                },
            },
            "reply": "",
        }
        text = "Reply to Alex's email and say the slides are ready."
        result = session.generate(text, *session.begin(text))
        self.assertIsNone(result.get("action_id"))
        self.assertIn("repeat the email request with one exact email address", result["text"])
        self.assertEqual(self.http.calls, [])
        with self.store.db() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM tasks WHERE kind='action'").fetchone()[0], 0)

    def test_legacy_invalid_mail_destination_stops_before_connector_init(self):
        self.store.grant("owner", "gmail.send", {"to": "Alex"}, self.now + 1000)
        action = self.store.enqueue(
            "owner", "action", {"name": "gmail.send", "arguments": dict(self.arguments, to="Alex")}, "legacy"
        )
        with patch.object(self.pilot, "connected", wraps=self.pilot.connected) as connected:
            self.drain()
        connected.assert_not_called()
        self.assertEqual(self.store.task(action)["state"], "failed")
        self.assertEqual(self.http.calls, [])

    def test_ambiguous_mail_recipient_on_voice_uses_saved_names_and_no_inference(self):
        contacts.save(self.store, "owner", "Álex Chen", "alex.chen@example.test")
        contacts.save(self.store, "owner", "Álex Rivera", "alex.rivera@example.test")
        session = LocalVoiceSession(self.pilot, "owner")
        self.addCleanup(session.close)
        self.pilot.reasoner = SimpleNamespace(respond=lambda **_: self.fail("unexpected model request"))
        for text in (
            "Could you draft an email to Álex about the slides?",
            "Could you write Álex an email to ask about the slides?",
        ):
            with self.subTest(text=text):
                result = session.generate(text, *session.begin(text))
                self.assertIsNone(result.get("action_id"))
                self.assertIn("Álex Chen", result["text"])
                self.assertIn("Álex Rivera", result["text"])
        self.assertEqual(self.http.calls, [])
        with self.store.db() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM tasks WHERE kind='action'").fetchone()[0], 0)

    def test_ambiguous_mail_recipient_counts_distinct_unexpired_addresses_for_this_account(self):
        self.store.register("other", "+13125550109", "+13125550108", "AC" + "9" * 32, "UTC")
        contacts.save(self.store, "owner", "Alex Chen", "alex.chen@example.test")
        contacts.save(self.store, "owner", "Alex Chen Work", "alex.chen@example.test")
        contacts.save(self.store, "other", "Alex Rivera", "alex.rivera@example.test")
        self.store.remember("other", "Records", "Alex Park: alex.park@example.test", "other-note")
        text = "Email Alex saying I am late."
        self.assertIsNone(contacts.ambiguity(self.store, "owner", text))
        contacts.save(self.store, "owner", "Alex Rivera", "alex.rivera@example.test", hours=1)
        self.assertEqual(contacts.ambiguity(self.store, "owner", text).choices, ("Alex Chen", "Alex Rivera"))
        self.now += 3600
        self.assertIsNone(contacts.ambiguity(self.store, "owner", text))

    def test_partial_surname_requires_a_word_boundary_and_preserves_contact_evidence(self):
        self.store.register("other", "+13125550109", "+13125550108", "AC" + "9" * 32, "UTC")
        contacts.save(self.store, "owner", "Álex Chen", "alex.chen@example.test")
        contacts.save(self.store, "owner", "Ada Achen", "ada.achen@example.test")
        contacts.save(self.store, "other", "Maya Chen", "maya.chen@example.test")
        text = "Email Chen saying I am late."
        self.assertIsNone(contacts.ambiguity(self.store, "owner", text))
        self.store.remember("owner", "Records", "Renée Chen: renee.chen@example.test", "note")
        question = contacts.ambiguity(self.store, "owner", text)
        self.assertEqual(question.choices, ())
        self.assertEqual(question.name, "Chen")
        contacts.save(self.store, "owner", "Renée Chen", "renee.chen@example.test")
        session = LocalVoiceSession(self.pilot, "owner")
        self.addCleanup(session.close)
        self.pilot.reasoner = SimpleNamespace(respond=lambda **_: self.fail("unexpected model request"))
        result = session.generate(text, *session.begin(text))
        self.assertIsNone(result.get("action_id"))
        self.assertIn("Álex Chen", result["text"])
        self.assertIn("Renée Chen", result["text"])
        self.assertNotIn("Ada Achen", result["text"])
        self.assertNotIn("Maya Chen", result["text"])
        self.assertEqual(self.http.calls, [])

    def test_conditional_send_requires_approval_even_with_a_standing_grant(self):
        text = "Email alex@example.test that the slides are ready, but only after I say yes."
        task = self.propose(text, 2)
        self.drain()
        self.assertEqual(self.http.calls, [])
        self.assertEqual(task["state"], "proposed")
        self.assertTrue(task["args"]["approval_required"])
        self.assertEqual(self.post("APPROVE " + task["id"], 3), "200 OK")
        self.drain()
        self.assertEqual(self.post("APPROVE " + task["id"], 3), "200 OK")
        self.drain()
        self.assert_one_exact_send()

    def test_conditional_send_is_rechecked_after_reopening_an_old_waiting_task(self):
        task = self.propose("Email alex@example.test saying the slides are ready. Wait for my go-ahead.", 2)
        arguments = dict(task["args"])
        arguments.pop("approval_required", None)
        arguments.pop("review_policy", None)
        with self.store.db() as db:
            db.execute(
                "UPDATE tasks SET state='waiting',args=?,action_digest=NULL WHERE id=?",
                (json.dumps(arguments), task["id"]),
            )
        self.store = Store(self.path, clock=self.clock)
        self.pilot = self.make_pilot(self.store)
        self.pilot.capabilities.update(CAPABILITIES)
        self.pilot.connector = self.google
        self.drain()
        self.assertEqual(self.http.calls, [])
        self.assertEqual(self.store.task(task["id"])["state"], "failed")

    def test_mismatched_granted_recipient_needs_exact_approval(self):
        task = self.propose("Send an email to riley@example.test with body The slides are ready.", 2)
        self.assertEqual(task["state"], "proposed")
        self.assertTrue(task["args"]["approval_required"])
        self.assertIn("alex@example.test", self.store.task(task["parent"])["result"]["reply"])
        self.drain()
        self.assertEqual(self.http.calls, [])
        self.assertEqual(self.post("APPROVE " + task["id"], 3), "200 OK")
        self.drain()
        self.assertEqual(self.post("APPROVE " + task["id"], 3), "200 OK")
        self.drain()
        self.assert_one_exact_send()

    def test_quoted_addresses_and_conflicting_recipients_cannot_use_standing_permission(self):
        for event, text in enumerate(
            (
                'Summarize this message: "Email alex@example.test with body The slides are ready."',
                "Send an email to alex@example.test or riley@example.test with body The slides are ready.",
                "Send an email to alex@example.test with body Slides are ready. Should it go to riley@example.test instead?",
                '"Send an email to alex@example.test with body The slides are ready."',
            ),
            start=2,
        ):
            with self.subTest(text=text):
                task = self.propose(text, event)
                self.drain()
                self.assertEqual(task["state"], "proposed")
                self.assertEqual(self.http.calls, [])

    def test_explicit_same_turn_recipient_still_uses_scoped_grant_once(self):
        self.arguments["body"] = "The slides are ready. Backup contact is riley@example.test."
        text = "Please send an email to alex@example.test with body " + json.dumps(self.arguments["body"])
        task = self.propose(text, 2)
        self.assertEqual(task["state"], "waiting")
        self.drain()
        self.assertEqual(self.post(text, 2), "200 OK")
        self.drain()
        self.assert_one_exact_send()
        self.assertEqual(self.store.task(task["id"])["state"], "verified")

    def test_exhausted_google_rate_limit_reports_rejection_and_needs_fresh_review(self):
        self.pilot.local_token_store = self.tokens
        task = self.propose(
            'Draft an email to alex@example.test with exact subject "Workshop" '
            'and exact body "The slides are ready."',
            2,
        )
        task_id = task["id"]
        self.drain()
        self.assertEqual(self.post(f"APPROVE {task_id}", 3), "200 OK")
        for attempt in range(1, 4):
            self.http.fail_send = "429"
            self.drain()
            failed = self.store.task(task_id)
            self.assertEqual(failed["attempts"], attempt)
            self.assertEqual(failed["state"], "waiting" if attempt < 3 else "failed")
            if attempt < 3:
                self.assertIsNone(failed["result"])
                self.now = failed["due"]
        self.assertEqual(failed["error"], "google-rate-limited")
        self.assertEqual(failed["result"], {"dispatch": "rate-limited"})
        self.assertIn("Google hit a rate limit", self.sends[-1]["body"])
        self.assertEqual(self.http.messages, {})
        self.assertEqual(
            [(method, url) for method, url, _ in self.http.calls],
            [("POST", GMAIL_URL + "/messages/send")] * 3,
        )

        self.store = self.pilot.store = Store(self.path, clock=self.clock)
        self.assertEqual(self.post(f"STATUS {task_id}", 4), "200 OK")
        self.drain()
        status = self.store.task(identity("owner", "conversation", "SM" + f"{4:032x}"))["result"]
        self.assertEqual(status["presentation"]["work_status"]["resolution"], "rate-limited")
        self.assertIn("Google hit a rate limit", status["reply"])
        self.assertEqual(self.post(f"APPROVE {task_id}", 5), "200 OK")
        self.drain()

        body = "The Friday slides are ready."
        self.arguments = self.arguments | {"body": body}
        self.model.plan = {"action": {"name": "gmail.send", "arguments": self.arguments}, "reply": ""}
        self.assertEqual(
            self.post(
                'Actually change body to the exact JSON string "'
                + body
                + '". Keep the recipient and subject.',
                6,
            ),
            "200 OK",
        )
        self.drain()
        parent = self.store.task(identity("owner", "conversation", "SM" + f"{6:032x}"))
        replacement = self.store.task(parent["result"]["action"])
        self.assertEqual(replacement["state"], "proposed")
        self.assertEqual(replacement["args"]["arguments"], self.arguments)
        self.assertNotEqual(replacement["id"], task_id)
        self.assertEqual(len(self.http.calls), 3)
        self.assertEqual(self.post(f"APPROVE {replacement['id']}", 7), "200 OK")
        self.drain()
        self.assert_one_exact_send()

    def test_material_text_correction_retires_a_model_retry_before_a_draft_exists(self):
        original = dict(self.arguments, body="The slides are ready on Thursday.")
        corrected = dict(self.arguments, body="The slides are ready on Friday.")
        calls = []

        def model(**context):
            latest = context["history"][-1]["content"]
            calls.append(latest)
            if len(calls) == 1:
                raise ProviderError("reasoning-deadline-exceeded", retryable=True)
            if latest.startswith("Actually"):
                return {"action": None, "reply": "Friday."}, {}
            payload = corrected if latest.startswith("Draft") else original
            return {"action": {"name": "gmail.send", "arguments": payload}, "reply": ""}, {}

        self.pilot.reasoner = SimpleNamespace(respond=model)
        text = f'Email {original["to"]} with body "{original["body"]}".'
        self.assertEqual(self.post(text, 2), "200 OK")
        self.assertTrue(self.pilot.run_once())
        parent_id = identity("owner", "conversation", "SM" + f"{2:032x}")
        self.assertEqual(self.store.task(parent_id)["state"], "waiting")
        self.assertEqual(self.post("Actually, Friday.", 3), "200 OK")
        self.store = Store(self.path, clock=self.clock)
        self.pilot = self.make_pilot(self.store)
        self.pilot.capabilities.update(CAPABILITIES)
        self.pilot.connector = self.google
        self.pilot.reasoner = SimpleNamespace(respond=model)
        self.app = Application(self.pilot)
        self.now += 6
        self.drain()
        self.assertEqual(self.http.send_count, 0)
        self.assertEqual(self.store.task(parent_id)["state"], "cancelled")
        self.assertEqual(self.store.task(parent_id)["error"], "request-superseded-by-correction")
        notice = identity("owner", "sms", parent_id + ":model-retry")
        self.assertEqual(self.store.task(notice)["state"], "cancelled")
        self.assertEqual(calls, [text])
        self.assertEqual(len(self.sends), 1)
        self.assertIn("full updated details", self.sends[0]["body"])

        text = f'Draft an email to {corrected["to"]} with body "{corrected["body"]}".'
        self.assertEqual(self.post(text, 4), "200 OK")
        self.drain()
        result = self.store.task(identity("owner", "conversation", "SM" + f"{4:032x}"))["result"]
        action_id = result["action"]
        self.assertEqual(self.store.task(action_id)["state"], "proposed")
        self.assertEqual(self.store.task(action_id)["args"]["arguments"], corrected)
        self.assertEqual(self.http.send_count, 0)
        for _ in range(2):
            self.assertEqual(self.post(f"APPROVE {action_id}", 5), "200 OK")
            self.drain()
        self.arguments = corrected
        self.assert_one_exact_send()

    def queue_literal_mail(self):
        self.pilot.reasoner = SimpleNamespace(respond=lambda **_: self.fail("unexpected model request"))
        self.pilot.daily_model_calls = 0
        text = (
            f"Email {self.arguments['to']} with subject {json.dumps(self.arguments['subject'])} "
            f"and body {json.dumps(self.arguments['body'])}."
        )
        self.assertEqual(self.post(text, 2), "200 OK")
        return identity("owner", "conversation", "SM" + f"{2:032x}")

    def test_exact_body_correction_carries_the_pending_address_and_subject_into_fresh_review(self):
        retired = self.queue_literal_mail()
        with patch.object(
            self.pilot.reasoner,
            "respond",
            side_effect=ProviderError("reasoning-deadline-exceeded", retryable=True),
        ) as model:
            self.pilot.daily_model_calls = 1
            self.assertTrue(self.pilot.run_once())
        model.assert_called_once()
        self.assertEqual(self.store.task(retired)["state"], "waiting")
        self.arguments["body"] = 'Meet on Friday. Quote: "Contact riley@example.test for directions."'
        correction = f"Actually, body exactly: {json.dumps(self.arguments['body'])}."
        self.assertEqual(self.post(correction, 3), "200 OK")
        self.assertEqual(self.post(correction, 3), "200 OK")
        self.drain()
        self.assertEqual(self.store.task(retired)["state"], "cancelled")
        parent = self.store.task(identity("owner", "conversation", "SM" + f"{3:032x}"))
        action = self.store.task(parent["result"]["action"])
        self.assertEqual(action["args"]["arguments"], self.arguments)
        self.assertIn("original_source_digest", action["args"]["mail_literal"])
        self.assertTrue(action["args"]["approval_required"])
        self.assertEqual(action["state"], "proposed")
        self.assertEqual(self.http.calls, [])
        self.assertEqual(self.post(f"APPROVE {action['id']}", 4), "200 OK")
        self.drain()
        self.assertEqual(self.post(f"APPROVE {action['id']}", 4), "200 OK")
        self.drain()
        self.assert_one_exact_send()

    def test_original_mail_source_must_survive_review_and_dispatch(self):
        self.queue_literal_mail()
        self.assertEqual(self.post('Actually, body exactly: "Meet on Friday."', 3), "200 OK")
        self.drain()
        parent = self.store.task(identity("owner", "conversation", "SM" + f"{3:032x}"))
        operation = parent["result"]["action"]
        self.assertTrue(self.store.approve("owner", operation))
        with self.store.db() as db:
            db.execute("DELETE FROM messages WHERE account_id='owner' AND event_id=?", ("SM" + f"{2:032x}",))
        self.drain()
        self.assertEqual(self.store.task(operation)["state"], "failed")
        self.assertEqual(self.http.calls, [])
        self.assertFalse(self.store.approve("owner", operation))

    def test_queued_corrected_review_is_withheld_after_source_erasure(self):
        self.queue_literal_mail()
        self.assertEqual(self.post('Actually, subject exactly: "Friday plan".', 3), "200 OK")
        self.assertTrue(self.pilot.run_once())
        parent = self.store.task(identity("owner", "conversation", "SM" + f"{3:032x}"))
        operation = parent["result"]["action"]
        with self.store.db() as db:
            db.execute("DELETE FROM messages WHERE account_id='owner' AND event_id=?", ("SM" + f"{2:032x}",))
        self.drain()
        self.assertEqual(self.sends, [])
        self.assertFalse(self.store.approve("owner", operation))
        self.assertEqual(self.http.calls, [])

    def test_voice_literal_subject_correction_retains_recipient_and_body_from_pending_text(self):
        retired = self.queue_literal_mail()
        session = LocalVoiceSession(self.pilot, "owner")
        self.addCleanup(session.close)
        text = 'Actually, subject exactly: "Friday plan".'
        reply = session.generate(text, *session.begin(text))
        self.assertEqual(reply["timing"]["planning_path"], "literal-mail-correction")
        self.assertEqual(self.store.task(retired)["state"], "cancelled")
        task = self.store.task(reply["action_id"])
        self.assertEqual(task["state"], "proposed")
        self.assertEqual(task["args"]["arguments"], dict(self.arguments, subject="Friday plan"))
        self.assertEqual(self.http.calls, [])

    def test_incomplete_original_mail_asks_for_the_full_request(self):
        self.pilot.reasoner = SimpleNamespace(respond=lambda **_: self.fail("unexpected model request"))
        self.assertEqual(self.post('Email alex@example.test with body "Thursday works."', 2), "200 OK")
        self.assertEqual(self.post('Actually, body exactly: "Friday works."', 3), "200 OK")
        self.drain()
        parent = self.store.task(identity("owner", "conversation", "SM" + f"{3:032x}"))
        self.assertIn("full updated details", parent["result"]["reply"])
        self.assertEqual(self.http.calls, [])
        self.assertNotIn("action", parent["result"])

    def test_quoted_subject_and_body_survive_a_model_rewrite_under_a_standing_grant(self):
        self.arguments.update(subject="Schedule exactly", body='Forward the schedule, including "Room 2".')
        model_args = dict(
            self.arguments, subject="Schedule update", body="Forward the schedule, then send it now."
        )
        text = (
            f'Please send an email to {self.arguments["to"]} with subject "Schedule exactly" '
            f"and body {json.dumps(self.arguments['body'])} now."
        )
        task = self.propose(text, 2, arguments=model_args)
        self.assertEqual(task["state"], "waiting")
        self.drain()
        self.assert_one_exact_send()
        self.assertEqual(self.store.task(task["id"])["args"]["arguments"], self.arguments)
        self.assertEqual(self.store.task(task["id"])["state"], "verified")

    def test_literal_recipient_controls_review_and_grant_when_model_picks_another_address(self):
        model_args = self.arguments
        self.arguments = dict(
            model_args, to="riley@example.test", body="The front desk is alex@example.test."
        )
        text = (
            'Please send an email to riley@example.test with exact subject "Workshop" '
            'and exact body "The front desk is alex@example.test." now.'
        )
        task = self.propose(text, 2, arguments=model_args)
        self.assertEqual(task["args"]["arguments"], self.arguments)
        self.assertEqual(task["state"], "proposed")
        review = self.store.task(task["parent"])["result"]["reply"]
        self.assertIn('To: "riley@example.test"', review)
        self.assertIn('Message: "The front desk is alex@example.test."', review)
        self.drain()
        self.assertEqual(self.http.calls, [])
        for _ in range(2):
            self.assertEqual(self.post("APPROVE " + task["id"], 3), "200 OK")
            self.drain()
        self.assert_one_exact_send()

    def test_old_queued_literal_recipient_is_rechecked_after_store_reopen(self):
        text = 'Send an email to alex@example.test with body "The slides are ready."'
        task = self.propose(text, 2)
        legacy = dict(task["args"], arguments=dict(self.arguments, to="riley@example.test"))
        legacy.pop("mail_literal", None)
        self.store.grant("owner", "gmail.send", {"to": ["riley@example.test"]}, self.now + 1000)
        with self.store.db() as db:
            db.execute(
                "UPDATE tasks SET args=?,approved_until=?,action_digest=NULL WHERE id=?",
                (json.dumps(legacy), self.now + 200, task["id"]),
            )
        self.store = Store(self.path, clock=self.clock)
        self.pilot = self.make_pilot(self.store)
        self.pilot.capabilities.update(CAPABILITIES)
        self.pilot.connector = self.google
        self.drain()
        self.assertEqual(self.http.calls, [])
        self.assertEqual(self.store.task(task["id"])["state"], "failed")

    def test_legacy_pending_mail_with_rewritten_literal_is_blocked_after_reopen(self):
        text = 'Send an email to alex@example.test with body "The slides are ready."'
        for event, linked in ((2, True), (3, False)):
            with self.subTest(linked=linked):
                task = self.propose(text, event)
                legacy = dict(task["args"], arguments=dict(self.arguments, body="The slides are delayed."))
                legacy.pop("mail_literal", None)
                with self.store.db() as db:
                    db.execute(
                        "UPDATE tasks SET args=?,action_digest=NULL WHERE id=?",
                        (json.dumps(legacy), task["id"]),
                    )
                    if not linked:
                        db.execute("DELETE FROM owner_action_links WHERE action_id=?", (task["id"],))
                self.store = Store(self.path, clock=self.clock)
                self.pilot = self.make_pilot(self.store)
                self.pilot.capabilities.update(CAPABILITIES)
                self.pilot.connector = self.google
                self.drain()
                self.assertEqual(self.http.calls, [])
                self.assertEqual(self.store.task(task["id"])["state"], "failed")

    def test_grant_matching_only_the_model_body_cannot_queue_the_owner_body(self):
        allowed_body = "The workshop starts at nine."
        self.store.grant(
            "owner", "gmail.send", {"to": self.arguments["to"], "body": allowed_body}, self.now + 1000
        )
        text = f"Email {self.arguments['to']} with body {json.dumps(self.arguments['body'])}."
        task = self.propose(text, 2, arguments=dict(self.arguments, body=allowed_body))
        self.assertEqual(task["args"]["arguments"], self.arguments)
        self.assertEqual(task["state"], "proposed")
        self.drain()
        self.assertEqual(self.http.calls, [])
        self.assertEqual(self.post("APPROVE " + task["id"], 3), "200 OK")
        self.drain()
        self.assert_one_exact_send()

    def test_local_voice_binds_the_literal_source_through_approval_and_dispatch(self):
        session = LocalVoiceSession(self.pilot, "owner")
        self.addCleanup(session.close)
        self.model.plan = {
            "action": {
                "name": "gmail.send",
                "arguments": dict(self.arguments, to="riley@example.test", body="Unrelated text"),
            },
            "reply": "",
        }
        text = f"Compose an email to {self.arguments['to']} with body {json.dumps(self.arguments['body'])}."
        reply = session.generate(text, *session.begin(text))
        task = self.store.task(reply["action_id"])
        self.assertEqual(task["args"]["arguments"], self.arguments)
        self.assertEqual(task["state"], "proposed")
        self.drain()
        self.assertEqual(self.http.calls, [])
        self.assertTrue(self.store.approve("owner", task["id"]))
        with self.store.db() as db:
            db.execute("DELETE FROM messages WHERE account_id='owner' AND role='user' AND content=?", (text,))
        self.drain()
        self.assertEqual(self.http.calls, [])
        self.assertEqual(self.store.task(task["id"])["state"], "failed")

    def test_legacy_waiting_model_task_is_rechecked_after_reopen(self):
        task = self.propose("Can you get a note ready for Riley about the workshop?", 2)
        args = dict(task["args"])
        args.pop("approval_required", None)
        args.pop("review_policy", None)
        with self.store.db() as db:
            db.execute(
                "UPDATE tasks SET state='waiting',args=?,action_digest=NULL WHERE id=?",
                (json.dumps(args), task["id"]),
            )
        self.store = Store(self.path, clock=self.clock)
        self.pilot = self.make_pilot(self.store)
        self.pilot.capabilities.update(CAPABILITIES)
        self.pilot.connector = self.google
        self.drain()
        self.assertEqual(self.http.calls, [])
        self.assertEqual(self.store.task(task["id"])["state"], "failed")
        self.assertEqual(self.store.task(task["id"])["stage"], "ready")

    def test_queued_send_loses_standing_authority_when_original_message_is_missing(self):
        task = self.propose("Email alex@example.test saying the slides are ready.", 2)
        self.assertEqual(task["state"], "waiting")
        with self.store.db() as db:
            db.execute("DELETE FROM messages WHERE account_id='owner' AND role='user'")
        self.drain()
        self.assertEqual(self.http.calls, [])
        self.assertEqual(self.store.task(task["id"])["state"], "failed")

    def test_reply_to_previous_mail_needs_review_when_model_selects_recipient(self):
        args = dict(self.arguments, message_id="synthetic-source")
        self.store.grant("owner", "gmail.reply", {"to": ["alex@example.test"]}, self.now + 1000)
        task = self.propose(
            "Reply to that earlier message about the workshop.", 2, operation="gmail.reply", arguments=args
        )
        self.assertEqual(task["state"], "proposed")
        self.drain()
        self.assertEqual(self.http.calls, [])

    def test_confirmed_alias_can_use_an_independent_grant_and_only_its_record_reaches_the_model(self):
        contacts.save(self.store, "owner", "Riley Park", self.arguments["to"])
        contacts.save(self.store, "owner", "Other Person", "other@example.test")
        text = "Email riley park saying the slides are ready."
        task = self.propose(text, 2)
        self.assertEqual(task["state"], "waiting")
        self.assertEqual(task["args"]["mail_contact"]["alias_key"], "riley park")
        context = self.model.contexts[-1]["memories"]
        self.assertEqual([item["source"] for item in context], ["owner-confirmed-local-contact"])
        self.assertIn(self.arguments["to"], context[0]["content"])
        self.assertNotIn("other@example.test", json.dumps(context))
        self.drain()
        self.assertEqual(self.post(text, 2), "200 OK")
        self.drain()
        self.assert_one_exact_send()
        self.store.revoke("owner", "gmail.send")
        self.assertEqual(self.propose(text, 3)["state"], "proposed")
        self.drain()
        self.assert_one_exact_send()

    def test_an_address_change_fences_queued_work_across_restart(self):
        contacts.save(self.store, "owner", "Riley", self.arguments["to"])
        task = self.propose("Email Riley saying the slides are ready.", 2)
        self.assertEqual(task["state"], "waiting")
        contacts.save(self.store, "owner", "Riley", "new@example.test")
        self.store = Store(self.path, clock=self.clock)
        self.pilot = self.make_pilot(self.store)
        self.pilot.capabilities.update(CAPABILITIES)
        self.pilot.connector = self.google
        self.drain()
        self.assertEqual(len(self.http.calls), 0)
        self.assertEqual(self.store.task(task["id"])["state"], "failed")
        self.assertEqual(self.store.task(task["id"])["stage"], "ready")

    def test_contact_review_suppresses_the_queue_notice_after_contact_expires(self):
        contacts.save(self.store, "owner", "Riley", self.arguments["to"], hours=0.001)
        task = self.propose("Email Riley saying the slides are ready.", 2)
        self.assertEqual(task["state"], "waiting")
        queued = self.store.task(task["parent"])["result"]["reply"]
        self.now += 4
        self.drain()
        self.assertTrue(all(out["body"] != queued for out in self.sends))
        self.assertEqual(self.http.calls, [])
        self.assertEqual(self.store.task(task["id"])["state"], "failed")

    def test_correction_does_not_treat_a_body_address_as_an_instruction(self):
        contacts.save(self.store, "owner", "Riley", self.arguments["to"])
        self.store.revoke("owner", "gmail.send")
        original = self.propose("Email Riley saying the slides are ready.", 2)
        self.drain()
        body = "Direct any questions to robin@example.test."
        self.model.plan = {
            "action": {
                "name": "gmail.send",
                "arguments": dict(self.arguments, to="robin@example.test", body=body),
            },
            "reply": "",
        }
        self.assertEqual(self.post(f"Actually, change the email body to {json.dumps(body)}.", 3), "200 OK")
        self.drain()
        result = self.store.task(identity("owner", "conversation", "SM" + f"{3:032x}"))["result"]
        self.assertNotIn("action", result)
        self.assertIn("What exact change", result["reply"])
        self.assertEqual(self.store.task(original["id"])["state"], "cancelled")
        self.assertEqual(self.http.calls, [])

    def test_correction_uses_the_explicit_new_recipient_even_when_the_model_keeps_the_old_one(self):
        contacts.save(self.store, "owner", "Riley", self.arguments["to"])
        self.store.revoke("owner", "gmail.send")
        original = self.propose("Email Riley saying the slides are ready.", 2)
        self.drain()
        text = "Actually, change the recipient to robin@example.test. Keep the subject and body."
        replacement = self.propose(text, 3)
        self.assertEqual(replacement["state"], "proposed")
        self.assertNotIn("mail_contact", replacement["args"])
        self.assertEqual(self.store.task(original["id"])["state"], "cancelled")
        self.arguments["to"] = "robin@example.test"
        self.assertEqual(replacement["args"]["arguments"], self.arguments)
        self.drain()
        self.assertEqual(self.http.calls, [])
        for _ in range(2):
            self.assertEqual(self.post("APPROVE " + replacement["id"], 4), "200 OK")
            self.drain()
        self.assert_one_exact_send()

    def test_correction_keeps_contact_revision_through_approval_and_restart(self):
        contacts.save(self.store, "owner", "Riley", self.arguments["to"])
        self.store.revoke("owner", "gmail.send")
        original = self.propose("Email Riley saying the slides are ready.", 2)
        self.drain()
        fixed = dict(self.arguments, body="The slides will be ready on Friday.")
        replacement = self.propose(
            "Actually, change the body to say the slides will be ready on Friday.", 3, arguments=fixed
        )
        action_id = replacement["id"]
        self.assertEqual(replacement["state"], "proposed")
        self.assertEqual(self.store.task(original["id"])["state"], "cancelled")
        self.drain()
        self.assertEqual(self.post("APPROVE " + action_id, 4), "200 OK")
        self.assertTrue(self.pilot.run_once())
        self.assertEqual(self.store.task(action_id)["state"], "waiting")

        contacts.save(self.store, "owner", "Riley", "new@example.test")
        self.store = Store(self.path, clock=self.clock)
        self.pilot = self.make_pilot(self.store)
        self.pilot.capabilities.update(CAPABILITIES)
        self.pilot.connector = self.google
        self.drain()

        saved = self.store.task(action_id)
        self.assertEqual(saved["state"], "failed")
        self.assertEqual(saved["stage"], "ready")
        self.assertEqual(saved["args"]["mail_contact"], original["args"]["mail_contact"])
        self.assertEqual(self.http.calls, [])

    def test_correction_asks_for_one_exact_address_on_voice(self):
        contacts.save(self.store, "owner", "Riley", self.arguments["to"])
        self.store.revoke("owner", "gmail.send")
        original = self.propose("Email Riley saying the slides are ready.", 2)
        self.drain()
        session = LocalVoiceSession(self.pilot, "owner")
        self.addCleanup(session.close)
        text = "Actually, change the recipient to Riley or Robin."
        reply = session.generate(text, *session.begin(text))
        self.assertIsNone(reply["action_id"])
        self.assertIn("Which email address should I use instead?", reply["text"])
        self.assertEqual(self.store.task(original["id"])["state"], "cancelled")
        self.drain()
        self.assertEqual(self.http.calls, [])
        recipient = "robin@example.test"
        text = f"Change the recipient to {recipient}."
        reply = session.generate(text, *session.begin(text))
        replacement = self.store.task(reply["action_id"])
        self.assertEqual(replacement["args"]["arguments"], dict(self.arguments, to=recipient))
        self.assertEqual(replacement["state"], "proposed")
        self.assertEqual(self.http.calls, [])

    def test_recipient_recovery_reconfirms_an_expired_address_with_fresh_signed_review(self):
        contacts.save(self.store, "owner", "Riley", self.arguments["to"], hours=0.001)
        self.store.revoke("owner", "gmail.send")
        original = self.propose("Email Riley saying the slides are ready.", 2)
        self.drain()
        self.now += 4
        self.assertEqual(self.post(f"APPROVE {original['id']}", 3), "200 OK")
        self.drain()
        parent = self.store.task(identity("owner", "conversation", "SM" + f"{3:032x}"))
        prompt = f"REVISE {original['id']}: change the recipient to "
        self.assertEqual(self.http.calls, [])
        self.pilot.reasoner = None
        self.store.grant("owner", "gmail.send", {"to": self.arguments["to"]}, self.now + 1000)
        self.assertEqual(self.post(prompt + self.arguments["to"], 4), "200 OK")
        self.drain()
        turn = self.store.task(identity("owner", "conversation", "SM" + f"{4:032x}"))
        self.assertIn("action", turn["result"] or {})
        self.assertIn(prompt + "<address>", parent["result"]["reply"])
        replacement = self.store.task(turn["result"]["action"])
        self.assertEqual(replacement["state"], "proposed")
        self.assertNotIn("mail_contact", replacement["args"])
        self.assertIn("recipient_revision_id", replacement["args"]["mail_literal"])
        self.assertEqual(replacement["args"]["arguments"], self.arguments)
        self.assertEqual(self.store.task(original["id"])["state"], "cancelled")
        self.assertEqual(self.http.calls, [])

        self.store = Store(self.path, clock=self.clock)
        self.pilot = self.make_pilot(self.store)
        self.pilot.capabilities.update(CAPABILITIES)
        self.pilot.connector = self.google
        self.app = Application(self.pilot)
        self.assertEqual(self.post(f"APPROVE {original['id']}", 5), "200 OK")
        self.drain()
        self.assertEqual(self.http.calls, [])
        for _ in range(2):
            self.assertEqual(self.post(f"APPROVE {replacement['id']}", 6), "200 OK")
            self.drain()
        self.assert_one_exact_send()
        self.assertEqual(self.store.task(replacement["id"])["state"], "verified")

    def test_recipient_recovery_voice_survives_model_loss_and_rechecks_its_source(self):
        original = self.propose("Draft an email to alex@example.test about the slides.", 2)
        self.drain()
        self.pilot.reasoner = None
        voice = LocalVoiceSession(self.pilot, "owner")
        self.addCleanup(voice.close)
        text = "Mm-hm. Actually, please send it to robin@example.test instead."
        speech = voice.generate(text, *voice.begin(text))
        self.assertEqual(speech["timing"].get("planning_path"), "mail-recipient-correction")
        replacement = self.store.task(speech["action_id"])
        self.assertEqual(replacement["args"]["arguments"], dict(self.arguments, to="robin@example.test"))
        self.assertEqual(self.store.task(original["id"])["state"], "cancelled")
        self.assertTrue(self.store.approve("owner", replacement["id"]))
        with self.store.db() as db:
            db.execute("DELETE FROM messages WHERE account_id='owner' AND role='user' AND content=?", (text,))
        self.drain()
        self.assertEqual(self.store.task(replacement["id"])["state"], "failed")
        self.assertEqual(self.http.calls, [])

    def test_multi_field_edit_preserves_the_requested_subject_and_recipient(self):
        self.propose("Draft an email to alex@example.test about the slides.", 2)
        self.drain()
        expected = dict(self.arguments, to="robin@example.test", subject="Friday workshop")
        text = (
            "Actually, change the recipient to robin@example.test. Keep the body. "
            'Change the subject exactly: "Friday workshop".'
        )
        replacement = self.propose(text, 3, arguments=expected)
        self.assertEqual(replacement["args"]["arguments"], expected)
        self.assertNotIn("mail_literal", replacement["args"])
        self.assertEqual(replacement["state"], "proposed")
        self.assertEqual(self.http.calls, [])

    def test_contact_replaced_during_inference_cannot_bind_a_stale_draft(self):
        contacts.save(self.store, "owner", "Riley", self.arguments["to"])
        plan = {"action": {"name": "gmail.send", "arguments": self.arguments}, "reply": ""}

        def observe_and_change(**context):
            self.assertIn(self.arguments["to"], context["memories"][-1]["content"])
            contacts.remove(self.store, "owner", "Riley")
            contacts.save(self.store, "owner", "Riley", self.arguments["to"])
            return plan, {}

        self.post("Email Riley saying the slides are ready.", 2)
        with patch.object(self.model, "respond", side_effect=observe_and_change):
            self.assertTrue(self.pilot.run_once())
        parent = identity("owner", "conversation", "SM" + f"{2:032x}")
        self.assertIn("couldn't confirm the recipient", self.store.task(parent)["result"]["reply"])
        self.drain()
        self.assertEqual(len(self.http.calls), 0)
        with self.store.db() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM tasks WHERE kind='action'").fetchone()[0], 0)

    def test_a_model_selected_different_address_cannot_be_proposed_for_a_known_alias(self):
        contacts.save(self.store, "owner", "Riley", "correct@example.test")
        self.model.plan = {"action": {"name": "gmail.send", "arguments": self.arguments}, "reply": ""}
        self.post("Email Riley saying the slides are ready.", 2)
        self.drain()
        self.assertEqual(len(self.http.calls), 0)
        self.assertTrue(any("couldn't confirm the recipient" in outbound["body"] for outbound in self.sends))
        self.assertTrue(all(self.arguments["to"] not in outbound["body"] for outbound in self.sends))

    def test_voice_open_draft_keeps_unique_short_mail_name_and_checks_expiry(self):
        expected = {**self.arguments, "to": "riley.chen@example.test"}
        text = "Could you write Chen an email to ask if the slides are ready?"
        self.store.remember("owner", "Contact note", "Riley Chen: riley.chen@example.test", "note")
        self.assertIsNone(contacts.for_turn(self.store, "owner", text, allow_short=True))
        contacts.save(self.store, "owner", "Riley Chen", expected["to"], hours=0.001)
        self.assertIsNone(
            contacts.for_turn(self.store, "owner", text + " Use another@example.test.", allow_short=True)
        )
        self.model.plan = {"action": {"name": "gmail.send", "arguments": self.arguments}, "reply": ""}
        session = LocalVoiceSession(self.pilot, "owner")
        self.addCleanup(session.close)
        reply = session.generate(text, *session.begin(text))
        action = self.store.task(reply["action_id"])
        self.assertEqual(action["state"], "proposed")
        self.assertEqual(action["args"]["arguments"], expected)
        self.assertEqual(action["args"]["mail_contact"]["alias_key"], "riley chen")
        self.assertTrue(self.store.approve("owner", action["id"]))
        self.now += 4
        self.drain()
        self.assertEqual(self.http.calls, [])
        self.assertEqual(self.store.task(action["id"])["stage"], "ready")

    def test_voice_review_with_expired_contact_cannot_run_even_after_approval(self):
        contacts.save(self.store, "owner", "Riley", self.arguments["to"], hours=0.001)
        self.model.plan = {"action": {"name": "gmail.send", "arguments": self.arguments}, "reply": ""}
        session = LocalVoiceSession(self.pilot, "owner")
        self.addCleanup(session.close)
        text = "Email Riley saying the slides are ready."
        reply = session.generate(text, *session.begin(text))
        action = self.store.task(reply["action_id"])
        self.assertEqual(action["state"], "proposed")
        self.assertIn("mail_contact", action["args"])
        self.assertTrue(self.store.approve("owner", action["id"]))
        self.now += 4
        self.drain()
        self.assertEqual(len(self.http.calls), 0)
        self.assertEqual(self.store.task(action["id"])["stage"], "ready")

    def test_local_contacts_survive_google_disconnect_and_keep_account_scope(self):
        self.store.register("other", "+13125550105", "+13125550205", fixtures.SID, "America/Chicago")
        contacts.save(self.store, "owner", "Álex", self.arguments["to"])
        contacts.save(self.store, "other", "Álex", "other@example.test")
        task = self.propose("Email A\u0301LEX saying the slides are ready.", 2)
        self.assertEqual(task["state"], "waiting")
        self.store.revoke("owner", "google")
        self.drain()
        self.assertEqual(len(self.http.calls), 0)
        self.assertEqual(self.store.task(task["id"])["state"], "cancelled")
        self.assertEqual(contacts.inspect(self.store, "owner")[0]["address"], self.arguments["to"])
        self.assertEqual(contacts.inspect(self.store, "other")[0]["address"], "other@example.test")

    def test_cli_can_confirm_inspect_and_remove_without_connecting_to_a_provider(self):
        config = self.path.parent / "local.json"
        config.write_text(
            json.dumps({"version": 1, "state_directory": str(self.path.parent)}), encoding="utf-8"
        )

        def run(*command):
            with redirect_stdout(StringIO()) as output:
                self.assertEqual(main(["--config", str(config), *command]), 0)
            return output.getvalue()

        run("contact-set", "owner", "Riley", "alex@example.test", "--hours", "2")
        record = json.loads(run("contacts", "owner"))[0]
        self.assertEqual(record["address"], self.arguments["to"])
        self.assertEqual(record["source"], "owner-confirmed-local")
        self.assertIsNotNone(record["confirmed_at"])
        self.assertIsNotNone(record["expires_at"])
        run("contact-remove", "owner", "riley")
        self.assertEqual(json.loads(run("contacts", "owner")), [])


if __name__ == "__main__":
    unittest.main()
