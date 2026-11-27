"""Native Tk widget and launch-boundary rehearsal using only a temporary owner fixture."""

from importlib.util import module_from_spec, spec_from_file_location
import json
from pathlib import Path
import sys
import tkinter as tk
import unittest
from unittest.mock import Mock, patch

import test_pilot_studio_reminders as fixtures


SPEC = spec_from_file_location(
    "vance_monitor_ui", Path(__file__).with_name("vance-local-reminder-monitor.py")
)
if SPEC is None or SPEC.loader is None:
    raise RuntimeError("monitor-script-missing")
UI = module_from_spec(SPEC)
SPEC.loader.exec_module(UI)


@unittest.skipUnless(sys.platform == "win32", "native Windows monitor")
class MonitorUITests(unittest.TestCase):
    def setUp(self):
        self.fixture = fixtures.StudioReminderTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.fixture.schedule(text="PRIVATE BODY NEVER SHOWN OUTSIDE STUDIO")
        self.fixture.session.close()
        self.fixture.advance(61)
        self.config = Path(self.fixture.store.path).parent / "monitor-fixture.json"
        self.config.write_text(json.dumps({"version": 1, "state_directory": "."}), encoding="utf-8")
        # Real Tk root and widget event handlers; hidden to avoid disrupting
        # the currently signed-in desktop. No actual owner configuration.
        self.root = tk.Tk()
        self.root.withdraw()
        self.addCleanup(self.root.destroy)
        self.desktop = Mock(return_value=False)
        self.owned_child = Mock()
        self.owned_child.poll.return_value = None
        self.launch = Mock(return_value=self.owned_child)
        self.window = UI.MonitorWindow(
            self.root,
            "owner",
            self.config,
            "vulkan",
            desktop=self.desktop,
            launch=self.launch,
            clock=self.fixture.now,
        )
        self.addCleanup(self.window.pause)
        self.root.update_idletasks()

    def label(self):
        return self.window.status.cget("text")

    def refresh(self):
        self.window._stop_timer()
        self.window.refresh()
        self.root.update()

    def test_real_widgets_opt_in_ready_private_pause_and_explicit_open(self):
        self.assertEqual(self.label(), "Monitoring is off")
        self.assertFalse(self.window.open.instate(["!disabled"]))
        self.window.toggle.invoke()
        self.assertIsNone(self.window.monitor)
        self.desktop.return_value = True
        self.window.toggle.invoke()
        self.assertEqual(self.label(), "A reminder is ready")
        self.assertIsNotNone(self.window.timer)
        self.assertTrue(self.window.open.instate(["!disabled"]))
        labels = [self.label(), self.window.detail.cget("text"), self.root.title()]
        self.assertNotIn("PRIVATE BODY", " ".join(labels))
        self.launch.assert_not_called()
        self.desktop.return_value = False
        self.refresh()
        self.assertEqual(self.label(), "No reminder shown")
        self.assertFalse(self.window.open.instate(["!disabled"]))
        self.window.open.invoke()
        self.launch.assert_not_called()
        self.desktop.return_value = True
        self.fixture.preferences(quiet_start="00:00", quiet_end="00:00")
        self.refresh()
        self.assertEqual(self.label(), "No reminder shown")
        self.fixture.preferences(quiet_start=None, quiet_end=None)
        self.refresh()
        self.assertEqual(self.label(), "A reminder is ready")
        self.window.open.invoke()
        self.launch.assert_called_once_with("owner", self.config, "vulkan")
        self.assertFalse(self.window.open.instate(["!disabled"]))
        self.window.toggle.invoke()
        self.assertEqual(self.label(), "Monitoring is off")
        self.assertIsNone(self.window.timer)
        self.assertIsNone(self.window.monitor)
        self.owned_child.terminate.assert_not_called()
        self.owned_child.kill.assert_not_called()
        self.fixture.no_external()

    def test_profile_switch_or_route_change_stops_monitor(self):
        self.desktop.return_value = True
        self.window.toggle.invoke()
        self.assertEqual(self.label(), "A reminder is ready")
        self.config.write_text(json.dumps({"version": 1, "state_directory": "missing"}), encoding="utf-8")
        self.refresh()
        self.assertIsNone(self.window.monitor)
        self.assertEqual(self.label(), "Profile changed")
        self.assertFalse(self.window.open.instate(["!disabled"]))
        self.launch.assert_not_called()
        self.config.write_text(json.dumps({"version": 1, "state_directory": "."}), encoding="utf-8")
        self.window.toggle.invoke()
        self.assertEqual(self.label(), "A reminder is ready")
        self.fixture.store.set_provisioned("owner", verified=False)
        self.refresh()
        self.assertEqual(self.label(), "Profile changed")
        self.assertIsNone(self.window.monitor)
        self.launch.assert_not_called()

    def test_studio_launch_arguments_offline_and_hidden_helper(self):
        with (
            patch.object(UI.shutil, "which", return_value=r"C:\Apps\PowerShell\pwsh.exe"),
            patch.object(UI.subprocess, "Popen") as popen,
        ):
            UI.launch_studio("owner", self.config, "vulkan")
        command = popen.call_args.args[0]
        self.assertIn("-Offline", command)
        self.assertIn("-OpenBrowser", command)
        self.assertNotIn("-ReconnectGoogle", command)
        self.assertEqual(command[command.index("-Account") + 1], "owner")
        self.assertEqual(command[command.index("-Config") + 1], str(self.config.resolve()))
        self.assertEqual(command[command.index("-Device") + 1], "vulkan")
        self.assertEqual(popen.call_args.kwargs["creationflags"], UI.subprocess.CREATE_NO_WINDOW)
        self.assertNotIn("env", popen.call_args.kwargs)


if __name__ == "__main__":
    unittest.main()
