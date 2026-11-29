"""Real disposable DPAPI normal Studio supervisor inheritance; no actual Studio."""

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
WRAPPER = ROOT / "ops/vance-owner-studio.ps1"
READER = ROOT / "ops/vance-provider-secret-reader.ps1"
REFS = {
    "notion": "VANCE_NOTION_STUDIO_FIXTURE_ENCRYPTION_KEY",
    "microsoft_todo": "VANCE_MICROSOFT_TODO_STUDIO_FIXTURE_ENCRYPTION_KEY",
    "microsoft_todo_create": "VANCE_MICROSOFT_TODO_CREATE_STUDIO_FIXTURE_ENCRYPTION_KEY",
    "slack": "VANCE_SLACK_STUDIO_FIXTURE_ENCRYPTION_KEY",
    "google_sheets": "VANCE_GOOGLE_SHEETS_STUDIO_FIXTURE_ENCRYPTION_KEY",
    "google_contacts": "VANCE_GOOGLE_CONTACTS_STUDIO_FIXTURE_ENCRYPTION_KEY",
    "google_tasks": "VANCE_GOOGLE_TASKS_STUDIO_FIXTURE_ENCRYPTION_KEY",
    "google_tasks_create": "VANCE_GOOGLE_TASKS_CREATE_STUDIO_FIXTURE_ENCRYPTION_KEY",
    "outlook_mail": "VANCE_OUTLOOK_MAIL_STUDIO_FIXTURE_ENCRYPTION_KEY",
    "discord": "VANCE_DISCORD_STUDIO_FIXTURE_ENCRYPTION_KEY",
    "dropbox": "VANCE_DROPBOX_STUDIO_FIXTURE_ENCRYPTION_KEY",
    "google_slides": "VANCE_GOOGLE_SLIDES_STUDIO_FIXTURE_ENCRYPTION_KEY",
    "outlook_calendar": "VANCE_OUTLOOK_CALENDAR_STUDIO_FIXTURE_ENCRYPTION_KEY",
    "outlook_contacts": "VANCE_OUTLOOK_CONTACTS_STUDIO_FIXTURE_ENCRYPTION_KEY",
    "microsoft_teams": "VANCE_MICROSOFT_TEAMS_STUDIO_FIXTURE_ENCRYPTION_KEY",
    "airtable": "VANCE_AIRTABLE_STUDIO_FIXTURE_ENCRYPTION_KEY",
    "linear": "VANCE_LINEAR_STUDIO_FIXTURE_ENCRYPTION_KEY",
    "asana": "VANCE_ASANA_STUDIO_FIXTURE_ENCRYPTION_KEY",
    "onedrive": "VANCE_ONEDRIVE_STUDIO_FIXTURE_ENCRYPTION_KEY",
    "google_classroom": "VANCE_GOOGLE_CLASSROOM_STUDIO_FIXTURE_ENCRYPTION_KEY",
    "microsoft_onenote": "VANCE_MICROSOFT_ONENOTE_STUDIO_FIXTURE_ENCRYPTION_KEY",
    "trello": "VANCE_TRELLO_STUDIO_FIXTURE_ENCRYPTION_KEY",
    "gitlab": "VANCE_GITLAB_STUDIO_FIXTURE_ENCRYPTION_KEY",
    "google_forms": "VANCE_GOOGLE_FORMS_STUDIO_FIXTURE_ENCRYPTION_KEY",
    "google_chat": "VANCE_GOOGLE_CHAT_STUDIO_FIXTURE_ENCRYPTION_KEY",
    "google": "VANCE_GOOGLE_STUDIO_FIXTURE_ENCRYPTION_KEY",
    "canvas": "VANCE_CANVAS_STUDIO_FIXTURE_ENCRYPTION_KEY",
    "google_workspace": "VANCE_WORKSPACE_STUDIO_FIXTURE_ENCRYPTION_KEY",
    "github": "VANCE_GITHUB_STUDIO_FIXTURE_ENCRYPTION_KEY",
}
KEYS = {
    reference: base64.urlsafe_b64encode(bytes([i] * 32)).decode()
    for i, reference in enumerate(REFS.values(), 10)
}
EXTRAS = {
    "VANCE_NOTION_STUDIO_FIXTURE_CLIENT_ID": "synthetic-oauth-client-id",
    "VANCE_NOTION_STUDIO_FIXTURE_CLIENT_SECRET": "synthetic-oauth-client-secret",
    "VANCE_MICROSOFT_TODO_ACCESS_TOKEN": "synthetic-provider-access-token",
    "VANCE_SLACK_ACCESS_TOKEN": "synthetic-slack-token",
    "VANCE_SLACK_CLIENT_SECRET": "synthetic-slack-client-secret",
    "VANCE_GOOGLE_SHEETS_ACCESS_TOKEN": "synthetic-sheets-access-token",
    "VANCE_GOOGLE_SHEETS_CLIENT_SECRET": "synthetic-sheets-client-secret",
    "VANCE_GOOGLE_CONTACTS_ACCESS_TOKEN": "synthetic-contacts-access-token",
    "VANCE_GOOGLE_CONTACTS_CLIENT_SECRET": "synthetic-contacts-client-secret",
    "VANCE_GOOGLE_TASKS_ACCESS_TOKEN": "synthetic-tasks-access-token",
    "VANCE_GOOGLE_TASKS_CLIENT_SECRET": "synthetic-tasks-client-secret",
    "VANCE_GOOGLE_TASKS_CREATE_ACCESS_TOKEN": "synthetic-tasks-create-access-token",
    "VANCE_GOOGLE_TASKS_CREATE_CLIENT_SECRET": "synthetic-tasks-create-client-secret",
    "VANCE_OUTLOOK_MAIL_ACCESS_TOKEN": "synthetic-outlook-token",
    "VANCE_OUTLOOK_MAIL_CLIENT_SECRET": "synthetic-outlook-client-secret",
    "VANCE_DISCORD_STUDIO_FIXTURE_BOT_TOKEN": "synthetic-discord-setup-only-bot-token",
    "VANCE_DROPBOX_ACCESS_TOKEN": "synthetic-dropbox-token",
    "VANCE_GOOGLE_SLIDES_ACCESS_TOKEN": "synthetic-slides-token",
    "VANCE_GOOGLE_SLIDES_CLIENT_SECRET": "synthetic-slides-client-secret",
    "VANCE_OUTLOOK_CALENDAR_ACCESS_TOKEN": "synthetic-outlook-calendar-token",
    "VANCE_OUTLOOK_CALENDAR_CLIENT_SECRET": "synthetic-outlook-calendar-client-secret",
    "VANCE_OUTLOOK_CONTACTS_ACCESS_TOKEN": "synthetic-outlook-contacts-token",
    "VANCE_OUTLOOK_CONTACTS_CLIENT_SECRET": "synthetic-outlook-contacts-client-secret",
    "VANCE_OUTLOOK_CONTACTS_CLIENT_ID": "synthetic-outlook-contacts-client-id",
    "VANCE_MICROSOFT_TEAMS_ACCESS_TOKEN": "synthetic-microsoft-teams-token",
    "VANCE_MICROSOFT_TEAMS_CLIENT_SECRET": "synthetic-microsoft-teams-client-secret",
    "VANCE_MICROSOFT_TEAMS_CLIENT_ID": "synthetic-microsoft-teams-client-id",
    "VANCE_LINEAR_ACCESS_TOKEN": "synthetic-linear-token",
    "VANCE_LINEAR_CLIENT_SECRET": "synthetic-linear-client-secret",
    "VANCE_ASANA_ACCESS_TOKEN": "synthetic-asana-token",
    "VANCE_ASANA_CLIENT_SECRET": "synthetic-asana-client-secret",
    "VANCE_ONEDRIVE_ACCESS_TOKEN": "synthetic-onedrive-token",
    "VANCE_ONEDRIVE_CLIENT_SECRET": "synthetic-onedrive-client-secret",
    "VANCE_GOOGLE_CLASSROOM_ACCESS_TOKEN": "synthetic-classroom-token",
    "VANCE_GOOGLE_CLASSROOM_CLIENT_SECRET": "synthetic-classroom-client-secret",
    "VANCE_MICROSOFT_ONENOTE_ACCESS_TOKEN": "synthetic-onenote-token",
    "VANCE_MICROSOFT_ONENOTE_CLIENT_SECRET": "synthetic-onenote-client-secret",
    "VANCE_TRELLO_ACCESS_TOKEN": "synthetic-trello-token",
    "VANCE_TRELLO_CLIENT_SECRET": "synthetic-trello-client-secret",
    "VANCE_GITLAB_ACCESS_TOKEN": "synthetic-gitlab-token",
    "VANCE_GITLAB_CLIENT_SECRET": "synthetic-gitlab-client-secret",
    "VANCE_GOOGLE_CHAT_ACCESS_TOKEN": "synthetic-chat-token",
    "VANCE_GOOGLE_CHAT_CLIENT_SECRET": "synthetic-chat-client-secret",
    "VANCE_MICROSOFT_TODO_CREATE_ACCESS_TOKEN": "synthetic-todo-create-token",
    "VANCE_MICROSOFT_TODO_CREATE_CLIENT_SECRET": "synthetic-todo-create-client-secret",
    "VANCE_GOOGLE_FORMS_ACCESS_TOKEN": "synthetic-forms-token",
    "VANCE_GOOGLE_FORMS_CLIENT_SECRET": "synthetic-forms-client-secret",
    "VANCE_NOTION_ACCESS_TOKEN": "synthetic-notion-access-token",
    "VANCE_TWILIO_AUTH_TOKEN": "synthetic-carrier-token",
    "VANCE_LOCAL_MODEL_KEY": "synthetic-model-key",
    "VANCE_UNSELECTED_ENCRYPTION_KEY": "synthetic-unselected-provider-key",
    "HTTPS_PROXY": "http://example.test:1",
}
OS_ENV = (
    "SystemRoot",
    "WINDIR",
    "SYSTEMDRIVE",
    "PATH",
    "TEMP",
    "TMP",
    "LOCALAPPDATA",
    "APPDATA",
    "USERPROFILE",
    "HOMEDRIVE",
    "HOMEPATH",
    "PROGRAMFILES",
    "PROGRAMFILES(X86)",
    "PROGRAMDATA",
    "COMSPEC",
    "PATHEXT",
)
PROTECT = r"""
$ErrorActionPreference='Stop'
foreach($name in @('VANCE_NOTION_STUDIO_FIXTURE_ENCRYPTION_KEY','VANCE_MICROSOFT_TODO_STUDIO_FIXTURE_ENCRYPTION_KEY','VANCE_MICROSOFT_TODO_CREATE_STUDIO_FIXTURE_ENCRYPTION_KEY','VANCE_SLACK_STUDIO_FIXTURE_ENCRYPTION_KEY','VANCE_GOOGLE_SHEETS_STUDIO_FIXTURE_ENCRYPTION_KEY','VANCE_GOOGLE_CONTACTS_STUDIO_FIXTURE_ENCRYPTION_KEY','VANCE_GOOGLE_TASKS_STUDIO_FIXTURE_ENCRYPTION_KEY','VANCE_GOOGLE_TASKS_CREATE_STUDIO_FIXTURE_ENCRYPTION_KEY','VANCE_OUTLOOK_MAIL_STUDIO_FIXTURE_ENCRYPTION_KEY','VANCE_DISCORD_STUDIO_FIXTURE_ENCRYPTION_KEY','VANCE_DROPBOX_STUDIO_FIXTURE_ENCRYPTION_KEY','VANCE_GOOGLE_SLIDES_STUDIO_FIXTURE_ENCRYPTION_KEY','VANCE_OUTLOOK_CALENDAR_STUDIO_FIXTURE_ENCRYPTION_KEY','VANCE_OUTLOOK_CONTACTS_STUDIO_FIXTURE_ENCRYPTION_KEY','VANCE_MICROSOFT_TEAMS_STUDIO_FIXTURE_ENCRYPTION_KEY','VANCE_AIRTABLE_STUDIO_FIXTURE_ENCRYPTION_KEY','VANCE_LINEAR_STUDIO_FIXTURE_ENCRYPTION_KEY','VANCE_ASANA_STUDIO_FIXTURE_ENCRYPTION_KEY','VANCE_ONEDRIVE_STUDIO_FIXTURE_ENCRYPTION_KEY','VANCE_GOOGLE_CLASSROOM_STUDIO_FIXTURE_ENCRYPTION_KEY','VANCE_MICROSOFT_ONENOTE_STUDIO_FIXTURE_ENCRYPTION_KEY','VANCE_TRELLO_STUDIO_FIXTURE_ENCRYPTION_KEY','VANCE_GITLAB_STUDIO_FIXTURE_ENCRYPTION_KEY','VANCE_GOOGLE_FORMS_STUDIO_FIXTURE_ENCRYPTION_KEY','VANCE_GOOGLE_CHAT_STUDIO_FIXTURE_ENCRYPTION_KEY')) {
  $value=[Environment]::GetEnvironmentVariable($name,'Process')
  if(-not $value){continue}
  $raw=[Text.Encoding]::UTF8.GetBytes($value)
  try {
    $encrypted=[Security.Cryptography.ProtectedData]::Protect($raw,[Text.Encoding]::UTF8.GetBytes('VANCE provider secret v1'),[Security.Cryptography.DataProtectionScope]::CurrentUser)
    [IO.File]::WriteAllBytes((Join-Path $env:VANCE_FIXTURE_SECRET_ROOT ($name.ToLowerInvariant()+'.dpapi')),$encrypted)
  } finally { [Array]::Clear($raw,0,$raw.Length) }
}
"""
STUB = """
import os, json, sys
from pathlib import Path
keys = FIXTURE_KEYS
config_path = Path(sys.argv[sys.argv.index('--owner-config')+1])
config = json.loads(config_path.read_text(encoding='utf-8'))
refs = FIXTURE_REFS
expected = {} if '--owner-offline' in sys.argv else {ref:keys[ref] for name,ref in refs.items() if config.get(name,{}).get('enabled') or name=='google' and config.get('google')}
actual={name:value for name,value in os.environ.items() if name.startswith('VANCE_')}
assert actual == expected
assert 'HTTPS_PROXY' not in os.environ
assert 'PYTHONNOUSERSITE' in os.environ
assert '--owner-local-review' in sys.argv
Path(__file__).with_name('fixture-result.json').write_text(json.dumps({'key_names': sorted(actual), 'args':sys.argv[1:]}),encoding='utf-8')
""".replace("FIXTURE_KEYS", repr(KEYS)).replace("FIXTURE_REFS", repr(REFS))


