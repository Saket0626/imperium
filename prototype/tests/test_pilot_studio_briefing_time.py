"""Exact owner-local future briefing time revision; scheduler races and no duplicate."""

from copy import deepcopy
from datetime import datetime
from zoneinfo import ZoneInfo
import threading
import unittest
from unittest.mock import patch
from imperium.pilot import studio_briefing_time as t, studio_briefing_controls as stop
from imperium.pilot.local_voice import LocalVoiceSession
from imperium.pilot.store import Store, encode
from test_pilot_studio_briefing_controls import StudioBriefingControlTests


class BriefingTimeTests(unittest.TestCase):
    def setUp(self):
        f = StudioBriefingControlTests()
        f.setUp()
        self.addCleanup(f.doCleanups)
        self.f = f
        self.store = f.store
        self.pilot = f.pilot
        self.clock = f.f.fixture
        self.source = f.f.schedule("09:15", first=90)
        self.original = deepcopy(self.store.task(self.source))
        self.old = self.row()
        self.reopen()

    def reopen(self):
        if hasattr(self, "session"):
            self.session.close()
        else:
            self.f.session.close()
        self.session = LocalVoiceSession(self.pilot, "owner", browser_live=lambda: True, studio_origin=True)
        self.session.local_review_enabled = True
        self.addCleanup(self.session.close)

    def binding(self):
        return self.session.context_generation(), self.session.generation

    def row(self):
        with self.store.read_db() as db:
            return dict(db.execute("SELECT * FROM schedules WHERE id=?", (self.source,)).fetchone())

    def prepare(self, clock="11:00"):
        return t.prepare(self.session, *self.binding(), self.source, clock)

    def confirm(self, proof, digest=None):
        return t.confirm(self.session, *self.binding(), self.source, digest or proof["digest"], proof)

    def children(self):
        with self.store.read_db() as db:
            return [
                dict(r)
                for r in db.execute(
                    "SELECT id,state,stage,created FROM tasks WHERE parent=? AND kind='briefing' ORDER BY created,id",
                    (self.source,),
                )
            ]

    def test_same_schedule_route_receipt_and_one_exact_revision_restart(self):
        p = self.prepare()
        self.assertIsNotNone(p)
        self.assertEqual(self.row(), self.old)
        self.assertEqual(self.confirm(p, "0" * 64), "unavailable")
        self.assertEqual(self.confirm(p), "rescheduled")
        row = self.row()
        self.assertEqual(row["id"], self.source)
        self.assertEqual(row["local_time"], "11:00")
        self.assertEqual(row["next_at"], p["snapshot"]["new_next"])
        self.assertEqual(self.store.task(self.source), self.original)
        self.assertEqual(self.children(), [])
        self.assertEqual(self.confirm(p), "changed")
        self.assertEqual(stop.project(self.session, *self.binding())["schedules"][0]["local_time"], "11:00")
        self.session.close()
        self.store = Store(self.store.path, clock=self.store.clock)
        self.pilot.store = self.store
        self.reopen()
        self.assertEqual(stop.project(self.session, *self.binding())["schedules"][0]["local_time"], "11:00")
        p = self.prepare("12:00")
        self.assertEqual(p["snapshot"]["revision"], 1)
        self.assertEqual(self.confirm(p), "rescheduled")
        self.assertEqual(self.row()["local_time"], "12:00")
        self.assertEqual(self.store.task(self.source), self.original)

    def test_due_between_preview_and_confirm_no_mutation(self):
        p = self.prepare()
        self.assertIsNotNone(p)
        self.clock.now = self.old["next_at"]
        self.assertEqual(self.confirm(p), "changed")
        self.assertEqual(self.row(), self.old)

    def test_atomic_write_failure_rolls_back_revision_and_schedule(self):
        p = self.prepare()
        original = t.chain
        calls = 0

        def fail_after(*args):
            nonlocal calls
            calls += 1
            # Snapshot uses the status projection + source check; after actual
            # update the chain sees the new local_time and injected failure.
            if args[2]["local_time"] == "11:00":
                return None
            return original(*args)

        with patch.object(t, "chain", side_effect=fail_after):
            self.assertEqual(self.confirm(p), "uncertain")
        self.assertEqual(self.row(), self.old)
        self.assertEqual(self.store.task(self.source), self.original)
        with self.store.read_db() as db:
            self.assertFalse(t.has_revision(db, self.source))

    def test_scheduler_existing_today_untouched_next_day_and_no_duplicate(self):
        self.clock.now = self.old["next_at"]
        self.pilot.tick_schedules()
        before = self.children()
        self.assertEqual(len(before), 1)
        self.reopen()
        p = self.prepare("11:00")
        self.assertIsNotNone(p)
        zone = ZoneInfo("America/Chicago")
        self.assertGreater(
            datetime.fromtimestamp(p["snapshot"]["new_next"], zone).date(),
            datetime.fromtimestamp(self.clock.now, zone).date(),
        )
        self.assertEqual(self.confirm(p), "rescheduled")
        self.assertEqual(self.children(), before)
        self.clock.now = self.row()["next_at"]
        self.pilot.tick_schedules()
        self.pilot.tick_schedules()
        self.assertEqual(len(self.children()), 2)
        self.assertEqual(self.children()[0], before[0])

    def test_race_scheduler_future_confirm_no_replay(self):
        p = self.prepare()
        barrier = threading.Barrier(2)
        errors = []

        def scheduler():
            try:
                barrier.wait(timeout=3)
                self.pilot.tick_schedules()
            except Exception as ex:
                errors.append(ex)

        worker = threading.Thread(target=scheduler)
        worker.start()
        barrier.wait(timeout=3)
        self.assertEqual(self.confirm(p), "rescheduled")
        worker.join(3)
        self.assertFalse(worker.is_alive())
        self.assertFalse(errors)
        self.assertEqual(self.children(), [])
        due = self.row()["next_at"]
        self.clock.now = due
        self.pilot.tick_schedules()
        self.pilot.tick_schedules()
        self.assertEqual(len(self.children()), 1)

    def test_policy_changed_or_quiet_time_refused(self):
        p = self.prepare()
        prefs = self.store.account("owner")["preferences"]
        with self.store.db() as db:
            db.execute(
                "UPDATE accounts SET preferences=? WHERE id='owner'",
                (encode(prefs | {"quiet_start": "00:00", "quiet_end": "00:00"}),),
            )
        self.assertEqual(self.confirm(p), "changed")
        self.assertEqual(self.row(), self.old)
        self.assertIsNone(self.prepare())

    def test_invalid_chain_fails_closed_scheduler_and_inspector(self):
        p = self.prepare()
        self.assertEqual(self.confirm(p), "rescheduled")
        due = self.row()["next_at"]
        with self.store.db() as db:
            db.execute(
                "UPDATE studio_briefing_time_revisions SET digest=? WHERE schedule_id=?",
                ("0" * 64, self.source),
            )
        self.assertEqual(stop.project(self.session, *self.binding())["schedules"], [])
        self.clock.now = due
        self.pilot.tick_schedules()
        self.assertEqual(self.children(), [])

    def test_dst_clock_contract_first_fold_and_gap(self):
        # Existing policy's recurring schedule uses first fold and rolls a gap
        # forward. Preview publishes the exact computed UTC occurrence.
        self.clock.now = datetime(2027, 3, 14, 0, 30, tzinfo=ZoneInfo("America/Chicago")).timestamp()
        with self.store.db() as db:
            db.execute("UPDATE schedules SET next_at=? WHERE id=?", (self.clock.now + 7200, self.source))
        self.reopen()
        p = self.prepare("02:30")
        self.assertIsNotNone(p)
        local = datetime.fromtimestamp(p["snapshot"]["new_next"], ZoneInfo("America/Chicago"))
        self.assertEqual((local.hour, local.minute), (3, 0))
        self.assertEqual(self.confirm(p), "rescheduled")

    def test_expired_preview_scope_and_noop(self):
        self.assertIsNone(self.prepare("09:15"))
        p = self.prepare()
        self.clock.now += 121
        self.assertEqual(self.confirm(p), "changed")
        self.assertEqual(self.row(), self.old)

    def test_route_changed_after_confirmation_blocks_tick_and_new_review(self):
        p = self.prepare()
        self.assertEqual(self.confirm(p), "rescheduled")
        row = self.row()
        with self.store.db() as db:
            db.execute("UPDATE accounts SET number='+13125550199' WHERE id='owner'")
        self.assertIsNone(self.prepare("12:00"))
        self.clock.now = row["next_at"]
        self.pilot.tick_schedules()
        self.assertEqual(self.children(), [])
        self.assertEqual(self.row(), row)

    def test_route_changed_after_queue_blocks_future_occurrence_before_connector(self):
        p = self.prepare()
        self.assertEqual(self.confirm(p), "rescheduled")
        self.clock.now = self.row()["next_at"]
        self.pilot.tick_schedules()
        child = self.children()[0]["id"]
        with self.store.db() as db:
            self.assertTrue(t.occurrence_route_current(db, "owner", child))
            db.execute("UPDATE accounts SET number='+13125550199' WHERE id='owner'")
            self.assertFalse(t.occurrence_route_current(db, "owner", child))
        before = len(self.clock.connector.calls), len(self.clock.sends)
        self.assertTrue(self.pilot.run_once())
        self.assertEqual(self.store.task(child)["state"], "failed")
        self.assertIn(
            self.store.task(child)["error"], {"scheduled-route-unavailable", "permission-revision-changed"}
        )
        self.assertEqual((len(self.clock.connector.calls), len(self.clock.sends)), before)

    def test_changed_quiet_contact_policy_skips_without_replay(self):
        p = self.prepare()
        self.assertEqual(self.confirm(p), "rescheduled")
        due = self.row()["next_at"]
        with self.store.db() as db:
            prefs = self.store.account("owner")["preferences"]
            db.execute(
                "UPDATE accounts SET preferences=? WHERE id='owner'",
                (encode(prefs | {"quiet_start": "00:00", "quiet_end": "00:00"}),),
            )
        self.clock.now = due
        self.pilot.tick_schedules()
        self.pilot.tick_schedules()
        self.assertEqual(self.children(), [])
        self.assertGreater(self.row()["next_at"], due)

    def test_fall_fold_and_changed_zone_fence(self):
        self.clock.now = datetime(2027, 11, 7, 0, 10, tzinfo=ZoneInfo("America/Chicago")).timestamp()
        with self.store.db() as db:
            db.execute("UPDATE schedules SET next_at=? WHERE id=?", (self.clock.now + 4 * 3600, self.source))
        self.reopen()
        p = self.prepare("01:30")
        self.assertIsNotNone(p)
        local = datetime.fromtimestamp(p["snapshot"]["new_next"], ZoneInfo("America/Chicago"))
        self.assertEqual((local.hour, local.minute, local.fold), (1, 30, 0))
        self.assertEqual(self.confirm(p), "rescheduled")
        due = self.row()["next_at"]
        # New owner zone does not retroactively authorize a prior exact
        # time review; a fresh explicit future review is necessary.
        prefs = self.store.account("owner")["preferences"]
        with self.store.db() as db:
            db.execute(
                "UPDATE accounts SET timezone=?,preferences=? WHERE id='owner'",
                ("America/New_York", encode(prefs | {"timezone": "America/New_York"})),
            )
        self.clock.now = due
        self.pilot.tick_schedules()
        self.assertEqual(self.children(), [])

    def test_explicit_verified_correction_does_not_cancel_or_duplicate(self):
        from imperium.pilot import revisions

        text = f"REVISE {self.source}: set it for 11 AM"
        calls = len(self.clock.model.contexts)
        ticket = self.session.begin(text)
        revision = revisions.for_turn(self.store, "owner", ticket[1])
        self.assertIsNotNone(revision)
        self.assertEqual(revision["state"], "clarification")
        result = self.session.generate(text, *ticket)
        self.assertIsNone(result["action_id"])
        self.assertIn("review a new daily time", result["text"])
        self.assertEqual(self.store.task(self.source), self.original)
        self.assertEqual(self.row(), self.old)
        self.assertEqual(len(self.clock.model.contexts), calls)
