"""Copied setup launcher and disposable DPAPI key; no Google or actual credentials."""

import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from test_vance_notion_setup_launcher import _OS_ENV


ROOT = Path(__file__).resolve().parents[1]
WRAPPER = ROOT / "ops/vance-google-contacts-setup.ps1"
HELPER = ROOT / "ops/vance-provider-secrets.ps1"
READER = ROOT / "ops/vance-provider-secret-reader.ps1"
KEY = "A" * 43 + "="
KEY_REF = "VANCE_GOOGLE_CONTACTS_WRAPPER_FIXTURE_ENCRYPTION_KEY"
FILE = "people/cFixture42=private-source-42"
EMAIL = "fixture@example.test"
STUB = f"""import os, re, sys
assert re.fullmatch(r"[A-Za-z0-9_-]{{43}}=", os.environ[{KEY_REF!r}])
assert "VANCE_UNRELATED_FIXTURE_SECRET" not in os.environ
assert "VANCE_FIXTURE_SECRET_ROOT" not in os.environ
assert sys.argv[1] == "--config" and sys.argv[3:7] == ["--account", "owner", "--expected-email", {EMAIL!r}]
assert sys.argv[7:] in (["--contact-binding", {FILE!r}, "--replace-existing"], ["--pick-contact", "--replace-existing"])
print("FIXTURE_PICKER_OK" if "--pick-contact" in sys.argv else "FIXTURE_CHILD_OK")
"""


