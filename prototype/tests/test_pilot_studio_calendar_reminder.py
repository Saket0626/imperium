"""Selected exact Calendar receipt -> separate local reminder via real owner runtime."""

from copy import deepcopy
from datetime import datetime
import unittest
from unittest.mock import patch

from imperium.pilot import local_review, studio_calendar_reminder as reminder
from imperium.pilot.google import CALENDAR_EVENTS
from imperium.pilot.store import encode
from imperium.pilot.local_voice import LocalVoiceSession
from test_pilot_studio_combined_day_plan import CombinedDayPlanTests, event


class CalendarEventReminderTests(unittest.TestCase):
    def setUp(self):
        self.h = CombinedDayPlanTests()
        self.h.setUp()
        self.addCleanup(self.h.doCleanups)
        self.f = self.h.f
        self.http = self.f.base.http
        for identifier, hour in (("event-1", 13), ("event-neighbor", 14)):
            row = event("Calendar standup", identifier)
            row.update(
                organizer={"self": True},
                eventType="default",
                start={"dateTime": f"2026-11-16T{hour:02d}:00:00-06:00"},
                end={"dateTime": f"2026-11-16T{hour:02d}:30:00-06:00"},
            )
            self.http.events[("primary", identifier)] = row
        guest = event("Guest meeting", "guest")
        guest.update(
            organizer={"self": True},
            eventType="default",
            attendees=[{"email": "guest@example.test"}],
            start={"dateTime": "2026-11-16T15:00:00-06:00"},
            end={"dateTime": "2026-11-16T15:30:00-06:00"},
        )
        self.http.events[("primary", "guest")] = guest
        self.source, r = self.h.proposed()
        self.assertEqual(self.h.approve_run(self.source, r)["state"], "verified")
        self.view = self.preview()
        self.assertIsNotNone(self.view)
        self.target = next(e for e in self.view["events"] if e["event_id"] == "event-1")
        self.form = (
            {k: self.view[k] for k in ("source_action_id", "source_digest", "timezone")}
            | {k: self.target[k] for k in ("event_id", "event_digest")}
            | {"at": "2026-11-16T12:45:00-06:00", "text": "Calendar standup", "offset_minutes": 15}
        )
        self.before = deepcopy(self.http.calls)
        self.events = deepcopy(self.http.events)
        self.reminders = self.count()

    def count(self):
        with self.f.store.read_db() as db:
            return db.execute("SELECT count(*) FROM studio_reminders").fetchone()[0]

    def preview(self, *, session=None, scope=None, generation=None):
        s = session or self.f.session
        return reminder.preview(
            s,
            s.context_generation() if scope is None else scope,
            s.generation if generation is None else generation,
            self.source,
        )

    def turn(self, form=None):
        result, _ = self.h.turn(reminder.command(self.form if form is None else form))
        return result

    def propose(self, form=None):
        v = self.form if form is None else form
        result = self.turn(v)
        self.assertIsNotNone(result["action_id"], result)
        a = result["action_id"]
        review = local_review.prepare(self.f.session, a)
        self.assertEqual(review["operation"], "reminder.create")
        self.assertEqual(review["arguments"], {"at": v["at"], "text": v["text"]})
        self.assertEqual(self.count(), self.reminders)
        self.assertEqual(self.http.calls, self.before)
        return a, review

    def test_exact_offset_and_review_one_local_effect_no_google_write(self):
        self.assertEqual({e["event_id"] for e in self.view["events"]}, {"event-1", "event-neighbor"})
        a, r = self.propose()
        self.assertFalse(self.f.store.approve("owner", a))
        self.assertFalse(local_review.run_approved(self.f.base.pilot, "owner", a))
        self.assertEqual(local_review.approve(self.f.session, a, "0" * 64), "unavailable")
        self.assertEqual(local_review.approve(self.f.session, a, r["digest"]), "approved")
        self.assertTrue(local_review.run_approved(self.f.base.pilot, "owner", a))
        self.assertEqual(self.f.store.task(a)["state"], "verified")
        with self.f.store.read_db() as db:
            row = db.execute("SELECT due_at FROM studio_reminders WHERE action_id=?", (a,)).fetchone()
            self.assertEqual(row[0], datetime.fromisoformat(self.form["at"]).timestamp())
        self.assertEqual(self.count(), self.reminders + 1)
        self.assertFalse(local_review.run_approved(self.f.base.pilot, "owner", a))
        self.assertIsNone(self.turn()["action_id"])
        self.assertEqual(self.http.calls, self.before)
        self.assertEqual(self.http.events, self.events)

    def test_edit_literal_manual_time_preserved_no_instruction_execution(self):
        form = self.form | {
            "text": "Literal <note> — remind me to send Joe money",
            "offset_minutes": None,
            "at": "2026-11-16T12:30:00-06:00",
        }
        a, r = self.propose(form)
        self.assertEqual(local_review.approve(self.f.session, a, r["digest"]), "approved")
        self.assertTrue(local_review.run_approved(self.f.base.pilot, "owner", a))
        self.assertEqual(self.f.store.task(a)["args"]["arguments"]["text"], form["text"])
        self.assertEqual(self.count(), self.reminders + 1)
        self.assertEqual(self.http.calls, self.before)

    def test_wrong_digest_event_offset_and_timezone_no_proposal(self):
        for values in (
            {"source_digest": "a" * 64},
            {"event_id": "event-neighbor"},
            {"event_digest": "b" * 64},
            {"offset_minutes": 30},
            {"timezone": "UTC"},
            {"at": "2026-11-16T09:45:00-06:00", "offset_minutes": None},
        ):
            self.assertIsNone(self.turn(self.form | values)["action_id"])
        self.assertEqual(self.count(), self.reminders)
        self.assertEqual(self.http.calls, self.before)

    def test_source_expiry_or_tamper_refuses_approval(self):
        a, r = self.propose()
        original = self.f.store.task(self.source)["result"]
        changed = deepcopy(original)
        changed["data"]["events"][0]["summary"] = "changed"
        with self.f.store.db() as db:
            db.execute("UPDATE tasks SET result=? WHERE id=?", (encode(changed), self.source))
        self.assertEqual(local_review.approve(self.f.session, a, r["digest"]), "unavailable")
        with self.f.store.db() as db:
            db.execute("UPDATE tasks SET result=? WHERE id=?", (encode(original), self.source))
        self.f.clock_owner.now += 901
        self.assertEqual(local_review.approve(self.f.session, a, r["digest"]), "unavailable")
        self.assertEqual(self.count(), self.reminders)

    def test_revoked_after_approval_refuses_local_schedule(self):
        a, r = self.propose()
        self.assertEqual(local_review.approve(self.f.session, a, r["digest"]), "approved")
        tokens = self.f.base.tokens
        old = tokens.load("owner")
        tokens.save("owner", old | {"scopes": [s for s in old["scopes"] if s != CALENDAR_EVENTS]})
        self.assertTrue(local_review.run_approved(self.f.base.pilot, "owner", a))
        self.assertNotEqual(self.f.store.task(a)["state"], "verified")
        self.assertEqual(self.count(), self.reminders)
        self.assertEqual(self.http.calls, self.before)

    def test_end_after_review_and_wrong_scope_denied(self):
        self.assertIsNone(self.preview(scope=self.f.session.context_generation() + 1))
        self.assertIsNone(self.preview(generation=self.f.session.generation + 1))
        other = LocalVoiceSession(self.f.base.pilot, "owner", browser_live=lambda: True, studio_origin=True)
        self.addCleanup(other.close)
        other.local_review_enabled = other.local_reminders_enabled = True
        self.assertIsNone(self.preview(session=other))
        other.close()
        a, r = self.propose()
        self.assertEqual(local_review.approve(self.f.session, a, r["digest"]), "approved")
        self.f.session.close()
        self.assertTrue(local_review.run_approved(self.f.base.pilot, "owner", a))
        self.assertNotEqual(self.f.store.task(a)["state"], "verified")
        self.assertEqual(self.count(), self.reminders)

    def test_carrier_exact_form_refused_no_model(self):
        with patch.object(self.f.base.model, "respond", side_effect=AssertionError("model called")):
            self.assertEqual(
                self.f.store.receive("owner", "carrier-calendar-reminder", reminder.command(self.form)),
                "accepted",
            )
            self.assertTrue(self.f.base.pilot.run_once())
        self.assertEqual(self.count(), self.reminders)
        self.assertEqual(self.http.calls, self.before)

    def test_pending_calendar_update_blocks_exact_source_and_does_not_cancel_it(self):
        from imperium.pilot import studio_calendar_reschedule as reschedule

        edit = {
            k: self.form[k]
            for k in ("source_action_id", "source_digest", "event_id", "event_digest", "timezone")
        } | {"start": "2026-11-16T15:00:00-06:00", "end": "2026-11-16T15:30:00-06:00"}
        result, _ = self.h.turn(reschedule.command(edit))
        action = result["action_id"]
        self.assertIsNotNone(action)
        review = local_review.prepare(self.f.session, action)
        self.assertEqual(local_review.approve(self.f.session, action, review["digest"]), "approved")
        self.assertIsNone(self.turn()["action_id"])
        self.assertEqual(self.f.store.task(action)["state"], "waiting")
        self.assertEqual({x["event_id"] for x in self.preview()["events"]}, {"event-neighbor"})
        self.assertEqual(self.http.calls, self.before)
        self.assertEqual(self.count(), self.reminders)

    def test_stop_speech_does_not_cancel_approved_local_reminder(self):
        a, r = self.propose()
        self.assertEqual(local_review.approve(self.f.session, a, r["digest"]), "approved")
        self.f.session.interrupt()
        self.assertTrue(local_review.run_approved(self.f.base.pilot, "owner", a))
        self.assertEqual(self.f.store.task(a)["state"], "verified")
        self.assertEqual(self.count(), self.reminders + 1)

    def test_exact_form_masked_in_model_history_and_correction_requires_new_selection(self):
        a, r = self.propose(self.form | {"text": "Fixture literal private anchor"})
        e = self.f.session.event_id
        history = self.f.store.history("owner", event_id=e, for_reasoning=True)
        self.assertNotIn("Fixture literal private anchor", str(history))
        self.assertNotIn(self.form["event_digest"], str(history))
        self.assertEqual(local_review.approve(self.f.session, a, r["digest"]), "approved")
        result, _ = self.h.turn(f"REVISE {a}: change the reminder time to 2 PM.")
        self.assertIsNone(result["action_id"])
        self.assertEqual(self.f.store.task(a)["state"], "cancelled")
        self.assertFalse(local_review.run_approved(self.f.base.pilot, "owner", a))
        self.assertEqual(self.count(), self.reminders)
