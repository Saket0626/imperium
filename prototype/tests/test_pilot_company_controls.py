"""Real Store/scheduler/dispatch-boundary checks with synthetic owners only."""

from copy import deepcopy
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import io
import unittest
from unittest.mock import MagicMock, patch

from imperium.pilot import company_controls as controls, privacy
from imperium.pilot.contracts import ProviderError
from imperium.pilot.engine import Pilot
from imperium.pilot.local_voice import LocalVoiceSession
from imperium.pilot.store import Store, identity


class Model:
    endpoint = "http://127.0.0.1:8089/v1/chat/completions"

    def __init__(self):
        self.calls = []
        self.after = None

    def respond(self, **context):
        self.calls.append(deepcopy({key: value for key, value in context.items() if key != "cancellation"}))
        if self.after:
            self.after()
        return {"action": None, "reply": "We can talk about plants."}, {}


class Adapter:
    def __init__(self):
        self.messages = []
        self.fail = False

    def submit(self, **message):
        self.messages.append(message)
        if self.fail:
            raise ProviderError("fixture-response-lost", uncertain=True)
        return "SM" + "1" * 32


class CompanyControlsTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "main.sqlite3"
        self.now = datetime.fromisoformat("2026-11-17T17:00:00-06:00").timestamp()
        self.store = Store(self.path, clock=lambda: self.now)
        for account, tail in (("owner", "01"), ("other", "03")):
            self.store.register(
                account, "+131255501" + tail, "+131255502" + tail, "AC" + "1" * 32, "America/Chicago"
            )
            self.store.set_provisioned(account, verified=True)
        with self.store.db() as db:
            db.execute("UPDATE accounts SET enabled=1")
        self.model = Model()
        self.adapter = Adapter()
        self.pilot = Pilot(
            self.store, reasoner=self.model, sms_adapter=lambda _: self.adapter, daily_model_calls=100
        )
        self.seq = 0

    def sms(self, text, account="owner"):
        self.seq += 1
        event = f"control-{self.seq}"
        self.assertEqual(self.store.receive(account, event, text), "accepted")
        task_id = identity(account, "conversation", event)
        with self.store.db() as db:
            db.execute(
                "UPDATE tasks SET state='running',lease='test',lease_until=? WHERE id=?",
                (self.now + 60, task_id),
            )
        self.pilot._conversation(self.store.task(task_id))
        return self.store.task(task_id)

    def start(self):
        self.sms("Company on habitat")

    def schedule(self, text="Company check-ins daily at 18:00 America/Chicago"):
        return self.sms(text)

    def slots(self):
        with self.store.db() as db:
            return [
                dict(row)
                for row in db.execute("SELECT * FROM tasks WHERE kind='sms'")
                if json.loads(row["args"]).get("company_checkin")
            ]

    def due(self):
        self.now = controls.settings(self.store, "owner", "habitat")["next_at"]
        self.pilot.tick_schedules()
        return self.slots()[-1]

    def running(self, task_id):
        with self.store.db() as db:
            db.execute(
                "UPDATE tasks SET state='running',lease='send',lease_until=? WHERE id=?",
                (self.now + 60, task_id),
            )
        return self.store.task(task_id)

    def test_defaults_preview_and_ordinary_chat_never_schedule_checkins(self):
        self.start()
        self.sms("Let's talk about plants")
        self.sms("Company check-ins preview")
        self.now += 10 * 86400
        self.pilot.tick_schedules()
        self.assertEqual(self.slots(), [])
        self.assertEqual(controls.settings(self.store, "owner", "habitat")["cadence"], "off")
        self.assertEqual(self.adapter.messages, [])

    def test_daily_optin_queues_once_and_dispatches_only_to_authenticated_owner(self):
        self.start()
        self.schedule()
        row = self.due()
        for _ in range(3):
            self.pilot.tick_schedules()
        self.assertEqual(len(self.slots()), 1)
        task = self.running(row["id"])
        self.pilot._sms(task)
        self.assertEqual(self.adapter.messages[0]["recipient"], self.store.account("owner")["owner"])
        self.assertEqual(self.adapter.messages[0]["sender"], self.store.account("owner")["number"])
        self.assertEqual(self.store.task(row["id"])["state"], "submitted")
        self.assertNotEqual(self.store.task(row["id"])["state"], "delivered")
        self.assertEqual(self.model.calls, [])

    def test_weekly_day_and_clock_are_explicit_and_persist_across_restart(self):
        self.start()
        self.schedule("Company check-ins weekly on Tuesday at 18:00 America/Chicago")
        before = controls.settings(self.store, "owner", "habitat")
        self.assertEqual(
            datetime.fromtimestamp(before["next_at"], controls.ZoneInfo("America/Chicago")).weekday(), 1
        )
        self.store = Store(self.path, clock=lambda: self.now)
        self.pilot.store = self.store
        self.assertEqual(controls.settings(self.store, "owner", "habitat"), before)
        self.due()
        self.now += 6 * 86400
        self.pilot.tick_schedules()
        self.assertEqual(len(self.slots()), 1)

    def test_ambiguous_or_invalid_time_does_not_enable_contact(self):
        self.start()
        for text in (
            "Company check-ins daily at 9",
            "Company check-ins daily at 25:00",
            "Company check-ins weekly at 18:00",
            "Company check-ins daily at 18:00 Not/AZone",
            "Company check-ins weekly on someday at 18:00",
        ):
            self.sms(text)
        self.assertEqual(controls.settings(self.store, "owner", "habitat")["cadence"], "off")
        self.assertEqual(self.model.calls, [])

    def test_missed_days_and_reconnect_skip_backlog(self):
        self.start()
        self.schedule()
        first = controls.settings(self.store, "owner", "habitat")["next_at"]
        self.now = first + 4 * 86400 + 301
        self.pilot.tick_schedules()
        self.assertEqual(self.slots(), [])
        self.assertGreater(controls.settings(self.store, "owner", "habitat")["next_at"], self.now)
        self.due()
        self.assertEqual(len(self.slots()), 1)

    def test_quiet_hours_skip_slot_instead_of_delaying_it(self):
        self.start()
        self.store.set_preferences("owner", {"quiet_start": "17:00", "quiet_end": "19:00"})
        self.schedule()
        self.now = controls.settings(self.store, "owner", "habitat")["next_at"]
        self.pilot.tick_schedules()
        self.assertEqual(self.slots(), [])
        self.now += 3601
        self.pilot.tick_schedules()
        self.assertEqual(self.slots(), [])

    def test_quiet_or_mute_change_after_queue_blocks_dispatch(self):
        for action in ("quiet", "mute", "offline"):
            with self.subTest(action=action):
                self.start()
                self.schedule()
                row = self.due()
                task = self.running(row["id"])
                if action == "quiet":
                    self.store.set_preferences("owner", {"quiet_start": "17:00", "quiet_end": "19:00"})
                else:
                    text = "Priority mute" if action == "mute" else "Company offline"
                    self.store.receive("owner", "fence-" + action, text)
                self.assertFalse(self.store.prepare_sms(task)["allowed"])
                self.store.set_preferences("owner", {"quiet_start": "00:00", "quiet_end": "00:01"})

    def test_global_checkins_off_at_intake_stops_old_queue_without_worker_wait(self):
        self.start()
        self.schedule()
        row = self.due()
        task = self.running(row["id"])
        self.store.receive("owner", "off-now", "Company check-ins off")
        self.assertFalse(self.store.prepare_sms(task)["allowed"])
        self.assertEqual(controls.settings(self.store, "owner", "habitat")["cadence"], "off")
        self.assertEqual(self.adapter.messages, [])

    def test_checkin_opt_out_after_sms_reservation_stops_transport(self):
        self.start()
        self.schedule()
        row = self.due()

        def stop_before_transport(account):
            self.assertEqual(self.store.task(row["id"])["stage"], "issuing")
            self.assertEqual(self.store.receive(account, "off-now", "Company check-ins off"), "accepted")
            return self.adapter

        self.pilot.sms_adapter = stop_before_transport
        self.pilot._run_task(self.running(row["id"]))
        saved = self.store.task(row["id"])
        self.assertEqual((saved["state"], saved["error"]), ("failed", "contact-revoked"))
        self.assertEqual(self.adapter.messages, [])

    def test_legacy_sms_schedule_with_exact_source_retains_the_sms_route(self):
        self.start()
        self.schedule()
        anchor = controls.settings(self.store, "owner", "habitat")["anchor"]
        with self.store.db() as db:
            db.execute("UPDATE tasks SET args=? WHERE id=?", (json.dumps({"context": "habitat"}), anchor))
        self.pilot.store = self.store = Store(self.path, clock=lambda: self.now)
        self.assertTrue(controls.settings(self.store, "owner", "habitat")["authorization_current"])
        row = self.due()
        self.pilot._sms(self.running(row["id"]))
        (outbound,) = self.adapter.messages
        self.assertEqual(outbound["recipient"], self.store.account("owner")["owner"])
        self.assertEqual(self.store.task(row["id"])["state"], "submitted")

    def test_stop_and_company_off_require_fresh_optin(self):
        self.start()
        self.schedule()
        self.sms("Company off")
        self.start()
        self.assertEqual(controls.settings(self.store, "owner", "habitat")["cadence"], "off")
        self.schedule()
        self.assertEqual(self.store.receive("owner", "stop", "STOP"), "opted-out")
        self.assertEqual(controls.settings(self.store, "owner", "habitat")["cadence"], "off")

    def test_expiry_or_epoch_revision_cannot_send_old_slot(self):
        self.start()
        self.schedule()
        row = self.due()
        task = self.running(row["id"])
        self.now += 301
        self.assertFalse(self.store.prepare_sms(task)["allowed"])
        self.schedule()
        row = self.due()
        task = self.running(row["id"])
        self.store.revoke("owner", "google")
        self.assertFalse(self.store.prepare_sms(task)["allowed"])
        self.assertFalse(controls.settings(self.store, "owner", "habitat")["authorization_current"])
        self.assertIn("suspended", controls.status_text(controls.settings(self.store, "owner", "habitat")))
        before = len(self.slots())
        self.now += 86400
        self.pilot.tick_schedules()
        self.assertEqual(len(self.slots()), before)

    def test_provider_uncertainty_does_not_retry_checkin_after_lease_recovery(self):
        self.start()
        self.schedule()
        row = self.due()
        task = self.running(row["id"])
        self.adapter.fail = True
        with self.assertRaises(ProviderError):
            self.pilot._sms(task)
        self.now += 61
        with self.store.db() as db:
            # Other conversation confirmations are irrelevant to this dispatch scenario.
            db.execute("UPDATE tasks SET state='cancelled' WHERE kind='sms' AND stage!='issuing'")
        self.store.claim()
        self.assertEqual(self.store.task(row["id"])["state"], "uncertain")
        self.assertEqual(len(self.adapter.messages), 1)

    def test_checkin_body_contains_no_private_fact_context_or_model_content(self):
        self.start()
        self.sms("Remember private: private-sentinel-639")
        for profile in ("butler", "robotic", "friend"):
            self.store.set_preferences("owner", {"communication": {"wording_profile": profile}})
            self.schedule()
            row = self.due()
            body = json.loads(row["args"])["body"]
            self.assertNotIn("private-sentinel", body)
            self.assertNotIn("habitat", body)
            self.assertLessEqual(len(body), 129)
            self.assertTrue(body.isascii())
        self.assertEqual(self.model.calls, [])

    def test_recall_facts_and_off_filter_context_and_never_delete_without_erasure(self):
        self.start()
        self.sms("Remember plant: orchid-sentinel")
        self.sms("A previous-topic-sentinel")
        self.sms("Company recall facts")
        self.sms("What do you remember?")
        context = self.model.calls[-1]
        self.assertNotIn("previous-topic-sentinel", json.dumps(context))
        self.assertIn("orchid-sentinel", json.dumps(context))
        self.sms("Company recall off")
        self.sms("What do you remember now?")
        self.assertNotIn("orchid-sentinel", json.dumps(self.model.calls[-1]))
        self.sms("Remember refused: never-save-this")
        with self.store.db() as db:
            self.assertIsNone(db.execute("SELECT 1 FROM company_facts WHERE name='refused'").fetchone())
        self.sms("Company recall on")
        self.sms("Recall my plant")
        self.assertIn("orchid-sentinel", json.dumps(self.model.calls[-1]))
        self.assertNotIn("never-save-this", json.dumps(self.model.calls[-1]))
        self.assertNotIn("What do you remember now?", json.dumps(self.model.calls[-1]))

    def test_recall_off_fences_inflight_voice_and_is_shared_with_text(self):
        self.start()
        self.sms("Remember private: orchid-sentinel")
        session = LocalVoiceSession(self.pilot, "owner")
        self.addCleanup(session.close)
        generation, event, token = session.begin("Tell me about my plant")
        self.model.after = lambda: self.store.receive("owner", "recall-off", "Company recall off")
        with self.assertRaises(ProviderError):
            session.generate("Tell me about my plant", generation, event, token)
        self.assertFalse(session.acknowledge(generation, 1))
        self.model.after = None
        self.sms("Tell me about my plant")
        self.assertNotIn("orchid-sentinel", json.dumps(self.model.calls[-1]))

    def test_voice_can_pause_but_cannot_enable_recurring_contact(self):
        self.start()
        session = LocalVoiceSession(self.pilot, "owner")
        self.addCleanup(session.close)
        text = "Company check-ins daily at 18:00 America/Chicago"
        generation, event, token = session.begin(text)
        reply = session.generate(text, generation, event, token)
        self.assertIn("No schedule was changed by voice", reply["text"])
        self.assertEqual(controls.settings(self.store, "owner", "habitat")["cadence"], "off")
        self.schedule()
        generation, event, token = session.begin("Company check-ins off")
        session.generate("Company check-ins off", generation, event, token)
        self.assertEqual(controls.settings(self.store, "owner", "habitat")["cadence"], "off")

    def test_context_and_account_isolation(self):
        self.start()
        self.schedule()
        self.sms("Company recall off")
        self.sms("Company on work")
        self.assertEqual(controls.settings(self.store, "owner", "work")["recall"], "on")
        self.now = controls.settings(self.store, "owner", "habitat")["next_at"]
        self.pilot.tick_schedules()
        self.assertEqual(self.slots(), [])
        self.sms("Company on habitat", account="other")
        self.assertEqual(controls.settings(self.store, "other", "habitat")["cadence"], "off")

    def test_erasure_removes_controls_and_queued_copies_and_allows_fresh_new_schedule(self):
        self.start()
        self.schedule()
        self.due()
        self.assertEqual(privacy.erase_company(self.store, "owner", "habitat")["state"], "complete")
        self.assertEqual(controls.settings(self.store, "owner", "habitat")["cadence"], "off")
        self.start()
        self.schedule()
        row = self.due()
        self.assertTrue(self.store.prepare_sms(self.running(row["id"]))["allowed"])

    def test_local_control_is_explicit_and_does_not_start_a_worker(self):
        value = controls.configure(
            self.store, "owner", "habitat", "Company check-ins daily at 18:00 America/Chicago"
        )
        self.assertEqual(value["cadence"], "daily")
        self.now = value["next_at"]
        self.pilot.tick_schedules()
        self.assertEqual(self.slots(), [])
        self.assertEqual(self.adapter.messages, [])

    def test_dst_gap_and_fold_reuse_existing_local_clock_policy(self):
        gap = controls.next_slot(
            "02:30", "America/Chicago", datetime.fromisoformat("2027-03-14T00:00:00-06:00").timestamp()
        )
        self.assertEqual(
            datetime.fromtimestamp(gap, controls.ZoneInfo("America/Chicago")).strftime("%H:%M"), "03:00"
        )
        first = controls.next_slot(
            "01:30", "America/Chicago", datetime.fromisoformat("2027-11-07T00:00:00-05:00").timestamp()
        )
        second = controls.next_slot("01:30", "America/Chicago", first + 60)
        self.assertGreater(second - first, 20 * 3600)

    def test_real_adapter_zero_allowance_blocks_provider_create(self):
        from imperium.pilot.config import Adapters

        self.start()
        self.schedule()
        row = self.due()
        task = self.running(row["id"])
        client = MagicMock()
        config = {
            "public_base_url": "https://fixture.example.test",
            "limits": {"sms_per_24h": 0},
            "twilio": {
                "owner": {
                    "account_sid": self.store.account("owner")["provider_account"],
                    "auth_token_env": "FIXTURE_ONLY",
                }
            },
        }
        with (
            patch("imperium.pilot.config.twilio_client", return_value=client),
            patch("imperium.pilot.config.secret", return_value="synthetic-token"),
        ):
            self.pilot.sms_adapter = Adapters(self.store, config)
            with self.assertRaisesRegex(ProviderError, "sms-usage-limit"):
                self.pilot._sms(task)
        client.messages.create.assert_not_called()

    def test_briefing_ignores_erased_action_payload_instead_of_crashing_or_recalling_it(self):
        action = self.store.enqueue("owner", "action", {"content_erased": True}, "erased", state="verified")
        with self.store.db() as db:
            db.execute("UPDATE tasks SET stage='erased' WHERE id=?", (action,))
            db.execute(
                "INSERT INTO activity(account_id,task_id,event,detail,created) VALUES('owner',?,'verified','{}',?)",
                (action, self.now),
            )
        briefing = self.store.enqueue("owner", "briefing", {}, "daily")
        self.pilot._briefing(self.running(briefing))
        self.assertEqual(self.store.task(briefing)["state"], "verified")
        self.assertEqual(self.store.task(briefing)["result"]["sources"], [])

    def test_duplicate_optin_event_and_imported_text_cannot_add_authority(self):
        self.start()
        text = "Company check-ins daily at 18:00 America/Chicago"
        self.schedule(text)
        before = controls.settings(self.store, "owner", "habitat")
        self.assertEqual(self.store.receive("owner", f"control-{self.seq}", text), "duplicate")
        self.assertEqual(controls.settings(self.store, "owner", "habitat"), before)
        with self.store.db() as db:
            db.execute(
                "INSERT INTO messages(account_id,event_id,role,content,created) VALUES('other','external','assistant',?,?)",
                (text, self.now),
            )
        self.assertEqual(controls.settings(self.store, "other", "habitat")["cadence"], "off")

    def test_local_cli_preserves_subcommand_and_applies_exact_setting(self):
        from imperium.pilot.cli import main

        directory = self.path.parent / "cli"
        cli_store = Store(directory / "pilot.sqlite3", clock=lambda: self.now)
        cli_store.register("owner", "+13125550101", "+13125550102", "AC" + "1" * 32, "America/Chicago")
        config = self.path.parent / "cli.json"
        config.write_text(json.dumps({"version": 1, "state_directory": str(directory)}), encoding="utf-8")
        output = io.StringIO()
        with patch("sys.stdout", output):
            result = main(
                [
                    "--config",
                    str(config),
                    "company-settings",
                    "owner",
                    "habitat",
                    "--command",
                    "Company recall facts",
                ]
            )
        self.assertEqual(result, 0)
        self.assertEqual(json.loads(output.getvalue())["recall"], "facts")
        self.assertEqual(controls.settings(cli_store, "owner", "habitat")["cadence"], "off")


if __name__ == "__main__":
    unittest.main()
