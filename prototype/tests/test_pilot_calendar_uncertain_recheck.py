"""Existing owner voice Calendar reconciliation on exact form fixture (no live provider)."""

import unittest
from imperium.pilot import local_review, studio_activity
from unittest.mock import patch
from imperium.pilot.contracts import ProviderError
from imperium.pilot.local_voice import LocalVoiceSession
import test_pilot_studio_calendar_entry_workflow as fixture

OWNER = fixture.OWNER


class CalendarUncertainRecheckTests(unittest.TestCase):
    def setUp(self):
        self.f = fixture.StudioCalendarEntryWorkflow()
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.store, self.pilot, self.http = self.f.store, self.f.pilot, self.f.http
        self.tokens = self.f.f.tokens

    def uncertain(self):
        action, _ = self.f.proposal()
        self.f.approve(action)
        self.http.fail_create = "after"
        self.assertTrue(local_review.run_approved(self.pilot, OWNER, action))
        self.assertEqual(self.store.task(action)["state"], "uncertain")
        self.assertEqual([call[0] for call in self.http.calls], ["GET", "POST"])
        self.assertEqual(self.http.create_count, 1)
        [(calendar, remote_id)] = self.http.events
        self.assertEqual(calendar, "primary")
        return action, remote_id

    def recheck(self):
        return self.f.turn("Please check Google again.")

    def calls_since_initial(self):
        return self.http.calls[2:]

    def assert_only_exact_get(self, remote_id):
        calls = self.calls_since_initial()
        self.assertEqual([call[0] for call in calls], ["GET"])
        self.assertTrue(calls[0][1].endswith("/calendars/primary/events/" + remote_id))
        self.assertEqual(self.http.create_count, 1)
        self.assertEqual(len(self.http.events), 1)
        with self.store.read_db() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM tasks WHERE kind='action'").fetchone()[0], 1)
        self.f.assert_no_carrier_or_model()

    def assert_no_recheck(self, action):
        self.assertEqual(self.calls_since_initial(), [])
        self.assertEqual(self.store.task(action)["state"], "uncertain")
        self.assertEqual(self.http.create_count, 1)
        self.f.assert_no_carrier_or_model()

    def test_natural_current_owner_recheck_exact_original_id_no_post(self):
        action, remote_id = self.uncertain()
        before = self.store.task(action)
        reply = self.recheck()
        final = self.store.task(action)
        self.assertEqual(final["state"], "verified")
        self.assertEqual(final["result"]["external_id"], remote_id)
        self.assertEqual(final["result"]["data"]["summary"], fixture.FORM["summary"])
        self.assertEqual(final["args"], before["args"])
        self.assertEqual(final["action_digest"], before["action_digest"])
        self.assertEqual(final["approved_until"], before["approved_until"])
        self.assertIsNone(reply.get("action_id"))
        self.assert_only_exact_get(remote_id)
        self.assertFalse(local_review.run_approved(self.pilot, OWNER, action))
        self.assertEqual(self.http.create_count, 1)

    def test_fresh_session_exact_status_then_recheck_expired_original_approval(self):
        action, remote_id = self.uncertain()
        self.f.session.close()
        self.f.f.now = self.store.task(action)["approved_until"] + 1
        self.f.session = self.f.f.session = LocalVoiceSession(self.pilot, OWNER)
        self.f.session.local_review_enabled = True
        self.addCleanup(self.f.session.close)
        self.assertLess(self.store.task(action)["approved_until"], self.f.f.now)
        status = self.f.turn("status " + action)
        self.assertIsNone(status.get("action_id"))
        self.assertEqual(self.calls_since_initial(), [])
        reply = self.recheck()
        self.assertIsNone(reply.get("action_id"))
        self.assertEqual(self.store.task(action)["state"], "verified")
        self.assert_only_exact_get(remote_id)

    def test_missing_exact_protected_operation_no_read_or_write(self):
        action, _ = self.uncertain()
        with self.tokens._db() as db:
            db.execute("DELETE FROM operations WHERE account=? AND operation_id=?", (OWNER, action))
        self.recheck()
        self.assert_no_recheck(action)

    def test_provider_mismatching_external_state_remains_uncertain(self):
        action, remote_id = self.uncertain()
        self.http.events[("primary", remote_id)]["summary"] = "Changed elsewhere"
        reply = self.recheck()
        self.assertIsNone(reply.get("action_id"))
        self.assertEqual(self.store.task(action)["state"], "uncertain")
        self.assert_only_exact_get(remote_id)

    def test_private_scope_does_not_inspect_or_repost_old_event(self):
        action, _ = self.uncertain()
        self.f.turn("Company on habitat")
        self.recheck()
        self.assert_no_recheck(action)

    def test_changed_google_subject_does_not_read_old_event(self):
        action, _ = self.uncertain()
        original = self.tokens.load(OWNER)
        self.tokens.save(
            OWNER,
            original
            | {
                "subject": "different-fixture-subject",
                "email": "other@example.test",
                "access_token": "different-fixture-token",
            },
        )
        try:
            self.recheck()
        except ProviderError:
            pass  # Current owner session can be retired by changed connection.
        self.assert_no_recheck(action)

    def test_changed_google_subject_during_exact_get_drops_late_result(self):
        action, remote_id = self.uncertain()
        original = self.tokens.load(OWNER)
        self.http.before = lambda: self.tokens.save(
            OWNER,
            original
            | {
                "subject": "different-fixture-subject",
                "email": "other@example.test",
                "access_token": "different-fixture-token",
            },
        )
        try:
            self.recheck()
        except ProviderError:
            pass
        self.assertEqual(self.store.task(action)["state"], "uncertain")
        self.assert_only_exact_get(remote_id)

    def direct(self, action, *, background=False):
        text = "RECHECK " + action
        with patch.object(self.f.f.model, "respond", side_effect=AssertionError("exact recheck used model")):
            generation, event_id, token = self.f.session.begin(text, browser_request="1" * 24)
            return self.f.session.generate(text, generation, event_id, token, background_recheck=background)

    def test_explicit_activity_recheck_background_exact_action_after_rejoin(self):
        action, remote_id = self.uncertain()
        original = self.store.task(action)
        self.f.session.close()
        self.f.f.now = original["approved_until"] + 1
        self.f.session = self.f.f.session = LocalVoiceSession(self.pilot, OWNER)
        self.f.session.local_review_enabled = True
        self.addCleanup(self.f.session.close)
        detail = studio_activity.detail(self.f.session, action, 0)
        self.assertIs(detail.get("calendar_recheck_available"), True, detail)
        self.assertEqual(self.calls_since_initial(), [])
        reply = self.direct(action, background=True)
        work = reply["timing"]["work_recheck"]
        self.assertEqual(work["target"], action)
        self.assertEqual(self.calls_since_initial(), [])
        self.assertTrue(self.pilot.run_once())
        self.assertEqual(self.store.task(work["job"])["state"], "verified")
        final = self.store.task(action)
        self.assertEqual(final["state"], "verified")
        self.assertEqual(final["args"], original["args"])
        self.assertEqual(final["approved_until"], original["approved_until"])
        self.assertNotIn("calendar_recheck_available", studio_activity.detail(self.f.session, action, 0))
        self.direct(action)
        self.assert_only_exact_get(remote_id)

    def test_direct_missing_journal_does_not_offer_or_read(self):
        action, _ = self.uncertain()
        with self.tokens._db() as db:
            db.execute("DELETE FROM operations WHERE account=? AND operation_id=?", (OWNER, action))
        self.assertNotIn("calendar_recheck_available", studio_activity.detail(self.f.session, action, 0))
        self.direct(action)
        self.assert_no_recheck(action)

    def test_explicit_direct_wrong_task_digest_no_offer_or_check(self):
        action, _ = self.uncertain()
        with self.store.db() as db:
            db.execute("UPDATE tasks SET action_digest=? WHERE id=?", ("0" * 64, action))
        self.assertIsNone(studio_activity.detail(self.f.session, action, 0))
        self.direct(action)
        self.assert_no_recheck(action)

    def test_direct_private_or_changed_subject_cannot_read(self):
        action, _ = self.uncertain()
        original = self.tokens.load(OWNER)
        self.tokens.save(
            OWNER, original | {"subject": "different-fixture-subject", "email": "other@example.test"}
        )
        try:
            detail = studio_activity.detail(self.f.session, action, 0)
            self.assertFalse(detail and detail.get("calendar_recheck_available"))
            self.direct(action)
        except ProviderError:
            pass
        self.assert_no_recheck(action)
        # Restore only the synthetic record, then select a private context.
        self.tokens.save(OWNER, original)
        self.f.turn("Company on habitat")
        self.direct(action)
        self.assert_no_recheck(action)

    def test_direct_changed_subject_during_get_drops_result(self):
        action, remote_id = self.uncertain()
        original = self.tokens.load(OWNER)
        self.http.before = lambda: self.tokens.save(
            OWNER, original | {"subject": "different-fixture-subject", "email": "other@example.test"}
        )
        try:
            self.direct(action)
        except ProviderError:
            pass
        self.assertEqual(self.store.task(action)["state"], "uncertain")
        self.assert_only_exact_get(remote_id)


if __name__ == "__main__":
    unittest.main()
