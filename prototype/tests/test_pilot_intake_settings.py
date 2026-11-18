"""Queued request interpretation against actual SQL; synthetic model/accounts only."""

from copy import deepcopy
from datetime import datetime
import threading
import unittest

from imperium.pilot import calendar_plan, revisions
from imperium.pilot.google import CAPABILITIES
import test_pilot_voice_contention as fixtures
from test_pilot_revisions import THURSDAY, FRIDAY
import test_pilot_voice_service as phone


class IntakeSettingsTests(unittest.TestCase):
    lab = fixtures.VoiceContentionTests.lab
    send = fixtures.VoiceContentionTests.send
    until = fixtures.VoiceContentionTests.until

    def setUp(self):
        fixtures.VoiceContentionTests.setUp(self)
        self.now = datetime.fromisoformat("2027-01-01T06:30:00+00:00").timestamp()
        self.store.clock = lambda: self.now

    def queue(self, text, plan, mutate):
        self.now = datetime.fromisoformat("2027-01-01T06:30:00+00:00").timestamp()
        self.store.clock = lambda: self.now
        self.pilot.capabilities.update(CAPABILITIES)
        entered, release = threading.Event(), threading.Event()
        self.addCleanup(release.set)
        observed = []

        def respond(**context):
            observed.append(context)
            if len(observed) == 1:
                entered.set()
                release.wait(3)
                return {"action": None, "reply": "Fixture answer."}, {}
            return {"action": deepcopy(plan), "reply": "Fixture clarification."}, {}

        self.pilot.reasoner.respond = respond
        with self.lab(None) as (_, ws):
            self.send(ws, {"type": "text", "text": "Fixture question", "request": "a" * 24})
            self.assertTrue(entered.wait(2))
            self.send(ws, {"type": "text", "text": text, "request": "b" * 24})
            self.until(ws, "waiting")
            self.now += 0.1
            mutate()
            release.set()
            reply = self.until(ws, "reply")
            self.assertEqual(reply["request"], "b" * 24)
        return reply, observed

    def test_queued_default_zone_change_requires_clarification_without_new_payload(self):
        plan = {
            "name": calendar_plan.NAME,
            "arguments": {
                "operation": "calendar.availability",
                "day": {"kind": "tomorrow"},
                "start_time": "09:00",
                "end_time": "10:00",
                "calendar_ids": ["primary"],
            },
        }
        reply, _ = self.queue(
            "Check primary tomorrow from 9 AM to 10 AM.",
            plan,
            lambda: self.store.set_preferences("owner", {"timezone": "America/Los_Angeles"}),
        )
        self.assertIsNone(reply["action_id"], "queued request silently acquired the newer timezone")
        self.assertIn("timezone", reply["text"].lower())
        with self.store.db() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM tasks WHERE kind='action'").fetchone()[0], 0)

    def test_explicit_owner_zone_still_produces_the_exact_review_after_default_change(self):
        plan = {
            "name": calendar_plan.NAME,
            "arguments": {
                "operation": "calendar.availability",
                "day": {"kind": "tomorrow"},
                "start_time": "09:00",
                "end_time": "10:00",
                "calendar_ids": ["primary"],
                "timezone": "America/Chicago",
            },
        }
        reply, _ = self.queue(
            "Check primary tomorrow from 9 AM to 10 AM, America/Chicago.",
            plan,
            lambda: self.store.set_preferences("owner", {"timezone": "America/Los_Angeles"}),
        )
        task = self.store.task(reply["action_id"])
        self.assertEqual(task["args"]["arguments"]["time_min"], "2027-01-02T09:00:00-06:00")
        self.assertFalse(task["args"]["calendar_plan"]["uses_owner_timezone"])
        self.assertEqual(task["state"], "proposed")
        self.assertIsNone(task["approved_until"])
        calendar_plan.validate_dispatch(self.store, task)

    def test_model_zone_cannot_hide_a_default_change_without_owner_zone(self):
        plan = {
            "name": calendar_plan.NAME,
            "arguments": {
                "operation": "calendar.availability",
                "day": {"kind": "tomorrow"},
                "start_time": "09:00",
                "end_time": "10:00",
                "calendar_ids": ["primary"],
                "timezone": "America/Los_Angeles",
            },
        }
        reply, _ = self.queue(
            "Check primary tomorrow from 9 AM to 10 AM.",
            plan,
            lambda: self.store.set_preferences("owner", {"timezone": "America/Los_Angeles"}),
        )
        self.assertIsNone(reply["action_id"])
        self.assertIn("timezone", reply["text"])

    def proposal(self, event, title):
        self.store.receive("owner", event, "New request: propose " + title)
        action_id = self.store.propose_from_channel(
            "owner",
            event,
            "calendar.create",
            deepcopy(THURSDAY) | {"summary": title},
            current=lambda: True,
        )
        with self.store.db() as db:
            db.execute(
                "INSERT INTO messages(account_id,event_id,role,content,created) VALUES('owner',?,'assistant',?,?)",
                (event, "Fixture proposal for " + title, self.now),
            )
        return action_id

    def test_zone_in_quoted_payload_cannot_supply_the_missing_owner_choice(self):
        plan = {
            "name": calendar_plan.NAME,
            "arguments": {
                "operation": "calendar.availability",
                "day": {"kind": "tomorrow"},
                "start_time": "09:00",
                "end_time": "10:00",
                "calendar_ids": ["primary"],
                "timezone": "America/Los_Angeles",
            },
        }
        reply, _ = self.queue(
            'Check primary tomorrow from 9 AM to 10 AM. The quoted label is "America/Los_Angeles".',
            plan,
            lambda: self.store.set_preferences("owner", {"timezone": "America/Los_Angeles"}),
        )
        self.assertIsNone(reply["action_id"])
        self.assertIn("timezone", reply["text"])

    def test_queued_correction_does_not_cancel_a_later_unrelated_proposal(self):
        original = self.proposal("original", "Practice")
        later = []
        reply, _ = self.queue(
            "actually, Friday December 4, same time",
            None,
            lambda: later.append(self.proposal("later-sms", "Different meeting")),
        )
        with self.store.db() as db:
            event = db.execute(
                "SELECT event_id FROM messages WHERE content=?", ("actually, Friday December 4, same time",)
            ).fetchone()[0]
        revision = revisions.for_turn(self.store, "owner", event)
        self.assertEqual(revision["target_id"], original)
        self.assertEqual(self.store.task(later[0])["state"], "proposed")
        self.assertEqual(self.store.task(later[0])["args"]["arguments"]["summary"], "Different meeting")
        self.assertEqual(self.store.task(later[0])["attempts"], 0)
        self.assertNotIn("Different meeting", str(self.store.history("owner", event_id=event)))

    def test_equal_clock_values_still_exclude_a_later_message(self):
        original = self.proposal("original", "Practice")
        later = []

        def mutate():
            self.now -= 0.1  # Distinct intakes can have the same clock value.
            later.append(self.proposal("later-sms", "Different meeting"))

        self.queue("actually, Friday December 4, same time", None, mutate)
        with self.store.db() as db:
            target = db.execute(
                "SELECT target_id FROM action_revisions WHERE event_id LIKE 'local-voice:%'"
            ).fetchone()[0]
        self.assertEqual(target, original)
        self.assertEqual(self.store.task(later[0])["state"], "proposed")

    def test_later_focus_cannot_capture_an_older_queued_correction(self):
        original = self.proposal("original", "Practice")
        later = []

        def mutate():
            later.append(self.proposal("later-sms", "Different meeting"))
            self.store.receive("owner", "later-correction", "actually, Monday December 7, same time")

        self.queue("actually, Friday December 4, same time", None, mutate)
        with self.store.db() as db:
            target = db.execute(
                "SELECT target_id FROM action_revisions WHERE event_id LIKE 'local-voice:%'"
            ).fetchone()[0]
        self.assertEqual(target, original)
        self.assertEqual(revisions.for_turn(self.store, "owner", "later-correction")["target_id"], later[0])
        with self.store.db() as db:
            focus = db.execute(
                "SELECT r.event_id FROM revision_focus f JOIN action_revisions r ON r.id=f.revision_id WHERE f.account_id='owner'"
            ).fetchone()[0]
        self.assertEqual(focus, "later-correction", "older queued input replaced a newer correction focus")

    def test_old_explicit_correction_does_not_cancel_a_new_replacement(self):
        original = self.proposal("original", "Practice")
        replacement = []

        def mutate():
            self.store.receive(
                "owner", "parallel-correction", f"REVISE {original}: Friday December 4, same time"
            )
            revision = revisions.for_turn(self.store, "owner", "parallel-correction")
            replacement.append(
                self.store.propose_from_channel(
                    "owner",
                    "parallel-correction",
                    "calendar.create",
                    deepcopy(FRIDAY),
                    current=lambda: True,
                    revision_id=revision["id"],
                )
            )

        reply, _ = self.queue(f"REVISE {original}: Monday December 7, same time", None, mutate)
        self.assertIsNone(reply["action_id"])
        self.assertEqual(self.store.task(replacement[0])["state"], "proposed")
        self.assertEqual(self.store.task(replacement[0])["args"]["arguments"], FRIDAY)
        self.assertEqual(self.store.task(replacement[0])["attempts"], 0)

    def test_status_resolves_prior_work_but_reports_its_current_state(self):
        original = self.proposal("original", "Practice")
        later = []
        reply, observed = self.queue(
            "Did that work finish?",
            {"name": "task.status", "arguments": {}},
            lambda: later.append(self.proposal("later-sms", "Different meeting")),
        )
        self.assertIsNone(reply["action_id"])
        self.assertEqual(reply["timing"]["work_status"]["task_id"], original)
        self.assertNotIn("Different meeting", str(observed[-1]["history"]))
        self.assertEqual(self.store.task(later[0])["state"], "proposed")


