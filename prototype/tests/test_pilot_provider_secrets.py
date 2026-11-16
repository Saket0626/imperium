"""Real Windows DPAPI provider-secret persistence and launcher boundaries."""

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


REPO = Path(__file__).resolve().parents[2]
PWSH = shutil.which("pwsh")
NAME = "VANCE_TEST_PROVIDER_CREDENTIAL"


@unittest.skipUnless(sys.platform == "win32" and PWSH, "Windows and PowerShell 7 required")
class ProviderSecretTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="vance provider test ")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.key_name = "provider-test-" + uuid.uuid4().hex
        self.secret_file = Path(os.environ["LOCALAPPDATA"]) / "Vance" / "secrets" / (self.key_name + ".dpapi")
        self.addCleanup(lambda: self.secret_file.unlink(missing_ok=True))
        self.config = self.root / "config.json"
        self.settings = {
            "version": 1,
            "state_directory": str(self.root / "state"),
            "secret_files": {NAME: str(self.secret_file)},
            "twilio": {"test": {"account_sid": "AC" + "a" * 32, "auth_token_env": NAME}},
        }
        self.value = "synthetic-test-only-value-" + uuid.uuid4().hex

    def run_ps(self, script, **extra):
        env = dict(os.environ)
        env.pop(NAME, None)
        env.update(
            VANCE_TEST_SAVE=str(REPO / "ops" / "vance-provider-secrets.ps1"),
            VANCE_TEST_LAUNCH=str(REPO / "ops" / "vance-local.ps1"),
            VANCE_TEST_CONFIG=str(self.config),
            VANCE_TEST_NAME=NAME,
            VANCE_TEST_FILENAME=self.key_name,
            **extra,
        )
        return subprocess.run(
            [PWSH, "-NoProfile", "-NonInteractive", "-Command", script],
            env=env,
            text=True,
            capture_output=True,
            timeout=30,
            check=False,
        )

    def save(self, value=None, rotate=False):
        return self.run_ps(
            """
            $vanceSecret = ConvertTo-SecureString $env:VANCE_TEST_VALUE -AsPlainText -Force
            & $env:VANCE_TEST_SAVE -Name $env:VANCE_TEST_NAME -KeyName $env:VANCE_TEST_FILENAME `
                -Secret $vanceSecret -Rotate:($env:VANCE_TEST_ROTATE -eq '1')
            exit $LASTEXITCODE
            """,
            VANCE_TEST_VALUE=value or self.value,
            VANCE_TEST_ROTATE="1" if rotate else "0",
        )

    def launch(self):
        self.config.write_text(json.dumps(self.settings), encoding="utf-8")
        return self.run_ps(
            """
            & $env:VANCE_TEST_LAUNCH -Config $env:VANCE_TEST_CONFIG -PilotArguments doctor
            $vanceCode = $LASTEXITCODE
            if ([Environment]::GetEnvironmentVariable($env:VANCE_TEST_NAME)) { exit 91 }
            exit $vanceCode
            """
        )

    def test_saved_secret_reaches_child_without_plaintext_output_or_parent_mutation(self):
        saved = self.save()
        self.assertEqual(saved.returncode, 0, saved.stderr)
        self.assertEqual(Path(saved.stdout.strip()), self.secret_file)
        self.assertNotIn(self.value.encode(), self.secret_file.read_bytes())
        for _ in range(2):
            result = self.launch()
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue(json.loads(result.stdout)["twilio"]["test"]["auth_token_configured"])
            self.assertNotIn(self.value, result.stdout + result.stderr + saved.stdout)

    def test_create_refuses_overwrite_and_rotation_is_explicit(self):
        self.assertEqual(self.save().returncode, 0)
        digest = hashlib.sha256(self.secret_file.read_bytes()).digest()
        replacement = "replacement-test-only"
        refused = self.save(replacement)
        self.assertEqual(refused.returncode, 1)
        self.assertEqual(hashlib.sha256(self.secret_file.read_bytes()).digest(), digest)
        self.assertEqual(self.save(replacement, rotate=True).returncode, 0)
        self.assertNotEqual(hashlib.sha256(self.secret_file.read_bytes()).digest(), digest)
        self.assertEqual(self.launch().returncode, 0)

    def test_invalid_blob_fails_without_output_or_replacement(self):
        self.assertEqual(self.save().returncode, 0)
        self.secret_file.write_bytes(b"corrupt-test-secret")
        result = self.launch()
        self.assertEqual(result.returncode, 1)
        self.assertIn("provider-secret-invalid", result.stderr)
        self.assertNotIn("corrupt-test-secret", result.stdout + result.stderr)
        self.assertEqual(self.secret_file.read_bytes(), b"corrupt-test-secret")

    def test_reserved_aliases_and_untrusted_paths_fail_before_launch(self):
        self.assertEqual(self.save().returncode, 0)
        original = dict(self.settings)
        cases = [
            {"PATH": str(self.secret_file)},
            {"VANCE_LOCAL_MODEL_KEY": str(self.secret_file)},
            {"VANCE_GOOGLE_ENCRYPTION_KEY": str(self.secret_file)},
            {NAME: "relative.dpapi"},
            {NAME: str(self.root / "outside.dpapi")},
        ]
        for mapping in cases:
            with self.subTest(mapping=list(mapping)):
                self.settings = original | {"secret_files": mapping}
                result = self.launch()
                self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                self.assertIn("provider-secret-invalid", result.stderr)
        self.settings = original | {"reasoning": {"api_key_env": NAME}}
        self.assertEqual(self.launch().returncode, 1)


if __name__ == "__main__":
    unittest.main()
