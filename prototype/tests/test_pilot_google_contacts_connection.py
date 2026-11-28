"""Contacts-specific encrypted grant and namespace tests; no provider calls."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from cryptography.fernet import Fernet

from imperium.pilot import google_contacts_provider as p, google_workspace_provider as ws
from imperium.pilot.google_contacts_connection import GoogleContactsConnectionStore
from imperium.pilot.google_workspace_connection import WorkspaceConnectionStore
from imperium.pilot.contracts import ProviderError
from test_pilot_google_contacts_provider import ACCOUNT, SUBJECT, RESOURCE, OTHER, PIN, TOKEN, NOW


class ConnectionTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.epochs = {p.NAMESPACE: 0, ws.NAMESPACE: 0}
        self.key = Fernet.generate_key()
        self.now = NOW
        self.contacts = self.open_contacts()
        self.peer = WorkspaceConnectionStore(
            self.root / "workspace", Fernet.generate_key(), **self.hooks(ws.NAMESPACE)
        )

    def hooks(self, namespace):
        def epoch(owner):
            return self.epochs[namespace] if owner == ACCOUNT else None

        def change(actual_namespace, owner, prior, revision, event):
            if actual_namespace != namespace or owner != ACCOUNT or prior != self.epochs[namespace]:
                return None
            self.epochs[namespace] += 1
            return self.epochs[namespace]

        return {"current_epoch": epoch, "on_change": change, "clock": lambda: self.now}

    def open_contacts(self, key=None):
        return GoogleContactsConnectionStore(
            self.root / "contacts", self.key if key is None else key, **self.hooks(p.NAMESPACE)
        )

    def credentials(self, **changes):
        return {
            "subject": SUBJECT,
            "scopes": sorted(p.SCOPES),
            "contacts": [{"resource_name": RESOURCE, "source_id": PIN}],
            "access_token": TOKEN,
            "expires_at": NOW + 600,
        } | changes

    def publish(self, **changes):
        return self.contacts.publish(
            ACCOUNT,
            expected_revision=self.contacts.revision(ACCOUNT),
            expected_epoch=self.epochs[p.NAMESPACE],
            credentials=self.credentials(**changes),
        )

    def test_independent_protected_grant_and_revoke(self):
        self.assertEqual(
            self.peer.publish(
                ACCOUNT,
                expected_revision=0,
                expected_epoch=0,
                credentials={
                    "subject": SUBJECT,
                    "scopes": sorted(ws.SCOPES),
                    "access_token": "synthetic-workspace-independent",
                    "expires_at": NOW + 3600,
                },
            ),
            1,
        )
        prior = self.peer.load(ACCOUNT)
        self.assertEqual(self.publish(), 1)
        grant = self.open_contacts().load(ACCOUNT)
        self.assertEqual(
            (grant.namespace, grant.subject, grant.revision, grant.account_epoch, grant.contacts),
            (p.NAMESPACE, SUBJECT, 1, 1, (p.ContactBinding(RESOURCE, PIN),)),
        )
        self.assertEqual(grant.access_token, TOKEN)
        self.assertNotIn(TOKEN, repr(grant))
        self.assertEqual(self.peer.load(ACCOUNT), prior)
        status = self.contacts.status(ACCOUNT)
        self.assertTrue(status["connected"])
        for secret in (TOKEN, SUBJECT, RESOURCE, PIN):
            self.assertNotIn(secret, repr(status))
            self.assertNotIn(secret.encode(), self.contacts.path.read_bytes())
        self.assertFalse(self.open_contacts(Fernet.generate_key()).status(ACCOUNT)["connected"])
        self.assertEqual(self.contacts.revoke(ACCOUNT, expected_revision=1, expected_epoch=1), 2)
        self.assertIsNone(self.contacts.load(ACCOUNT))
        self.assertEqual(self.peer.load(ACCOUNT), prior)
        self.assertEqual(self.epochs[ws.NAMESPACE], 1)
        with self.assertRaises(ProviderError):
            self.contacts.publish(
                ACCOUNT, expected_revision=1, expected_epoch=1, credentials=self.credentials()
            )
        self.assertEqual(self.contacts.status(ACCOUNT)["reason"], "revoked")

    def test_invalid_admission_cannot_publish(self):
        for changes in (
            {"scopes": sorted(p.SCOPES | {"https://www.googleapis.com/auth/contacts"})},
            {"scopes": sorted(p.SCOPES | {ws.DOCS_READ_SCOPE})},
            {"scopes": sorted(p.SCOPES - {p.CONTACTS_READ_SCOPE})},
            {"contacts": []},
            {"contacts": [{"resource_name": "people/me", "source_id": PIN}]},
            {
                "contacts": [
                    {"resource_name": RESOURCE, "source_id": PIN},
                    {"resource_name": OTHER, "source_id": PIN},
                ]
            },
            {
                "contacts": [
                    {"resource_name": RESOURCE, "source_id": PIN},
                    {"resource_name": RESOURCE, "source_id": "other"},
                ]
            },
            {"contacts": [{"resource_name": RESOURCE, "source_id": "https://invalid.test/"}]},
            {"contacts": [{"resource_name": RESOURCE, "source_id": PIN, "email": "private@example.test"}]},
            {"refresh_token": "not-admitted"},
            {"expires_at": None},
            {"expires_at": True},
            {"access_token": "\r\ninvalid"},
        ):
            with self.subTest(changes=changes), self.assertRaises(ProviderError):
                self.publish(**changes)
        self.assertEqual(self.contacts.revision(ACCOUNT), 0)
        self.assertEqual(self.epochs[p.NAMESPACE], 0)

    def test_expiry_and_epoch_change_never_rebind(self):
        self.publish()
        self.now = NOW + 601
        self.assertIsNone(self.contacts.load(ACCOUNT))
        self.assertEqual(self.contacts.status(ACCOUNT)["reason"], "expired")
        self.now = NOW
        self.epochs[p.NAMESPACE] += 1
        self.assertIsNone(self.contacts.load(ACCOUNT))
        self.assertEqual(self.contacts.status(ACCOUNT)["reason"], "owner-epoch-changed")


if __name__ == "__main__":
    unittest.main()
