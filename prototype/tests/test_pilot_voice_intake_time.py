"""Host intake time and canonical calendar payloads; all accounts/model output are fixtures."""

from copy import deepcopy
from datetime import datetime
import threading
import unittest
from unittest.mock import patch

from imperium.pilot import calendar_plan
from imperium.pilot.contracts import ProviderError
from imperium.pilot.google import CAPABILITIES
from imperium.pilot.store import Store
import test_pilot_voice_contention as fixtures
import test_pilot_voice_service as phone


class VoiceIntakeTimeTests(unittest.TestCase):
    setUp = fixtures.VoiceContentionTests.setUp
    lab = fixtures.VoiceContentionTests.lab
    send = fixtures.VoiceContentionTests.send
    until = fixtures.VoiceContentionTests.until

    def queued(self, instant, *, delay=0.2, day=None, text=None, clock_error=False):
        self.now = datetime.fromisoformat(instant).timestamp()
        self.store.clock = lambda: self.now
        received_at = self.now
        self.pilot.capabilities.update(CAPABILITIES)
        entered, release = threading.Event(), threading.Event()
        self.addCleanup(release.set)
        observed = []
        plan = {
            "name": calendar_plan.NAME,
            "arguments": {
                "operation": "calendar.availability",
                "day": day or {"kind": "tomorrow"},
                "start_time": "09:00",
                "end_time": "10:00",
                "timezone": "America/Chicago",
                "calendar_ids": ["primary"],
            },
        }

        def respond(**context):
            observed.append(context)
            if len(observed) == 1:
                entered.set()
                release.wait(3)
                return {"action": None, "reply": "First fixture answer."}, {}
            return {"action": deepcopy(plan), "reply": ""}, {}

        self.pilot.reasoner.respond = respond
        with self.lab(None) as (lab, ws):
            self.send(ws, {"type": "text", "text": "First fixture question", "request": "a" * 24})
            self.assertTrue(entered.wait(2))
            self.send(
                ws,
                {
                    "type": "text",
                    "text": text or "Check primary tomorrow from 9 AM to 10 AM, America/Chicago.",
                    "request": "b" * 24,
                },
            )
            self.until(ws, "waiting")
            self.now += delay
            release.set()
            reply = self.until(ws, "error" if clock_error else "reply")
            self.assertEqual(reply["request"], "b" * 24)
            if clock_error:
                self.assertEqual(reply["code"], "voice-intake-time-unavailable")
                self.assertIn("new private session", reply["message"])
                self.assertNotIn("generation", reply)
                self.assertEqual(len(observed), 1)
                with self.store.db() as db:
                    self.assertEqual(db.execute("SELECT COUNT(*) FROM tasks").fetchone()[0], 0)
                    self.assertEqual(
                        db.execute(
                            "SELECT COUNT(*) FROM messages WHERE content LIKE 'Check primary%'"
                        ).fetchone()[0],
                        0,
                    )
                return
            task = self.store.task(reply["action_id"])
            self.assertEqual(task["state"], "proposed")
            self.assertEqual(task["attempts"], 0)
            self.assertTrue(task["args"]["approval_required"])
            metadata = task["args"]["calendar_plan"]
            with self.store.db() as db:
                source = db.execute(
                    "SELECT created FROM messages WHERE event_id=? AND role='user'",
                    (metadata["source_event_id"],),
                ).fetchone()[0]
                journal = db.execute(
                    "SELECT created FROM local_voice_turns WHERE event_id=?",
                    (metadata["source_event_id"],),
                ).fetchone()[0]
                review = db.execute("SELECT args FROM tasks WHERE parent=?", (task["id"],)).fetchone()[0]
            calendar_plan.validate_dispatch(self.store, task)
            return task, source, journal, received_at, observed, review

    def test_queued_tomorrow_keeps_the_received_day_across_new_year_midnight(self):
        task, source, journal, received, observed, review = self.queued("2027-01-01T05:59:59.9+00:00")
        self.assertEqual(task["args"]["arguments"]["time_min"], "2027-01-01T09:00:00-06:00")
        self.assertEqual(source, received)
        self.assertEqual(task["args"]["calendar_plan"]["anchor"], received)
        self.assertEqual(journal, self.now)
        self.assertNotEqual(source, journal)
        self.assertIn("2027-01-01T09:00:00-06:00", review)

        self.assertEqual(observed[-1]["now"], "2027-01-01T06:00:00.100000+00:00")

    def test_month_week_and_dst_boundaries_use_the_received_day(self):
        cases = (
            ("2027-05-01T04:59:59.9+00:00", {"kind": "today"}, "today", "2027-04-30T09:00:00-05:00"),
            (
                "2027-05-03T04:59:59.9+00:00",
                {"kind": "weekday", "weekday": "monday", "week": "next"},
                "next week on Monday",
                "2027-05-03T09:00:00-05:00",
            ),
            ("2027-03-14T05:59:59.9+00:00", {"kind": "tomorrow"}, "tomorrow", "2027-03-14T09:00:00-05:00"),
            ("2027-11-07T04:59:59.9+00:00", {"kind": "tomorrow"}, "tomorrow", "2027-11-07T09:00:00-06:00"),
        )
        for instant, day, words, expected in cases:
            with self.subTest(instant=instant, day=day):
                task, source, _, received, _, review = self.queued(
                    instant,
                    day=day,
                    text=f"Check primary {words}, from 9 AM to 10 AM, America/Chicago.",
                )
                self.assertEqual(task["args"]["arguments"]["time_min"], expected)
                self.assertEqual(source, received)
                self.assertEqual(task["args"]["calendar_plan"]["anchor"], received)
                self.assertIn(expected, review)

    def test_clock_rollback_rejects_queued_time_without_reanchoring_or_inference(self):
        self.queued("2027-01-01T05:59:59.9+00:00", delay=-0.2, clock_error=True)

    def test_invalid_intake_does_not_create_a_turn_or_cancel_the_current_generation(self):
        with self.lab(None) as (lab, _):
            session = lab.session
            before = session.generation
            for stamp in (
                None,
                True,
                "now",
                float("nan"),
                float("inf"),
                -float("inf"),
                session.started_at - 1,
                self.store.clock() + 60,
            ):
                with self.subTest(stamp=stamp), self.assertRaises(ProviderError) as error:
                    session.begin("Check primary tomorrow", received_at=stamp)
                self.assertEqual(error.exception.code, "voice-intake-time-unavailable")
                self.assertEqual(session.generation, before)
            with self.store.db() as db:
                self.assertEqual(db.execute("SELECT COUNT(*) FROM local_voice_turns").fetchone()[0], 0)
                self.assertEqual(db.execute("SELECT COUNT(*) FROM messages").fetchone()[0], 0)

    def test_intake_is_rechecked_after_the_write_transaction_starts(self):
        self.now = datetime.fromisoformat("2027-01-01T05:59:59.9+00:00").timestamp()
        self.store.clock = lambda: self.now
        with self.lab(None) as (lab, _):
            original = lab.session.context_generation
            received = self.now

            def change_clock(db=None):
                if db is not None:
                    self.now -= 0.2
                return original(db)

            with (
                patch.object(lab.session, "context_generation", change_clock),
                self.assertRaises(ProviderError) as error,
            ):
                lab.session.begin("Check primary tomorrow", expected_context=0, received_at=received)
            self.assertEqual(error.exception.code, "voice-intake-time-unavailable")
            self.assertIsNone(lab.session.event_id)
            self.assertFalse(lab.session.busy)
            with self.store.db() as db:
                self.assertEqual(db.execute("SELECT COUNT(*) FROM messages").fetchone()[0], 0)

    def test_saved_approved_payload_and_review_never_move_on_reopen_or_expiry(self):
        task, _, _, received, _, review = self.queued("2027-01-01T05:59:59.9+00:00")
        self.assertTrue(self.store.approve("owner", task["id"]))
        saved = deepcopy(self.store.task(task["id"])["args"])
        self.now += 60
        reopened = Store(self.store.path, clock=lambda: self.now)
        calendar_plan.validate_dispatch(reopened, reopened.task(task["id"]))
        self.assertEqual(reopened.task(task["id"])["args"], saved)
        self.now += 86400
        with self.assertRaises(ProviderError) as error:
            calendar_plan.validate_dispatch(reopened, reopened.task(task["id"]))
        self.assertEqual(error.exception.code, "calendar-plan-needs-fresh-review")
        self.assertEqual(reopened.task(task["id"])["args"], saved)
        self.assertEqual(saved["calendar_plan"]["anchor"], received)
        self.assertIn("2027-01-01T09:00:00-06:00", review)


