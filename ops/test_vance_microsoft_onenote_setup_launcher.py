"""Hard gate must exit before config, credential or browser access."""

import os
from pathlib import Path
import shutil
import subprocess
import sys
import unittest
from test_vance_notion_setup_launcher import _OS_ENV

ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(sys.platform == "win32" and shutil.which("pwsh"), "Windows PowerShell fixture")
class OneNoteLauncherTests(unittest.TestCase):
    def test_hard_gate_before_configuration(self):
        env = {name: os.environ[name] for name in _OS_ENV if name in os.environ}
        result = subprocess.run(
            [
                "pwsh",
                "-NoProfile",
                "-File",
                str(ROOT / "ops/vance-microsoft-onenote-setup.ps1"),
                "-Config",
                "nonexistent-fixture",
            ],
            capture_output=True,
            text=True,
            timeout=15,
            env=env,
        )
        self.assertEqual(result.returncode, 1)
        self.assertIn("verified transient host", result.stderr)

    def test_existing_peer_wrappers_reject_onenote_client_and_key_aliases(self):
        import test_vance_microsoft_todo_setup_launcher as todo
        import test_vance_outlook_mail_setup_launcher as mail
        import test_vance_outlook_calendar_setup_launcher as calendar
        import test_vance_onedrive_setup_launcher as drive

        for module, cls in (
            (todo, todo.MicrosoftTodoLauncherTests),
            (mail, mail.OutlookMailLauncherTests),
            (calendar, calendar.OutlookCalendarLauncherTests),
            (drive, drive.OneDriveLauncherTests),
        ):
            fixture = cls()
            try:
                fixture.setUp()
                other_ref = "VANCE_MICROSOFT_ONENOTE_SYNTHETIC_ENCRYPTION_KEY"
                distinct_client = "e1e1e1e1-2345-8765-2345-abcdefabcdea"
                for profile in (
                    {"enabled": True},
                    {"enabled": True, "client_id": module.CLIENT},
                    {
                        "enabled": True,
                        "client_id": distinct_client,
                        "encryption_key_env": module.KEY_REF.lower(),
                    },
                    {"enabled": True, "client_id": distinct_client, "encryption_key_env": other_ref},
                ):
                    fixture.write_config(microsoft_onenote=profile)
                    result = fixture.launch(process_env={module.KEY_REF: module.KEY, other_ref: module.KEY})
                    self.assertNotEqual(result.returncode, 0)
                    self.assertNotIn("FIXTURE_CHILD_OK", result.stdout)
                fixture.write_config(
                    microsoft_onenote={
                        "enabled": True,
                        "client_id": distinct_client,
                        "encryption_key_env": other_ref,
                    }
                )
                result = fixture.launch(process_env={module.KEY_REF: module.KEY, other_ref: "B" * 43 + "="})
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("FIXTURE_CHILD_OK", result.stdout)
            finally:
                fixture.doCleanups()