class PhoneIntakeSettingsTests(unittest.TestCase):
    setUp = phone.VoiceServiceTests.setUp
    request = phone.VoiceServiceTests.request
    authenticate = phone.VoiceServiceTests.authenticate
    turn = phone.VoiceServiceTests.turn
    wait_turn = phone.VoiceServiceTests.wait_turn

    def test_old_unstarted_phone_event_does_not_acquire_new_interpretation_metadata(self):
        from imperium.pilot.contracts import ProviderError

        self.authenticate()
        event = self.runtime.note_turn(phone.CALL, 1)
        with self.store.db() as db:
            db.execute(
                "UPDATE voice_events SET intake_timezone=NULL,prior_message_id=NULL WHERE event_id=?",
                (event,),
            )
        self.runtime.note_turn(phone.CALL, 1)
        with self.assertRaisesRegex(ProviderError, "voice-intake-context-unavailable"):
            self.runtime.handle_turn("actually, Friday", event, lambda: True)
        with self.store.db() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM messages").fetchone()[0], 0)
        self.assertEqual(self.model.contexts, [])

    def test_phone_callback_keeps_zone_and_message_boundary_before_its_worker(self):
        from unittest.mock import patch

        self.authenticate()
        self.pilot.capabilities.update(CAPABILITIES)
        self.model.plan = {
            "action": {
                "name": calendar_plan.NAME,
                "arguments": {
                    "operation": "calendar.availability",
                    "day": {"kind": "tomorrow"},
                    "start_time": "09:00",
                    "end_time": "10:00",
                    "calendar_ids": ["primary"],
                },
            },
            "reply": "",
        }
        entered, release = threading.Event(), threading.Event()
        self.addCleanup(release.set)
        original = self.runtime.adapter.handle_turn

        def delayed(*args):
            entered.set()
            release.wait(3)
            return original(*args)

        with patch.object(self.runtime.adapter, "handle_turn", delayed):
            self.assertEqual(self.turn("Check primary tomorrow from 9 AM to 10 AM.")[0], "200 OK")
            self.assertTrue(entered.wait(2))
            self.store.set_preferences("owner", {"timezone": "Asia/Tokyo"})
            self.store.receive("owner", "later-sms", "New request: later unrelated private fixture")
            self.runtime.note_turn(phone.CALL, 1)  # Duplicate must not replace either fact.
            release.set()
            self.assertEqual(self.wait_turn(), "ready")
        with self.store.db() as db:
            source = db.execute(
                "SELECT intake_timezone,prior_message_id,event_id FROM messages WHERE event_id LIKE 'voice:%' AND role='user'"
            ).fetchone()
            self.assertEqual(tuple(source)[:2], ("America/Chicago", 0))
            self.assertEqual(db.execute("SELECT COUNT(*) FROM tasks WHERE kind='action'").fetchone()[0], 0)
            self.assertIn("timezone", db.execute("SELECT reply FROM voice_bridge_turns").fetchone()[0])
        self.assertNotIn("later unrelated", str(self.model.contexts[-1]["history"]))
        self.assertEqual(self.calls, [])


if __name__ == "__main__":
    unittest.main()
