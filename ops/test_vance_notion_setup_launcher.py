"""Copied Windows launcher / disposable real DPAPI fixtures, no real credentials."""

from pathlib import Path
import json
import os
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest


ROOT = Path(__file__).resolve().parents[1]
WRAPPER = ROOT / "ops/vance-notion-setup.ps1"
HELPER = ROOT / "ops/vance-provider-secrets.ps1"
CLIENT_ID = "12345678-abcd-4000-8000-000000000010"
SECRET = "synthetic-client-secret-fixture"
KEY = "A" * 43 + "="
PAGE = "12345678-abcd-4000-8000-000000000003"
KEY_REF = "VANCE_NOTION_WRAPPER_FIXTURE_ENCRYPTION_KEY"
ID_REF = "VANCE_NOTION_WRAPPER_FIXTURE_CLIENT_ID"
SECRET_REF = "VANCE_NOTION_WRAPPER_FIXTURE_CLIENT_SECRET"
_OS_ENV = (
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
    "PSModulePath",
)
PROTECT = r"""
$ErrorActionPreference='Stop'
foreach($name in @('VANCE_NOTION_WRAPPER_FIXTURE_ENCRYPTION_KEY','VANCE_NOTION_WRAPPER_FIXTURE_CLIENT_ID','VANCE_NOTION_WRAPPER_FIXTURE_CLIENT_SECRET')){
    $value=[Environment]::GetEnvironmentVariable($name,'Process')
    if(-not $value){continue}
    $raw=[Text.Encoding]::UTF8.GetBytes($value)
    try {
        $cipher=[Security.Cryptography.ProtectedData]::Protect(
            $raw,[Text.Encoding]::UTF8.GetBytes('VANCE provider secret v1'),
            [Security.Cryptography.DataProtectionScope]::CurrentUser)
        [IO.File]::WriteAllBytes((Join-Path $env:VANCE_FIXTURE_SECRET_ROOT ($name.ToLowerInvariant()+'.dpapi')),$cipher)
    } finally {[Array]::Clear($raw,0,$raw.Length)}
}
"""
STUB = """
import os
import re
import sys
assert os.environ["VANCE_NOTION_WRAPPER_FIXTURE_CLIENT_ID"] == "12345678-abcd-4000-8000-000000000010"
assert os.environ["VANCE_NOTION_WRAPPER_FIXTURE_CLIENT_SECRET"] == "synthetic-client-secret-fixture"
assert re.fullmatch(r"[A-Za-z0-9_-]{43}=", os.environ["VANCE_NOTION_WRAPPER_FIXTURE_ENCRYPTION_KEY"])
assert "VANCE_UNRELATED_FIXTURE_SECRET" not in os.environ
assert "VANCE_FIXTURE_SECRET_ROOT" not in os.environ
assert sys.argv[1] == "--config" and sys.argv[3:] == [
    "--account", "owner", "--hours", "12", "--page-id",
    "12345678-abcd-4000-8000-000000000003", "--replace-existing",
]
print("FIXTURE_CHILD_OK")
"""


