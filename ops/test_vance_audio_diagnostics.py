"""Windows read-only diagnostic: closed output, no playback/setting changes."""

import json
from pathlib import Path
import shutil
import subprocess
import sys
import unittest


ROOT = Path(__file__).resolve().parents[1]
DIAGNOSTIC = ROOT / "ops/vance-audio-diagnostics.ps1"
INSTALLER = ROOT / "ops/install-vance-studio-shortcuts.ps1"


@unittest.skipUnless(sys.platform == "win32" and shutil.which("pwsh"), "Windows PowerShell required")
class AudioDiagnosticTests(unittest.TestCase):
    def run_diagnostic(self, *args):
        return subprocess.run(
            ["pwsh", "-NoProfile", "-File", str(DIAGNOSTIC), *args],
            capture_output=True,
            text=True,
            timeout=30,
        )

    def test_actual_read_only_default_output_closed_schema(self):
        for browser in ("Chrome", "Edge"):
            with self.subTest(browser=browser):
                result = self.run_diagnostic("-Browser", browser, "-Json")
                self.assertEqual(result.returncode, 0, result.stderr)
                report = json.loads(result.stdout)
                self.assertEqual(
                    set(report),
                    {
                        "version",
                        "browser",
                        "status",
                        "default_output_available",
                        "default_output_volume_percent",
                        "default_output_muted",
                        "browser_sessions_available",
                        "browser_sessions",
                        "hearing_verified",
                        "settings_changed",
                    },
                )
                self.assertEqual(report["version"], "vance-windows-audio-check-v1")
                self.assertEqual(report["browser"], browser)
                self.assertIs(report["hearing_verified"], False)
                self.assertIs(report["settings_changed"], False)
                self.assertIn(
                    report["status"],
                    {
                        "default-output-unavailable",
                        "default-output-muted-or-zero",
                        "browser-mixer-unavailable",
                        "no-browser-session-on-default-output",
                        "browser-session-muted-or-zero",
                        "no-mute-detected-on-default-output",
                    },
                )
                if report["default_output_available"]:
                    self.assertTrue(0 <= report["default_output_volume_percent"] <= 100)
                    self.assertIs(type(report["default_output_muted"]), bool)
                else:
                    self.assertIsNone(report["default_output_volume_percent"])
                    self.assertIsNone(report["default_output_muted"])
                for item in report["browser_sessions"]:
                    self.assertEqual(set(item), {"state", "volume_percent", "muted"})
                    self.assertIn(item["state"], {"active", "inactive"})
                    self.assertTrue(0 <= item["volume_percent"] <= 100)
                    self.assertIs(type(item["muted"]), bool)

    def test_no_device_identifiers_no_unrecognized_application_or_combined_output(self):
        self.assertNotEqual(self.run_diagnostic("-Browser", "other-process", "-Json").returncode, 0)
        self.assertNotEqual(self.run_diagnostic("-Json", "-Window").returncode, 0)
        src = DIAGNOSTIC.read_text(encoding="utf-8")
        self.assertNotIn(".SetMute(", src)
        self.assertNotIn(".SetMasterVolume", src)
        self.assertNotIn("Start-Process", src)
        self.assertIn("No settings were changed", src)
        self.assertIn("cannot confirm what you hear", src)
        installer = INSTALLER.read_text(encoding="utf-8")
        self.assertIn("Name='VANCE - Check sound'", installer)
        self.assertIn(" -Window", installer)


if __name__ == "__main__":
    unittest.main()