@unittest.skipUnless(
    sys.platform == "win32" and shutil.which("pwsh"), "Windows DPAPI and PowerShell 7 required"
)
class ContactsLauncherTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory(prefix="vance-contacts-launcher-fixture-")
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.repo = self.base / "copied-repo"
        self.state = self.repo / "state"
        self.state.mkdir(parents=True)
        (self.state / "pilot.sqlite3").touch()
        self.secrets = self.base / "private-fixtures"
        self.secrets.mkdir()
        ops = self.repo / "ops"
        ops.mkdir()
        self.wrapper = ops / WRAPPER.name
        self.helper = ops / HELPER.name
        shutil.copyfile(READER, ops / READER.name)
        # Alter only the copied default directory; cannot read the real secret directory.
        body, count = re.subn(
            r"(?m)^    \$vanceRoot = .*?$",
            "    $vanceRoot = [IO.Path]::GetFullPath($env:VANCE_FIXTURE_SECRET_ROOT)",
            WRAPPER.read_text(encoding="utf-8-sig"),
        )
        self.assertEqual(count, 1)
        self.wrapper.write_text(body, encoding="utf-8")
        helper = HELPER.read_text(encoding="utf-8-sig")
        helper, count = re.subn(
            r"(?ms)^    \$vanceRoot = \[IO\.Path\]::GetFullPath\(\(Join-Path \(.*?\) 'Vance\\secrets'\)\)",
            "    $vanceRoot = [IO.Path]::GetFullPath($env:VANCE_FIXTURE_SECRET_ROOT)",
            helper,
        )
        self.assertEqual(count, 1)
        self.helper.write_text(helper, encoding="utf-8")
        self.client = self.base / "synthetic-client.json"
        self.client.write_text("{}", encoding="utf-8")
        self.config = self.repo / "owner.json"
        self.profile = {
            "enabled": True,
            "operations": ["people.contact.get"],
            "encryption_key_env": KEY_REF,
            "client_secrets_file": str(self.client),
        }
        self.write_config()
        module = self.repo / "prototype/imperium/pilot"
        module.mkdir(parents=True)
        for package in (module.parent, module):
            (package / "__init__.py").touch()
        (module / "google_contacts_setup.py").write_text(STUB, encoding="utf-8")
        interpreter = Path(sys.executable)
        venv_cfg = interpreter.parent.parent / "pyvenv.cfg"
        if not venv_cfg.is_file():
            self.skipTest("Run with existing project venv")
        exe = self.repo / ".venv/Scripts/python.exe"
        exe.parent.mkdir(parents=True)
        shutil.copyfile(interpreter, exe)
        shutil.copyfile(venv_cfg, exe.parent.parent / "pyvenv.cfg")
        self.environment = {name: os.environ[name] for name in _OS_ENV if name in os.environ} | {
            "VANCE_FIXTURE_SECRET_ROOT": str(self.secrets),
            "VANCE_UNRELATED_FIXTURE_SECRET": "not-forwarded",
        }

    def write_config(self, **extra):
        self.config.write_text(
            json.dumps({"version": 1, "state_directory": "state", "google_contacts": self.profile} | extra),
            encoding="utf-8",
        )

    def save_key(self):
        script = f"""$raw=[Text.Encoding]::UTF8.GetBytes($env:{KEY_REF});try{{[IO.File]::WriteAllBytes((Join-Path $env:VANCE_FIXTURE_SECRET_ROOT '{KEY_REF.lower()}.dpapi'),[Security.Cryptography.ProtectedData]::Protect($raw,[Text.Encoding]::UTF8.GetBytes('VANCE provider secret v1'),[Security.Cryptography.DataProtectionScope]::CurrentUser))}}finally{{[Array]::Clear($raw,0,$raw.Length)}}"""
        result = subprocess.run(
            ["pwsh", "-NoProfile", "-NonInteractive", "-Command", script],
            env=self.environment | {KEY_REF: KEY},
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        self.assertEqual(result.returncode, 0, "Synthetic DPAPI failed")

    def launch(self, *extra, picker=False):
        result = subprocess.run(
            [
                "pwsh",
                "-NoProfile",
                "-NonInteractive",
                "-File",
                str(self.wrapper),
                "-Config",
                str(self.config),
                "-Account",
                "owner",
                *(["-PickContact"] if picker else ["-ContactBinding", FILE]),
                "-ExpectedEmail",
                EMAIL,
                "-ReplaceExisting",
                *extra,
            ],
            env=self.environment,
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        self.assertNotIn(KEY, result.stdout + result.stderr)
        self.assertNotIn("not-forwarded", result.stdout + result.stderr)
        return result

    def test_dpapi_key_only_and_exact_child(self):
        self.save_key()
        result = self.launch()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("FIXTURE_CHILD_OK", result.stdout)
        self.assertNotIn(KEY.encode(), (self.secrets / (KEY_REF.lower() + ".dpapi")).read_bytes())

    def test_picker_forwards_only_explicit_flag_not_private_query(self):
        self.save_key()
        result = self.launch(picker=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("FIXTURE_PICKER_OK", result.stdout)
        self.assertNotIn(FILE, result.stdout + result.stderr)
        # Parameter sets make the two modes mutually exclusive before launch.
        result = self.launch("-ContactBinding", FILE, picker=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn("FIXTURE_PICKER_OK", result.stdout)

    def test_missing_key_broad_scope_or_checkout_client_refuses(self):
        result = self.launch()
        self.assertIn("protected-key-unavailable", result.stderr)
        self.assertNotIn("FIXTURE_CHILD_OK", result.stdout)
        self.save_key()
        self.profile["operations"] = ["people.contact.update"]
        self.write_config()
        result = self.launch()
        self.assertIn("invalid-contacts-setup-configuration", result.stderr)
        self.profile["operations"] = ["people.contact.get"]
        self.profile["client_secrets_file"] = str(self.repo / "client.json")
        self.write_config()
        result = self.launch()
        self.assertIn("invalid-contacts-setup-configuration", result.stderr)

    def test_initialize_empty_state_then_refuse_replacement(self):
        result = self.launch("-InitializeEncryptionKey")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("FIXTURE_CHILD_OK", result.stdout)
        key_path = self.secrets / (KEY_REF.lower() + ".dpapi")
        self.assertTrue(key_path.is_file())
        before = key_path.read_bytes()
        result = self.launch("-InitializeEncryptionKey")
        self.assertIn("key-initialization-refused", result.stderr)
        self.assertEqual(key_path.read_bytes(), before)

    def test_peer_client_reuse_and_existing_state_cannot_initialize(self):
        self.write_config(google_sheets={"client_secrets_file": str(self.client)})
        result = self.launch("-InitializeEncryptionKey")
        self.assertIn("invalid-contacts-setup-configuration", result.stderr)
        self.assertFalse((self.secrets / (KEY_REF.lower() + ".dpapi")).exists())
        self.write_config()
        state = self.state / "google-contacts"
        state.mkdir()
        journal = state / "google-contacts-read.sqlite3"
        journal.write_bytes(b"synthetic prior protected state")
        result = self.launch("-InitializeEncryptionKey")
        self.assertIn("contacts-key-initialization-refused", result.stderr)
        self.assertFalse((self.secrets / (KEY_REF.lower() + ".dpapi")).exists())
        self.assertEqual(journal.read_bytes(), b"synthetic prior protected state")
