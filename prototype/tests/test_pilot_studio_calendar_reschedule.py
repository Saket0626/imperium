"""Selected verified personal Calendar event -> exact time-only reviewed update."""

from copy import deepcopy
import unittest
from unittest.mock import patch

from imperium.pilot import local_review, studio_calendar_reschedule as reschedule
from imperium.pilot.google import CALENDAR_EVENTS
from imperium.pilot.store import encode
from test_pilot_studio_combined_day_plan import CombinedDayPlanTests, event


class SelectedCalendarRescheduleTests(unittest.TestCase):
    def setUp(self):
        helper = CombinedDayPlanTests()
        helper.setUp()
        self.addCleanup(helper.doCleanups)
        self.h = helper
        self.f = helper.f
        self.http = self.f.base.http
        current = self.http.events[("primary", "event-1")]
        current.update(
            organizer={"self": True},
            eventType="default",
            description="Preserve description",
            extendedProperties={"private": {"other": "keep"}},
        )
        self.other = event("Calendar standup", "event-duplicate")
        self.other.update(organizer={"self": True}, eventType="default")
        self.http.events[("primary", "event-duplicate")] = self.other
        # Other event types/guest lists cannot supply an exact personal target.
        for name, changes in (
            ("guest", {"attendees": [{"email": "guest@example.test"}]}),
            ("recurring", {"recurringEventId": "master"}),
            ("locked", {"locked": True}),
            ("nondefault", {"eventType": "focusTime"}),
            ("omitted", {"attendeesOmitted": True}),
            ("other-organizer", {"organizer": {"self": False}}),
        ):
            row = event(name, name)
            row.update(organizer={"self": True}, eventType="default")
            row.update(changes)
            self.http.events[("primary", name)] = row
        source, r = helper.proposed()
        self.source = source
        status = helper.approve_run(source, r)
        self.assertEqual(status["state"], "verified")
        self.view = self.preview()
        self.assertIsNotNone(self.view)
        self.target = next(e for e in self.view["events"] if e["event_id"] == "event-1")
        self.form = (
            {k: self.view[k] for k in ("source_action_id", "source_digest", "timezone")}
            | {k: self.target[k] for k in ("event_id", "event_digest")}
            | {"start": "2026-11-16T13:15:00-06:00", "end": "2026-11-16T14:00:00-06:00"}
        )
        self.before = deepcopy(self.http.calls)

    def preview(self):
        f = self.f
        return reschedule.preview(
            f.session, f.session.context_generation(), f.session.generation, self.source
        )

    def turn(self, form=None):
        answer, _ = self.h.turn(reschedule.command(form or self.form))
        return answer

    def propose(self):
        answer = self.turn()
        action = answer.get("action_id")
        self.assertIsNotNone(action, answer)
        review = local_review.prepare(self.f.session, action)
        self.assertEqual(review["operation"], "calendar.update")
        self.assertEqual(
            review["arguments"],
            {
                "event_id": "event-1",
                "etag": '"v1"',
                "calendar_id": "primary",
                "summary": "Calendar standup",
                "start": self.form["start"],
                "end": self.form["end"],
                "timezone": "America/Chicago",
                "attendees": [],
                "send_updates": "none",
            },
        )
        self.assertEqual(self.http.calls, self.before)
        return action, review

    def approve(self, action, review):
        self.assertEqual(local_review.approve(self.f.session, action, review["digest"]), "approved")

    def test_exact_eligible_distinct_id_only_and_one_conditional_patch(self):
        self.assertEqual({x["event_id"] for x in self.view["events"]}, {"event-1", "event-duplicate"})
        action, r = self.propose()
        self.assertFalse(self.f.store.approve("owner", action))
        self.assertEqual(local_review.approve(self.f.session, action, "f" * 64), "unavailable")
        self.approve(action, r)
        self.assertTrue(local_review.run_approved(self.f.base.pilot, "owner", action))
        task = self.f.store.task(action)
        self.assertEqual(task["state"], "verified")
        actual = self.http.events[("primary", "event-1")]
        self.assertEqual(actual["start"]["dateTime"], self.form["start"])
        self.assertEqual(actual["end"]["dateTime"], self.form["end"])
        self.assertEqual(actual["summary"], r["arguments"]["summary"])
        self.assertEqual(actual["description"], "Preserve description")
        self.assertEqual(actual["extendedProperties"]["private"]["other"], "keep")
        self.assertEqual(self.http.events[("primary", "event-duplicate")], self.other)
        writes = [x for x in self.http.calls if x[0] == "PATCH"]
        self.assertEqual(len(writes), 1)
        self.assertEqual(writes[0][2]["headers"]["If-Match"], '"v1"')
        self.assertEqual(writes[0][2]["params"], {"sendUpdates": "none"})
        self.assertNotIn("attendees", writes[0][2]["json"])
        self.assertNotIn("description", writes[0][2]["json"])
        self.assertFalse(local_review.run_approved(self.f.base.pilot, "owner", action))
        self.assertIsNone(self.turn().get("action_id"))
        self.assertEqual(self.http.patch_count, 1)

    def test_forged_source_event_digest_and_noop_inert(self):
        for form in (
            self.form | {"source_digest": "a" * 64},
            self.form | {"event_digest": "b" * 64},
            self.form | {"event_id": "event-duplicate"},
            self.form | {"start": self.target["old_start"], "end": self.target["old_end"]},
        ):
            self.assertIsNone(self.turn(form).get("action_id"))
        self.assertEqual(self.http.calls, self.before)

    def test_version_changed_and_same_etag_guest_change_abort_before_write(self):
        a, r = self.propose()
        self.approve(a, r)
        self.http.events[("primary", "event-1")]["etag"] = '"v2"'
        self.assertTrue(local_review.run_approved(self.f.base.pilot, "owner", a))
        self.assertEqual(self.f.store.task(a)["state"], "failed")
        self.assertEqual(self.http.patch_count, 0)

    def test_same_etag_changed_guests_abort_without_removing_invitees(self):
        a, r = self.propose()
        self.approve(a, r)
        self.http.events[("primary", "event-1")]["attendees"] = [{"email": "new@example.test"}]
        self.assertTrue(local_review.run_approved(self.f.base.pilot, "owner", a))
        self.assertEqual(self.f.store.task(a)["state"], "failed")
        self.assertEqual(self.http.patch_count, 0)
        self.assertEqual(
            self.http.events[("primary", "event-1")]["attendees"], [{"email": "new@example.test"}]
        )

    def test_source_tamper_and_expiry_refuse_approval(self):
        a, r = self.propose()
        original = self.f.store.task(self.source)["result"]
        changed = deepcopy(original)
        changed["data"]["events"][0]["summary"] = "Changed"
        with self.f.store.db() as db:
            db.execute("UPDATE tasks SET result=? WHERE id=?", (encode(changed), self.source))
        self.assertEqual(local_review.approve(self.f.session, a, r["digest"]), "unavailable")
        with self.f.store.db() as db:
            db.execute("UPDATE tasks SET result=? WHERE id=?", (encode(original), self.source))
        self.f.clock_owner.now += reschedule.FRESH_SECONDS
        self.assertEqual(local_review.approve(self.f.session, a, r["digest"]), "unavailable")
        self.assertEqual(self.http.calls, self.before)

    def test_revoked_scope_after_approval_no_provider_read_or_write(self):
        a, r = self.propose()
        self.approve(a, r)
        tokens = self.f.base.tokens
        old = tokens.load("owner")
        tokens.save("owner", old | {"scopes": [s for s in old["scopes"] if s != CALENDAR_EVENTS]})
        self.assertTrue(local_review.run_approved(self.f.base.pilot, "owner", a))
        self.assertEqual(self.f.store.task(a)["state"], "failed")
        self.assertEqual(self.http.calls, self.before)
        self.assertIsNone(self.preview())

    def test_prior_approved_update_remains_independent_and_conflict_blocks_second(self):
        a, r = self.propose()
        self.approve(a, r)
        answer = self.turn(
            self.form | {"start": "2026-11-16T15:00:00-06:00", "end": "2026-11-16T16:00:00-06:00"}
        )
        self.assertIsNone(answer.get("action_id"))
        self.assertIn("pending", answer["text"])
        self.assertEqual(self.f.store.task(a)["state"], "waiting")
        self.assertTrue(local_review.run_approved(self.f.base.pilot, "owner", a))
        self.assertEqual(self.f.store.task(a)["state"], "verified")
        self.assertEqual(self.http.patch_count, 1)

    def test_raw_form_from_carrier_not_model_or_authority(self):
        with patch.object(
            self.f.base.model, "respond", side_effect=AssertionError("carrier raw form reached model")
        ):
            self.assertEqual(
                self.f.store.receive("owner", "carrier-reschedule", reschedule.command(self.form)), "accepted"
            )
            self.assertTrue(self.f.base.pilot.run_once())
        self.assertEqual(self.http.calls, self.before)

    def test_provider_readback_ineligible_after_write_is_uncertain_not_retried(self):
        a, r = self.propose()
        self.approve(a, r)
        request = self.http.request

        def changed(method, url, **kwargs):
            result = request(method, url, **kwargs)
            if method == "PATCH":
                self.http.events[("primary", "event-1")]["locked"] = True
            return result

        with patch.object(self.http, "request", side_effect=changed):
            self.assertTrue(local_review.run_approved(self.f.base.pilot, "owner", a))
        self.assertEqual(self.f.store.task(a)["state"], "uncertain")
        self.assertEqual(self.http.patch_count, 1)
        self.assertIsNone(self.turn().get("action_id"))
        self.assertEqual(self.http.patch_count, 1)

    def test_partial_list_wrong_scope_generation_and_session_are_ineligible(self):
        f = self.f
        self.assertIsNone(
            reschedule.preview(
                f.session, f.session.context_generation() + 1, f.session.generation, self.source
            )
        )
        self.assertIsNone(
            reschedule.preview(
                f.session, f.session.context_generation(), f.session.generation + 1, self.source
            )
        )
        from imperium.pilot.local_voice import LocalVoiceSession

        other = LocalVoiceSession(f.base.pilot, "owner", browser_live=lambda: True, studio_origin=True)
        other.local_review_enabled = True
        self.addCleanup(other.close)
        self.assertIsNone(
            reschedule.preview(other, other.context_generation(), other.generation, self.source)
        )
        other.close()
        result = f.store.task(self.source)["result"]
        result["data"]["complete"] = False
        with f.store.db() as db:
            db.execute("UPDATE tasks SET result=? WHERE id=?", (encode(result), self.source))
        self.assertIsNone(self.preview())
        self.assertEqual(self.http.calls, self.before)

    def test_selected_reschedule_correction_cancels_only_pre_dispatch_and_requires_fresh_exact_form(self):
        a, r = self.propose()
        self.approve(a, r)
        text = f"REVISE {a}: change the start time to 4 PM."
        s = self.f.session
        g, e, t = s.begin(text)
        from imperium.pilot import revisions

        revision = revisions.for_turn(self.f.store, "owner", e)
        self.assertEqual(revision["error"], "calendar-reschedule-cancelled-for-review")
        with patch.object(
            self.f.base.model, "respond", side_effect=AssertionError("generic revision reached model")
        ):
            result = s.generate(text, g, e, t)
        self.assertIsNone(result["action_id"])
        self.assertEqual(self.f.store.task(a)["state"], "cancelled")
        self.assertFalse(local_review.run_approved(self.f.base.pilot, "owner", a))
        self.assertEqual(self.http.calls, self.before)