class PhoneIntakeTimeTests(unittest.TestCase):
    setUp = phone.VoiceServiceTests.setUp
    request = phone.VoiceServiceTests.request
    authenticate = phone.VoiceServiceTests.authenticate
    turn = phone.VoiceServiceTests.turn
    wait_turn = phone.VoiceServiceTests.wait_turn

    def admitted(self):
        self.now = datetime.fromisoformat("2027-01-01T05:59:59.9+00:00").timestamp()
        self.store.grant("owner", "voice.inbound", {}, self.now + 86400)
        self.pilot.capabilities.update(CAPABILITIES)
        self.model.plan = {
            "action": {
                "name": calendar_plan.NAME,
                "arguments": {
                    "operation": "calendar.availability",
                    "day": {"kind": "tomorrow"},
                    "start_time": "09:00",
                    "end_time": "10:00",
                    "timezone": "America/Chicago",
                    "calendar_ids": ["primary"],
                },
            },
            "reply": "",
        }
        self.authenticate()

    def delayed(self, *, switch=False):
        self.admitted()
        received = self.now
        entered, release = threading.Event(), threading.Event()
        self.addCleanup(release.set)
        original = self.runtime.adapter.handle_turn

        def delayed(text, event, current):
            entered.set()
            release.wait(3)
            return original(text, event, current)

        with patch.object(self.runtime.adapter, "handle_turn", delayed):
            self.assertEqual(
                self.turn("Check primary tomorrow from 9 AM to 10 AM, America/Chicago.")[0], "200 OK"
            )
            self.assertTrue(entered.wait(2))
            if switch:
                self.store.receive("owner", "context-switch", "Company on personal")
            self.now += 0.2
            release.set()
            state = self.wait_turn()
        return received, state

    def test_signed_pin_phone_uses_callback_time_before_worker_delay(self):
        received, state = self.delayed()
        self.assertEqual(state, "ready")
        with self.store.db() as db:
            rows = db.execute("SELECT id FROM tasks WHERE kind='action'").fetchall()
        self.assertEqual(len(rows), 1)
        task = self.store.task(rows[0][0])
        self.assertEqual(task["args"]["arguments"]["time_min"], "2027-01-01T09:00:00-06:00")
        self.assertEqual(task["args"]["calendar_plan"]["anchor"], received)
        self.assertTrue(task["args"]["approval_required"])
        self.assertEqual(task["attempts"], 0)
        calendar_plan.validate_dispatch(self.store, task)
        self.assertEqual(
            self.turn("Check primary tomorrow from 9 AM to 10 AM, America/Chicago.")[0], "200 OK"
        )
        self.assertEqual(len(self.model.contexts), 1)
        with self.store.db() as db:
            provenance = db.execute(
                "SELECT created,context_generation FROM voice_events WHERE event_id=?",
                (task["args"]["calendar_plan"]["source_event_id"],),
            ).fetchone()
            self.assertEqual(tuple(provenance), (received, 0))
        calendar_plan.validate_dispatch(self.store, self.store.task(task["id"]))
        self.assertEqual(self.calls, [])

    def test_phone_input_cannot_rebind_context_before_its_worker_starts(self):
        _, state = self.delayed(switch=True)
        self.assertEqual(state, "failed")
        self.assertEqual(self.model.contexts, [])
        with self.store.db() as db:
            self.assertEqual(
                db.execute("SELECT COUNT(*) FROM messages WHERE event_id LIKE 'voice:%'").fetchone()[0], 0
            )
            self.assertEqual(db.execute("SELECT COUNT(*) FROM tasks WHERE kind='action'").fetchone()[0], 0)

    def test_legacy_provenance_migrates_without_assigning_a_new_context(self):
        self.admitted()
        event = phone.voice_event_id(phone.ACCOUNT, phone.CALL, 1)
        with self.store.db() as db:
            db.execute("DROP TABLE voice_events")  # This test's disposable fixture database only.
            db.execute(
                "CREATE TABLE voice_events(account_id TEXT NOT NULL,event_id TEXT NOT NULL,call_sid TEXT NOT NULL,"
                "sequence INTEGER NOT NULL,created REAL NOT NULL,PRIMARY KEY(account_id,event_id))"
            )
            db.execute(
                "INSERT INTO voice_events VALUES(?,?,?,?,?)", ("owner", event, phone.CALL, 1, self.now)
            )
        migrated = phone.VoiceRuntime(
            self.pilot,
            "owner",
            phone.Path(self.temp.name) / "migrated-voice.sqlite3",
            public_base_url=phone.BASE,
            validate=self.validator.validate,
            create=lambda **_: self.fail("unexpected carrier call"),
            fetch=lambda _: None,
        )
        self.addCleanup(migrated.close)
        migrated.note_turn(phone.CALL, 1)
        with self.store.db() as db:
            row = db.execute("SELECT * FROM voice_events WHERE event_id=?", (event,)).fetchone()
            self.assertEqual(row["created"], self.now)
            self.assertIsNone(row["context_generation"])
        with self.assertRaises(ProviderError) as error:
            migrated.handle_turn("Check primary tomorrow from 9 AM to 10 AM.", event, lambda: True)
        self.assertEqual(error.exception.code, "voice-intake-context-unavailable")
        self.assertEqual(self.model.contexts, [])

    def test_completed_legacy_reply_stays_frozen_but_context_change_still_blocks_replay(self):
        self.admitted()
        self.assertEqual(self.turn("123 + 456")[0], "200 OK")
        self.assertEqual(self.wait_turn(), "ready")
        event = phone.voice_event_id(phone.ACCOUNT, phone.CALL, 1)
        with self.store.db() as db:
            frozen = db.execute("SELECT reply FROM voice_bridge_turns WHERE event_id=?", (event,)).fetchone()[
                0
            ]
            db.execute("UPDATE voice_events SET context_generation=NULL WHERE event_id=?", (event,))
        self.now += 1
        self.assertEqual(self.runtime.handle_turn("123 + 456", event, lambda: True), frozen)
        self.assertEqual(self.model.contexts, [])
        self.store.receive("owner", "change", "Company on personal")
        with self.assertRaises(ProviderError) as error:
            self.runtime.handle_turn("123 + 456", event, lambda: True)
        self.assertEqual(error.exception.code, "company-context-changed")

    def test_phone_future_intake_is_not_replaced_with_processing_time(self):
        self.admitted()
        event = self.runtime.note_turn(phone.CALL, 1)
        self.now -= 0.2
        with self.assertRaises(ProviderError) as error:
            self.runtime.handle_turn("Check primary tomorrow from 9 AM to 10 AM.", event, lambda: True)
        self.assertEqual(error.exception.code, "voice-intake-time-unavailable")
        self.assertEqual(self.model.contexts, [])
        with self.store.db() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM messages").fetchone()[0], 0)
