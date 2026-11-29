"""Disposable copied Windows launcher with real synthetic DPAPI and stub child."""

import json
import os
import re
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[1]
WRAPPER = ROOT / "ops/vance-microsoft-teams-setup.ps1"
READER = ROOT / "ops/vance-provider-secret-reader.ps1"
KEY_REF = "VANCE_MICROSOFT_TEAMS_WRAPPER_FIXTURE_ENCRYPTION_KEY"
KEY = "A" * 43 + "="
CLIENT = "aeaeaeae-1234-9876-1234-abcdefabcdef"
TENANT = "23456789-2345-2345-2345-2345678901bc"
OS_ENV = (
    "SystemRoot",
    "WINDIR",
    "PATH",
    "TEMP",
    "TMP",
    "USERPROFILE",
    "LOCALAPPDATA",
    "APPDATA",
    "COMSPEC",
    "HOMEDRIVE",
    "HOMEPATH",
    "PROGRAMFILES",
    "PROGRAMDATA",
    "PATHEXT",
)
PROTECT = r"""
$ErrorActionPreference='Stop'
$raw=[Text.Encoding]::UTF8.GetBytes($env:VANCE_MICROSOFT_TEAMS_WRAPPER_FIXTURE_ENCRYPTION_KEY)
try {
  $encrypted=[Security.Cryptography.ProtectedData]::Protect($raw,[Text.Encoding]::UTF8.GetBytes('VANCE provider secret v1'),[Security.Cryptography.DataProtectionScope]::CurrentUser)
  [IO.File]::WriteAllBytes((Join-Path $env:VANCE_FIXTURE_SECRET_ROOT 'vance_microsoft_teams_wrapper_fixture_encryption_key.dpapi'),$encrypted)
} finally { [Array]::Clear($raw,0,$raw.Length) }
"""
STUB = r"""
import os, re, sys
assert re.fullmatch(r"[A-Za-z0-9_-]{43}=", os.environ["VANCE_MICROSOFT_TEAMS_WRAPPER_FIXTURE_ENCRYPTION_KEY"])
assert "VANCE_UNRELATED_FIXTURE_SECRET" not in os.environ
assert "VANCE_OUTLOOK_MAIL_WRAPPER_FIXTURE_ENCRYPTION_KEY" not in os.environ
assert "VANCE_MICROSOFT_TODO_WRAPPER_FIXTURE_ENCRYPTION_KEY" not in os.environ
assert "VANCE_FIXTURE_SECRET_ROOT" not in os.environ
assert sys.argv[1] == "--owner-config"
assert sys.argv[3:] in [
  ["--owner-account","owner","--client-id","aeaeaeae-1234-9876-1234-abcdefabcdef","--tenant-id","23456789-2345-2345-2345-2345678901bc","--exact-channel-pairs"],
  ["--owner-account","owner","--client-id","aeaeaeae-1234-9876-1234-abcdefabcdef","--tenant-id","23456789-2345-2345-2345-2345678901bc","--exact-channel-pairs"],
  ["--owner-account","owner","--client-id","aeaeaeae-1234-9876-1234-abcdefabcdef","--tenant-id","23456789-2345-2345-2345-2345678901bc","--exact-channel-pairs","--replace-existing"],
]
print("FIXTURE_CHILD_OK")
"""


