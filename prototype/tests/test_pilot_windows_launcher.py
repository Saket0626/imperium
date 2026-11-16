"""Actual Windows DPAPI/child-process checks; no Google or phone network calls."""

import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
import uuid

from cryptography.fernet import Fernet


REPO = Path(__file__).resolve().parents[2]
LAUNCHER = REPO / "ops" / "vance-local.ps1"
PWSH = shutil.which("pwsh")
KEY_ENV = "VANCE_LAUNCHER_TEST_KEY"


@unittest.skipUnless(sys.platform == "win32" and PWSH, "Windows and PowerShell 7 required")
class WindowsLauncherTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="vance launcher test ")
        self.root = Path(self.temporary.name).resolve()
        self.assertTrue(self.root.is_relative_to(Path(tempfile.gettempdir()).resolve()))
        self.key_name = "launcher-test-" + uuid.uuid4().hex
        self.key_file = Path(os.environ["LOCALAPPDATA"]) / "Vance" / "secrets" / (self.key_name + ".dpapi")
        self.config = self.root / "pilot config.json"
        self.config.write_text(
            json.dumps({"version": 1, "state_directory": "state", "google": {"encryption_key_env": KEY_ENV}}),
            encoding="utf-8",
        )

    def tearDown(self):
        # Only this test's named file and verified temporary tree are removed.
        self.assertTrue(self.key_file.name.startswith("launcher-test-"))
        self.key_file.unlink(missing_ok=True)
        self.temporary.cleanup()

    def run_launcher(self, *arguments, initialize=False, supplied_key=None):
        environment = dict(os.environ)
        environment.pop(KEY_ENV, None)
        if supplied_key is not None:
            environment[KEY_ENV] = supplied_key
        environment.update(
            VANCE_TEST_LAUNCHER=str(LAUNCHER),
            VANCE_TEST_CONFIG=str(self.config),
            VANCE_TEST_KEY_NAME=self.key_name,
            VANCE_TEST_ARGUMENTS=json.dumps(arguments or ("doctor",)),
            VANCE_TEST_INITIALIZE="1" if initialize else "0",
        )
        # Arguments/data arrive through environment values, never interpolated shell code.
        command = """
        $vanceBefore = [Environment]::GetEnvironmentVariable('VANCE_LAUNCHER_TEST_KEY')
        $vanceArguments = @(ConvertFrom-Json $env:VANCE_TEST_ARGUMENTS)
        $vanceInitialize = $env:VANCE_TEST_INITIALIZE -eq '1'
        & $env:VANCE_TEST_LAUNCHER -Config $env:VANCE_TEST_CONFIG -KeyName $env:VANCE_TEST_KEY_NAME `
            -InitializeGoogleKey:$vanceInitialize -PilotArguments $vanceArguments
        $vanceCode = $LASTEXITCODE
        if ([Environment]::GetEnvironmentVariable('VANCE_LAUNCHER_TEST_KEY') -cne $vanceBefore) {
            [Console]::Error.WriteLine('parent-environment-changed')
            exit 91
        }
        exit $vanceCode
        """
        return subprocess.run(
            [PWSH, "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", command],
            env=environment,
            cwd=self.root,
            text=True,
            capture_output=True,
            timeout=30,
            check=False,
        )

    def test_new_key_survives_process_restart_and_repeat_initialization(self):
        created = self.run_launcher(initialize=True)
        self.assertEqual(created.returncode, 0, created.stderr)
        self.assertTrue(json.loads(created.stdout)["google_key_configured"])
        digest = hashlib.sha256(self.key_file.read_bytes()).digest()
        worker = self.run_launcher("worker", "--once")
        self.assertEqual(worker.returncode, 0, worker.stderr)
        self.assertTrue((self.root / "state" / "google" / "google.sqlite").is_file())
        for initialize in (False, True):
            restarted = self.run_launcher(initialize=initialize)
            self.assertEqual(restarted.returncode, 0, restarted.stderr)
            self.assertTrue(json.loads(restarted.stdout)["google_key_configured"])
            self.assertEqual(hashlib.sha256(self.key_file.read_bytes()).digest(), digest)

    def test_unconfigured_google_needs_no_key_for_diagnostics(self):
        self.config.write_text(json.dumps({"version": 1, "google": {}}), encoding="utf-8")
        result = self.run_launcher()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(json.loads(result.stdout)["google_key_configured"])
        self.assertFalse(self.key_file.exists())

    def test_missing_key_requires_explicit_initialization(self):
        result = self.run_launcher()
        self.assertEqual(result.returncode, 1)
        self.assertIn("google-key-missing-use-InitializeGoogleKey", result.stderr)
        self.assertFalse(self.key_file.exists())

    def test_corrupt_key_is_never_replaced(self):
        self.assertEqual(self.run_launcher(initialize=True).returncode, 0)
        self.key_file.write_bytes(b"intentionally corrupt test blob")
        for initialize in (False, True):
            result = self.run_launcher(initialize=initialize)
            self.assertEqual(result.returncode, 1)
            self.assertIn("google-key-unreadable-restore-original-key", result.stderr)
            self.assertEqual(self.key_file.read_bytes(), b"intentionally corrupt test blob")

    def test_database_or_recovery_file_requires_original_key(self):
        google = self.root / "state" / "google"
        google.mkdir(parents=True)
        for filename in ("google.sqlite", "google.sqlite-wal", "google.sqlite-journal"):
            with self.subTest(filename=filename):
                record = google / filename
                record.write_bytes(b"test existing state")
                result = self.run_launcher(initialize=True)
                self.assertEqual(result.returncode, 1)
                self.assertIn("existing-google-state-requires-original-key", result.stderr)
                self.assertFalse(self.key_file.exists())
                record.unlink()

    def test_existing_environment_key_is_reused_without_persistence_or_output(self):
        key = Fernet.generate_key().decode()
        result = self.run_launcher(initialize=True, supplied_key=key)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(json.loads(result.stdout)["google_key_configured"])
        self.assertFalse(self.key_file.exists())
        self.assertNotIn(key, result.stdout + result.stderr)
        invalid = self.run_launcher(supplied_key="invalid-secret-value")
        self.assertEqual(invalid.returncode, 1)
        self.assertIn("google-key-environment-invalid", invalid.stderr)
        self.assertNotIn("invalid-secret-value", invalid.stdout + invalid.stderr)

    def test_child_failure_preserves_exit_status_and_argument_boundaries(self):
        key = Fernet.generate_key().decode()
        result = self.run_launcher("preferences", "account with spaces", supplied_key=key)
        # A single account argument reaches the CLI and fails lookup; splitting it
        # would produce an argparse "unrecognized arguments" error instead.
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("Check configuration with doctor", result.stderr)
        self.assertNotIn("unrecognized arguments", result.stderr)
        self.assertNotIn(key, result.stdout + result.stderr)
        invalid_command = self.run_launcher("unknown-command", supplied_key=key)
        self.assertEqual(invalid_command.returncode, 2, invalid_command.stderr)


if __name__ == "__main__":
    unittest.main()