@unittest.skipUnless(
    sys.platform == "win32" and shutil.which("pwsh"), "Windows DPAPI and PowerShell 7 required"
)
class OwnerStudioProviderKeyLauncherTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory(prefix="vance-owner-studio-key-fixture-")
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.repo = self.base / "copied-repo"
        self.state = self.repo / "state"
        self.state.mkdir(parents=True)
        self.secrets = self.base / "private-protected-fixtures"
        self.secrets.mkdir()
        ops = self.repo / "ops"
        ops.mkdir()
        self.wrapper = ops / WRAPPER.name
        self.reader = ops / READER.name
        shutil.copyfile(WRAPPER, self.wrapper)
        shutil.copyfile(READER, self.reader)
        self.result = ops / "fixture-result.json"
        (ops / "run_shared_voice_studio.py").write_text(STUB, encoding="utf-8")
        self.config = self.repo / "owner.json"
        self.write_config("notion", "microsoft_todo")
        interpreter = Path(sys.executable)
        venv_cfg = interpreter.parent.parent / "pyvenv.cfg"
        if not venv_cfg.is_file():
            self.skipTest("Run with existing VANCE project venv")
        fixture_python = self.repo / ".vance/activity-env/Scripts/python.exe"
        fixture_python.parent.mkdir(parents=True)
        shutil.copyfile(interpreter, fixture_python)
        shutil.copyfile(venv_cfg, fixture_python.parent.parent / "pyvenv.cfg")
        self.environment = {key: os.environ[key] for key in OS_ENV if key in os.environ}

    def write_config(self, *providers, extra=None):
        config = {"version": 1, "state_directory": "state"}
        for provider in providers:
            config[provider] = {"enabled": True, "encryption_key_env": REFS[provider]}
            if provider in (
                "microsoft_todo",
                "outlook_mail",
                "outlook_calendar",
                "outlook_contacts",
                "onedrive",
                "microsoft_onenote",
                "microsoft_teams",
            ):
                config[provider]["client_id"] = (
                    f"{list(REFS).index(provider) + 1:08x}-1234-1234-1234-abcdefabcdef"
                )
            if provider == "microsoft_todo_create":
                config[provider].update(
                    operations=["microsoft.todo.task.create"],
                    client_id="acacacac-1234-1234-1234-abcdefabcdef",
                    tenant_id="23456789-2345-2345-2345-2345678901bc",
                    expected_subject="12345678-1234-1234-1234-1234567890ab",
                )
            if provider == "google_chat":
                config[provider]["account_context"] = "workspace-managed"
            if provider == "google_tasks_create":
                config[provider]["operations"] = ["tasks.task.create"]
            if provider in {
                "google_classroom",
                "microsoft_onenote",
                "trello",
                "gitlab",
                "google_forms",
                "google_chat",
                "outlook_contacts",
                "microsoft_teams",
                "airtable",
            }:
                config[provider]["metadata_retention"] = "transient-only"
        if extra:
            config.update(extra)
        self.config.write_text(json.dumps(config), encoding="utf-8")

    def save_keys(self, *names):
        env = (
            self.environment
            | {"VANCE_FIXTURE_SECRET_ROOT": str(self.secrets)}
            | {REFS[name]: KEYS[REFS[name]] for name in names}
        )
        result = subprocess.run(
            ["pwsh", "-NoProfile", "-NonInteractive", "-Command", PROTECT],
            env=env,
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        self.assertEqual(result.returncode, 0, "Synthetic protected key fixture failed")

    def launch(self, *extra, process_keys=None, root=None):
        if self.result.exists():
            self.result.unlink()
        environment = self.environment | EXTRAS | (process_keys or {})
        args = [
            "pwsh",
            "-NoProfile",
            "-NonInteractive",
            "-File",
            str(self.wrapper),
            "-Account",
            "owner",
            "-Config",
            str(self.config),
            "-ProviderSecretDirectory",
            str(root or self.secrets),
            "-Minutes",
            "1",
        ]
        result = subprocess.run(
            args + list(extra), env=environment, capture_output=True, text=True, timeout=25, check=False
        )
        for secret in [*KEYS.values(), *EXTRAS.values()]:
            self.assertNotIn(secret, result.stdout + result.stderr)
        return result

    def recorded(self):
        return json.loads(self.result.read_text(encoding="utf-8"))

    def test_existing_dpapi_twenty_four_and_other_provider_process_keys_preserved_no_oauth(self):
        self.write_config(*REFS)
        self.save_keys(
            "notion",
            "microsoft_todo",
            "microsoft_todo_create",
            "slack",
            "google_sheets",
            "google_contacts",
            "google_tasks",
            "google_tasks_create",
            "outlook_mail",
            "discord",
            "dropbox",
            "google_slides",
            "outlook_calendar",
            "outlook_contacts",
            "microsoft_teams",
            "linear",
            "asana",
            "onedrive",
            "google_classroom",
            "microsoft_onenote",
            "trello",
            "gitlab",
            "google_forms",
            "google_chat",
        )
        others = {
            REFS[name]: KEYS[REFS[name]]
            for name in REFS
            if name
            not in {
                "notion",
                "microsoft_todo",
                "microsoft_todo_create",
                "slack",
                "google_sheets",
                "google_contacts",
                "google_tasks",
                "google_tasks_create",
                "outlook_mail",
                "discord",
                "dropbox",
                "google_slides",
                "outlook_calendar",
                "outlook_contacts",
                "microsoft_teams",
                "linear",
                "asana",
                "onedrive",
                "google_classroom",
                "microsoft_onenote",
                "trello",
                "gitlab",
                "google_forms",
                "google_chat",
            }
        }
        result = self.launch("-WarmModel", "-Device", "vulkan", "-OpenBrowser", process_keys=others)
        self.assertEqual(result.returncode, 0, result.stderr)
        record = self.recorded()
        self.assertEqual(record["key_names"], sorted(REFS.values()))
        self.assertIn("--warm-model", record["args"])
        self.assertIn("--open-browser", record["args"])
        self.assertEqual(record["args"][record["args"].index("--device") + 1], "vulkan")
        for path in self.secrets.glob("*.dpapi"):
            for key in KEYS.values():
                self.assertNotIn(key.encode(), path.read_bytes())

    def test_slack_only_missing_key_and_process_precedence_no_extra_credentials(self):
        self.write_config("slack")
        result = self.launch()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("existing-protected-slack-key-unavailable", result.stderr)
        self.assertFalse(self.result.exists())
        self.save_keys("slack")
        result = self.launch()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.recorded()["key_names"], [REFS["slack"]])
        (self.secrets / (REFS["slack"].lower() + ".dpapi")).write_bytes(b"fixture-not-dpapi")
        result = self.launch(process_keys=KEYS)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.recorded()["key_names"], [REFS["slack"]])

    def test_sheets_only_protected_key_and_preferred_mode_no_unrelated_credentials(self):
        self.write_config("google_sheets")
        result = self.launch("-PreferWarmModel")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("existing-protected-google-sheets-key-unavailable", result.stderr)
        self.assertFalse(self.result.exists())
        self.save_keys("google_sheets")
        result = self.launch("-PreferWarmModel")
        self.assertEqual(result.returncode, 0, result.stderr)
        recorded = self.recorded()
        self.assertEqual(recorded["key_names"], [REFS["google_sheets"]])
        self.assertIn("--prefer-warm-model", recorded["args"])
        self.assertNotIn("--warm-model", recorded["args"])
        self.assertNotIn("--reconnect-google", recorded["args"])
        (self.secrets / (REFS["google_sheets"].lower() + ".dpapi")).write_bytes(b"fixture-not-dpapi")
        result = self.launch(process_keys=KEYS)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.recorded()["key_names"], [REFS["google_sheets"]])

    def test_process_precedence_no_dpapi_required_and_only_configured_key(self):
        self.write_config("notion")
        # Corrupt fallback is never opened when the exact configured env exists.
        (self.secrets / (REFS["notion"].lower() + ".dpapi")).write_bytes(b"fixture-not-dpapi")
        result = self.launch(process_keys=KEYS)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.recorded()["key_names"], [REFS["notion"]])

    def test_contacts_only_existing_protected_key_and_exact_inheritance(self):
        self.write_config("google_contacts")
        result = self.launch()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("existing-protected-google-contacts-key-unavailable", result.stderr)
        self.assertFalse(self.result.exists())
        self.save_keys("google_contacts")
        result = self.launch()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.recorded()["key_names"], [REFS["google_contacts"]])
        (self.secrets / (REFS["google_contacts"].lower() + ".dpapi")).write_bytes(b"fixture-not-dpapi")
        result = self.launch(process_keys=KEYS)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.recorded()["key_names"], [REFS["google_contacts"]])

    def test_tasks_only_existing_protected_key_and_exact_inheritance(self):
        self.write_config("google_tasks")
        result = self.launch()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("existing-protected-google-tasks-key-unavailable", result.stderr)
        self.assertFalse(self.result.exists())
        self.save_keys("google_tasks")
        result = self.launch()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.recorded()["key_names"], [REFS["google_tasks"]])
        (self.secrets / (REFS["google_tasks"].lower() + ".dpapi")).write_bytes(b"fixture-not-dpapi")
        result = self.launch(process_keys=KEYS)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.recorded()["key_names"], [REFS["google_tasks"]])

    def test_tasks_create_only_existing_key_and_exact_process_inheritance(self):
        self.write_config("google_tasks_create")
        result = self.launch()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("existing-protected-google-tasks-create-key-unavailable", result.stderr)
        self.assertFalse(self.result.exists())
        self.save_keys("google_tasks_create")
        result = self.launch()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.recorded()["key_names"], [REFS["google_tasks_create"]])
        (self.secrets / (REFS["google_tasks_create"].lower() + ".dpapi")).write_bytes(b"invalid-fixture")
        result = self.launch(process_keys=KEYS)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.recorded()["key_names"], [REFS["google_tasks_create"]])

    def test_tasks_create_normal_profile_and_reserved_reference_refuse(self):
        own = {
            "enabled": True,
            "operations": ["tasks.task.create"],
            "encryption_key_env": REFS["google_tasks_create"],
        }
        for invalid in (
            "not a profile",
            own | {"enabled": "true"},
            own | {"operations": "tasks.task.create"},
            own | {"operations": ["tasks.tasks.list"]},
            own | {"operations": ["tasks.task.create", "tasks.task.delete"]},
            own | {"encryption_key_env": REFS["google_tasks"]},
            own | {"access_token": "unapproved"},
        ):
            self.write_config("google_tasks", extra={"google_tasks_create": invalid})
            result = self.launch(process_keys=KEYS)
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse(self.result.exists())
        for peer in ("google_tasks", "google"):
            self.write_config(
                "google_tasks_create",
                extra={peer: {"enabled": True, "encryption_key_env": REFS["google_tasks_create"]}},
            )
            result = self.launch(process_keys=KEYS)
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse(self.result.exists())

    def test_tasks_create_distinct_key_material_even_noncanonical_base64(self):
        self.write_config("google_tasks", "google_tasks_create")
        ref = REFS["google_tasks_create"]
        peer = REFS["google_tasks"]
        original = KEYS[peer]
        # The final Base64 sextet for 32 bytes has two unused bits.
        alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"
        index = alphabet.index(original[-2])
        alias = original[:-2] + alphabet[index ^ 1] + "="
        self.assertEqual(base64.urlsafe_b64decode(alias), base64.urlsafe_b64decode(original))
        for value in (original, alias):
            result = self.launch(process_keys=KEYS | {ref: value})
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("google-tasks-create-key-not-independent", result.stderr)
            self.assertFalse(self.result.exists())
        result = self.launch(process_keys=KEYS)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.recorded()["key_names"], sorted([ref, peer]))

    def test_offline_ignores_even_malformed_tasks_create_profile_and_keys(self):
        self.write_config(
            "google_tasks",
            extra={
                "google_tasks_create": {
                    "enabled": "invalid",
                    "access_token": "synthetic-do-not-use",
                    "encryption_key_env": REFS["google_tasks_create"],
                }
            },
        )
        self.reader.unlink()
        result = self.launch("-Offline", process_keys=KEYS, root=self.state)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.recorded()["key_names"], [])
        self.assertIn("--owner-offline", self.recorded()["args"])

    def test_todo_create_only_existing_key_and_exact_process_inheritance(self):
        self.write_config("microsoft_todo_create")
        result = self.launch()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("existing-protected-microsoft-todo-create-key-unavailable", result.stderr)
        self.assertFalse(self.result.exists())
        self.save_keys("microsoft_todo_create")
        result = self.launch()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.recorded()["key_names"], [REFS["microsoft_todo_create"]])
        (self.secrets / (REFS["microsoft_todo_create"].lower() + ".dpapi")).write_bytes(b"invalid-fixture")
        result = self.launch(process_keys=KEYS)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.recorded()["key_names"], [REFS["microsoft_todo_create"]])

    def test_todo_create_normal_profile_and_reserved_reference_refuse(self):
        own = {
            "enabled": True,
            "operations": ["microsoft.todo.task.create"],
            "encryption_key_env": REFS["microsoft_todo_create"],
            "client_id": "acacacac-1234-1234-1234-abcdefabcdef",
            "tenant_id": "23456789-2345-2345-2345-2345678901bc",
            "expected_subject": "12345678-1234-1234-1234-1234567890ab",
        }
        for invalid in (
            "not a profile",
            own | {"enabled": "true"},
            own | {"operations": "microsoft.todo.task.create"},
            own | {"operations": ["microsoft.todo.tasks.list"]},
            own | {"operations": ["microsoft.todo.task.create", "microsoft.todo.task.delete"]},
            own | {"encryption_key_env": REFS["microsoft_todo"]},
            own | {"access_token": "unapproved"},
            own | {"tenant_id": "consumer"},
            own | {"client_id": "not-guid"},
            own | {"expected_subject": "name@example.test"},
        ):
            self.write_config("microsoft_todo", extra={"microsoft_todo_create": invalid})
            result = self.launch(process_keys=KEYS)
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse(self.result.exists())
        for peer in ("microsoft_todo", "google"):
            self.write_config(
                "microsoft_todo_create",
                extra={peer: {"enabled": True, "encryption_key_env": REFS["microsoft_todo_create"]}},
            )
            result = self.launch(process_keys=KEYS)
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse(self.result.exists())

    def test_todo_create_distinct_key_material_even_noncanonical_base64(self):
        self.write_config("microsoft_todo", "microsoft_todo_create")
        ref = REFS["microsoft_todo_create"]
        peer = REFS["microsoft_todo"]
        original = KEYS[peer]
        # The final Base64 sextet for 32 bytes has two unused bits.
        alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"
        index = alphabet.index(original[-2])
        alias = original[:-2] + alphabet[index ^ 1] + "="
        self.assertEqual(base64.urlsafe_b64decode(alias), base64.urlsafe_b64decode(original))
        for value in (original, alias):
            result = self.launch(process_keys=KEYS | {ref: value})
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("microsoft-todo-create-key-not-independent", result.stderr)
            self.assertFalse(self.result.exists())
        result = self.launch(process_keys=KEYS)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.recorded()["key_names"], sorted([ref, peer]))

    def test_offline_ignores_even_malformed_todo_create_profile_and_keys(self):
        self.write_config(
            "microsoft_todo",
            extra={
                "microsoft_todo_create": {
                    "enabled": "invalid",
                    "access_token": "synthetic-do-not-use",
                    "encryption_key_env": REFS["microsoft_todo_create"],
                }
            },
        )
        self.reader.unlink()
        result = self.launch("-Offline", process_keys=KEYS, root=self.state)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.recorded()["key_names"], [])
        self.assertIn("--owner-offline", self.recorded()["args"])

    def test_outlook_only_existing_protected_key_and_exact_inheritance(self):
        self.write_config("outlook_mail")
        result = self.launch()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("existing-protected-outlook-mail-key-unavailable", result.stderr)
        self.assertFalse(self.result.exists())
        self.save_keys("outlook_mail")
        result = self.launch()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.recorded()["key_names"], [REFS["outlook_mail"]])
        (self.secrets / (REFS["outlook_mail"].lower() + ".dpapi")).write_bytes(b"fixture-not-dpapi")
        result = self.launch(process_keys=KEYS)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.recorded()["key_names"], [REFS["outlook_mail"]])

    def test_discord_only_protected_key_not_setup_bot_token(self):
        self.write_config("discord")
        result = self.launch()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("existing-protected-discord-key-unavailable", result.stderr)
        self.assertFalse(self.result.exists())
        self.save_keys("discord")
        result = self.launch()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.recorded()["key_names"], [REFS["discord"]])
        (self.secrets / (REFS["discord"].lower() + ".dpapi")).write_bytes(b"fixture-not-dpapi")
        result = self.launch(process_keys=KEYS)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.recorded()["key_names"], [REFS["discord"]])

    def test_dropbox_only_protected_key_not_token(self):
        self.write_config("dropbox")
        result = self.launch()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("existing-protected-dropbox-key-unavailable", result.stderr)
        self.assertFalse(self.result.exists())
        self.save_keys("dropbox")
        result = self.launch()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.recorded()["key_names"], [REFS["dropbox"]])
        (self.secrets / (REFS["dropbox"].lower() + ".dpapi")).write_bytes(b"fixture-not-dpapi")
        result = self.launch(process_keys=KEYS)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.recorded()["key_names"], [REFS["dropbox"]])

    def test_offline_does_not_even_import_reader_or_forward_any_provider_secret(self):
        self.write_config(*REFS)
        self.reader.unlink()
        result = self.launch("-Offline", "-WarmModel", process_keys=KEYS, root=self.state)
        self.assertEqual(result.returncode, 0, result.stderr)
        record = self.recorded()
        self.assertEqual(record["key_names"], [])
        self.assertIn("--owner-offline", record["args"])
        self.assertIn("--warm-model", record["args"])

    def test_slides_only_protected_key_not_setup_client_or_token(self):
        self.write_config("google_slides")
        result = self.launch()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("existing-protected-slides-key-unavailable", result.stderr)
        self.assertFalse(self.result.exists())
        self.save_keys("google_slides")
        result = self.launch()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.recorded()["key_names"], [REFS["google_slides"]])
        (self.secrets / (REFS["google_slides"].lower() + ".dpapi")).write_bytes(b"fixture-not-dpapi")
        result = self.launch(process_keys=KEYS)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.recorded()["key_names"], [REFS["google_slides"]])

    def test_outlook_calendar_only_protected_key_not_setup_client_or_token(self):
        self.write_config("outlook_calendar")
        result = self.launch()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("existing-protected-outlook-calendar-key-unavailable", result.stderr)
        self.assertFalse(self.result.exists())
        self.save_keys("outlook_calendar")
        result = self.launch()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.recorded()["key_names"], [REFS["outlook_calendar"]])
        (self.secrets / (REFS["outlook_calendar"].lower() + ".dpapi")).write_bytes(b"fixture-not-dpapi")
        result = self.launch(process_keys=KEYS)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.recorded()["key_names"], [REFS["outlook_calendar"]])

    def test_linear_only_protected_key_not_setup_client_or_token(self):
        self.write_config("linear")
        result = self.launch()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("existing-protected-linear-key-unavailable", result.stderr)
        self.assertFalse(self.result.exists())
        self.save_keys("linear")
        result = self.launch()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.recorded()["key_names"], [REFS["linear"]])
        (self.secrets / (REFS["linear"].lower() + ".dpapi")).write_bytes(b"fixture-not-dpapi")
        result = self.launch(process_keys=KEYS)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.recorded()["key_names"], [REFS["linear"]])

    def test_asana_only_protected_key_not_setup_client_or_token(self):
        self.write_config("asana")
        result = self.launch()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("existing-protected-asana-key-unavailable", result.stderr)
        self.assertFalse(self.result.exists())
        self.save_keys("asana")
        result = self.launch()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.recorded()["key_names"], [REFS["asana"]])
        (self.secrets / (REFS["asana"].lower() + ".dpapi")).write_bytes(b"fixture-not-dpapi")
        result = self.launch(process_keys=KEYS)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.recorded()["key_names"], [REFS["asana"]])

    def test_onedrive_only_protected_key_not_setup_client_or_token(self):
        self.write_config("onedrive")
        result = self.launch()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("existing-protected-onedrive-key-unavailable", result.stderr)
        self.assertFalse(self.result.exists())
        self.save_keys("onedrive")
        result = self.launch()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.recorded()["key_names"], [REFS["onedrive"]])
        (self.secrets / (REFS["onedrive"].lower() + ".dpapi")).write_bytes(b"fixture-not-dpapi")
        result = self.launch(process_keys=KEYS)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.recorded()["key_names"], [REFS["onedrive"]])

    def test_classroom_only_protected_key_not_setup_client_or_token(self):
        self.write_config("google_classroom")
        result = self.launch()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("existing-protected-classroom-key-unavailable", result.stderr)
        self.assertFalse(self.result.exists())
        self.save_keys("google_classroom")
        result = self.launch()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.recorded()["key_names"], [REFS["google_classroom"]])
        (self.secrets / (REFS["google_classroom"].lower() + ".dpapi")).write_bytes(b"fixture-not-dpapi")
        result = self.launch(process_keys=KEYS)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.recorded()["key_names"], [REFS["google_classroom"]])

    def test_classroom_missing_transient_policy_refuses_before_key_or_worker(self):
        self.write_config(
            "google_classroom",
            extra={"google_classroom": {"enabled": True, "encryption_key_env": REFS["google_classroom"]}},
        )
        self.save_keys("google_classroom")
        result = self.launch()
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(self.result.exists())

    def test_onenote_only_protected_key_not_setup_client_or_token(self):
        self.write_config("microsoft_onenote")
        missing = self.launch()
        self.assertNotEqual(missing.returncode, 0)
        self.assertIn("existing-protected-onenote-key-unavailable", missing.stderr)
        self.assertFalse(self.result.exists())
        self.save_keys("microsoft_onenote")
        result = self.launch()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.recorded()["key_names"], [REFS["microsoft_onenote"]])
        (self.secrets / (REFS["microsoft_onenote"].lower() + ".dpapi")).write_bytes(b"fixture-not-dpapi")
        result = self.launch(process_keys=KEYS)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.recorded()["key_names"], [REFS["microsoft_onenote"]])

    def test_onenote_missing_transient_policy_refuses_before_key_or_worker(self):
        self.write_config(
            "microsoft_onenote",
            extra={"microsoft_onenote": {"enabled": True, "encryption_key_env": REFS["microsoft_onenote"]}},
        )
        self.save_keys("microsoft_onenote")
        result = self.launch()
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(self.result.exists())

    def test_trello_only_protected_key_not_setup_client_or_token(self):
        self.write_config("trello")
        missing = self.launch()
        self.assertNotEqual(missing.returncode, 0)
        self.assertIn("existing-protected-trello-key-unavailable", missing.stderr)
        self.assertFalse(self.result.exists())
        self.save_keys("trello")
        result = self.launch()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.recorded()["key_names"], [REFS["trello"]])
        (self.secrets / (REFS["trello"].lower() + ".dpapi")).write_bytes(b"fixture-not-dpapi")
        result = self.launch(process_keys=KEYS)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.recorded()["key_names"], [REFS["trello"]])

    def test_trello_missing_transient_policy_refuses_before_key_or_worker(self):
        self.write_config("trello", extra={"trello": {"enabled": True, "encryption_key_env": REFS["trello"]}})
        self.save_keys("trello")
        result = self.launch()
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(self.result.exists())

    def test_gitlab_only_protected_key_not_setup_client_or_token(self):
        self.write_config("gitlab")
        missing = self.launch()
        self.assertNotEqual(missing.returncode, 0)
        self.assertIn("existing-protected-gitlab-key-unavailable", missing.stderr)
        self.assertFalse(self.result.exists())
        self.save_keys("gitlab")
        result = self.launch()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.recorded()["key_names"], [REFS["gitlab"]])
        (self.secrets / (REFS["gitlab"].lower() + ".dpapi")).write_bytes(b"fixture-not-dpapi")
        result = self.launch(process_keys=KEYS)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.recorded()["key_names"], [REFS["gitlab"]])

    def test_gitlab_missing_transient_policy_refuses_before_key_or_worker(self):
        self.write_config("gitlab", extra={"gitlab": {"enabled": True, "encryption_key_env": REFS["gitlab"]}})
        self.save_keys("gitlab")
        result = self.launch()
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(self.result.exists())

    def test_forms_only_protected_key_not_setup_client_or_token(self):
        self.write_config("google_forms")
        missing = self.launch()
        self.assertNotEqual(missing.returncode, 0)
        self.assertIn("existing-protected-forms-key-unavailable", missing.stderr)
        self.assertFalse(self.result.exists())
        self.save_keys("google_forms")
        result = self.launch()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.recorded()["key_names"], [REFS["google_forms"]])
        (self.secrets / (REFS["google_forms"].lower() + ".dpapi")).write_bytes(b"fixture-not-dpapi")
        result = self.launch(process_keys=KEYS)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.recorded()["key_names"], [REFS["google_forms"]])

    def test_forms_missing_transient_policy_refuses_before_key_or_worker(self):
        self.write_config(
            "google_forms",
            extra={"google_forms": {"enabled": True, "encryption_key_env": REFS["google_forms"]}},
        )
        self.save_keys("google_forms")
        result = self.launch()
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(self.result.exists())

    def test_outlook_contacts_only_protected_key_not_setup_client_or_token(self):
        self.write_config("outlook_contacts")
        missing = self.launch()
        self.assertNotEqual(missing.returncode, 0)
        self.assertIn("existing-protected-outlook-contacts-key-unavailable", missing.stderr)
        self.assertFalse(self.result.exists())
        self.save_keys("outlook_contacts")
        result = self.launch()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.recorded()["key_names"], [REFS["outlook_contacts"]])
        protected = self.secrets / (REFS["outlook_contacts"].lower() + ".dpapi")
        self.assertNotIn(KEYS[REFS["outlook_contacts"]].encode(), protected.read_bytes())
        protected.write_bytes(b"fixture-not-dpapi")
        result = self.launch(process_keys=KEYS)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.recorded()["key_names"], [REFS["outlook_contacts"]])

    def test_outlook_contacts_missing_or_durable_policy_refuses_before_key_or_worker(self):
        self.save_keys("outlook_contacts")
        base = {"enabled": True, "encryption_key_env": REFS["outlook_contacts"]}
        for invalid in (base, base | {"metadata_retention": "durable"}):
            self.write_config("outlook_contacts", extra={"outlook_contacts": invalid})
            result = self.launch(process_keys=KEYS)
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse(self.result.exists())

    def test_offline_ignores_malformed_outlook_contacts_policy_and_all_secrets(self):
        self.write_config(
            "outlook_contacts",
            extra={"outlook_contacts": {"enabled": True, "encryption_key_env": REFS["outlook_contacts"]}},
        )
        self.reader.unlink()
        result = self.launch("-Offline", process_keys=KEYS, root=self.state)
        self.assertEqual(result.returncode, 0, result.stderr)
        recorded = self.recorded()
        self.assertEqual(recorded["key_names"], [])
        self.assertIn("--owner-offline", recorded["args"])

    def test_microsoft_teams_only_protected_key_not_setup_client_or_token(self):
        self.write_config("microsoft_teams")
        missing = self.launch()
        self.assertNotEqual(missing.returncode, 0)
        self.assertIn("existing-protected-microsoft-teams-key-unavailable", missing.stderr)
        self.assertFalse(self.result.exists())
        self.save_keys("microsoft_teams")
        result = self.launch()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.recorded()["key_names"], [REFS["microsoft_teams"]])
        protected = self.secrets / (REFS["microsoft_teams"].lower() + ".dpapi")
        self.assertNotIn(KEYS[REFS["microsoft_teams"]].encode(), protected.read_bytes())
        protected.write_bytes(b"fixture-not-dpapi")
        result = self.launch(process_keys=KEYS)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.recorded()["key_names"], [REFS["microsoft_teams"]])

    def test_microsoft_teams_missing_or_durable_policy_and_peer_reference_refuse(self):
        self.save_keys("microsoft_teams")
        base = {"enabled": True, "encryption_key_env": REFS["microsoft_teams"]}
        for invalid in (
            base,
            base | {"metadata_retention": "durable"},
            base | {"metadata_retention": "transient-only", "encryption_key_env": REFS["outlook_contacts"]},
        ):
            self.write_config("microsoft_teams", extra={"microsoft_teams": invalid})
            result = self.launch(process_keys=KEYS)
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse(self.result.exists())

    def test_offline_ignores_malformed_microsoft_teams_policy_and_all_secrets(self):
        self.write_config(
            "microsoft_teams",
            extra={"microsoft_teams": {"enabled": True, "encryption_key_env": REFS["microsoft_teams"]}},
        )
        self.reader.unlink()
        result = self.launch("-Offline", process_keys=KEYS, root=self.state)
        self.assertEqual(result.returncode, 0, result.stderr)
        recorded = self.recorded()
        self.assertEqual(recorded["key_names"], [])
        self.assertIn("--owner-offline", recorded["args"])

    def test_airtable_protected_key_and_peer_reference_are_independent(self):
        self.write_config("airtable")
        self.assertNotEqual(self.launch().returncode, 0)
        self.save_keys("airtable")
        result = self.launch()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.recorded()["key_names"], [REFS["airtable"]])
        self.result.unlink()
        self.write_config("airtable", extra={"airtable": {"enabled":True, "metadata_retention":"transient-only", "encryption_key_env":REFS["notion"]}})
        self.assertNotEqual(self.launch(process_keys=KEYS).returncode, 0)
        self.assertFalse(self.result.exists())

    def test_google_chat_only_protected_key_not_setup_client_or_token(self):
        self.write_config("google_chat")
        missing = self.launch()
        self.assertNotEqual(missing.returncode, 0)
        self.assertIn("existing-protected-chat-key-unavailable", missing.stderr)
        self.assertFalse(self.result.exists())
        self.save_keys("google_chat")
        result = self.launch()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.recorded()["key_names"], [REFS["google_chat"]])
        protected = self.secrets / (REFS["google_chat"].lower() + ".dpapi")
        self.assertNotIn(KEYS[REFS["google_chat"]].encode(), protected.read_bytes())
        protected.write_bytes(b"fixture-not-dpapi")
        result = self.launch(process_keys=KEYS)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.recorded()["key_names"], [REFS["google_chat"]])

    def test_google_chat_missing_or_durable_policy_and_peer_reference_refuse(self):
        self.save_keys("google_chat")
        base = {
            "enabled": True,
            "encryption_key_env": REFS["google_chat"],
            "account_context": "workspace-managed",
        }
        for invalid in (
            base,
            base | {"metadata_retention": "durable"},
            base | {"metadata_retention": "transient-only", "account_context": "personal"},
            base | {"metadata_retention": "transient-only", "encryption_key_env": REFS["outlook_contacts"]},
        ):
            self.write_config("google_chat", extra={"google_chat": invalid})
            result = self.launch(process_keys=KEYS)
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse(self.result.exists())

    def test_offline_ignores_malformed_google_chat_policy_and_all_secrets(self):
        self.write_config(
            "google_chat",
            extra={"google_chat": {"enabled": True, "encryption_key_env": REFS["google_chat"]}},
        )
        self.reader.unlink()
        result = self.launch("-Offline", process_keys=KEYS, root=self.state)
        self.assertEqual(result.returncode, 0, result.stderr)
        recorded = self.recorded()
        self.assertEqual(recorded["key_names"], [])
        self.assertIn("--owner-offline", recorded["args"])

    def test_missing_invalid_key_reference_and_protected_path_refuse_before_launch(self):
        result = self.launch()
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(self.result.exists())
        self.save_keys("notion", "microsoft_todo")
        result = self.launch(process_keys={REFS["microsoft_todo"]: "invalid-process-key"})
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(self.result.exists())
        result = self.launch(root=self.state)
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(self.result.exists())
        self.write_config(
            "notion",
            extra={
                "notion": {"enabled": True, "encryption_key_env": "VANCE_NOTION_STUDIO_FIXTURE_CLIENT_SECRET"}
            },
        )
        result = self.launch()
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(self.result.exists())
        self.write_config("notion", "microsoft_todo")
        (self.secrets / (REFS["microsoft_todo"].lower() + ".dpapi")).write_bytes(b"invalid-dpapi-fixture")
        result = self.launch()
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(self.result.exists())


if __name__ == "__main__":
    unittest.main()
