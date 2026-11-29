"""Actual shared voice -> exact Calendar-derived Gmail review -> verified fixture mailbox."""

from copy import deepcopy
import unittest
from unittest.mock import patch

from imperium.pilot import local_review, studio_calendar_offer as offer
from imperium.pilot.google import CALENDAR_FREEBUSY
from imperium.pilot.store import encode, identity
import test_pilot_studio_calendar_offer as contract_fixture


class CalendarOfferWorkflowTests(unittest.TestCase):
    def setUp(self):
        fixture = contract_fixture.CalendarOfferSourceTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        self.c = fixture
        self.f = fixture.f
        self.session = fixture.session
        self.store = fixture.store

    def proposal(self, form=None):
        if form is None:
            form = self.c.form()
        reply = self.f.turn(offer.command(form))
        self.assertIsNotNone(reply.get("action_id"), reply)
        self.assertEqual(reply["timing"]["model_ms"], 0)
        action = reply["action_id"]
        review = local_review.prepare(self.session, action)
        self.assertIsNotNone(review)
        self.assertEqual(review["operation"], "gmail.send")
        self.assertEqual(
            review["expires_at"], self.store.task(action)["args"]["calendar_offer"]["expires_at"]
        )
        return action, review

    def test_exact_separate_approval_and_one_verified_send(self):
        form = self.c.form()
        form["windows"][1]["end"] = "2026-11-17T10:30:00-06:00"
        action, review = self.proposal(form)
        self.assertEqual(self.f.http.calls, self.c.calls)
        self.assertEqual(self.f.http.send_count, 0)
        self.assertEqual(len(self.f.model.contexts), self.c.model_count)
        payload = review["arguments"]
        self.assertIn("10:30 AM (UTC-06:00)", payload["body"])
        self.assertNotIn("12:00 PM", payload["body"])
        self.assertEqual(payload["to"], "joe@example.test")
        self.assertEqual(
            self.store.task(action)["args"]["calendar_offer"]["availability_action_id"], self.c.action
        )
        self.assertFalse(self.store.approve("owner", action))
        self.assertEqual(local_review.approve(self.session, action, "f" * 64), "unavailable")
        self.assertEqual(local_review.approve(self.session, action, review["digest"]), "approved")
        self.session.interrupt()  # Stop speaking is not work cancellation.
        self.assertFalse(self.f.pilot.run_once())
        self.assertTrue(local_review.run_approved(self.f.pilot, "owner", action))
        self.assertEqual(self.store.task(action)["state"], "verified")
        self.assertEqual(self.f.http.send_count, 1)
        actual = self.f.http.parsed("sent1")
        self.assertEqual(str(actual["To"]), payload["to"])
        self.assertEqual(str(actual["Subject"]), payload["subject"])
        self.assertEqual(actual.get_body().get_content().replace("\r\n", "\n").strip(), payload["body"])
        self.assertFalse(local_review.run_approved(self.f.pilot, "owner", action))
        replay = self.f.turn(offer.command(form))
        self.assertIsNone(replay.get("action_id"))
        self.assertIn("already", replay["text"])
        self.assertEqual(self.f.http.send_count, 1)
        self.f.assert_no_carrier()

    def test_expired_or_changed_source_refuses_approval(self):
        action, review = self.proposal()
        original = self.store.task(self.c.action)["result"]
        tampered = deepcopy(original)
        tampered["data"]["calendars"]["primary"]["busy"] = []
        with self.store.db() as db:
            db.execute("UPDATE tasks SET result=? WHERE id=?", (encode(tampered), self.c.action))
        self.assertEqual(local_review.approve(self.session, action, review["digest"]), "unavailable")
        with self.store.db() as db:
            db.execute("UPDATE tasks SET result=? WHERE id=?", (encode(original), self.c.action))
        self.f.now += offer.FRESH_SECONDS
        self.assertEqual(local_review.approve(self.session, action, review["digest"]), "unavailable")
        self.assertEqual(self.f.http.send_count, 0)

    def test_calendar_grant_lost_after_approval_blocks_dispatch(self):
        action, review = self.proposal()
        self.assertEqual(local_review.approve(self.session, action, review["digest"]), "approved")
        saved = self.f.tokens.load("owner")
        self.f.tokens.save(
            "owner", saved | {"scopes": [s for s in saved["scopes"] if s != CALENDAR_FREEBUSY]}
        )
        self.assertTrue(local_review.run_approved(self.f.pilot, "owner", action))
        self.assertEqual(self.store.task(action)["state"], "failed")
        self.assertEqual(self.f.http.send_count, 0)

    def test_approved_source_changed_before_dispatch_has_no_effect(self):
        action, review = self.proposal()
        self.assertEqual(local_review.approve(self.session, action, review["digest"]), "approved")
        original = self.store.task(self.c.action)["result"]
        changed = deepcopy(original)
        changed["data"]["calendars"]["primary"]["busy"] = []
        with self.store.db() as db:
            db.execute("UPDATE tasks SET result=? WHERE id=?", (encode(changed), self.c.action))
        self.assertTrue(local_review.run_approved(self.f.pilot, "owner", action))
        self.assertEqual(self.store.task(action)["state"], "failed")
        self.assertEqual(self.f.http.send_count, 0)
        self.assertEqual(self.f.http.calls, self.c.calls)

    def test_forged_source_and_raw_public_action_cannot_dispatch(self):
        form = self.c.form() | {"source_digest": "f" * 64}
        with patch.object(self.f.model, "respond", side_effect=AssertionError("model ran exact form")):
            reply = self.f.turn(offer.command(form))
        self.assertIsNone(reply.get("action_id"))
        self.assertIn("No email was sent", reply["text"])
        with self.assertRaises(ValueError):
            self.store.enqueue(
                "owner", "action", {"name": "gmail.send", "arguments": {}, "calendar_offer": {}}, "forged"
            )
        self.assertEqual(self.f.http.calls, self.c.calls)
        self.assertEqual(self.f.http.send_count, 0)

    def test_raw_form_from_text_channel_is_inert(self):
        text = offer.command(self.c.form())
        with patch.object(self.f.model, "respond", side_effect=AssertionError("carrier form invoked model")):
            self.assertEqual(self.store.receive("owner", "fixture-form-text", text), "accepted")
            self.assertTrue(self.f.pilot.run_once())
        with self.store.read_db() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM tasks WHERE kind='action'").fetchone()[0], 1)
        task = self.store.task(identity("owner", "conversation", "fixture-form-text"))
        self.assertEqual(task["state"], "verified")
        self.assertIn("Nothing was sent", task["result"]["reply"])
        self.assertEqual(self.f.http.send_count, 0)
        self.assertEqual(self.f.http.calls, self.c.calls)

    def test_unknown_gmail_outcome_never_repeats(self):
        action, review = self.proposal()
        self.f.http.fail_send = "after"
        self.assertEqual(local_review.approve(self.session, action, review["digest"]), "approved")
        self.assertTrue(local_review.run_approved(self.f.pilot, "owner", action))
        task = self.store.task(action)
        self.assertIn(task["state"], {"verified", "uncertain"})
        self.assertEqual(self.f.http.send_count, 1)
        self.assertFalse(local_review.run_approved(self.f.pilot, "owner", action))
        reply = self.f.turn(offer.command(self.c.form()))
        self.assertIsNone(reply.get("action_id"))
        self.assertEqual(self.f.http.send_count, 1)


if __name__ == "__main__":
    unittest.main()
