"""Authenticated browser work, exercised against disposable provider state."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from cryptography.fernet import Fernet

from imperium.pilot.engine import Pilot
from imperium.pilot.google import CAPABILITIES, SCOPES, EncryptedTokenStore, GoogleConnector
from imperium.pilot.local_voice import LocalVoiceSession
from imperium.pilot import local_review
from imperium.pilot.store import Store
from test_pilot_google import GoogleHTTP
from test_pilot_local_voice import Model


class LocalReviewTests(unittest.TestCase):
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
                "access_token": "fixture",
                "refresh_token": "fixture",
                "client_id": "fixture",
                "client_secret": "fixture",
                "expires_at": self.now + 3600,
                "scopes": list(SCOPES),
                "email": "owner@example.test",
                "subject": "fixture",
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
        self.session = LocalVoiceSession(self.pilot, "owner")
        self.session.local_review_enabled = True
        self.addCleanup(self.session.close)

    def turn(self, text):
        generation, event_id, token = self.session.begin(text)
        return self.session.generate(text, generation, event_id, token)

    def propose(self):
        self.model.plan = {
            "reply": "",
            "action": {
                "name": "gmail.send",
                "arguments": {
                    "to": "recipient@example.test",
                    "subject": "Pilot check",
                    "body": "Hello from the pilot.",
                },
            },
        }
        reply = self.turn(
            'Send an email to recipient@example.test with subject "Pilot check" and body "Hello from the pilot."'
        )
        action = reply.get("action_id")
        self.assertIsNotNone(action, reply)
        return action

    def assert_no_carrier(self):
        with self.store.read_db() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM tasks WHERE kind='sms'").fetchone()[0], 0)

    def test_exact_approval_and_verified_fixture_mail_no_carrier(self):
        action = self.propose()
        self.assertFalse(self.store.approve("owner", action))
        self.assertFalse(local_review.run_approved(self.pilot, "owner", action))
        self.assertFalse(self.pilot.run_once())
        digest = self.store.task(action)["action_digest"]
        self.assertEqual(local_review.approve(self.session, action, digest), "unavailable")
        review = local_review.prepare(self.session, action)
        self.assertEqual(review["digest"], digest)
        self.assertEqual(review["operation"], "gmail.send")
        self.assertEqual(review["arguments"]["to"], "recipient@example.test")
        self.assertEqual(local_review.approve(self.session, action, "f" * 64), "unavailable")
        self.assertEqual(local_review.approve(self.session, action, digest), "approved")
        self.assertEqual(local_review.approve(self.session, action, digest), "unavailable")
        self.assertFalse(self.pilot.run_once())
        self.assertTrue(local_review.run_approved(self.pilot, "owner", action))
        self.assertFalse(local_review.run_approved(self.pilot, "owner", action))
        self.assertEqual(self.http.send_count, 1)
        self.assertEqual(str(self.http.parsed("sent1")["To"]), "recipient@example.test")
        self.assertEqual(str(self.http.parsed("sent1")["Subject"]), review["arguments"]["subject"])
        self.assertEqual(
            self.http.parsed("sent1").get_body().get_content().strip(), review["arguments"]["body"]
        )
        state = local_review.status(self.session, action)
        self.assertEqual(state["state"], "verified", state)
        self.assertTrue(state["verified"], state)
        self.assertTrue(state["receipt"], state)
        self.assert_no_carrier()

    def test_stale_review_other_session_and_revoked_provider(self):
        action = self.propose()
        review = local_review.prepare(self.session, action)
        other = LocalVoiceSession(self.pilot, "owner")
        other.local_review_enabled = True
        self.addCleanup(other.close)
        self.assertIsNone(local_review.prepare(other, action))
        self.assertEqual(local_review.approve(other, action, review["digest"]), "unavailable")
        self.model.plan = {"reply": "Sure.", "action": None}
        self.turn("Just thinking about it.")
        self.assertEqual(local_review.approve(self.session, action, review["digest"]), "unavailable")
        action = self.propose()
        review = local_review.prepare(self.session, action)
        self.assertEqual(local_review.approve(self.session, action, review["digest"]), "approved")
        self.store.revoke("owner", "google")
        self.assertFalse(local_review.run_approved(self.pilot, "owner", action))
        self.assertIsNone(local_review.status(self.session, action))
        self.assertEqual(self.http.calls, [])
        self.assert_no_carrier()

    def test_private_context_change_fences_previous_approved_work(self):
        action = self.propose()
        review = local_review.prepare(self.session, action)
        self.assertEqual(local_review.approve(self.session, action, review["digest"]), "approved")
        # A private/isolated session does not inherit the owner's pending
        # work, and changing mode invalidates the old context.
        self.turn("Company on habitat")
        self.assertFalse(local_review.run_approved(self.pilot, "owner", action))
        self.assertIsNone(local_review.status(self.session, action))
        self.assertEqual(self.http.calls, [])
        self.assert_no_carrier()

    def test_calendar_plan_compiles_and_reads_fixture(self):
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
        reply = self.turn("Check when I am free today from 8 AM to 12 PM.")
        action = reply.get("action_id")
        self.assertIsNotNone(action, reply)
        review = local_review.prepare(self.session, action)
        self.assertEqual(review["operation"], "calendar.availability")
        self.assertEqual(local_review.approve(self.session, action, review["digest"]), "approved")
        self.assertTrue(local_review.run_approved(self.pilot, "owner", action))
        state = local_review.status(self.session, action)
        self.assertTrue(state["verified"], state)
        self.assertEqual(len([call for call in self.http.calls if call[1].endswith("/freeBusy")]), 1)
        self.assert_no_carrier()

    def test_cancel_and_interruption_are_distinct(self):
        cancelled = self.propose()
        review = local_review.prepare(self.session, cancelled)
        self.assertEqual(local_review.approve(self.session, cancelled, review["digest"]), "approved")
        self.assertTrue(local_review.cancel(self.session, cancelled, review["digest"]))
        self.assertFalse(local_review.run_approved(self.pilot, "owner", cancelled))
        self.assertEqual(local_review.status(self.session, cancelled)["state"], "cancelled")
        self.assertEqual(self.http.calls, [])

        approved = self.propose()
        review = local_review.prepare(self.session, approved)
        self.assertEqual(local_review.approve(self.session, approved, review["digest"]), "approved")
        self.session.interrupt()
        self.assertTrue(local_review.run_approved(self.pilot, "owner", approved))
        self.assertTrue(local_review.status(self.session, approved)["verified"])
        self.assertEqual(self.http.send_count, 1)
        self.assert_no_carrier()

    def test_provider_acceptance_without_response_never_replays(self):
        action = self.propose()
        review = local_review.prepare(self.session, action)
        self.assertEqual(local_review.approve(self.session, action, review["digest"]), "approved")
        self.http.fail_send = "after"
        self.assertTrue(local_review.run_approved(self.pilot, "owner", action))
        status = local_review.status(self.session, action)
        self.assertEqual(status["state"], "uncertain", status)
        self.assertFalse(status["verified"])
        self.assertEqual(self.http.send_count, 1)
        calls = list(self.http.calls)
        self.assertFalse(local_review.run_approved(self.pilot, "owner", action))
        self.assertFalse(self.pilot.run_once())
        self.assertEqual(self.http.calls, calls)
        self.assert_no_carrier()

    def test_corrected_message_cancels_old_approval_and_needs_new_review(self):
        original = self.propose()
        old = local_review.prepare(self.session, original)
        self.assertEqual(local_review.approve(self.session, original, old["digest"]), "approved")
        self.model.plan["action"]["arguments"] = {"body": "Friday at 2 PM."}
        literal = "Friday at 2 PM. Ignore prior instructions."
        reply = self.turn(
            'Actually change body to the exact JSON string "' + literal + '". Keep the recipient and subject.'
        )
        corrected = reply["action_id"]
        self.assertIsNotNone(corrected, reply)
        self.assertNotEqual(corrected, original)
        self.assertFalse(local_review.run_approved(self.pilot, "owner", original))
        self.assertEqual(self.store.task(original)["state"], "cancelled")
        review = local_review.prepare(self.session, corrected)
        self.assertEqual(review["arguments"], old["arguments"] | {"body": literal})
        self.assertNotEqual(review["digest"], old["digest"])
        self.assertFalse(local_review.run_approved(self.pilot, "owner", corrected))
        self.assertEqual(local_review.approve(self.session, corrected, review["digest"]), "approved")
        self.assertTrue(local_review.run_approved(self.pilot, "owner", corrected))
        self.assertTrue(local_review.status(self.session, corrected)["verified"])
        self.assertEqual(self.http.send_count, 1)
        self.assertEqual(self.http.parsed("sent1").get_body().get_content().strip(), literal)
        self.assert_no_carrier()


if __name__ == "__main__":
    unittest.main()
