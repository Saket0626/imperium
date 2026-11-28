"""Independent encrypted Outlook basic-calendar grant, CAS and Microsoft To Do peer isolation."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from cryptography.fernet import Fernet

from imperium.pilot import (
    outlook_calendar_provider as p,
    microsoft_todo_provider as todo,
    outlook_mail_provider as mail,
)
from imperium.pilot.outlook_calendar_connection import OutlookCalendarConnectionStore
from imperium.pilot.microsoft_todo_connection import MicrosoftTodoConnectionStore
from imperium.pilot.outlook_mail_connection import OutlookMailConnectionStore
from imperium.pilot.contracts import ProviderError
from test_pilot_outlook_calendar_provider import ACCOUNT, SUBJECT, TENANT, TOKEN, CALENDAR, OTHER, NOW


class OutlookConnectionTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.key = Fernet.generate_key()
        self.now = NOW
        self.epochs = {p.NAMESPACE: 0, todo.NAMESPACE: 0, mail.NAMESPACE: 0}
        self.manager = self.open_manager()
        self.peer = MicrosoftTodoConnectionStore(
            self.root / "todo", Fernet.generate_key(), **self.hooks(todo.NAMESPACE)
        )
        self.mail = OutlookMailConnectionStore(
            self.root / "mail", Fernet.generate_key(), **self.hooks(mail.NAMESPACE)
        )

    def hooks(self, namespace):
        def epoch(owner):
            return self.epochs[namespace] if owner == ACCOUNT else None

        def change(actual, owner, prior, revision, event):
            if actual != namespace or owner != ACCOUNT or prior != self.epochs[namespace]:
                return None
            self.epochs[namespace] += 1
            return self.epochs[namespace]

        return {"current_epoch": epoch, "on_change": change, "clock": lambda: self.now}

    def open_manager(self, key=None):
        return OutlookCalendarConnectionStore(
            self.root / "outlook-calendar", self.key if key is None else key, **self.hooks(p.NAMESPACE)
        )

    def credentials(self, **changes):
        return {
            "subject": SUBJECT,
            "tenant_id": TENANT,
            "scopes": sorted(p.SCOPES),
            "calendar_ids": [CALENDAR],
            "access_token": TOKEN,
            "expires_at": NOW + 600,
        } | changes

    def publish(self, **changes):
        return self.manager.publish(
            ACCOUNT,
            expected_revision=self.manager.revision(ACCOUNT),
            expected_epoch=self.epochs[p.NAMESPACE],
            credentials=self.credentials(**changes),
        )

    def test_protected_roundtrip_and_independent_todo_after_revoke(self):
        self.peer.publish(
            ACCOUNT,
            expected_revision=0,
            expected_epoch=0,
            credentials={
                "subject": SUBJECT,
                "tenant_id": TENANT,
                "scopes": sorted(todo.SCOPES),
                "lists": [{"id": "AAMkPeerList=", "display_name": "Peer list"}],
                "access_token": "synthetic-todo-peer-token",
                "expires_at": NOW + 3600,
            },
        )
        prior = self.peer.load(ACCOUNT)
        self.mail.publish(
            ACCOUNT,
            expected_revision=0,
            expected_epoch=0,
            credentials={
                "subject": SUBJECT,
                "tenant_id": TENANT,
                "scopes": sorted(mail.SCOPES),
                "folder_ids": ["AAMkPeerMailFolder="],
                "access_token": "synthetic-outlook-mail-peer-token",
                "expires_at": NOW + 600,
            },
        )
        mail_prior = self.mail.load(ACCOUNT)
        self.assertEqual(self.publish(calendar_ids=[OTHER, CALENDAR]), 1)
        grant = self.open_manager().load(ACCOUNT)
        self.assertEqual(
            (
                grant.namespace,
                grant.subject,
                grant.tenant_id,
                grant.revision,
                grant.account_epoch,
                grant.calendar_ids,
            ),
            (p.NAMESPACE, SUBJECT, TENANT, 1, 1, tuple(sorted([OTHER, CALENDAR]))),
        )
        self.assertEqual(grant.scopes, p.SCOPES)
        self.assertEqual(grant.access_token, TOKEN)
        self.assertNotIn(TOKEN, repr(grant))
        for private in (TOKEN, SUBJECT, TENANT, CALENDAR, OTHER):
            self.assertNotIn(private, repr(self.manager.status(ACCOUNT)))
            self.assertNotIn(private.encode(), self.manager.path.read_bytes())
        self.assertFalse(self.open_manager(Fernet.generate_key()).status(ACCOUNT)["connected"])
        self.assertEqual(self.peer.load(ACCOUNT), prior)
        self.assertEqual(self.mail.load(ACCOUNT), mail_prior)
        self.assertEqual(self.manager.revoke(ACCOUNT, expected_revision=1, expected_epoch=1), 2)
        self.assertIsNone(self.manager.load(ACCOUNT))
        self.assertEqual(self.peer.load(ACCOUNT), prior)
        self.assertEqual(self.mail.load(ACCOUNT), mail_prior)
        with self.assertRaises(ProviderError):
            self.manager.publish(
                ACCOUNT, expected_revision=1, expected_epoch=1, credentials=self.credentials()
            )

    def test_scope_alias_tenant_and_secret_validation(self):
        cases = (
            {"scopes": sorted(p.SCOPES | {"Mail.Read"})},
            {"scopes": sorted(p.SCOPES | {"Mail.ReadBasic.Shared"})},
            {"scopes": sorted(p.SCOPES | {"Mail.ReadWrite"})},
            {"scopes": sorted(todo.SCOPES)},
            {"scopes": sorted(p.SCOPES - {"User.Read"})},
            {"subject": "mail@example.test"},
            {"tenant_id": "consumer"},
            {"calendar_ids": []},
            {"calendar_ids": ["default"]},
            {"calendar_ids": ["calendar"]},
            {"calendar_ids": [CALENDAR, CALENDAR]},
            {"calendar_ids": ["https://invalid.test/"]},
            {"calendar_ids": [f"Calendar_{i}" for i in range(21)]},
            {"expires_at": True},
            {"expires_at": None},
            {"access_token": "bad\nsecret"},
            {"refresh_token": "unapproved"},
        )
        for changes in cases:
            with self.subTest(changes=changes), self.assertRaises(ProviderError):
                self.publish(**changes)
        self.assertEqual(self.manager.revision(ACCOUNT), 0)
        self.assertEqual(self.epochs[p.NAMESPACE], 0)

    def test_personal_tenant_expiry_and_owner_epoch_never_rebind(self):
        self.publish(tenant_id=p.PERSONAL_TENANT)
        self.assertEqual(self.manager.load(ACCOUNT).tenant_id, p.PERSONAL_TENANT)
        self.now = NOW + 601
        self.assertIsNone(self.manager.load(ACCOUNT))
        self.assertEqual(self.manager.status(ACCOUNT)["reason"], "expired")
        self.now = NOW
        self.epochs[p.NAMESPACE] += 1
        self.assertIsNone(self.manager.load(ACCOUNT))
        self.assertEqual(self.manager.status(ACCOUNT)["reason"], "owner-epoch-changed")


if __name__ == "__main__":
    unittest.main()
