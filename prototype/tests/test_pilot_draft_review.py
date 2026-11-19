"""Explicit owner draft/review intent cannot be replaced by a standing grant."""

import json
import unittest

from cryptography.fernet import Fernet

from imperium.pilot.contracts import ProviderError
from imperium.pilot.google import CAPABILITIES, SCOPES, EncryptedTokenStore, GoogleConnector
from imperium.pilot.policy import explicit_review_only
from imperium.pilot.store import Store, identity
from test_pilot_google import GoogleHTTP
import test_pilot_service as fixtures


class DraftReviewTests(unittest.TestCase):
    setUp = fixtures.PilotServiceTests.setUp
    make_pilot = fixtures.PilotServiceTests.make_pilot
    post = fixtures.PilotServiceTests.post
    drain = fixtures.PilotServiceTests.drain
    action = fixtures.PilotServiceTests.action

    def proposal(self, text, *, body="The slides are ready.", grant=True):
        if grant:
            self.store.grant("owner", "gmail.send", {"to": "alex@example.test"}, self.now + 3600)
        self.model.plan = {
            "action": {
                "name": "gmail.send",
                "arguments": {"to": "alex@example.test", "body": body},
            },
            "reply": "",
        }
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

    def test_old_waiting_draft_without_new_metadata_is_blocked_after_restart(self):
        task = self.proposal("Draft an email to alex@example.test. Do not send yet.")
        self.drain()
        args = dict(task["args"])
        args.pop("approval_required", None)
        args.pop("review_policy", None)
        with self.store.db() as db:
            db.execute("UPDATE tasks SET state='waiting',args=? WHERE id=?", (json.dumps(args), task["id"]))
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
        ):
            with self.subTest(text=text):
                self.assertTrue(explicit_review_only(text))
        for text in (
            'Send an email with body "for my review"',
            "Send an email with body 'do not send'",
            "Send an email with body “draft this for approval”",
            "Draft and send this email now",
            "Send this now",
        ):
            with self.subTest(text=text):
                self.assertFalse(explicit_review_only(text))
        self.assertFalse(self.store._owner_review_only("calendar.availability", "Draft an email"))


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

    def test_memory_quotes_payload_addresses_and_multiple_choices_do_not_supply_the_recipient(self):
        self.store.remember("owner", "Riley's address", "alex@example.test", "fixture-memory")
        for event, text in enumerate(
            (
                "Email Riley that the slides are ready.",
                'Summarize this message: "Email alex@example.test with body The slides are ready."',
                "Send an email to Riley with body The slides are ready. Write to alex@example.test.",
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

    def test_legacy_waiting_model_task_is_rechecked_after_reopen(self):
        task = self.propose("Email Riley about the workshop.", 2)
        args = dict(task["args"])
        args.pop("approval_required", None)
        args.pop("review_policy", None)
        with self.store.db() as db:
            db.execute("UPDATE tasks SET state='waiting',args=? WHERE id=?", (json.dumps(args), task["id"]))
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


if __name__ == "__main__":
    unittest.main()
