"""Actual hidden Tk and independent Essentials admission guard fixture tests."""

import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import threading
import unittest
from unittest.mock import Mock, patch

from imperium.pilot.studio_reminder_monitor import ReminderMonitor
from imperium.pilot.store import Store
from imperium.pilot.supervision import RuntimeLock
from test_local_reminder_monitor_ui import UI, MonitorUITests
import run_offline_essentials as essentials
import run_shared_voice_studio as studio


@unittest.skipUnless(sys.platform == "win32", "native Windows monitor")
class MonitorEssentialsTests(unittest.TestCase):
    def setUp(self):
        self.h = MonitorUITests()
        self.h.setUp()
        self.addCleanup(self.h.doCleanups)
        self.w = self.h.window
        self.start_essentials = Mock(return_value=self.h.owned_child)
        self.w.launch_essentials = self.start_essentials

    def start(self):
        self.h.desktop.return_value = True
        self.w.toggle.invoke()
        self.assertEqual(self.h.label(), "A reminder is ready")
        self.assertTrue(self.w.open.instate(["!disabled"]))
        self.assertTrue(self.w.essentials.instate(["!disabled"]))
        return self.w.monitor.launch_binding()

    def test_explicit_local_essentials_choice_no_auto_launch_and_one_child_both_modes(self):
        self.assertFalse(self.w.essentials.instate(["!disabled"]))
        self.w.essentials.invoke()
        self.start_essentials.assert_not_called()
        binding = self.start()
        self.assertRegex(binding, r"^[a-f0-9]{64}$")
        self.start_essentials.assert_not_called()
        self.h.launch.assert_not_called()
        self.w.essentials.invoke()
        self.start_essentials.assert_called_once_with("owner", self.h.config, binding)
        self.h.launch.assert_not_called()
        self.assertFalse(self.w.essentials.instate(["!disabled"]))
        self.assertFalse(self.w.open.instate(["!disabled"]))
        self.assertIn("Local Essentials has been requested", self.w.detail.cget("text"))
        self.assertNotIn("PRIVATE BODY", self.w.detail.cget("text") + self.h.label())
        self.w.open.invoke()
        self.h.launch.assert_not_called()
        self.h.owned_child.poll.return_value = 0
        self.h.refresh()
        self.assertTrue(self.w.open.instate(["!disabled"]))
        self.assertTrue(self.w.essentials.instate(["!disabled"]))
        self.h.owned_child.poll.return_value = None
        self.w.open.invoke()
        self.h.launch.assert_called_once_with("owner", self.h.config, "vulkan")
        self.assertFalse(self.w.essentials.instate(["!disabled"]))
        self.w.pause()
        self.assertFalse(self.w.essentials.instate(["!disabled"]))
        self.h.owned_child.terminate.assert_not_called()
        self.h.owned_child.kill.assert_not_called()
        self.h.fixture.no_external()

    def test_locked_desktop_and_stale_painted_config_or_route_refuse_explicit_launch(self):
        binding = self.start()
        self.h.desktop.return_value = False
        self.w.open_essentials()  # simulate direct click before timer updates painted cue
        self.start_essentials.assert_not_called()
        self.assertFalse(self.w.essentials.instate(["!disabled"]))
        self.h.desktop.return_value = True
        self.h.refresh()
        self.h.config.write_text(json.dumps({"version": 1, "state_directory": "missing"}), encoding="utf8")
        self.w.open_essentials()
        self.start_essentials.assert_not_called()
        self.assertIsNone(self.w.monitor)
        self.h.config.write_text(json.dumps({"version": 1, "state_directory": "."}), encoding="utf8")
        self.assertEqual(self.start(), binding)
        self.h.fixture.store.set_provisioned("owner", verified=False)
        self.w.open_essentials()
        self.start_essentials.assert_not_called()
        self.assertIsNone(self.w.monitor)
        self.assertEqual(self.h.label(), "Profile changed")

    def test_failed_spawn_releases_both_choices_no_success_claim(self):
        self.start()
        self.start_essentials.side_effect = OSError("synthetic")
        self.w.essentials.invoke()
        self.assertEqual(self.h.label(), "Local Essentials could not open")
        self.assertTrue(self.w.open.instate(["!disabled"]))
        self.assertTrue(self.w.essentials.instate(["!disabled"]))
        self.h.launch.assert_not_called()

    def test_exact_no_model_launcher_command_and_sanitized_environment(self):
        binding = self.start()
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            for relative in (".vance/activity-env/Scripts/python.exe", "ops/run_offline_essentials.py"):
                p = root / relative
                p.parent.mkdir(parents=True, exist_ok=True)
                p.touch()
            with (
                patch.object(UI, "ROOT", root),
                patch.object(UI.subprocess, "Popen") as spawn,
                patch.dict(
                    studio.os.environ,
                    {
                        "VANCE_HUME_EXPRESSION_API_KEY": "synthetic-not-secret",
                        "HTTPS_PROXY": "http://fixture.invalid",
                        "PYTHONPATH": "untrusted-fixture",
                    },
                    clear=False,
                ),
            ):
                UI.launch_local_essentials("owner", self.h.config, binding)
            cmd = spawn.call_args.args[0]
            kwargs = spawn.call_args.kwargs
            self.assertEqual(
                cmd,
                [
                    str(root / ".vance/activity-env/Scripts/python.exe"),
                    str(root / "ops/run_offline_essentials.py"),
                    "--account",
                    "owner",
                    "--config",
                    str(self.h.config.resolve()),
                    "--monitor-binding",
                    binding,
                    "--open-browser",
                ],
            )
            self.assertNotIn("VANCE_HUME_EXPRESSION_API_KEY", kwargs["env"])
            self.assertNotIn("HTTPS_PROXY", kwargs["env"])
            self.assertEqual(kwargs["env"]["PYTHONPATH"], str(studio.SOURCE))
            self.assertEqual(kwargs["creationflags"], UI.subprocess.CREATE_NO_WINDOW)
            self.assertEqual(kwargs["cwd"], root)

    def test_runner_under_existing_locks_refuses_changed_binding_before_child(self):
        binding = self.start()
        state = Path(self.h.fixture.store.path).parent
        args = essentials.parser().parse_args(
            ["--config", str(self.h.config), "--account", "owner", "--monitor-binding", binding]
        )
        essentials.check_monitor_binding(args, state)
        with TemporaryDirectory() as temp:
            root = Path(temp)
            # Same textual owner ID but independently different owner route/DB.
            another = Store(root / "other/pilot.sqlite3")
            another.register("owner", "+13125550111", "+13125550112", "AC" + "2" * 32, "America/Chicago")
            another.set_provisioned("owner", verified=True)
            with another.db() as db:
                db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
            with self.assertRaisesRegex(studio.StudioError, "reminder-monitor-admission-changed"):
                essentials.check_monitor_binding(args, Path(another.path).parent)
            self.h.fixture.store.set_provisioned("owner", verified=False)
            with (
                patch.object(studio, "STUDIO", root / "studio"),
                patch.object(studio, "read_owner_state", return_value=state),
                patch.object(studio, "start_process") as launch,
            ):
                with self.assertRaisesRegex(studio.StudioError, "reminder-monitor-admission-changed"):
                    essentials.run(args, threading.Event(), {})
                launch.assert_not_called()
            for path in (root / "studio/studio.lock", state / "runtime/worker.lock"):
                lock = RuntimeLock(path)
                self.assertTrue(lock.claim())
                lock.close()
        self.assertRaises(ValueError, ReminderMonitor, state / "pilot.sqlite3", "owner")