@unittest.skipUnless(
    sys.platform == "win32" and shutil.which("pwsh"), "Windows DPAPI and PowerShell 7 required"
)
class NotionLauncherTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory(prefix="vance-notion-launcher-fixture-")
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
        self.config = self.repo / "owner.json"
        self.profile = {
            "enabled": True,
            "operations": ["notion.page.read"],
            "encryption_key_env": KEY_REF,
            "oauth_client_id_env": ID_REF,
            "oauth_client_secret_env": SECRET_REF,
            "oauth_redirect_uri": "http://127.0.0.1:8765/notion/oauth/callback",
        }
        self.write_config()
        module = self.repo / "prototype/imperium/pilot"
        module.mkdir(parents=True)
        for package in (module.parent, module):
            (package / "__init__.py").touch()
        (module / "notion_setup.py").write_text(STUB, encoding="utf-8")
        # A disposable copy of the same existing venv redirector. The
        # production launcher does not accept an arbitrary executable path.
        interpreter = Path(sys.executable)
        venv_cfg = interpreter.parent.parent / "pyvenv.cfg"
        if not venv_cfg.is_file():
            self.skipTest("Run with the existing project venv")
        fixture_python = self.repo / ".venv/Scripts/python.exe"
        fixture_python.parent.mkdir(parents=True)
        shutil.copyfile(interpreter, fixture_python)
        shutil.copyfile(venv_cfg, fixture_python.parent.parent / "pyvenv.cfg")
        self.environment = {key: os.environ[key] for key in _OS_ENV if key in os.environ}

    def write_config(self):
        self.config.write_text(
            json.dumps({"version": 1, "state_directory": "state", "notion": self.profile}), encoding="utf-8"
        )

    def save_fixtures(self, *, with_key=True):
        env = self.environment | {
            "VANCE_FIXTURE_SECRET_ROOT": str(self.secrets),
            ID_REF: CLIENT_ID,
            SECRET_REF: SECRET,
        }
        if with_key:
            env[KEY_REF] = KEY
        saved = subprocess.run(
            ["pwsh", "-NoProfile", "-NonInteractive", "-Command", PROTECT],
            env=env,
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        self.assertEqual(saved.returncode, 0, "Synthetic DPAPI fixture failed")

    def launch(self, *extra, root=True):
        env = self.environment | {
            "VANCE_UNRELATED_FIXTURE_SECRET": "not-forwarded",
            "VANCE_FIXTURE_SECRET_ROOT": str(self.secrets),
        }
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
            "-PageId",
            PAGE,
            "-Hours",
            "12",
            "-ReplaceExisting",
        ]
        if root:
            args += ["-SecretDirectory", str(self.secrets)]
        result = subprocess.run(
            args + list(extra), env=env, capture_output=True, text=True, timeout=30, check=False
        )
        for secret in (SECRET, KEY, CLIENT_ID):
            self.assertNotIn(secret, result.stdout + result.stderr)
        return result

    def test_fixture_saved_dpapi_only_exact_child_environment(self):
        self.save_fixtures()
        result = self.launch()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("FIXTURE_CHILD_OK", result.stdout)
        for path in self.secrets.glob("*.dpapi"):
            self.assertNotIn(SECRET.encode(), path.read_bytes())
            self.assertNotIn(KEY.encode(), path.read_bytes())

    def test_wrong_reference_or_missing_key_refuses_before_child(self):
        self.save_fixtures(with_key=False)
        result = self.launch()
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn("FIXTURE_CHILD_OK", result.stdout)
        self.assertIn("protected-values-unavailable", result.stderr)
        self.profile["oauth_client_secret_env"] = "UNRELATED_FIXTURE"
        self.write_config()
        result = self.launch()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("invalid-notion-setup-configuration", result.stderr)

    def test_explicit_key_init_in_copied_default_directory_refuses_rotation(self):
        self.save_fixtures(with_key=False)
        # The real launcher and helper remain untouched. Change only the
        # copied default secret path to the disposable DPAPI fixture folder;
        # this exercises the actual helper and key creation branch without
        # opening the user's LocalApplicationData secret store.
        body = self.wrapper.read_text(encoding="utf-8-sig")
        body, count = re.subn(
            r"(?m)^    \$vanceDefaultRoot = .*?$",
            "    $vanceDefaultRoot = [IO.Path]::GetFullPath($env:VANCE_FIXTURE_SECRET_ROOT)",
            body,
        )
        self.assertEqual(count, 1)
        self.wrapper.write_text(body, encoding="utf-8")
        helper = HELPER.read_text(encoding="utf-8-sig")
        body, count = re.subn(
            r"(?s)    \$vanceRoot = \[IO.Path\]::GetFullPath\(\(Join-Path \(\s*\[Environment\]::GetFolderPath\(\[Environment\+SpecialFolder\]::LocalApplicationData\)\) 'Vance\\secrets'\)\)\r?\n",
            "    $vanceRoot = [IO.Path]::GetFullPath($env:VANCE_FIXTURE_SECRET_ROOT)\n",
            helper,
        )
        self.assertEqual(count, 1)
        (self.wrapper.parent / HELPER.name).write_text(body, encoding="utf-8")
        result = self.launch("-InitializeEncryptionKey", root=False)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("FIXTURE_CHILD_OK", result.stdout)
        key_path = self.secrets / (KEY_REF.lower() + ".dpapi")
        saved = key_path.read_bytes()
        self.assertTrue(saved)
        result = self.launch("-InitializeEncryptionKey", root=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("notion-key-initialization-refused", result.stderr)
        self.assertEqual(saved, key_path.read_bytes())
        # Disposable synthetic key only. Existing Notion grant state
        # must prevent regeneration even if the key file is missing.
        key_path.unlink()
        notion_state = self.state / "notion"
        notion_state.mkdir()
        (notion_state / "fixture-grant.sqlite3").touch()
        result = self.launch("-InitializeEncryptionKey", root=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("notion-key-initialization-refused", result.stderr)
        self.assertFalse(key_path.exists())


if __name__ == "__main__":
    unittest.main()