@unittest.skipUnless(
    sys.platform == "win32" and shutil.which("pwsh"), "Windows DPAPI and PowerShell 7 required"
)
class MicrosoftTeamsLauncherTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory(prefix="vance-outlook-launcher-fixture-")
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.repo = self.base / "copied-repo"
        self.state = self.repo / "state"
        self.state.mkdir(parents=True)
        (self.state / "pilot.sqlite3").touch()
        self.secrets = self.base / "private-protected-fixtures"
        self.secrets.mkdir()
        ops = self.repo / "ops"
        ops.mkdir()
        self.wrapper = ops / WRAPPER.name
        shutil.copyfile(WRAPPER, self.wrapper)
        shutil.copyfile(READER, ops / READER.name)
        self.config = self.repo / "owner.json"
        self.profile = {
            "enabled": True,
            "client_id": CLIENT,
            "operations": ["microsoft-teams.channel.get"],
            "tenant_id": TENANT,
            "expected_subject": "12345678-1234-1234-1234-1234567890ab",
            "metadata_retention": "transient-only",
            "encryption_key_env": KEY_REF,
        }
        self.write_config()
        module = self.repo / "prototype/imperium/pilot"
        module.mkdir(parents=True)
        for package in (module.parent, module):
            (package / "__init__.py").touch()
        (module / "microsoft_teams_setup.py").write_text(STUB, encoding="utf-8")
        interpreter = Path(sys.executable)
        venv_cfg = interpreter.parent.parent / "pyvenv.cfg"
        if not venv_cfg.is_file():
            self.skipTest("Run with existing VANCE project venv")
        fixture_python = self.repo / ".venv/Scripts/python.exe"
        fixture_python.parent.mkdir(parents=True)
        shutil.copyfile(interpreter, fixture_python)
        shutil.copyfile(venv_cfg, fixture_python.parent.parent / "pyvenv.cfg")
        self.environment = {key: os.environ[key] for key in OS_ENV if key in os.environ}

    def write_config(self, **extra):
        self.config.write_text(
            json.dumps({"version": 1, "state_directory": "state", "microsoft_teams": self.profile} | extra),
            encoding="utf-8",
        )

    def save_key(self):
        result = subprocess.run(
            ["pwsh", "-NoProfile", "-NonInteractive", "-Command", PROTECT],
            env=self.environment | {KEY_REF: KEY, "VANCE_FIXTURE_SECRET_ROOT": str(self.secrets)},
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        self.assertEqual(result.returncode, 0, "Synthetic DPAPI fixture failed")

    def launch(self, *extra, mode="exact", tenant=TENANT, process_env=None, root=None):
        environment = (
            self.environment
            | {
                "VANCE_UNRELATED_FIXTURE_SECRET": "not-forwarded",
                "VANCE_FIXTURE_SECRET_ROOT": str(self.secrets),
            }
            | (process_env or {})
        )
        args = [
            "pwsh",
            "-NoProfile",
            "-NonInteractive",
            "-File",
            str(self.wrapper),
            "-Config",
            str(self.config),
            "-Account",
            "owner",
            "-ClientId",
            CLIENT,
            "-TenantId",
            tenant,
            "-SecretDirectory",
            str(root or self.secrets),
        ]
        if mode == "exact":
            args.append("-ExactChannelPairs")
        result = subprocess.run(
            args + list(extra), env=environment, capture_output=True, text=True, timeout=30, check=False
        )
        self.assertNotIn(KEY, result.stdout + result.stderr)
        return result

    def test_real_dpapi_fixture_forward_only_exact_key_and_args(self):
        self.save_key()
        result = self.launch()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("FIXTURE_CHILD_OK", result.stdout)
        protected = self.secrets / (KEY_REF.lower() + ".dpapi")
        self.assertNotIn(KEY.encode(), protected.read_bytes())

    def test_existing_process_key_exact_mode_no_disk_setup(self):
        self.profile["tenant_id"] = TENANT
        self.write_config()
        result = self.launch(mode="exact", tenant=TENANT, process_env={KEY_REF: KEY})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("FIXTURE_CHILD_OK", result.stdout)
        self.assertEqual(list(self.secrets.iterdir()), [])

    def test_explicit_replace_switch_is_forwarded(self):
        self.save_key()
        result = self.launch("-ReplaceExisting")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("FIXTURE_CHILD_OK", result.stdout)

    def test_peer_app_identity_and_key_must_be_distinct(self):
        self.save_key()
        for name in (
            "microsoft_todo",
            "outlook_mail",
            "outlook_calendar",
            "onedrive",
            "outlook_contacts",
            "microsoft_onenote",
        ):
            for peer in (
                {"enabled": True},
                {"enabled": True, "client_id": CLIENT},
                {"enabled": True, "client_id": TENANT, "encryption_key_env": KEY_REF.lower()},
            ):
                self.write_config(**{name: peer})
                result = self.launch()
                self.assertNotEqual(result.returncode, 0)
                self.assertNotIn("FIXTURE_CHILD_OK", result.stdout)
            self.write_config(**{name: {"enabled": True, "client_id": TENANT}})
            result = self.launch()
            self.assertEqual(result.returncode, 0, result.stderr)
        other_ref = "VANCE_OUTLOOK_MAIL_WRAPPER_FIXTURE_ENCRYPTION_KEY"
        self.write_config(
            outlook_mail={"enabled": True, "client_id": TENANT, "encryption_key_env": other_ref}
        )
        self.assertNotEqual(self.launch(process_env={other_ref: KEY}).returncode, 0)
        self.assertEqual(self.launch(process_env={other_ref: "B" * 43 + "="}).returncode, 0)

    def test_reverse_peer_wrappers_refuse_teams_client_and_key(self):
        import test_vance_outlook_mail_setup_launcher as mail
        import test_vance_microsoft_todo_setup_launcher as todo
        import test_vance_outlook_calendar_setup_launcher as calendar
        import test_vance_onedrive_setup_launcher as drive
        import test_vance_outlook_contacts_setup_launcher as contacts

        for module, cls in (
            (mail, mail.OutlookMailLauncherTests),
            (todo, todo.MicrosoftTodoLauncherTests),
            (calendar, calendar.OutlookCalendarLauncherTests),
            (drive, drive.OneDriveLauncherTests),
            (contacts, contacts.OutlookContactsLauncherTests),
        ):
            fixture = cls()
            try:
                fixture.setUp()
                for extra in (
                    {"enabled": True},
                    {"enabled": True, "client_id": module.CLIENT},
                    {"enabled": True, "client_id": TENANT, "encryption_key_env": module.KEY_REF.lower()},
                ):
                    fixture.write_config(microsoft_teams=extra)
                    result = fixture.launch(process_env={module.KEY_REF: module.KEY})
                    self.assertNotEqual(result.returncode, 0)
                    self.assertNotIn("FIXTURE_CHILD_OK", result.stdout)
            finally:
                fixture.doCleanups()

    def test_explicit_initialization_uses_disposable_dpapi_and_never_replaces(self):
        # Replace only the copied launcher's default root and copied protected
        # helper's default root. This test cannot read/write the real secret dir.
        body, count = re.subn(
            r"(?m)^    \$vanceDefaultRoot = .*?$",
            "    $vanceDefaultRoot = [IO.Path]::GetFullPath($env:VANCE_FIXTURE_SECRET_ROOT)",
            self.wrapper.read_text(encoding="utf-8-sig"),
        )
        self.assertEqual(count, 1)
        self.assertNotIn("Vance\\secrets", body)
        self.wrapper.write_text(body, encoding="utf-8")
        helper = ROOT / "ops/vance-provider-secrets.ps1"
        text, count = re.subn(
            r"(?ms)^    \$vanceRoot = \[IO\.Path\]::GetFullPath\(\(Join-Path \(.*?\) 'Vance\\secrets'\)\)",
            "    $vanceRoot = [IO.Path]::GetFullPath($env:VANCE_FIXTURE_SECRET_ROOT)",
            helper.read_text(encoding="utf-8-sig"),
        )
        self.assertEqual(count, 1)
        self.assertNotIn("Vance\\secrets", text)
        (self.wrapper.parent / helper.name).write_text(text, encoding="utf-8")
        result = self.launch("-InitializeEncryptionKey")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("FIXTURE_CHILD_OK", result.stdout)
        path = self.secrets / (KEY_REF.lower() + ".dpapi")
        before = path.read_bytes()
        result = self.launch("-InitializeEncryptionKey")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(path.read_bytes(), before)

    def test_missing_invalid_key_or_profile_or_scope_never_launches_child(self):
        for kwargs in (
            {},
            {"process_env": {KEY_REF: "not-valid"}},
            {"mode": None},
            {"root": self.state},
            {"tenant": "consumer"},
            {"tenant": "9188040d-6c67-4c5b-b112-36a304b66dad"},
        ):
            with self.subTest(kwargs=kwargs):
                result = self.launch(**kwargs)
                self.assertNotEqual(result.returncode, 0)
                self.assertNotIn("FIXTURE_CHILD_OK", result.stdout)
        self.save_key()
        for profile in (
            {"operations": ["microsoft-teams.channel.delete"]},
            {"metadata_retention": "durable"},
            {"tenant_id": "9188040d-6c67-4c5b-b112-36a304b66dad"},
            {"expected_subject": "email@example.test"},
            {"access_token": "fixture-should-not-forward"},
            {"encryption_key_env": "VANCE_OTHER_KEY"},
            {"operations": ["microsoft-teams.channel.get", "microsoft-teams.channel.get"]},
        ):
            prior = self.profile
            self.profile = prior | profile
            self.write_config()
            result = self.launch()
            self.assertNotEqual(result.returncode, 0)
            self.assertNotIn("FIXTURE_CHILD_OK", result.stdout)
            self.profile = prior
            self.write_config()
        result = self.launch("-InitializeEncryptionKey")
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn("FIXTURE_CHILD_OK", result.stdout)
        self.write_config(google={"encryption_key_env": KEY_REF})
        result = self.launch()
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn("FIXTURE_CHILD_OK", result.stdout)


if __name__ == "__main__":
    unittest.main()
