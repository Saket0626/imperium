"""An opt-in desktop cue cannot grant work, leaks no details, and never settles a reminder."""

import json
from pathlib import Path
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from imperium.pilot import studio_reminder_monitor as monitor, studio_reminders as reminders
from imperium.pilot.local_voice import LocalVoiceSession
from imperium.pilot.store import Store, encode
import test_pilot_studio_reminders as fixture


class ReminderMonitorTests(unittest.TestCase):
    def setUp(self):
        self.fixture = fixture.StudioReminderTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.store = self.fixture.store
        self.path = Path(self.store.path)

    def create(self):
        return monitor.ReminderMonitor(self.path, "owner")

    def poll(self, watch):
        return watch.poll(now=self.fixture.now())

    def snapshot(self):
        with self.store.read_db() as db:
            return tuple(
                tuple(tuple(row) for row in db.execute(f"SELECT * FROM {table} ORDER BY rowid"))
                for table in ("accounts", "studio_reminders", "activity", "tasks", "schedules")
            )

    def test_actual_due_after_studio_closes_read_only_until_reopen(self):
        action, digest, _, _ = self.fixture.schedule(text="DO NOT DISPLAY PRIVATE REMINDER CONTENT")
        watch = self.create()
        self.assertEqual(self.poll(watch), "idle")
        self.fixture.session.close()
        self.fixture.advance(61)
        before = self.snapshot()
        # Multiple polls and a monitor-process restart cannot create any
        # due event, notification task, review, acknowledgment or provider work.
        for candidate in (watch, watch, self.create()):
            self.assertEqual(self.poll(candidate), "ready")
        self.assertEqual(before, self.snapshot())
        self.assertEqual(self.fixture.events(action, "due"), 0)
        self.assertEqual(self.fixture.events(action, "acknowledged"), 0)
        # The existing authenticated Studio still owns actual presentation.
        reopened = LocalVoiceSession(self.fixture.pilot, "owner")
        reopened.local_reminders_enabled = True
        self.addCleanup(reopened.close)
        scope = reopened.context_generation()
        self.assertEqual(reminders.tick(reopened)["due"], 1)
        self.assertEqual(reminders.notifications(reopened, scope)[0]["action_id"], action)
        self.assertEqual(self.poll(watch), "ready")
        self.assertEqual(reminders.acknowledge(reopened, scope, action, digest), "acknowledged")
        self.assertEqual(self.poll(watch), "idle")
        self.assertEqual(self.fixture.events(action, "due"), 1)
        self.fixture.no_external()

    def test_independent_real_process_poll_and_restart_never_mutates_journal(self):
        self.fixture.schedule(text="PRIVATE REMINDER MUST NEVER EXIT THE JOURNAL")
        self.fixture.session.close()
        self.fixture.advance(61)
        before = self.snapshot()
        script = (
            "import sys; from pathlib import Path; "
            "from imperium.pilot.studio_reminder_monitor import ReminderMonitor; "
            "watch=ReminderMonitor(Path(sys.argv[1]),'owner'); "
            "print(watch.poll(now=float(sys.argv[2])))"
        )
        for _ in range(2):
            result = subprocess.run(
                [sys.executable, "-c", script, str(self.path), str(self.fixture.now())],
                capture_output=True,
                text=True,
                timeout=20,
                check=True,
            )
            self.assertEqual(result.stdout.strip(), "ready")
            self.assertEqual(result.stderr, "")
        self.assertEqual(before, self.snapshot())
        self.fixture.no_external()

    def test_quiet_temporary_private_mute_and_contact_gate(self):
        self.fixture.schedule()
        self.fixture.advance(61)
        watch = self.create()
        self.assertEqual(self.poll(watch), "ready")
        self.fixture.preferences(quiet_start="00:00", quiet_end="00:00")
        self.assertEqual(self.poll(watch), "idle")
        self.fixture.preferences(
            quiet_start=None,
            quiet_end=None,
            temporary_restriction={
                "by_channel": {"sms": {"until": self.fixture.now() + 100, "allow_urgent": True}}
            },
        )
        self.assertEqual(self.poll(watch), "idle")
        self.fixture.preferences(temporary_restriction=None, preferred_channels=["voice"])
        self.assertEqual(self.poll(watch), "idle")
        self.fixture.preferences(preferred_channels=["sms", "voice"])
        self.assertEqual(self.poll(watch), "ready")
        self.assertEqual(self.store.receive("owner", "private-monitor", "Company on habitat"), "accepted")
        self.assertEqual(self.poll(watch), "idle")
        self.assertEqual(self.store.receive("owner", "normal-monitor", "Company off"), "accepted")
        with self.store.db() as db:
            db.execute("UPDATE company_state SET muted=1 WHERE account_id='owner'")
        self.assertEqual(self.poll(watch), "idle")
        with self.store.db() as db:
            db.execute("UPDATE company_state SET muted=0 WHERE account_id='owner'")
        self.assertEqual(self.poll(watch), "ready")
        self.fixture.no_external()

    def test_expired_cancelled_or_erased_exact_payload_is_not_ready(self):
        action, digest, _, _ = self.fixture.schedule()
        other, _, _, _ = self.fixture.schedule(due=self.fixture.now() + 1000)
        late, _, _, _ = self.fixture.schedule(due=self.fixture.now() + 5000)
        watch = self.create()
        self.fixture.advance(61)
        self.assertEqual(self.poll(watch), "ready")
        self.assertEqual(
            reminders.cancel(self.fixture.session, self.fixture.scope(), action, digest), "cancelled"
        )
        self.assertEqual(self.poll(watch), "idle")
        self.fixture.advance(1000)
        self.assertEqual(self.poll(watch), "ready")
        # Original journal content disappears; a duplicated schedule row by
        # itself cannot cause even a generic cue after erasure.
        with self.store.db() as db:
            db.execute("UPDATE tasks SET args=? WHERE id=?", (encode({"content_erased": True}), other))
        self.assertEqual(self.poll(watch), "idle")
        self.fixture.advance(reminders.MAX_LATE_SECONDS + 5001)
        self.assertEqual(self.poll(watch), "idle")
        self.assertEqual(self.fixture.events(late, "expired"), 0)
        self.fixture.no_external()

    def test_read_only_fence_clears_stale_cue_on_busy_or_bad_snapshot(self):
        self.fixture.schedule()
        self.fixture.advance(61)
        watch = self.create()
        self.assertEqual(self.poll(watch), "ready")
        with patch.object(monitor, "_read_only", side_effect=sqlite3.OperationalError("busy")):
            self.assertEqual(self.poll(watch), "unavailable")
        self.assertEqual(self.poll(watch), "ready")
        self.assertEqual(watch.poll(now=float("nan")), "unavailable")
        with self.store.db() as db:
            db.execute("UPDATE accounts SET preferences='not-json' WHERE id='owner'")
        self.assertEqual(self.poll(watch), "unavailable")

    def test_scope_retirement_never_rebinds_after_reenable_or_epoch_change(self):
        self.fixture.schedule()
        self.fixture.advance(61)
        watch = self.create()
        self.assertEqual(self.poll(watch), "ready")
        self.store.set_provisioned("owner", verified=False)
        self.assertEqual(self.poll(watch), "retired")
        self.store.set_provisioned("owner", verified=True)
        self.assertEqual(self.poll(watch), "retired")
        fresh = self.create()
        with self.store.db() as db:
            db.execute("UPDATE accounts SET epoch=epoch+1 WHERE id='owner'")
        self.assertEqual(self.poll(fresh), "retired")
        self.assertEqual(self.poll(self.create()), "idle")

    def test_owner_route_change_and_wrong_or_local_account(self):
        watch = self.create()
        with self.store.db() as db:
            db.execute("UPDATE accounts SET number='+13125550109' WHERE id='owner'")
        self.assertEqual(self.poll(watch), "retired")
        with self.assertRaisesRegex(ValueError, "owner-state-unavailable"):
            monitor.ReminderMonitor(self.path, "other")
        with TemporaryDirectory() as folder:
            path = Path(folder) / "pilot.sqlite3"
            local = Store(path)
            local.register_local("crew-test", "UTC")
            with self.assertRaisesRegex(ValueError, "owner-state-unavailable"):
                monitor.ReminderMonitor(path, "crew-test")
            self.assertFalse((Path(folder) / "missing.sqlite3").exists())
            with self.assertRaisesRegex(ValueError, "owner-state-unavailable"):
                monitor.ReminderMonitor(Path(folder) / "missing.sqlite3", "owner")
            self.assertFalse((Path(folder) / "missing.sqlite3").exists())

    def test_missing_reminder_schema_and_config_resolution_never_create_state(self):
        with TemporaryDirectory(prefix="local monitor ") as folder:
            parent = Path(folder)
            state = parent / "test state"
            state.mkdir()
            path = state / "pilot.sqlite3"
            store = Store(path)
            store.register("owner", "+13125550101", "+13125550102", "123", "UTC", sms_provider="bandwidth")
            store.set_provisioned("owner", verified=True)
            with store.db() as db:
                db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
            config = parent / "pilot.json"
            config.write_text(
                json.dumps({"version": 1, "state_directory": "test state"}), encoding="utf-8-sig"
            )
            self.assertEqual(monitor.database_from_config(config), path.resolve())
            self.assertEqual(monitor.ReminderMonitor(path, "owner").poll(), "idle")
            with store.read_db() as db:
                self.assertIsNone(
                    db.execute("SELECT 1 FROM sqlite_master WHERE name='studio_reminders'").fetchone()
                )
            config.write_text(json.dumps({"version": True, "state_directory": "missing"}), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "owner-state-unavailable"):
                monitor.database_from_config(config)
            self.assertFalse((parent / "missing").exists())


if __name__ == "__main__":
    unittest.main()
