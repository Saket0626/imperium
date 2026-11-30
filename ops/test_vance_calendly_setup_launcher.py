"""Disposable Windows copied wrapper, synthetic DPAPI and inert child only."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest


ROOT = Path(__file__).resolve().parents[1]
WRAPPER = ROOT / "ops/vance-calendly-setup.ps1"
READER = ROOT / "ops/vance-provider-secret-reader.ps1"
KEY_REF = "VANCE_CALENDLY_WRAPPER_FIXTURE_ENCRYPTION_KEY"
PEER_REF = "VANCE_PEER_WRAPPER_FIXTURE_ENCRYPTION_KEY"
KEY = "A" * 43 + "="
CLIENT = "fixture-calendly-client"
SUBJECT = "SyntheticFixtureUser"
ORG = "SyntheticFixtureOrg"
SECRET_REF = "VANCE_CALENDLY_WRAPPER_FIXTURE_CLIENT_SECRET"
SECRET = "synthetic-calendly-client-secret-never-real"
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
foreach ($ref in @('VANCE_CALENDLY_WRAPPER_FIXTURE_ENCRYPTION_KEY','VANCE_CALENDLY_WRAPPER_FIXTURE_CLIENT_SECRET')) {
$raw=[Text.Encoding]::UTF8.GetBytes([Environment]::GetEnvironmentVariable($ref,'Process'))
try {
  $encrypted=[Security.Cryptography.ProtectedData]::Protect($raw,[Text.Encoding]::UTF8.GetBytes('VANCE provider secret v1'),[Security.Cryptography.DataProtectionScope]::CurrentUser)
  [IO.File]::WriteAllBytes((Join-Path $env:VANCE_FIXTURE_SECRET_ROOT ($ref.ToLowerInvariant()+'.dpapi')),$encrypted)
} finally { [Array]::Clear($raw,0,$raw.Length) }
}
"""
STUB = r"""
import os, re, sys
assert re.fullmatch(r"[A-Za-z0-9_-]{43}=", os.environ["VANCE_CALENDLY_WRAPPER_FIXTURE_ENCRYPTION_KEY"])
assert os.environ["VANCE_CALENDLY_WRAPPER_FIXTURE_CLIENT_SECRET"] == "synthetic-calendly-client-secret-never-real"
assert "VANCE_UNRELATED_FIXTURE_SECRET" not in os.environ
assert "VANCE_PEER_WRAPPER_FIXTURE_ENCRYPTION_KEY" not in os.environ
assert "VANCE_FIXTURE_SECRET_ROOT" not in os.environ
assert "VANCE_CALENDLY_ACCESS_TOKEN" not in os.environ
assert sys.argv[1] == '--owner-config'
assert sys.argv[3:] in [
 ['--owner-account','owner','--client-id','fixture-calendly-client','--callback-port','8797','--exact-event-types'],
 ['--owner-account','owner','--client-id','fixture-calendly-client','--callback-port','8797','--exact-event-types','--replace-existing'],
]
print('FIXTURE_CHILD_OK')
"""


