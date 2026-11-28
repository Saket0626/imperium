"""Synthetic Forms peer collisions at actual copied Windows setup wrappers."""

import json
import shutil
import sys
import unittest

import test_vance_google_sheets_setup_launcher as sheets
import test_vance_google_contacts_setup_launcher as contacts
import test_vance_google_tasks_setup_launcher as tasks
import test_vance_google_slides_setup_launcher as slides


@unittest.skipUnless(sys.platform == "win32" and shutil.which("pwsh"), "Windows PowerShell fixtures")
class FormsPeerLauncherTests(unittest.TestCase):
    def test_peer_wrappers_reject_same_client_path_id_or_key_ref(self):
        for module, cls, name in (
            (sheets, sheets.SheetsLauncherTests, "sheets"),
            (contacts, contacts.ContactsLauncherTests, "contacts"),
            (tasks, tasks.TasksLauncherTests, "tasks"),
            (slides, slides.SlidesLauncherTests, "slides"),
        ):
            fixture = cls()
            try:
                fixture.setUp()
                config = json.loads(fixture.config.read_text(encoding="utf-8"))
                config["google_" + name]["client_id"] = "synthetic-peer.apps.googleusercontent.com"
                key_path = fixture.secrets / (module.KEY_REF.lower() + ".dpapi")
                for collision in (
                    {"client_secrets_file": str(fixture.client)},
                    {"encryption_key_env": module.KEY_REF.lower()},
                    {"client_id": "synthetic-peer.apps.googleusercontent.com"},
                ):
                    config["google_forms"] = collision
                    fixture.config.write_text(json.dumps(config), encoding="utf-8")
                    result = fixture.launch("-InitializeEncryptionKey")
                    self.assertIn("invalid-" + name + "-setup-configuration", result.stderr)
                    self.assertNotIn("FIXTURE_CHILD_OK", result.stdout)
                    self.assertFalse(key_path.exists())
            finally:
                fixture.doCleanups()

    def test_peer_wrapper_refuses_same_loaded_key_value(self):
        ref = "VANCE_GOOGLE_FORMS_FIXTURE_ENCRYPTION_KEY"
        for module, cls, name in (
            (sheets, sheets.SheetsLauncherTests, "sheets"),
            (contacts, contacts.ContactsLauncherTests, "contacts"),
            (tasks, tasks.TasksLauncherTests, "tasks"),
            (slides, slides.SlidesLauncherTests, "slides"),
        ):
            fixture = cls()
            try:
                fixture.setUp()
                fixture.save_key()
                fixture.environment[ref] = module.KEY
                config = json.loads(fixture.config.read_text(encoding="utf-8"))
                config["google_forms"] = {"encryption_key_env": ref}
                fixture.config.write_text(json.dumps(config), encoding="utf-8")
                path = fixture.secrets / (module.KEY_REF.lower() + ".dpapi")
                before = path.read_bytes()
                result = fixture.launch()
                self.assertNotEqual(result.returncode, 0)
                self.assertNotIn("FIXTURE_CHILD_OK", result.stdout)
                self.assertEqual(path.read_bytes(), before)
            finally:
                fixture.doCleanups()
