"""Exact on-demand briefing fixture tests with no carrier or real provider."""

from copy import deepcopy
from datetime import datetime, timezone
import unittest
from unittest.mock import patch
from imperium.pilot import local_review, studio_briefing_now as now, studio_saved_briefing as saved
from imperium.pilot.local_voice import LocalVoiceSession
from test_pilot_local_review import LocalReviewTests


class BriefingNowTests(unittest.TestCase):
    def setUp(self):
        f = LocalReviewTests()
        f.setUp()
        self.addCleanup(f.doCleanups)
        self.f = f
        self.store = f.store
        self.pilot = f.pilot
        f.session.close()
        self.session = f.session = LocalVoiceSession(
            self.pilot, "owner", browser_live=lambda: True, studio_origin=True
        )
        self.session.local_review_enabled = True
        self.addCleanup(self.session.close)
        self.store.set_preferences(
            "owner", {"briefing_categories": ["meetings", "completed"], "briefing_public_sources": []}
        )
        self.store.grant("owner", "calendar.list", {"calendar_id": "primary"}, f.now + 3600)
        self.title = "Synthetic <literal> workshop"
        self.f.http.events[("primary", "fixture-briefing")] = {
            "id": "fixture-briefing",
            "summary": self.title,
            "start": {"dateTime": datetime.fromtimestamp(f.now + 3600, timezone.utc).isoformat()},
            "end": {"dateTime": datetime.fromtimestamp(f.now + 7200, timezone.utc).isoformat()},
        }
        self.events = deepcopy(f.http.events)

    def turn(self, text="Prepare a briefing now"):
        with patch.object(self.f.model, "respond", side_effect=AssertionError("model must not be called")):
            return self.session.generate(text, *self.session.begin(text, browser_request="e" * 24))

    def proposal(self):
        reply = self.turn()
        action = reply["action_id"]
        self.assertIsNotNone(action, reply)
        review = local_review.prepare(self.session, action)
        self.assertIsNotNone(review)
        self.assertEqual(review["operation"], now.OP)
        self.assertEqual(self.store.task(action)["state"], "proposed")
        return action, review

    def view(self):
        return saved.project(self.session, self.session.context_generation(), self.session.generation)

    def assert_no_external_writes(self):
        self.assertEqual(self.f.http.events, self.events)
        self.assertEqual(self.f.http.send_count, 0)
        self.f.assert_no_carrier()
        with self.store.read_db() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM schedules").fetchone()[0], 0)

    def test_review_then_one_actual_read_and_local_snapshot_no_sms(self):
        a, r = self.proposal()
        self.assertIn("Primary Calendar", r["arguments"]["calendar_source"])
        self.assertEqual(self.f.http.calls, [])
        self.assertFalse(self.store.approve("owner", a))
        self.assertFalse(local_review.run_approved(self.pilot, "owner", a))
        self.assertEqual(local_review.approve(self.session, a, r["digest"]), "approved")
        self.assertTrue(local_review.run_approved(self.pilot, "owner", a))
        self.assertEqual(self.store.task(a)["state"], "verified", self.store.task(a)["error"])
        receipt = self.store.task(a)["result"]
        self.assertEqual(receipt["calendar_query"], now._window(self.f.now))
        self.assertEqual(len(self.f.http.calls), 1)
        self.assertIn(self.title, self.view()["content"])
        self.assertEqual(self.view()["coverage"][0]["status"], "retrieved")
        status = local_review.status(self.session, a)
        self.assertTrue(status["verified"])
        self.assertIn(self.title, status["receipt"])
        self.assertNotIn("sources", status["result"])
        self.assertFalse(local_review.run_approved(self.pilot, "owner", a))
        self.assertEqual(len(self.f.http.calls), 1)
        self.assert_no_external_writes()

    def test_missing_permission_truthful_partial_no_provider_read(self):
        self.store.revoke("owner", "calendar.list")
        # Granular revoke may advance epoch; reopen active normal profile.
        self.session.close()
        self.session = self.f.session = LocalVoiceSession(
            self.pilot, "owner", browser_live=lambda: True, studio_origin=True
        )
        self.session.local_review_enabled = True
        self.addCleanup(self.session.close)
        a, r = self.proposal()
        self.assertIn("Unavailable", r["arguments"]["calendar_source"])
        self.assertEqual(local_review.approve(self.session, a, r["digest"]), "approved")
        self.assertTrue(local_review.run_approved(self.pilot, "owner", a))
        self.assertEqual(self.store.task(a)["state"], "verified", self.store.task(a)["error"])
        self.assertEqual(self.f.http.calls, [])
        view = self.view()
        self.assertEqual(view["coverage"][0]["status"], "not-retrieved")
        self.assertIn("unavailable", view["content"])
        self.assertNotIn(self.title, view["content"])
        self.assert_no_external_writes()

    def test_categories_changed_after_proposal_and_grant_revoked_after_approval(self):
        a, r = self.proposal()
        self.store.set_preferences("owner", {"briefing_categories": ["completed"]})
        self.assertEqual(local_review.approve(self.session, a, r["digest"]), "unavailable")
        self.assertEqual(self.f.http.calls, [])
        self.store.set_preferences("owner", {"briefing_categories": ["meetings", "completed"]})
        with self.store.db() as db:
            self.store._cancel(db, "owner", a)
        a, r = self.proposal()
        self.assertEqual(local_review.approve(self.session, a, r["digest"]), "approved")
        self.store.revoke("owner", "calendar.list")
        local_review.run_approved(self.pilot, "owner", a)
        self.assertNotEqual(self.store.task(a)["state"], "verified")
        self.assertEqual(self.f.http.calls, [])

    def test_duplicate_pending_and_expired_review_do_not_fetch(self):
        a, r = self.proposal()
        self.assertIsNone(self.turn()["action_id"])
        self.assertEqual(self.f.http.calls, [])
        self.f.now += 601
        self.assertEqual(local_review.approve(self.session, a, r["digest"]), "unavailable")
        self.assertFalse(local_review.run_approved(self.pilot, "owner", a))

    def test_receipt_corruption_and_disconnect_erases_retained_snapshot(self):
        a, r = self.proposal()
        self.assertEqual(local_review.approve(self.session, a, r["digest"]), "approved")
        self.assertTrue(local_review.run_approved(self.pilot, "owner", a))
        old = self.store.task(a)["result"]
        self.assertIsNotNone(self.view())
        with self.store.db() as db:
            db.execute("DELETE FROM activity WHERE task_id=? AND event='studio-briefing-now-verified'", (a,))
        self.assertIsNone(self.view())
        self.assertFalse(local_review.status(self.session, a)["verified"])
        # Restore actual task result and exercise existing disconnect scrub.
        self.assertEqual(self.store.task(a)["result"], old)
        self.store.revoke("owner", "google")
        self.assertIsNone(self.store.task(a)["result"])
        self.assertIsNone(self.view())
        self.assertEqual(len(self.f.http.calls), 1)
        self.assert_no_external_writes()

    def test_private_and_plain_information_requests_do_not_mint_review(self):
        for text in (
            "What was my latest briefing?",
            "When is my briefing?",
            "Schedule my briefing",
            "Prepare a briefing for James",
        ):
            self.assertFalse(now.recognizes(text))
        self.session.generate("Company on habitat", *self.session.begin("Company on habitat"))
        reply = self.turn()
        self.assertIsNone(reply["action_id"])
        self.assertEqual(self.f.http.calls, [])

    def test_partial_provider_page_retains_honest_coverage(self):
        from test_pilot_google import Response

        self.f.http.override = lambda method, url, kw: Response(
            {
                "items": list(self.events.values()),
                "timeZone": "America/Chicago",
                "nextPageToken": "fixture-next",
            }
        )
        a, r = self.proposal()
        self.assertEqual(local_review.approve(self.session, a, r["digest"]), "approved")
        self.assertTrue(local_review.run_approved(self.pilot, "owner", a))
        self.assertEqual(self.store.task(a)["state"], "verified")
        view = self.view()
        self.assertIn("incomplete page", view["coverage"][0]["coverage"])
        self.assertIn("incomplete page", view["content"])
        self.assertEqual(len(self.f.http.calls), 1)
        self.assert_no_external_writes()

    def test_revoke_during_provider_boundary_no_stale_snapshot(self):
        a, r = self.proposal()
        self.assertEqual(local_review.approve(self.session, a, r["digest"]), "approved")
        self.f.http.before = lambda: self.store.revoke("owner", "calendar.list")
        local_review.run_approved(self.pilot, "owner", a)
        self.assertNotEqual(self.store.task(a)["state"], "verified")
        self.assertIsNone(self.view())
        self.assertEqual(len(self.f.http.calls), 1)
        self.assert_no_external_writes()

    def test_crash_issuing_not_replayed_or_recorded_as_done(self):
        a, r = self.proposal()
        self.assertEqual(local_review.approve(self.session, a, r["digest"]), "approved")
        task = local_review._claim(self.pilot, "owner", a)
        self.assertTrue(self.store.mark_issuing(task))
        self.f.now += 121
        self.assertFalse(local_review.run_approved(self.pilot, "owner", a))
        self.assertEqual(self.store.task(a)["state"], "uncertain")
        self.assertFalse(local_review.run_approved(self.pilot, "owner", a))
        self.assertEqual(self.f.http.calls, [])
        self.assertIsNone(self.view())
        self.assert_no_external_writes()

    def test_cancel_exact_proposal_before_approval(self):
        a, r = self.proposal()
        self.assertTrue(local_review.cancel(self.session, a, r["digest"]))
        self.assertFalse(local_review.run_approved(self.pilot, "owner", a))
        self.assertEqual(self.store.task(a)["state"], "cancelled")
        self.assertEqual(self.f.http.calls, [])
        self.assertIsNone(self.view())

    def test_expired_unapproved_proposal_no_longer_blocks_fresh_exact_request(self):
        old, review = self.proposal()
        self.f.now += 601
        newer, proposal = self.proposal()
        self.assertNotEqual(old, newer)
        self.assertEqual(local_review.approve(self.session, old, review["digest"]), "unavailable")
        self.assertFalse(local_review.run_approved(self.pilot, "owner", old))
        self.assertEqual(self.f.http.calls, [])
        self.assertEqual(local_review.approve(self.session, newer, proposal["digest"]), "approved")
        self.assertTrue(local_review.run_approved(self.pilot, "owner", newer))
        self.assertEqual(self.store.task(newer)["state"], "verified")
        self.assertEqual(len(self.f.http.calls), 1)
        self.assert_no_external_writes()
