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
WRAPPER = ROOT / "ops/vance-linear-setup.ps1"
READER = ROOT / "ops/vance-provider-secret-reader.ps1"
KEY_REF = "VANCE_LINEAR_WRAPPER_FIXTURE_ENCRYPTION_KEY"
KEY = "A" * 43 + "="
CLIENT = "syntheticLinearAppKey"
OTHER_CLIENT = "syntheticOtherAppKey"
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
$raw=[Text.Encoding]::UTF8.GetBytes($env:VANCE_LINEAR_WRAPPER_FIXTURE_ENCRYPTION_KEY)
try {
  $encrypted=[Security.Cryptography.ProtectedData]::Protect($raw,[Text.Encoding]::UTF8.GetBytes('VANCE provider secret v1'),[Security.Cryptography.DataProtectionScope]::CurrentUser)
  [IO.File]::WriteAllBytes((Join-Path $env:VANCE_FIXTURE_SECRET_ROOT 'vance_linear_wrapper_fixture_encryption_key.dpapi'),$encrypted)
} finally { [Array]::Clear($raw,0,$raw.Length) }
"""
STUB = r"""
import os, re, sys
assert re.fullmatch(r"[A-Za-z0-9_-]{43}=", os.environ["VANCE_LINEAR_WRAPPER_FIXTURE_ENCRYPTION_KEY"])
assert "VANCE_UNRELATED_FIXTURE_SECRET" not in os.environ
assert "VANCE_FIXTURE_SECRET_ROOT" not in os.environ
assert "VANCE_LINEAR_ACCESS_TOKEN" not in os.environ
assert sys.argv[1] == "--owner-config"
assert sys.argv[3:] in [
  ["--owner-account","owner","--client-id","syntheticLinearAppKey","--callback-port","8798","--discover-projects"],
  ["--owner-account","owner","--client-id","syntheticLinearAppKey","--callback-port","8798","--exact-project-ids"],
  ["--owner-account","owner","--client-id","syntheticLinearAppKey","--callback-port","8798","--discover-projects","--replace-existing"],
]
print("FIXTURE_CHILD_OK")
"""


@unittest.skipUnless(
    sys.platform == "win32" and shutil.which("pwsh"), "Windows DPAPI and PowerShell 7 required"
)
class LinearLauncherTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory(prefix="vance-linear-launcher-fixture-")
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
            "callback_port": 8798,
            "operations": ["linear.project.get", "linear.issues.list"],
            "encryption_key_env": KEY_REF,
        }
        self.write_config()
        module = self.repo / "prototype/imperium/pilot"
        module.mkdir(parents=True)
        for package in (module.parent, module):
            (package / "__init__.py").touch()
        (module / "linear_setup.py").write_text(STUB, encoding="utf-8")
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
            json.dumps({"version": 1, "state_directory": "state", "linear": self.profile} | extra),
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

    def launch(self, *extra, mode="discover", port=8798, process_env=None, root=None):
        environment = (
            self.environment
            | {
                "VANCE_UNRELATED_FIXTURE_SECRET": "not-forwarded",
                "VANCE_FIXTURE_SECRET_ROOT": str(self.secrets),
                "VANCE_LINEAR_ACCESS_TOKEN": "not-forwarded-synthetic-token",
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
            "-CallbackPort",
            str(port),
            "-SecretDirectory",
            str(root or self.secrets),
        ]
        if mode == "discover":
            args.append("-DiscoverProjects")
        elif mode == "exact":
            args.append("-ExactProjectIds")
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
        result = self.launch(mode="exact", process_env={KEY_REF: KEY})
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
        for peer in (
            {"enabled": True, "client_id": CLIENT},
            {"enabled": True, "client_id": OTHER_CLIENT, "encryption_key_env": KEY_REF},
        ):
            self.write_config(microsoft_todo=peer)
            result = self.launch()
            self.assertNotEqual(result.returncode, 0)
            self.assertNotIn("FIXTURE_CHILD_OK", result.stdout)
        self.write_config(microsoft_todo={"enabled": True, "client_id": OTHER_CLIENT})
        result = self.launch()
        self.assertEqual(result.returncode, 0, result.stderr)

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
        for kwargs in ({}, {"process_env": {KEY_REF: "not-valid"}}, {"mode": None}, {"root": self.state}):
            with self.subTest(kwargs=kwargs):
                result = self.launch(**kwargs)
                self.assertNotEqual(result.returncode, 0)
                self.assertNotIn("FIXTURE_CHILD_OK", result.stdout)
        self.save_key()
        for profile in (
            {"operations": ["linear.issue.delete"]},
            {"encryption_key_env": "VANCE_OTHER_KEY"},
            {"operations": ["linear.issues.list", "linear.issues.list"]},
            {"client_secret": "synthetic-forbidden"},
            {"callback_port": 8799},
            {"expected_subject": "not-a-uuid"},
        ):
            prior = self.profile
            self.profile = prior | profile
            self.write_config()
            result = self.launch()
            self.assertNotEqual(result.returncode, 0)
            self.assertNotIn("FIXTURE_CHILD_OK", result.stdout)
            self.profile = prior
            self.write_config()
        self.assertNotEqual(self.launch(port=8799).returncode, 0)
        result = self.launch("-InitializeEncryptionKey")
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn("FIXTURE_CHILD_OK", result.stdout)
        self.write_config(google={"encryption_key_env": KEY_REF})
        result = self.launch()
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn("FIXTURE_CHILD_OK", result.stdout)


if __name__ == "__main__":
    unittest.main()
