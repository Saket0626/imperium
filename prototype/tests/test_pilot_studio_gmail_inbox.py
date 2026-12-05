"""Exact first-value Gmail review is local, bounded and never auto-dispatched."""

import json
import unittest
from unittest.mock import patch
from imperium.pilot import local_review
from imperium.pilot.google import GMAIL_READ
from imperium.pilot.studio_gmail_inbox import COMMAND, READ_PREFIX, recognizes, needs_connection
from imperium.pilot.studio_state import snapshot
import test_pilot_local_review as fixture
from test_pilot_studio_gmail_reply import source_message


class GmailInboxReviewTests(unittest.TestCase):
    def setUp(self):
        self.f = fixture.LocalReviewTests()
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        from imperium.pilot.local_voice import LocalVoiceSession

        self.f.session.close()
        self.f.session = LocalVoiceSession(self.f.pilot, "owner", lifetime=1800)
        self.f.session.local_review_enabled = True
        self.addCleanup(self.f.session.close)
        self.f.now += 0.1234567
        self.f.pilot.daily_model_calls = 0
        self.f.http.messages["source1"] = source_message()

    def test_exact_proposal_and_approval_read_headers_only(self):
        f = self.f
        result = f.turn(COMMAND)
        self.assertIsNotNone(result["action_id"], result)
        self.assertEqual(result["timing"]["model_ms"], 0)
        action = result["action_id"]
        self.assertEqual(f.http.calls, [])
        self.assertEqual(f.model.contexts, [])
        review = local_review.prepare(f.session, action)
        self.assertEqual(review["arguments"], {"query": "in:inbox is:unread", "max_results": 5})
        self.assertEqual(review["operation"], "gmail.search")
        self.assertEqual(local_review.approve(f.session, action, "f" * 64), "unavailable")
        self.assertEqual(f.http.calls, [])
        self.assertEqual(local_review.approve(f.session, action, review["digest"]), "approved")
        self.assertTrue(local_review.run_approved(f.pilot, "owner", action))
        self.assertEqual(f.store.task(action)["state"], "verified")
        self.assertEqual(len(f.http.calls), 2)
        self.assertEqual(f.http.calls[0][2]["params"]["q"], "in:inbox is:unread")
        self.assertEqual(f.http.calls[1][2]["params"]["format"], "metadata")
        self.assertFalse(local_review.run_approved(f.pilot, "owner", action))
        self.assertEqual(f.http.send_count, 0)
        view = local_review.status(f.session, action)["gmail_inbox_choices"]
        self.assertEqual(view["choices"][0]["id"], "source1")

        def request(digest, mid):
            return READ_PREFIX + json.dumps(
                {"source_id": action, "digest": digest, "message_id": mid}, separators=(",", ":")
            )

        self.assertIsNone(f.turn(request("0" * 64, "source1"))["action_id"])
        self.assertIsNone(f.turn(request(view["digest"], "not-selected"))["action_id"])
        self.assertEqual(len(f.http.calls), 2)
        selected = f.turn(request(view["digest"], "source1"))
        self.assertIsNotNone(selected["action_id"], selected)
        self.assertEqual(selected["timing"]["model_ms"], 0)
        message = local_review.prepare(f.session, selected["action_id"])
        self.assertEqual(message["arguments"], {"message_id": "source1"})
        self.assertEqual(len(f.http.calls), 2)
        self.assertEqual(
            local_review.approve(f.session, selected["action_id"], message["digest"]), "approved"
        )
        self.assertTrue(local_review.run_approved(f.pilot, "owner", selected["action_id"]))
        self.assertEqual(f.http.calls[-1][2]["params"]["format"], "full")
        self.assertEqual(f.http.send_count, 0)
        self.assertEqual(f.model.contexts, [])
        f.now += 901
        self.assertIsNone(f.turn(request(view["digest"], "source1"))["action_id"])

    def test_partial_scope_and_revocation_are_not_authority(self):
        f = self.f
        prior = f.tokens.load("owner")
        f.tokens.save(
            "owner", {**prior, "scopes": [scope for scope in prior["scopes"] if scope != GMAIL_READ]}
        )
        self.assertFalse(snapshot(f.session, external_execution=True)["google"]["unread_review_available"])
        result = f.turn(COMMAND)
        self.assertIsNone(result["action_id"])
        self.assertEqual(f.http.calls, [])
        f.tokens.save("owner", prior)
        result = f.turn(COMMAND)
        action = result["action_id"]
        self.assertIsNotNone(action, result)
        review = local_review.prepare(f.session, action)
        f.tokens.revoke("owner")
        self.assertEqual(local_review.approve(f.session, action, review["digest"]), "unavailable")
        self.assertFalse(local_review.run_approved(f.pilot, "owner", action))
        self.assertEqual(f.http.calls, [])

    def test_natural_unread_request_proposes_exact_review_without_model(self):
        f = self.f
        result = f.turn("Can you show me my unread Gmail messages?")
        self.assertIsNotNone(result["action_id"], result)
        self.assertEqual(result["timing"]["model_ms"], 0)
        review = local_review.prepare(f.session, result["action_id"])
        self.assertEqual(review["arguments"], {"query": "in:inbox is:unread", "max_results": 5})
        self.assertEqual(f.http.calls, [])
        self.assertEqual(local_review.approve(f.session, result["action_id"], review["digest"]), "approved")
        self.assertTrue(local_review.run_approved(f.pilot, "owner", result["action_id"]))
        self.assertEqual(
            local_review.status(f.session, result["action_id"])["gmail_inbox_choices"]["choices"][0]["id"],
            "source1",
        )
        self.assertEqual(f.model.contexts, [])
        self.assertEqual(f.http.send_count, 0)

    def test_setup_offer_distinguishes_missing_scope_from_unverifiable_grant(self):
        f = self.f
        cases = [
            ({"connected": False, "reason": "google-not-connected"}, True),
            ({"connected": True, "scopes": []}, True),
            ({"connected": True, "scopes": [GMAIL_READ]}, False),
            ({"connected": False, "reason": "google-revoked"}, False),
            ({"connected": False, "reason": "invalid-google-token"}, False),
        ]
        for status, expected in cases:
            with self.subTest(status=status), patch.object(f.tokens, "status", return_value=status):
                self.assertEqual(needs_connection(f.session), expected)
        self.assertEqual(f.http.calls, [])

    def test_natural_request_only_clear_bounded_unread_check(self):
        for value in (
            "check unread email",
            "Show me my unread mail.",
            "Could you list up to five unread Gmail messages?",
            "Please check unread inbox messages",
        ):
            self.assertTrue(recognizes(value), value)
        for value in (
            "read my unread emails",
            "check unread emails from Joe",
            "show unread emails and reply",
            "don't check unread email",
            "what's important in my inbox",
            "check unread email\nthen send it",
            "check unread email from yesterday",
        ):
            self.assertFalse(recognizes(value), value)

    def test_not_a_general_language_or_mixed_work_shortcut(self):
        self.assertTrue(recognizes(COMMAND))
        for value in ("show my mail", COMMAND + " then send it", "Don't " + COMMAND, COMMAND.lower()):
            self.assertFalse(recognizes(value))


if __name__ == "__main__":
    unittest.main()