@unittest.skipUnless(
    sys.platform == "win32" and shutil.which("pwsh"), "Windows DPAPI and PowerShell 7 required"
)
class CalendlyLauncherTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory(prefix="vance-calendly-launcher-fixture-")
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name).resolve()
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
            "expected_subject": SUBJECT,
            "expected_organization_id": ORG,
            "account_context": "scoped-oauth",
            "oauth_environment": "sandbox",
            "registered_redirect_uri": "http://localhost:8797/vance-calendly",
            "oauth_client_secret_env": SECRET_REF,
            "callback_port": 8797,
            "metadata_retention": "transient-only",
            "oauth_local_test": True,
            "operations": ["calendly.event_type.get"],
            "encryption_key_env": KEY_REF,
        }
        self.write_config()
        module = self.repo / "prototype/imperium/pilot"
        module.mkdir(parents=True)
        for package in (module.parent, module):
            (package / "__init__.py").touch()
        (module / "calendly_setup.py").write_text(STUB, encoding="utf-8")
        interpreter = Path(sys.executable)
        venv_cfg = interpreter.parent.parent / "pyvenv.cfg"
        if not venv_cfg.is_file():
            self.skipTest("Run using existing VANCE venv")
        fixture_python = self.repo / ".venv/Scripts/python.exe"
        fixture_python.parent.mkdir(parents=True)
        shutil.copyfile(interpreter, fixture_python)
        shutil.copyfile(venv_cfg, fixture_python.parent.parent / "pyvenv.cfg")
        self.environment = {key: os.environ[key] for key in OS_ENV if key in os.environ}

    def write_config(self, **extra):
        self.config.write_text(
            json.dumps({"version": 1, "state_directory": "state", "calendly": self.profile} | extra),
            encoding="utf-8",
        )

    def launch(self, *extra, process_env=None, port=8797):
        env = (
            self.environment
            | {
                "VANCE_UNRELATED_FIXTURE_SECRET": "synthetic-unrelated",
                "VANCE_CALENDLY_ACCESS_TOKEN": "synthetic-not-forwarded",
                "VANCE_FIXTURE_SECRET_ROOT": str(self.secrets),
            }
            | (process_env or {})
        )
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
                "-ClientId",
                CLIENT,
                "-CallbackPort",
                str(port),
                "-ExactEventTypes",
                "-SecretDirectory",
                str(self.secrets),
                *extra,
            ],
            env=env,
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        self.assertNotIn(KEY, result.stdout + result.stderr)
        self.assertNotIn(SECRET, result.stdout + result.stderr)
        return result

    def test_plan_only_validates_no_key_or_child(self):
        result = self.launch("-PlanOnly")
        self.assertEqual(result.returncode, 0, result.stderr)
        plan = json.loads(result.stdout)
        self.assertEqual(plan["callback_uri"], "http://localhost:8797/vance-calendly")
        self.assertEqual(plan["scopes"], ["event_types:read", "users:read"])
        self.assertTrue(plan["confidential_client"] and plan["protected_dpapi_secret"] and plan["pkce"])
        for flag in ("credentials_loaded", "browser_started", "provider_contacted", "registration_performed"):
            self.assertIs(plan[flag], False)
        self.assertNotIn("FIXTURE_CHILD_OK", result.stdout)
        self.assertFalse(list(self.secrets.iterdir()))

    def provision(self):
        written = subprocess.run(
            ["pwsh", "-NoProfile", "-NonInteractive", "-Command", PROTECT],
            env=self.environment | {KEY_REF: KEY, SECRET_REF: SECRET, "VANCE_FIXTURE_SECRET_ROOT": str(self.secrets)},
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        self.assertEqual(written.returncode, 0, "Synthetic DPAPI fixture failed")

    def test_actual_synthetic_dpapi_key_secret_only_and_exact_arguments(self):
        self.provision()
        result = self.launch("-ReplaceExisting")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("FIXTURE_CHILD_OK", result.stdout)
        self.assertNotIn(KEY.encode(), (self.secrets / (KEY_REF.lower() + ".dpapi")).read_bytes())
        self.assertNotIn(SECRET.encode(), (self.secrets / (SECRET_REF.lower() + ".dpapi")).read_bytes())
        refused = self.launch(process_env={SECRET_REF: SECRET})
        self.assertNotEqual(refused.returncode, 0)
        self.assertNotIn("FIXTURE_CHILD_OK", refused.stdout)

    def test_missing_key_and_invalid_owner_config_cannot_start(self):
        result = self.launch()
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn("FIXTURE_CHILD_OK", result.stdout)
        self.profile["expected_subject"] = "../invalid"
        self.write_config()
        result = self.launch("-PlanOnly")
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn("FIXTURE_CHILD_OK", result.stdout)

    def test_enabled_peer_key_material_alias_refused_before_child(self):
        self.provision()
        self.write_config(
            peer={"enabled": True, "client_id": "distinctSyntheticClient", "encryption_key_env": PEER_REF}
        )
        result = self.launch(process_env={KEY_REF: KEY, PEER_REF: KEY})
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("calendly-key-not-independent", result.stderr)
        self.assertNotIn("FIXTURE_CHILD_OK", result.stdout)
        result = self.launch(process_env={KEY_REF: KEY, PEER_REF: "B" * 42 + "A="})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("FIXTURE_CHILD_OK", result.stdout)

    def test_wrong_port_and_peer_same_reference_or_client_refuse_plan(self):
        self.assertNotEqual(self.launch("-PlanOnly", port=8798).returncode, 0)
        for issue in ({"oauth_environment": "production"}, {"registered_redirect_uri": "https://else.invalid"}, {"client_secret": SECRET}):
            old = self.profile.copy()
            self.profile.update(issue)
            self.write_config()
            self.assertNotEqual(self.launch("-PlanOnly").returncode, 0)
            self.profile = old
        for peer in ({"client_id": CLIENT}, {"encryption_key_env": KEY_REF}, {"secret_env": SECRET_REF}):
            self.write_config(peer=peer)
            result = self.launch("-PlanOnly")
            self.assertNotEqual(result.returncode, 0)
            self.assertNotIn("FIXTURE_CHILD_OK", result.stdout)


if __name__ == "__main__":
    unittest.main()
