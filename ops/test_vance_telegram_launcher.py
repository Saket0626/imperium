"""Disposable copied Telegram Windows launcher: synthetic DPAPI, stub children only."""

import base64
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[1]
WRAPPER = ROOT / "ops/vance-telegram.ps1"
READER = ROOT / "ops/vance-provider-secret-reader.ps1"
TOKEN_REF = "VANCE_TELEGRAM_BOT_TOKEN"
KEY_REF = "VANCE_TELEGRAM_ENCRYPTION_KEY"
GOOGLE_REF = "VANCE_GOOGLE_TELEGRAM_WRAPPER_ENCRYPTION_KEY"
TODO_REF = "VANCE_MICROSOFT_TODO_TELEGRAM_WRAPPER_ENCRYPTION_KEY"
TOKEN = "123456789:synthetic-telegram-bot-token-value"
VALUES = {
    TOKEN_REF: TOKEN,
    KEY_REF: base64.urlsafe_b64encode(b"k" * 32).decode(),
    GOOGLE_REF: base64.urlsafe_b64encode(b"g" * 32).decode(),
    TODO_REF: base64.urlsafe_b64encode(b"t" * 32).decode(),
}
EXTRAS = {
    "VANCE_UNRELATED_SECRET": "synthetic-not-forwarded",
    "VANCE_LOCAL_MODEL_KEY": "synthetic-wrong-model",
    "VANCE_NOTION_CLIENT_SECRET": "synthetic-notion-secret",
    "VANCE_TWILIO_AUTH_TOKEN": "synthetic-carrier-secret",
    "HTTPS_PROXY": "https://example.test/no-proxy",
}
OS_ENV = (
    "SystemRoot",
    "WINDIR",
    "SYSTEMDRIVE",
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
    "PROGRAMFILES(X86)",
    "PROGRAMDATA",
    "PATHEXT",
)
PROTECT = r"""
$ErrorActionPreference='Stop'
foreach($name in @('VANCE_TELEGRAM_BOT_TOKEN','VANCE_TELEGRAM_ENCRYPTION_KEY','VANCE_MICROSOFT_TODO_TELEGRAM_WRAPPER_ENCRYPTION_KEY')) {
 $value=[Environment]::GetEnvironmentVariable($name,'Process')
 if(-not $value){continue}
 $raw=[Text.Encoding]::UTF8.GetBytes($value)
 try {
  $encrypted=[Security.Cryptography.ProtectedData]::Protect($raw,[Text.Encoding]::UTF8.GetBytes('VANCE provider secret v1'),[Security.Cryptography.DataProtectionScope]::CurrentUser)
  [IO.File]::WriteAllBytes((Join-Path $env:VANCE_FIXTURE_SECRET_ROOT ($name.ToLowerInvariant()+'.dpapi')),$encrypted)
 } finally {[Array]::Clear($raw,0,$raw.Length)}
}
"""
STUB = (
    """
import os,json,sys
from pathlib import Path
values=FIXTURE_VALUES
actual={name:value for name,value in os.environ.items() if name.startswith('VANCE_')}
command='run' if Path(__file__).name=='run_telegram_owner.py' else sys.argv[5]
if command=='pair': expected={name:values[name] for name in (TOKEN_REF,KEY_REF)}
elif command=='revoke': expected={KEY_REF:values[KEY_REF]}
else: expected=values
assert actual==expected
assert 'HTTPS_PROXY' not in os.environ
assert all(value not in ' '.join(sys.argv) for value in values.values())
Path.cwd().joinpath('fixture-result.json').write_text(json.dumps({'command':command,'keys':sorted(actual),'args':sys.argv[1:]}),encoding='utf-8')
""".replace("FIXTURE_VALUES", repr(VALUES))
    .replace("TOKEN_REF", repr(TOKEN_REF))
    .replace("KEY_REF", repr(KEY_REF))
)


