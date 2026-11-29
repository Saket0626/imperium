"""Copied Windows peer setup launchers refuse To Do create app/key reuse."""

import shutil
import sys
import unittest

import test_vance_microsoft_todo_setup_launcher as todo
import test_vance_outlook_mail_setup_launcher as mail
import test_vance_outlook_calendar_setup_launcher as calendar
import test_vance_onedrive_setup_launcher as drive
import test_vance_outlook_contacts_setup_launcher as contacts
import test_vance_microsoft_teams_setup_launcher as teams


@unittest.skipUnless(sys.platform == "win32" and shutil.which("pwsh"), "Windows PowerShell fixtures")
class TodoCreatePeerLauncherTests(unittest.TestCase):
    def test_existing_peer_wrappers_refuse_write_client_or_key_before_child(self):
        for module, cls in (
            (todo, todo.MicrosoftTodoLauncherTests),
            (mail, mail.OutlookMailLauncherTests),
            (calendar, calendar.OutlookCalendarLauncherTests),
            (drive, drive.OneDriveLauncherTests),
            (contacts, contacts.OutlookContactsLauncherTests),
            (teams, teams.MicrosoftTeamsLauncherTests),
        ):
            fixture = cls()
            try:
                fixture.setUp()
                for profile in (
                    {"enabled": True},
                    {"enabled": True, "client_id": module.CLIENT},
                    {
                        "enabled": True,
                        "client_id": "acacacac-1234-5678-1234-abcdefabcdef",
                        "encryption_key_env": module.KEY_REF.lower(),
                    },
                ):
                    fixture.write_config(microsoft_todo_create=profile)
                    result = fixture.launch(process_env={module.KEY_REF: module.KEY})
                    self.assertNotEqual(result.returncode, 0)
                    self.assertNotIn("FIXTURE_CHILD_OK", result.stdout)
                fixture.write_config(
                    microsoft_todo_create={
                        "enabled": True,
                        "client_id": "acacacac-1234-5678-1234-abcdefabcdef",
                        "encryption_key_env": "VANCE_MICROSOFT_TODO_CREATE_FIXTURE_ENCRYPTION_KEY",
                    }
                )
                result = fixture.launch(
                    process_env={
                        module.KEY_REF: module.KEY,
                        "VANCE_MICROSOFT_TODO_CREATE_FIXTURE_ENCRYPTION_KEY": module.KEY,
                    }
                )
                self.assertNotEqual(result.returncode, 0)
                self.assertNotIn("FIXTURE_CHILD_OK", result.stdout)
            finally:
                fixture.doCleanups()


if __name__ == "__main__":
    unittest.main()
