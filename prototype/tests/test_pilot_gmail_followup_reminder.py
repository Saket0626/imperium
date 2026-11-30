"""Actual owner runtime and exact displayed Gmail source → local follow-up reminder."""

from copy import deepcopy
from datetime import datetime
import unittest
from unittest.mock import patch

from imperium.pilot import gmail_followup_reminder as reminder, local_review, studio_reminders
from imperium.pilot.google import GMAIL_READ
from imperium.pilot.store import encode
from imperium.pilot.local_voice import LocalVoiceSession
from test_pilot_gmail_reply_conversation import NaturalGmailReplyTests

TEXT = "Remind me to reply to that email tomorrow at 3 PM"


class GmailFollowupReminderTests(unittest.TestCase):
    def setUp(self):
        helper = NaturalGmailReplyTests()
        helper.setUp()
        self.addCleanup(helper.doCleanups)
        self.h = helper
        self.f = helper.f
        self.f.pilot.local_reminders_enabled = True
        self.f.session.local_reminders_enabled = True
        studio_reminders.initialize(self.f.store)
        self.before = deepcopy(self.f.http.calls)

    def count(self):
        with self.f.store.read_db() as db:
            return db.execute("SELECT count(*) FROM studio_reminders").fetchone()[0]

    def turn(self, text, *, ack=False):
        session = self.f.session
        request = f"{session.generation + 1:024x}"
        g, e, t = session.begin(text, browser_request=request)
        with patch.object(self.f.model, "respond", side_effect=AssertionError("follow-up reached model")):
            result = session.generate(text, g, e, t)
        if ack:
            self.assertTrue(session.acknowledge_displayed(g, request, len(result["text"])))
        return result

    def review(self, result):
        action = result.get("action_id")
        self.assertIsNotNone(action, result)
        view = local_review.prepare(self.f.session, action)
        self.assertIsNotNone(view)
        self.assertEqual(view["operation"], "reminder.create")
        self.assertEqual(
            view["arguments"],
            {
                "at": "2026-11-17T15:00:00-06:00",
                "text": 'Reply to Gmail message "Schedule" (reply address: reply@example.test).',
            },
        )
        self.assertEqual(self.count(), 0)
        self.assertEqual(self.f.http.calls, self.before)
        return action, view

    def finish(self, a, r):
        self.assertFalse(self.f.store.approve("owner", a))
        self.assertFalse(local_review.run_approved(self.f.pilot, "owner", a))
        self.assertEqual(local_review.approve(self.f.session, a, "0" * 64), "unavailable")
        self.assertEqual(local_review.approve(self.f.session, a, r["digest"]), "approved")
        self.assertTrue(local_review.run_approved(self.f.pilot, "owner", a))
        self.assertFalse(local_review.run_approved(self.f.pilot, "owner", a))
        self.assertEqual(self.f.store.task(a)["state"], "verified")
        self.assertEqual(self.f.store.task(a)["result"]["notification"], "local-visual-only")
        with self.f.store.read_db() as db:
            row = db.execute("SELECT due_at FROM studio_reminders WHERE action_id=?", (a,)).fetchone()
            self.assertEqual(row[0], datetime.fromisoformat(r["arguments"]["at"]).timestamp())
        self.assertEqual(self.count(), 1)
        self.assertEqual(self.f.http.send_count, 0)
        self.assertEqual(self.f.http.calls, self.before)

    def test_direct_natural_exact_time_separate_review_and_local_effect(self):
        self.assertTrue(self.h.ack())
        a, r = self.review(self.turn(TEXT))
        self.assertTrue(self.f.store.task(a)["args"]["gmail_reminder_source"]["positive_display"])
        self.finish(a, r)

    def test_missing_time_positive_question_then_exact_time_answer(self):
        self.assertTrue(self.h.ack())
        q = self.turn("Remind me to reply to that email tomorrow", ack=True)
        self.assertEqual(q["text"], reminder.QUESTION_TIME_TOMORROW)
        self.assertIsNone(q["action_id"])
        self.assertEqual(self.count(), 0)
        a, r = self.review(self.turn("3 PM"))
        self.assertIsNotNone(self.f.store.task(a)["args"]["gmail_reminder_source"]["question_event_id"])
        self.finish(a, r)

    def test_missing_date_exact_question_then_full_answer(self):
        self.assertTrue(self.h.ack())
        self.assertEqual(
            self.turn("Remind me to follow up on that message", ack=True)["text"], reminder.QUESTION
        )
        a, r = self.review(self.turn("Tomorrow at 3 PM"))
        self.finish(a, r)

    def test_unconfirmed_question_cannot_authorize_followup(self):
        self.assertTrue(self.h.ack())
        q = self.turn("Remind me to reply to that email")
        self.assertEqual(q["text"], reminder.QUESTION)
        self.assertIsNone(self.turn("Tomorrow at 3 PM")["action_id"])
        self.assertEqual(self.count(), 0)

    def test_without_display_and_mixed_instruction_safe_refusal(self):
        self.assertFalse(self.h.ack(source_digest="0" * 64))
        self.assertIsNone(self.turn(TEXT)["action_id"])
        self.assertEqual(self.count(), 0)
        self.assertEqual(self.f.http.calls, self.before)

    def test_mixed_instruction_no_question_or_action(self):
        self.assertTrue(self.h.ack())
        r = self.turn(TEXT + " and send it to other@example.test")
        self.assertIsNone(r["action_id"])
        self.assertNotEqual(r["text"], reminder.QUESTION)
        self.assertEqual(self.count(), 0)

    def test_revoked_read_scope_after_approval_no_schedule(self):
        self.assertTrue(self.h.ack())
        a, r = self.review(self.turn(TEXT))
        self.assertEqual(local_review.approve(self.f.session, a, r["digest"]), "approved")
        old = self.f.tokens.load("owner")
        self.f.tokens.save("owner", old | {"scopes": [s for s in old["scopes"] if s != GMAIL_READ]})
        self.assertTrue(local_review.run_approved(self.f.pilot, "owner", a))
        self.assertNotEqual(self.f.store.task(a)["state"], "verified")
        self.assertEqual(self.count(), 0)
        self.assertEqual(self.f.http.calls, self.before)

    def test_stale_tampered_source_refuses_approval(self):
        self.assertTrue(self.h.ack())
        a, r = self.review(self.turn(TEXT))
        source = self.f.store.task(self.h.action)["result"]
        source["data"]["message"]["thread_id"] = "wrong"
        with self.f.store.db() as db:
            db.execute("UPDATE tasks SET result=? WHERE id=?", (encode(source), self.h.action))
        self.assertEqual(local_review.approve(self.f.session, a, r["digest"]), "unavailable")
        self.assertEqual(self.count(), 0)

    def test_foreign_session_and_carrier_raw_request_inert(self):
        self.assertTrue(self.h.ack())
        other = LocalVoiceSession(self.f.pilot, "owner", browser_live=lambda: True, studio_origin=True)
        self.addCleanup(other.close)
        other.local_review_enabled = other.local_reminders_enabled = True
        g, e, t = other.begin(TEXT)
        with patch.object(self.f.model, "respond", side_effect=AssertionError("model called")):
            self.assertIsNone(other.generate(TEXT, g, e, t)["action_id"])
            self.assertEqual(self.f.store.receive("owner", "gmail-reminder-sms", TEXT), "accepted")
            self.assertTrue(self.f.pilot.run_once())
        self.assertEqual(self.count(), 0)
        self.assertEqual(self.f.http.calls, self.before)

    def test_dst_ambiguous_clock_needs_explicit_occurrence(self):
        self.assertTrue(self.h.ack())
        r = self.turn("Remind me to reply to that email on 2027-11-07 at 01:30", ack=True)
        self.assertEqual(r["text"], reminder.QUESTION_FOLD)
        self.assertIsNone(r["action_id"])
        q = self.turn("second occurrence")
        a = q["action_id"]
        self.assertIsNotNone(a, q)
        review = local_review.prepare(self.f.session, a)
        self.assertEqual(review["arguments"]["at"], "2027-11-07T01:30:00-06:00")
        self.assertEqual(self.count(), 0)
        self.assertEqual(self.f.http.calls, self.before)

    def test_stop_speech_preserves_approved_reminder(self):
        self.assertTrue(self.h.ack())
        a, r = self.review(self.turn(TEXT))
        self.assertEqual(local_review.approve(self.f.session, a, r["digest"]), "approved")
        self.f.session.interrupt()
        self.assertTrue(local_review.run_approved(self.f.pilot, "owner", a))
        self.assertEqual(self.f.store.task(a)["state"], "verified")
        self.assertEqual(self.count(), 1)

    def test_end_after_approval_fences_uncommitted_reminder(self):
        self.assertTrue(self.h.ack())
        a, r = self.review(self.turn(TEXT))
        self.assertEqual(local_review.approve(self.f.session, a, r["digest"]), "approved")
        self.f.session.close()
        self.assertTrue(local_review.run_approved(self.f.pilot, "owner", a))
        self.assertNotEqual(self.f.store.task(a)["state"], "verified")
        self.assertEqual(self.count(), 0)

    def test_intervening_turn_and_stale_display_no_source(self):
        self.assertTrue(self.h.ack())
        self.f.model.plan = {"reply": "Noted.", "action": None}
        self.f.turn("Let's discuss lunch.")
        self.assertIsNone(self.turn(TEXT)["action_id"])
        self.assertEqual(self.count(), 0)
        self.assertEqual(self.f.http.calls, self.before)

    def test_exact_duplicate_after_fresh_read_does_not_schedule_twice(self):
        from imperium.pilot import gmail_reply_conversation as display

        self.assertTrue(self.h.ack())
        a, r = self.review(self.turn(TEXT))
        self.finish(a, r)
        self.f.model.plan = {
            "reply": "",
            "action": {"name": "gmail.read", "arguments": {"message_id": "source1"}},
        }
        read = self.f.turn("Read Gmail message source1.")["action_id"]
        r = local_review.prepare(self.f.session, read)
        self.assertEqual(local_review.approve(self.f.session, read, r["digest"]), "approved")
        self.assertTrue(local_review.run_approved(self.f.pilot, "owner", read))
        s = local_review.status(self.f.session, read)
        p = s["gmail_reply_followup"]
        self.assertTrue(
            display.acknowledge_display(
                self.f.session,
                action_id=read,
                digest=s["digest"],
                source_digest=p["source_digest"],
                receipt_digest=p["receipt_digest"],
                generation=p["generation"],
                scope=p["scope"],
            )
        )
        self.assertIsNone(self.turn(TEXT)["action_id"])
        self.assertEqual(self.count(), 1)
        self.assertEqual(self.f.http.send_count, 0)

    def test_ambiguous_bare_hour_retains_explicit_day_for_clarification(self):
        self.assertTrue(self.h.ack())
        q = self.turn("Remind me to reply to that email tomorrow at 3", ack=True)
        self.assertEqual(q["text"], reminder.QUESTION_TIME_TOMORROW)
        a, r = self.review(self.turn("3 PM"))
        self.finish(a, r)
