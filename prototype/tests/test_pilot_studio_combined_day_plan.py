"""Reviewed exact Calendar/local day plan, real disposable shared runtime."""

from copy import deepcopy
from datetime import datetime
import unittest
from unittest.mock import patch

from imperium.pilot import local_review, studio_combined_day_plan as plan
from imperium.pilot.google import CALENDAR_EVENTS
from imperium.pilot.store import encode, _action_digest
from test_pilot_google import Response
from test_pilot_studio_local_plan import StudioLocalPlanTests
from test_pilot_studio_reminder_series import FIELDS


def event(title="Calendar standup", identifier="event-1", all_day=False):
    return {
        "id": identifier,
        "etag": '"v1"',
        "summary": title,
        "status": "confirmed",
        "start": {"date": "2026-11-16"} if all_day else {"dateTime": "2026-11-16T09:00:00-06:00"},
        "end": {"date": "2026-11-17"} if all_day else {"dateTime": "2026-11-16T09:30:00-06:00"},
    }


class CombinedDayPlanTests(unittest.TestCase):
    def setUp(self):
        helper = StudioLocalPlanTests()
        helper.setUp()
        self.addCleanup(helper.doCleanups)
        self.helper = helper
        self.f = helper.owner()
        f = self.f
        helper.create_checklist("Local open report", "2026-11-16")
        helper.create_checklist("LOCAL COMPLETED PRIVATE", "2026-11-16", completed=True)
        helper.create_checklist("Local overdue", "2026-11-15")
        helper.create_checklist("Local tomorrow", "2026-11-17")
        helper.fixture.one_time(f, "2026-11-16T10:30:00-06:00", "Local one-time reminder")
        f.create(FIELDS | {"text": "Local recurring reminder"})
        # New Calendar request must use the same real normal session, not a model plan.
        f.base.http.events[("primary", "event-1")] = event()
        f.base.http.events[("primary", "event-2")] = event("Calendar all day", "event-2", True)
        self.before = deepcopy(f.base.http.calls)

    def turn(self, text="Plan my day today", *, displayed=False):
        f = self.f
        request = f"{f.session.generation + 1:024x}"
        g, e, t = f.session.begin(text, browser_request=request)
        with patch.object(
            f.base.model, "respond", side_effect=AssertionError("day-plan request reached model")
        ):
            response = f.session.generate(text, g, e, t)
        if displayed:
            self.assertTrue(f.session.acknowledge_displayed(g, request, len(response["text"])))
        return response, e

    def proposed(self, text="Plan my day today"):
        response, _ = self.turn(text)
        a = response.get("action_id")
        self.assertIsNotNone(a, response)
        self.assertEqual(response["timing"]["model_ms"], 0)
        review = local_review.prepare(self.f.session, a)
        self.assertIsNotNone(review)
        self.assertEqual(review["operation"], "calendar.list")
        self.assertEqual(self.f.base.http.calls, self.before)
        self.assertFalse(self.f.store.approve("owner", a))
        return a, review

    def approve_run(self, a, review):
        f = self.f
        self.assertEqual(local_review.approve(f.session, a, review["digest"]), "approved")
        self.assertTrue(local_review.run_approved(f.base.pilot, "owner", a))
        return local_review.status(f.session, a)

    def test_exact_day_read_then_current_local_snapshot_with_no_write_or_copy(self):
        a, r = self.proposed("Vance, please plan my day today")
        self.assertEqual(
            r["arguments"],
            {
                "calendar_id": "primary",
                "time_min": "2026-11-16T00:00:00-06:00",
                "time_max": "2026-11-17T00:00:00-06:00",
            },
        )
        self.assertEqual(local_review.approve(self.f.session, a, "f" * 64), "unavailable")
        status = self.approve_run(a, r)
        view = status["combined_day_plan_view"]
        self.assertEqual(view["calendar"]["state"], "complete")
        self.assertIn("Calendar standup", view["calendar"]["summary"])
        self.assertIn("Calendar all day", view["calendar"]["summary"])
        self.assertIn("doesn't establish your availability", view["calendar"]["summary"])
        self.assertIn("Local open report", view["local"]["checklist"])
        self.assertNotIn("LOCAL COMPLETED", view["local"]["checklist"])
        self.assertNotIn("Local tomorrow", view["local"]["checklist"])
        self.assertIn("1 open overdue", view["local"]["checklist"])
        self.assertIn("Local one-time reminder", view["local"]["reminders"])
        self.assertIn("Local recurring reminder", view["local"]["reminders"])
        self.assertEqual(view["day"], "2026-11-16")
        self.assertEqual(view["timezone"], "America/Chicago")
        self.assertEqual(view["calendar"]["retrieved_at"], view["local"]["snapshot_at"])
        self.assertEqual(len(self.f.base.http.calls) - len(self.before), 1)
        self.assertEqual(self.f.base.http.calls[-1][0], "GET")
        self.assertEqual(self.f.base.http.create_count, 0)
        with self.f.store.read_db() as db:
            task = self.f.store.task(a)
            self.assertNotIn("Local open report", encode(task))
            self.assertNotIn("Local recurring reminder", encode(task))
            self.assertNotIn("Local one-time reminder", encode(task))
            messages = db.execute(
                "SELECT content FROM messages WHERE account_id='owner' AND event_id=?", (a,)
            ).fetchall()
            self.assertTrue(all("Local open report" not in row[0] for row in messages))
        # A second status fetch rereads local records, not the provider; no duplicates.
        snapshot = self.helper.snapshot()
        self.assertEqual(local_review.status(self.f.session, a)["combined_day_plan_view"], view)
        self.assertEqual(self.helper.snapshot(), snapshot)

    def test_partial_provider_page_not_complete_or_free_time(self):
        a, r = self.proposed()
        self.f.base.http.override = lambda *_: Response(
            {"items": [event()], "timeZone": "America/Chicago", "nextPageToken": "more"}
        )
        view = self.approve_run(a, r)["combined_day_plan_view"]
        self.assertEqual(view["calendar"]["state"], "partial")
        self.assertIn("More events may be available", view["calendar"]["summary"])
        self.assertIn("doesn't establish your availability", view["calendar"]["summary"])
        self.assertIn("Local open report", view["local"]["checklist"])

    def test_out_of_window_or_malformed_event_does_not_claim_calendar_coverage(self):
        a, r = self.proposed()
        wrong = event()
        wrong["start"] = {"dateTime": "2026-11-18T09:00:00-06:00"}
        wrong["end"] = {"dateTime": "2026-11-18T10:00:00-06:00"}
        self.f.base.http.override = lambda *_: Response({"items": [wrong], "timeZone": "America/Chicago"})
        view = self.approve_run(a, r)["combined_day_plan_view"]
        self.assertEqual(view["calendar"]["state"], "unavailable")
        self.assertNotIn("Calendar standup", view["calendar"]["summary"])
        self.assertIn("Local open report", view["local"]["checklist"])

    def test_provider_error_keeps_local_partial_and_no_fabricated_events(self):
        a, r = self.proposed()
        self.f.base.http.override = lambda *_: Response(status=403)
        status = self.approve_run(a, r)
        self.assertEqual(status["state"], "failed")
        view = status["combined_day_plan_view"]
        self.assertEqual(view["calendar"]["state"], "unavailable")
        self.assertIn("Local open report", view["local"]["checklist"])

    def test_scope_revoked_after_review_before_dispatch_has_no_provider_read(self):
        a, r = self.proposed()
        self.assertEqual(local_review.approve(self.f.session, a, r["digest"]), "approved")
        f = self.f
        saved = f.base.tokens.load("owner")
        f.base.tokens.save("owner", saved | {"scopes": [s for s in saved["scopes"] if s != CALENDAR_EVENTS]})
        self.assertTrue(local_review.run_approved(f.base.pilot, "owner", a))
        self.assertEqual(f.store.task(a)["state"], "failed")
        self.assertEqual(f.base.http.calls, self.before)
        status = local_review.status(f.session, a)
        self.assertEqual(status["combined_day_plan_view"]["calendar"]["state"], "unavailable")

    def test_missing_calendar_scope_returns_ephemeral_local_only(self):
        f = self.f
        saved = f.base.tokens.load("owner")
        f.base.tokens.save("owner", saved | {"scopes": [s for s in saved["scopes"] if s != CALENDAR_EVENTS]})
        response, event_id = self.turn(displayed=True)
        self.assertIsNone(response["action_id"])
        self.assertEqual(response["timing"]["tool_state"], "local-only-partial-day-plan")
        self.assertIn("Calendar unavailable", response["text"])
        self.assertIn("Local open report", response["text"])
        self.assertEqual(f.base.http.calls, self.before)
        with f.store.read_db() as db:
            row = db.execute(
                "SELECT content FROM messages WHERE account_id='owner' AND event_id=? AND role='assistant'",
                (event_id,),
            ).fetchone()
            self.assertNotIn("Local open report", row["content"])

    def test_correction_marker_stripping_and_invalid_date_inert(self):
        a, r = self.proposed()
        f = self.f
        args = f.store.task(a)["args"]
        del args["combined_day_plan"]
        with f.store.db() as db:
            db.execute(
                "UPDATE tasks SET args=?,action_digest=? WHERE id=?",
                (encode(args), _action_digest("owner", a, args), a),
            )
        self.assertEqual(local_review.approve(f.session, a, r["digest"]), "unavailable")
        response, _ = self.turn("Plan my day on 2026-02-30")
        self.assertIsNone(response["action_id"])
        response, _ = self.turn("Plan my day today and send my schedule")
        self.assertIsNone(response["action_id"])
        self.assertEqual(f.base.http.calls, self.before)

    def test_stale_verified_calendar_view_shows_only_current_local_snapshot(self):
        a, r = self.proposed()
        status = self.approve_run(a, r)
        self.assertEqual(status["combined_day_plan_view"]["calendar"]["state"], "complete")
        f = self.f
        f.session.expires += 1800
        with f.store.db() as db:
            db.execute(
                "UPDATE local_voice_sessions SET expires=? WHERE id=?", (f.session.expires, f.session.id)
            )
        f.clock_owner.now += 901
        view = local_review.status(f.session, a)["combined_day_plan_view"]
        self.assertEqual(view["calendar"]["state"], "stale")
        self.assertNotIn("Calendar standup", view["calendar"]["summary"])
        self.assertIn("Local open report", view["local"]["checklist"])
        self.assertNotEqual(view["calendar"]["retrieved_at"], view["local"]["snapshot_at"])
        self.assertEqual(len(f.base.http.calls) - len(self.before), 1)

    def test_carrier_request_is_inert(self):
        f = self.f
        with patch.object(
            f.base.model, "respond", side_effect=AssertionError("carrier day plan reached model")
        ):
            self.assertEqual(
                f.store.receive("owner", "carrier-plan-fixture", "Plan my day today"), "accepted"
            )
            self.assertTrue(f.base.pilot.run_once())
        self.assertEqual(f.base.http.calls, self.before)

    def test_date_zone_dst_boundaries(self):
        cases = [
            ("2026-03-08", "-06:00", "-05:00", 23),
            ("2026-11-01", "-05:00", "-06:00", 25),
        ]
        for day, start, end, hours in cases:
            selected, args = plan.arguments(
                "Plan my day on " + day, anchor=self.f.clock_owner.now, zone="America/Chicago"
            )
            self.assertEqual(selected.isoformat(), day)
            self.assertTrue(args["time_min"].endswith(start))
            self.assertTrue(args["time_max"].endswith(end))
            self.assertEqual(
                (
                    datetime.fromisoformat(args["time_max"]).timestamp()
                    - datetime.fromisoformat(args["time_min"]).timestamp()
                )
                / 3600,
                hours,
            )
        anchor = datetime.fromisoformat("2026-01-01T03:00:00+00:00").timestamp()
        today, _ = plan.arguments("Plan my day today", anchor=anchor, zone="America/Chicago")
        self.assertEqual(today.isoformat(), "2025-12-31")
        tomorrow, _ = plan.arguments("Plan my day tomorrow", anchor=anchor, zone="America/Chicago")
        self.assertEqual(tomorrow.isoformat(), "2026-01-01")

    def test_current_snapshot_reread_after_separate_local_update_no_provider(self):
        a, r = self.proposed()
        view = self.approve_run(a, r)["combined_day_plan_view"]
        self.assertNotIn("New local task", view["local"]["checklist"])
        self.f.clock_owner.now += 1
        # Simulate an independently persisted local revision during the saved read's lifetime.
        # The existing panel refuses overlap with unfinished proposal speech.
        with self.f.store.db() as db:
            db.execute(
                "UPDATE studio_local_checklist SET title=?,revision=revision+1,updated=? WHERE account_id=? AND title=?",
                ("New local task", self.f.clock_owner.now, "owner", "Local open report"),
            )
        after = local_review.status(self.f.session, a)["combined_day_plan_view"]
        self.assertIn("New local task", after["local"]["checklist"])
        self.assertEqual(after["calendar"], view["calendar"])
        self.assertNotEqual(after["local"]["snapshot_at"], view["local"]["snapshot_at"])
        self.assertEqual(len(self.f.base.http.calls) - len(self.before), 1)

    def test_scope_revoked_after_verified_hides_combined_read(self):
        a, r = self.proposed()
        self.assertEqual(self.approve_run(a, r)["combined_day_plan_view"]["calendar"]["state"], "complete")
        f = self.f
        saved = f.base.tokens.load("owner")
        f.base.tokens.save("owner", saved | {"scopes": [s for s in saved["scopes"] if s != CALENDAR_EVENTS]})
        self.assertIsNone(local_review.status(f.session, a))
        self.assertEqual(len(f.base.http.calls) - len(self.before), 1)

    def test_intervening_turn_retires_ephemeral_local_view(self):
        a, r = self.proposed()
        self.assertIn(
            "Local open report", self.approve_run(a, r)["combined_day_plan_view"]["local"]["checklist"]
        )
        f = self.f
        f.base.model.plan = {"reply": "Let's discuss lunch.", "action": None}
        g, e, t = f.session.begin("Different topic.")
        f.session.generate("Different topic.", g, e, t)
        old = local_review.status(f.session, a)
        self.assertIsNotNone(old)
        self.assertNotIn("combined_day_plan_view", old)
        self.assertNotIn("Local open report", encode(old))

    def test_peer_session_and_offline_cannot_read_combined_context(self):
        from imperium.pilot.local_voice import LocalVoiceSession

        f = self.f
        peer = LocalVoiceSession(f.base.pilot, "owner", browser_live=lambda: True, studio_origin=True)
        peer.local_review_enabled = True
        self.addCleanup(peer.close)
        response, _ = self.turn()
        self.assertIsNone(response["action_id"])
        self.assertNotIn("Local open report", response["text"])
        self.assertEqual(f.base.http.calls, self.before)

    def test_offline_combined_lane_not_local_only_rebrand(self):
        helper = StudioLocalPlanTests()
        helper.setUp()
        self.addCleanup(helper.doCleanups)
        f = helper.owner(offline=True)
        helper.create_checklist("Offline private local item", "2026-11-16")
        s = f.session
        g, e, t = s.begin("Plan my day today")
        result = s.generate("Plan my day today", g, e, t)
        self.assertIsNone(result["action_id"])
        self.assertNotIn("Offline private local item", result["text"])
        self.assertIn("local plan", result["text"])
