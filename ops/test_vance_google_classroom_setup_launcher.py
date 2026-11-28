"""Fail-closed Classroom gate and actual copied peer wrappers; no real secrets."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import unittest

import test_vance_google_sheets_setup_launcher as sheets
import test_vance_google_contacts_setup_launcher as contacts
import test_vance_google_tasks_setup_launcher as tasks
import test_vance_google_slides_setup_launcher as slides
from test_vance_notion_setup_launcher import _OS_ENV

ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(sys.platform == "win32" and shutil.which("pwsh"), "Windows PowerShell fixtures")
class ClassroomLauncherTests(unittest.TestCase):
    def test_gate_before_any_configuration(self):
        env = {name: os.environ[name] for name in _OS_ENV if name in os.environ}
        # Only this gated wrapper runs, not an owner configuration or credentials.
        result = subprocess.run(
            [
                "pwsh",
                "-NoProfile",
                "-File",
                str(ROOT / "ops/vance-google-classroom-setup.ps1"),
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

    def test_peer_wrappers_reject_same_client_or_key_ref(self):
        for module, cls, name in (
            (sheets, sheets.SheetsLauncherTests, "sheets"),
            (contacts, contacts.ContactsLauncherTests, "contacts"),
            (tasks, tasks.TasksLauncherTests, "tasks"),
            (slides, slides.SlidesLauncherTests, "slides"),
        ):
            fixture = cls()
            try:
                fixture.setUp()
                config = json.loads(fixture.config.read_text(encoding="utf-8"))
                for collision in (
                    {"client_secrets_file": str(fixture.client)},
                    {"encryption_key_env": module.KEY_REF.lower()},
                ):
                    config["google_classroom"] = collision
                    fixture.config.write_text(json.dumps(config), encoding="utf-8")
                    result = fixture.launch("-InitializeEncryptionKey")
                    self.assertIn("invalid-" + name + "-setup-configuration", result.stderr)
                    self.assertNotIn("FIXTURE_CHILD_OK", result.stdout)
                    self.assertFalse((fixture.secrets / (module.KEY_REF.lower() + ".dpapi")).exists())
            finally:
                fixture.doCleanups()
