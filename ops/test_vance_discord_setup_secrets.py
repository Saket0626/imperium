"""Copied private CurrentUser DPAPI helper injects only exact fixture key/token."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[1]
KEY_REF = "VANCE_DISCORD_DPAPI_FIXTURE_ENCRYPTION_KEY"
TOKEN_REF = "VANCE_DISCORD_DPAPI_FIXTURE_BOT_TOKEN"
KEY = "A" * 43 + "="
TOKEN = "synthetic-bot-token-fixture-not-credential"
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
foreach($name in @('VANCE_DISCORD_DPAPI_FIXTURE_ENCRYPTION_KEY','VANCE_DISCORD_DPAPI_FIXTURE_BOT_TOKEN')){
  $raw=[Text.Encoding]::UTF8.GetBytes([Environment]::GetEnvironmentVariable($name,'Process'))
  try {
    $encrypted=[Security.Cryptography.ProtectedData]::Protect($raw,[Text.Encoding]::UTF8.GetBytes('VANCE provider secret v1'),[Security.Cryptography.DataProtectionScope]::CurrentUser)
    [IO.File]::WriteAllBytes((Join-Path $env:VANCE_FIXTURE_ROOT ($name.ToLowerInvariant()+'.dpapi')),$encrypted)
  } finally { [Array]::Clear($raw,0,$raw.Length) }
}
"""
HARNESS = r"""
param([string]$Config,[string]$Root,[string]$Repo,[string]$State)
$ErrorActionPreference='Stop'
. (Join-Path $PSScriptRoot 'vance-discord-read-setup-secrets.ps1')
$child=[Diagnostics.ProcessStartInfo]::new((Join-Path $PSHOME 'pwsh.exe'))
$child.UseShellExecute=$false
$child.CreateNoWindow=$true
try {
  Set-VanceDiscordReadSetupEnvironment -Child $child -Config (Get-Content -LiteralPath $Config -Raw | ConvertFrom-Json -AsHashtable) -SecretDirectory $Root -Repository $Repo -StateDirectory $State
  $child.ArgumentList.Add('-NoProfile')
  $child.ArgumentList.Add('-NonInteractive')
  $child.ArgumentList.Add('-Command')
  $child.ArgumentList.Add(@'
if ($env:VANCE_DISCORD_DPAPI_FIXTURE_ENCRYPTION_KEY -cnotmatch '^[A-Za-z0-9_-]{43}=$' -or
    $env:VANCE_DISCORD_DPAPI_FIXTURE_BOT_TOKEN -cnotmatch '^[A-Za-z0-9_.-]{24,512}$' -or
    $env:VANCE_UNRELATED_FIXTURE_SECRET -or $env:VANCE_FIXTURE_ROOT) { exit 2 }
[Console]::WriteLine('FIXTURE_DISCORD_CHILD_OK')
'@)
  $process=[Diagnostics.Process]::Start($child)
  try {$process.WaitForExit(); exit $process.ExitCode}
  finally {$process.Dispose()}
} catch {
  if ($child.Environment.Count -ne 0) { exit 3 }
  [Console]::Error.WriteLine('FIXTURE_DISCORD_PROTECTED_GATE')
  exit 1
} finally {
  [void]$child.Environment.Remove('VANCE_DISCORD_DPAPI_FIXTURE_ENCRYPTION_KEY')
  [void]$child.Environment.Remove('VANCE_DISCORD_DPAPI_FIXTURE_BOT_TOKEN')
}
"""


@unittest.skipUnless(
    sys.platform == "win32" and shutil.which("pwsh"), "Windows DPAPI and PowerShell 7 required"
)
class DiscordSetupSecretTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory(prefix="vance-discord-dpapi-fixture-")
        self.addCleanup(directory.cleanup)
        root = Path(directory.name).resolve()
        self.repo = root / "copied-repo"
        self.state = self.repo / "state"
        self.state.mkdir(parents=True)
        self.secrets = root / "protected-fixtures"
        self.secrets.mkdir()
        ops = self.repo / "ops"
        ops.mkdir()
        for name in ("vance-discord-read-setup-secrets.ps1", "vance-provider-secret-reader.ps1"):
            shutil.copyfile(ROOT / "ops" / name, ops / name)
        self.harness = ops / "fixture.ps1"
        self.harness.write_text(HARNESS, encoding="utf-8")
        self.config = self.repo / "config.json"
        self.profile = {
            "enabled": True,
            "operations": ["discord.channel.get", "discord.messages.list"],
            "encryption_key_env": KEY_REF,
            "bot_token_env": TOKEN_REF,
        }
        self.write_config()
        self.environment = {name: os.environ[name] for name in OS_ENV if name in os.environ}

    def write_config(self, **extra):
        self.config.write_text(json.dumps({"version": 1, "discord": self.profile} | extra), encoding="utf-8")

    def protect(self, token=TOKEN):
        result = subprocess.run(
            ["pwsh", "-NoProfile", "-NonInteractive", "-Command", PROTECT],
            env=self.environment | {KEY_REF: KEY, TOKEN_REF: token, "VANCE_FIXTURE_ROOT": str(self.secrets)},
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        self.assertEqual(result.returncode, 0, "Synthetic DPAPI fixture failed")

    def launch(self, root=None):
        result = subprocess.run(
            [
                "pwsh",
                "-NoProfile",
                "-NonInteractive",
                "-File",
                str(self.harness),
                "-Config",
                str(self.config),
                "-Root",
                str(root or self.secrets),
                "-Repo",
                str(self.repo),
                "-State",
                str(self.state),
            ],
            env=self.environment
            | {"VANCE_UNRELATED_FIXTURE_SECRET": "not-forwarded", "VANCE_FIXTURE_ROOT": str(self.secrets)},
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        for value in (KEY, TOKEN):
            self.assertNotIn(value, result.stdout + result.stderr)
        return result

    def test_actual_dpapi_only_exact_two_protected_values_reach_stub_child(self):
        self.protect()
        result = self.launch()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("FIXTURE_DISCORD_CHILD_OK", result.stdout)
        for ref, value in ((KEY_REF, KEY), (TOKEN_REF, TOKEN)):
            self.assertNotIn(value.encode(), (self.secrets / (ref.lower() + ".dpapi")).read_bytes())

    def test_fail_closed_missing_invalid_collision_or_unsafe_directory(self):
        self.assertEqual(self.launch().returncode, 1)
        self.protect(token="invalid")
        self.assertEqual(self.launch().returncode, 1)
        self.protect()
        self.assertEqual(self.launch(root=self.state).returncode, 1)
        self.write_config(slack={"auth_token_env": TOKEN_REF})
        self.assertEqual(self.launch().returncode, 1)
        for changes in (
            {"operations": ["discord.send"]},
            {"bot_token": TOKEN},
            {"bot_token_env": "VANCE_UNRELATED_FIXTURE_SECRET"},
        ):
            prior = self.profile
            self.profile = prior | changes
            self.write_config()
            result = self.launch()
            self.assertEqual(result.returncode, 1)
            self.assertNotIn("FIXTURE_DISCORD_CHILD_OK", result.stdout)
            self.profile = prior
        self.write_config()
        (self.secrets / (TOKEN_REF.lower() + ".dpapi")).unlink()
        self.assertEqual(self.launch().returncode, 1)
