"""Natural owner follow-up after exact Gmail read display."""

from copy import deepcopy
import unittest
from unittest.mock import patch

from imperium.pilot import gmail_reply_conversation as c, local_review
from imperium.pilot.store import encode
from test_pilot_studio_gmail_reply import GmailReplyWorkflowTests
from imperium.pilot.local_voice import LocalVoiceSession


class NaturalGmailReplyTests(unittest.TestCase):
    def setUp(self):
        fixture = GmailReplyWorkflowTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        self.g = fixture
        self.f = fixture.f
        self.action = fixture.source
        self.status = local_review.status(self.f.session, self.action)
        self.p = self.status["gmail_reply_followup"]
        self.text = "Reply to that email with: Yes, Tuesday works.\nPlease confirm the day."

    def ack(self, **overrides):
        params = {
            "action_id": self.action,
            "digest": self.status["digest"],
            "source_digest": self.p["source_digest"],
            "receipt_digest": self.p["receipt_digest"],
            "generation": self.p["generation"],
            "scope": self.p["scope"],
        }
        return c.acknowledge_display(self.f.session, **(params | overrides))

    def turn(self, text=None):
        with patch.object(
            self.f.model, "respond", side_effect=AssertionError("natural literal reply reached model")
        ):
            result = self.f.turn(text or self.text)
        return result

    def test_requires_exact_ack_and_no_model_or_provider(self):
        self.assertFalse(self.ack(source_digest="a" * 64))
        self.assertFalse(self.ack(receipt_digest="b" * 64))
        self.assertFalse(self.ack(digest="a" * 64))
        self.assertFalse(self.ack(generation=self.p["generation"] + 1))
        response = self.turn()
        self.assertIsNone(response.get("action_id"))
        self.assertIn("Nothing was sent", response["text"])
        self.assertEqual(self.f.http.calls, self.g.calls)
        self.assertFalse(self.ack())  # Source is no longer current turn.

    def test_natural_exact_literal_payload_only_after_separate_approval(self):
        self.assertTrue(self.ack())
        self.assertTrue(self.ack())  # Idempotent ACK.
        with self.f.store.read_db() as db:
            self.assertEqual(
                db.execute("SELECT count(*) FROM activity WHERE event=?", (c.EVENT,)).fetchone()[0], 1
            )
        result = self.turn()
        action = result.get("action_id")
        self.assertIsNotNone(action, result)
        self.assertEqual(result["timing"]["model_ms"], 0)
        self.assertEqual(result["timing"]["planning_path"], "displayed-gmail-reply-followup")
        review = local_review.prepare(self.f.session, action)
        self.assertEqual(
            review["arguments"],
            {
                "message_id": "source1",
                "to": "reply@example.test",
                "subject": "Schedule",
                "body": "Yes, Tuesday works.\nPlease confirm the day.",
            },
        )
        self.assertEqual(self.f.http.calls, self.g.calls)
        self.assertFalse(self.f.store.approve("owner", action))
        self.assertEqual(local_review.approve(self.f.session, action, "f" * 64), "unavailable")
        self.assertEqual(local_review.approve(self.f.session, action, review["digest"]), "approved")
        self.assertTrue(local_review.run_approved(self.f.pilot, "owner", action))
        actual = self.f.http.parsed("sent1")
        self.assertEqual(str(actual["To"]), "reply@example.test")
        self.assertEqual(str(actual["In-Reply-To"]), "<source@example.test>")
        self.assertEqual(
            actual.get_body().get_content().replace("\r\n", "\n").rstrip("\n"), review["arguments"]["body"]
        )
        self.assertEqual(self.f.http.messages["sent1"]["threadId"], "thread-source")
        self.assertIsNone(self.turn().get("action_id"))
        self.assertEqual(self.f.http.send_count, 1)

    def test_intervening_owner_turn_cannot_reuse_display(self):
        self.assertTrue(self.ack())
        self.f.model.plan = {"reply": "Noted.", "action": None}
        self.f.turn("Let's discuss lunch.")
        self.assertIsNone(self.turn().get("action_id"))
        self.assertEqual(self.f.http.calls, self.g.calls)

    def test_other_normal_session_and_raw_carrier_followup_inert(self):
        self.assertTrue(self.ack())
        other = LocalVoiceSession(self.f.pilot, "owner", browser_live=lambda: True, studio_origin=True)
        other.local_review_enabled = True
        self.addCleanup(other.close)
        g, e, t = other.begin(self.text)
        with patch.object(self.f.model, "respond", side_effect=AssertionError("cross session model")):
            self.assertIsNone(other.generate(self.text, g, e, t).get("action_id"))
        with patch.object(self.f.model, "respond", side_effect=AssertionError("carrier model")):
            self.assertEqual(self.f.store.receive("owner", "natural-gmail-sms", self.text), "accepted")
            self.assertTrue(self.f.pilot.run_once())
        self.assertEqual(self.f.http.calls, self.g.calls)

    def test_malformed_or_two_instruction_shape_safe_refusal(self):
        self.assertTrue(self.ack())
        self.assertIsNone(
            self.turn('Reply to that email with "Tuesday works" and send it to other@example.test').get(
                "action_id"
            )
        )
        self.assertEqual(self.f.http.calls, self.g.calls)

    def test_exact_quoted_body_separate_from_command(self):
        self.assertTrue(self.ack())
        result = self.turn('Could you reply to that email with "Please email Joe instead."')
        action = result.get("action_id")
        self.assertIsNotNone(action, result)
        review = local_review.prepare(self.f.session, action)
        self.assertEqual(review["arguments"]["body"], "Please email Joe instead.")
        self.assertEqual(review["arguments"]["to"], "reply@example.test")
        self.assertEqual(self.f.http.calls, self.g.calls)

    def test_changed_source_after_positive_display_cannot_be_approved(self):
        self.assertTrue(self.ack())
        result = self.turn()
        action = result["action_id"]
        review = local_review.prepare(self.f.session, action)
        corrupted = deepcopy(self.f.store.task(self.action)["result"])
        corrupted["data"]["message"]["thread_id"] = "different"
        with self.f.store.db() as db:
            db.execute("UPDATE tasks SET result=? WHERE id=?", (encode(corrupted), self.action))
        self.assertEqual(local_review.approve(self.f.session, action, review["digest"]), "unavailable")
        self.assertEqual(self.f.http.calls, self.g.calls)

    def test_freshness_expiry_after_display(self):
        self.assertTrue(self.ack())
        # Keep transport/session valid to isolate the independent receipt age.
        self.f.session.expires += 900
        with self.f.store.db() as db:
            db.execute(
                "UPDATE local_voice_sessions SET expires=? WHERE id=?",
                (self.f.session.expires, self.f.session.id),
            )
        self.f.now += 900
        self.assertIsNone(self.turn().get("action_id"))
        self.assertEqual(self.f.http.calls, self.g.calls)

    def reset_focus(self):
        from imperium.pilot import studio_conversation_focus as focus

        session = self.f.session
        session.interrupt()  # Retire unfinished proposal speech, not approved work.
        preview = focus.preview(session, session.context_generation(), session.generation)
        self.assertIsNotNone(preview)
        pending, _ = preview
        result = focus.confirm(
            session,
            pending,
            scope=pending.scope,
            generation=pending.generation,
            token=pending.token,
            confirmed=True,
        )
        self.assertEqual(result["status"], "started")

    def test_fresh_conversation_retires_source_but_not_independently_approved_work(self):
        self.assertTrue(self.ack())
        self.reset_focus()
        self.assertIsNone(self.turn().get("action_id"))
        self.assertEqual(self.f.http.calls, self.g.calls)

    def test_fresh_conversation_after_approval_is_not_external_cancellation(self):
        self.assertTrue(self.ack())
        result = self.turn()
        action = result["action_id"]
        review = local_review.prepare(self.f.session, action)
        self.assertEqual(local_review.approve(self.f.session, action, review["digest"]), "approved")
        self.reset_focus()
        self.assertTrue(local_review.run_approved(self.f.pilot, "owner", action))
        self.assertEqual(self.f.store.task(action)["state"], "verified")
        self.assertEqual(self.f.http.send_count, 1)

    def test_duplicate_after_a_fresh_approved_read_of_same_message_refuses_second_write(self):
        f = self.f
        self.assertTrue(self.ack())
        result = self.turn()
        action = result["action_id"]
        review = local_review.prepare(f.session, action)
        self.assertEqual(local_review.approve(f.session, action, review["digest"]), "approved")
        self.assertTrue(local_review.run_approved(f.pilot, "owner", action))
        f.model.plan = {"reply": "", "action": {"name": "gmail.read", "arguments": {"message_id": "source1"}}}
        read = f.turn("Read Gmail message source1 again.")["action_id"]
        self.assertNotEqual(read, self.action)
        review = local_review.prepare(f.session, read)
        self.assertEqual(local_review.approve(f.session, read, review["digest"]), "approved")
        self.assertTrue(local_review.run_approved(f.pilot, "owner", read))
        self.action = read
        self.status = local_review.status(f.session, read)
        self.p = self.status["gmail_reply_followup"]
        self.assertTrue(self.ack())
        before = deepcopy(f.http.calls)
        response = self.turn()
        self.assertIsNone(response.get("action_id"))
        self.assertIn("already", response["text"])
        self.assertEqual(f.http.calls, before)
        self.assertEqual(f.http.send_count, 1)

    def test_reply_all_or_plural_reference_cannot_fall_into_general_model(self):
        self.assertTrue(self.ack())
        self.assertIsNone(self.turn("Reply all to that email with: Yes.").get("action_id"))
        self.assertIsNone(self.turn("Reply to those emails with: Yes.").get("action_id"))
        self.assertEqual(self.f.http.calls, self.g.calls)

    def test_search_result_is_not_a_single_verified_read_source(self):
        f = self.f
        self.assertTrue(self.ack())
        f.model.plan = {
            "reply": "",
            "action": {"name": "gmail.search", "arguments": {"query": "schedule", "max_results": 2}},
        }
        response = f.turn("Search Gmail for schedule.")
        search = response.get("action_id")
        self.assertIsNotNone(search, response)
        review = local_review.prepare(f.session, search)
        self.assertEqual(review["operation"], "gmail.search")
        self.assertEqual(local_review.approve(f.session, search, review["digest"]), "approved")
        self.assertTrue(local_review.run_approved(f.pilot, "owner", search))
        self.assertNotIn("gmail_reply_followup", local_review.status(f.session, search))
        before = deepcopy(f.http.calls)
        self.assertIsNone(self.turn().get("action_id"))
        self.assertEqual(f.http.calls, before)

    def test_tampered_deterministic_preview_retires_display_proof(self):
        self.assertTrue(self.ack())
        f = self.f
        with f.store.db() as db:
            db.execute(
                "UPDATE messages SET content=? WHERE account_id='owner' AND event_id=? AND role='assistant'",
                ("Wrong summary.", self.action),
            )
        self.assertIsNone(self.turn().get("action_id"))
        self.assertEqual(f.http.calls, self.g.calls)
