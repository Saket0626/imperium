"""Exact displayed Gmail context -> separate Calendar create with fixture recipient isolation."""

from copy import deepcopy
import unittest
from unittest.mock import patch

from imperium.pilot import gmail_calendar_event as c, local_review
from imperium.pilot.google import GMAIL_READ, GMAIL_SEND
from imperium.pilot.store import encode
from test_pilot_gmail_reply_conversation import NaturalGmailReplyTests

START = "Create a calendar event from that email"
DETAILS = '"Project review" on 2026-11-17 at 3 PM for 30 minutes in America/Chicago'
TEXT = START + " called " + DETAILS
ARGS = {
    "summary": "Project review",
    "start": "2026-11-17T15:00:00-06:00",
    "end": "2026-11-17T15:30:00-06:00",
    "timezone": "America/Chicago",
    "calendar_id": "primary",
    "attendees": [],
    "send_updates": "none",
}


class GmailCalendarEventTests(unittest.TestCase):
    def setUp(self):
        f = NaturalGmailReplyTests()
        f.setUp()
        self.addCleanup(f.doCleanups)
        self.h, self.f = f, f.f
        self.before = deepcopy(self.f.http.calls)

    def turn(self, text, *, ack=False):
        s = self.f.session
        req = f"{s.generation + 1:024x}"
        g, e, t = s.begin(text, browser_request=req)
        with patch.object(
            self.f.model, "respond", side_effect=AssertionError("exact Gmail Calendar request reached model")
        ):
            res = s.generate(text, g, e, t)
        if ack:
            self.assertTrue(s.acknowledge_displayed(g, req, len(res["text"])))
        return res

    def proposal(self, res):
        a = res["action_id"]
        self.assertIsNotNone(a, res)
        review = local_review.prepare(self.f.session, a)
        self.assertIsNotNone(review)
        self.assertEqual(review["operation"], "calendar.create")
        self.assertEqual(review["arguments"], ARGS)
        self.assertEqual(self.f.http.calls, self.before)
        self.assertEqual(self.f.http.create_count, 0)
        self.assertFalse(self.f.store.approve("owner", a))
        self.assertFalse(local_review.run_approved(self.f.pilot, "owner", a))
        return a, review

    def finish(self, a, r):
        self.assertEqual(local_review.approve(self.f.session, a, "0" * 64), "unavailable")
        self.assertEqual(local_review.approve(self.f.session, a, r["digest"]), "approved")
        self.assertTrue(local_review.run_approved(self.f.pilot, "owner", a))
        task = self.f.store.task(a)
        self.assertEqual(task["state"], "verified", task)
        item = self.f.http.events[("primary", task["result"]["external_id"])]
        self.assertEqual(
            (item["summary"], item["start"]["dateTime"], item["end"]["dateTime"]),
            (ARGS["summary"], ARGS["start"], ARGS["end"]),
        )
        self.assertFalse(item.get("attendees"))
        self.assertEqual(self.f.http.send_count, 0)
        self.assertEqual(self.f.http.create_count, 1)
        self.assertFalse(local_review.run_approved(self.f.pilot, "owner", a))

    def test_direct_exact_one_review_verified_fixture(self):
        self.assertTrue(self.h.ack())
        a, r = self.proposal(self.turn(TEXT))
        self.finish(a, r)
        self.assertIsNone(self.turn(TEXT)["action_id"])
        self.assertEqual(self.f.http.create_count, 1)

    def test_question_display_exact_answer_and_review(self):
        self.assertTrue(self.h.ack())
        q = self.turn(START, ack=True)
        self.assertEqual(q["text"], c.QUESTION)
        self.assertIsNone(q["action_id"])
        a, r = self.proposal(self.turn(DETAILS))
        self.assertIsNotNone(self.f.store.task(a)["args"]["gmail_calendar_source"]["question_event_id"])
        self.finish(a, r)

    def test_unconfirmed_question(self):
        self.assertTrue(self.h.ack())
        self.assertEqual(self.turn(START)["text"], c.QUESTION)
        self.assertIsNone(self.turn(DETAILS)["action_id"])
        self.assertEqual(self.f.http.calls, self.before)

    def test_no_ack_or_multi_message(self):
        self.assertIsNone(self.turn(TEXT)["action_id"])
        self.assertEqual(self.f.http.calls, self.before)

    def test_wrong_zone_or_mixed_instruction(self):
        self.assertTrue(self.h.ack())
        self.assertIsNone(self.turn(TEXT + " and invite reply@example.test")["action_id"])
        self.assertEqual(self.f.http.calls, self.before)

    def test_gmail_revoked_after_approval(self):
        self.assertTrue(self.h.ack())
        a, r = self.proposal(self.turn(TEXT))
        self.assertEqual(local_review.approve(self.f.session, a, r["digest"]), "approved")
        old = self.f.tokens.load("owner")
        self.f.tokens.save("owner", old | {"scopes": [s for s in old["scopes"] if s != GMAIL_READ]})
        self.assertTrue(local_review.run_approved(self.f.pilot, "owner", a))
        self.assertNotEqual(self.f.store.task(a)["state"], "verified")
        self.assertEqual(self.f.http.calls, self.before)

    def test_tampered_message_refused(self):
        self.assertTrue(self.h.ack())
        a, r = self.proposal(self.turn(TEXT))
        src = self.f.store.task(self.h.action)["result"]
        src["data"]["message"]["thread_id"] = "wrong"
        with self.f.store.db() as db:
            db.execute("UPDATE tasks SET result=? WHERE id=?", (encode(src), self.h.action))
        self.assertEqual(local_review.approve(self.f.session, a, r["digest"]), "unavailable")
        self.assertEqual(self.f.http.calls, self.before)

    def test_read_only_display_can_prepare_event_not_send_email(self):
        old = self.f.tokens.load("owner")
        self.f.tokens.save("owner", old | {"scopes": [s for s in old["scopes"] if s != GMAIL_SEND]})
        self.assertTrue(self.h.ack())
        a, r = self.proposal(self.turn(TEXT))
        self.finish(a, r)

    def test_read_only_display_never_authorizes_reply(self):
        old = self.f.tokens.load("owner")
        self.f.tokens.save("owner", old | {"scopes": [s for s in old["scopes"] if s != GMAIL_SEND]})
        self.assertTrue(self.h.ack())
        self.assertIsNone(self.turn("Reply to that email with: Yes.")["action_id"])
        self.assertEqual(self.f.http.calls, self.before)
        self.assertEqual(self.f.http.send_count, 0)

    def test_fresh_same_message_cannot_repeat_verified_event(self):
        self.assertTrue(self.h.ack())
        a, r = self.proposal(self.turn(TEXT))
        self.finish(a, r)
        self.f.model.plan = {
            "reply": "",
            "action": {"name": "gmail.read", "arguments": {"message_id": "source1"}},
        }
        result = self.f.turn("Read Gmail message source1 again")
        source = result["action_id"]
        review = local_review.prepare(self.f.session, source)
        self.assertEqual(local_review.approve(self.f.session, source, review["digest"]), "approved")
        self.assertTrue(local_review.run_approved(self.f.pilot, "owner", source))
        self.h.action = source
        self.h.status = local_review.status(self.f.session, source)
        self.h.p = self.h.status["gmail_reply_followup"]
        self.assertTrue(self.h.ack())
        before = deepcopy(self.f.http.calls)
        self.assertIsNone(self.turn(TEXT)["action_id"])
        self.assertEqual(self.f.http.create_count, 1)
        self.assertEqual(self.f.http.calls, before)

    def test_explicit_spoken_title_without_quotes(self):
        self.assertTrue(self.h.ack())
        a, r = self.proposal(self.turn(TEXT.replace('"Project review"', "Project review")))
        self.finish(a, r)

    def test_ambiguous_clock_no_guesses(self):
        self.assertTrue(self.h.ack())
        ambiguous = (
            START + ' called "Project review" on 2027-11-07 at 01:30 for 30 minutes in America/Chicago'
        )
        self.assertIsNone(self.turn(ambiguous)["action_id"])
        self.assertEqual(self.f.http.calls, self.before)

    def test_wrong_zone_refused(self):
        self.assertTrue(self.h.ack())
        self.assertIsNone(self.turn(TEXT.replace("America/Chicago", "America/New_York"))["action_id"])
        self.assertEqual(self.f.http.calls, self.before)

    def test_end_after_approval_fences_dispatch(self):
        self.assertTrue(self.h.ack())
        a, r = self.proposal(self.turn(TEXT))
        self.assertEqual(local_review.approve(self.f.session, a, r["digest"]), "approved")
        self.f.session.close()
        local_review.run_approved(self.f.pilot, "owner", a)
        self.assertNotEqual(self.f.store.task(a)["state"], "verified")
        self.assertEqual(self.f.http.calls, self.before)

    def test_carrier_inert(self):
        self.assertTrue(self.h.ack())
        self.assertEqual(self.f.store.receive("owner", "gmail-calendar-sms", TEXT), "accepted")
        with patch.object(self.f.model, "respond", side_effect=AssertionError("carrier model")):
            self.assertTrue(self.f.pilot.run_once())
        self.assertEqual(self.f.http.calls, self.before)