@unittest.skipUnless(
    sys.platform == "win32" and shutil.which("pwsh"), "Windows DPAPI and PowerShell 7 required"
)
class TelegramWrapperTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory(prefix="vance-telegram-wrapper-fixture-")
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
        (ops / "run_telegram_owner.py").write_text(STUB, encoding="utf-8")
        module = self.repo / "prototype/imperium/pilot"
        module.mkdir(parents=True)
        for package in (module.parent, module):
            (package / "__init__.py").touch()
        (module / "telegram_setup.py").write_text(STUB, encoding="utf-8")
        self.config = self.repo / "owner.json"
        self.write_config()
        interpreter = Path(sys.executable)
        cfg = interpreter.parent.parent / "pyvenv.cfg"
        if not cfg.is_file():
            self.skipTest("Existing project venv required")
        python = self.repo / ".vance/activity-env/Scripts/python.exe"
        python.parent.mkdir(parents=True)
        shutil.copyfile(interpreter, python)
        shutil.copyfile(cfg, python.parent.parent / "pyvenv.cfg")
        self.environment = {name: os.environ[name] for name in OS_ENV if name in os.environ}
        self.result = self.repo / "fixture-result.json"

    def write_config(self, **extra):
        self.config.write_text(
            json.dumps(
                {
                    "version": 1,
                    "state_directory": "state",
                    "google": {"encryption_key_env": GOOGLE_REF},
                    "microsoft_todo": {
                        "enabled": True,
                        "operations": ["microsoft.todo.tasks.list"],
                        "encryption_key_env": TODO_REF,
                    },
                }
                | extra
            ),
            encoding="utf-8",
        )

    def save(self, *names):
        env = (
            self.environment
            | {"VANCE_FIXTURE_SECRET_ROOT": str(self.secrets)}
            | {name: VALUES[name] for name in names}
        )
        result = subprocess.run(
            ["pwsh", "-NoProfile", "-NonInteractive", "-Command", PROTECT],
            env=env,
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        self.assertEqual(result.returncode, 0, "Synthetic DPAPI fixture failed")

    def launch(self, command, *extra, process_env=None, root=None):
        if self.result.exists():
            self.result.unlink()
        environment = self.environment | EXTRAS | (process_env or {})
        args = [
            "pwsh",
            "-NoProfile",
            "-NonInteractive",
            "-File",
            str(self.wrapper),
            "-Command",
            command,
            "-Config",
            str(self.config),
            "-Account",
            "owner",
            "-SecretDirectory",
            str(root or self.secrets),
        ]
        result = subprocess.run(
            args + list(extra), env=environment, capture_output=True, text=True, timeout=25, check=False
        )
        for value in [*VALUES.values(), *EXTRAS.values()]:
            self.assertNotIn(value, result.stdout + result.stderr)
        return result

    def record(self):
        return json.loads(self.result.read_text(encoding="utf-8"))

    def test_pair_dpapi_only_exact_token_and_key_no_peer_or_model(self):
        self.save(TOKEN_REF, KEY_REF)
        result = self.launch(
            "pair",
            "-BotId",
            "123456789",
            "-Days",
            "3",
            "-Replace",
            process_env={GOOGLE_REF: VALUES[GOOGLE_REF]},
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        record = self.record()
        self.assertEqual(record["command"], "pair")
        self.assertEqual(record["keys"], sorted([KEY_REF, TOKEN_REF]))
        self.assertEqual(record["args"][4:], ["pair", "--bot-id", "123456789", "--days", "3", "--replace"])
        for path in self.secrets.glob("*.dpapi"):
            for value in VALUES.values():
                self.assertNotIn(value.encode(), path.read_bytes())

    def test_revoke_never_reads_token_or_model_even_if_present(self):
        self.save(KEY_REF)
        result = self.launch(
            "revoke", process_env={TOKEN_REF: "bad-token-must-not-load", GOOGLE_REF: VALUES[GOOGLE_REF]}
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.record()["keys"], [KEY_REF])
        self.assertEqual(self.record()["command"], "revoke")

    def test_run_exact_warm_runner_recipe_and_only_existing_selected_keys(self):
        self.save(TOKEN_REF, KEY_REF, TODO_REF)
        result = self.launch(
            "run",
            "-Minutes",
            "2",
            "-Device",
            "vulkan",
            "-Threads",
            "4",
            "-ContextSize",
            "2048",
            process_env={GOOGLE_REF: VALUES[GOOGLE_REF]},
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        record = self.record()
        self.assertEqual(record["keys"], sorted(VALUES))
        self.assertEqual(record["command"], "run")
        self.assertEqual(
            record["args"][4:],
            ["--minutes", "2", "--threads", "4", "--context-size", "2048", "--device", "vulkan"],
        )

    def test_invalid_token_pair_identity_missing_key_wrong_mode_or_state_never_launch(self):
        for command, options, env in (
            ("pair", ["-BotId", "123456789"], {}),
            ("pair", ["-BotId", "123456789"], {KEY_REF: VALUES[KEY_REF], TOKEN_REF: "bad"}),
            ("pair", ["-BotId", "123456788"], VALUES),
            ("pair", ["-BotId", "123456789", "-Minutes", "2"], VALUES),
            ("run", ["-BotId", "123456789"], VALUES),
            ("revoke", ["-Minutes", "2"], VALUES),
            ("pair", ["-BotId", "123456789", "-InitializeEncryptionKey"], VALUES),
            ("pair", ["-BotId", "123456789", "-SaveBotToken"], VALUES),
        ):
            with self.subTest(command=command, options=options):
                result = self.launch(command, *options, process_env=env)
                self.assertNotEqual(result.returncode, 0)
                self.assertFalse(self.result.exists())
        result = self.launch("run", process_env=VALUES, root=self.state)
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(self.result.exists())
        result = self.launch("run", process_env={TOKEN_REF: TOKEN, KEY_REF: VALUES[KEY_REF]})
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(self.result.exists())


if __name__ == "__main__":
    unittest.main()
