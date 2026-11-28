"""Independent encrypted Google Classroom course grant, CAS and peer isolation."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from cryptography.fernet import Fernet

from imperium.pilot import google_classroom_provider as p, google_contacts_provider as contacts
from imperium.pilot.google_classroom_connection import GoogleClassroomConnectionStore
from imperium.pilot.google_contacts_connection import GoogleContactsConnectionStore
from imperium.pilot.contracts import ProviderError
from test_pilot_google_classroom_provider import ACCOUNT, SUBJECT, TOKEN, COURSE, OTHER, NOW


class ClassroomConnectionTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.key = Fernet.generate_key()
        self.now = NOW
        self.epochs = {p.NAMESPACE: 0, contacts.NAMESPACE: 0}
        self.manager = self.open_manager()
        self.peer = GoogleContactsConnectionStore(
            self.root / "contacts", Fernet.generate_key(), **self.hooks(contacts.NAMESPACE)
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
        return GoogleClassroomConnectionStore(
            self.root / "classroom", self.key if key is None else key, **self.hooks(p.NAMESPACE)
        )

    def credentials(self, **changes):
        return {
            "subject": SUBJECT,
            "scopes": sorted(p.SCOPES),
            "course_ids": [COURSE],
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

    def test_encrypted_round_trip_peer_independence_and_stale_republish(self):
        self.peer.publish(
            ACCOUNT,
            expected_revision=0,
            expected_epoch=0,
            credentials={
                "subject": SUBJECT,
                "scopes": sorted(contacts.SCOPES),
                "contacts": [{"resource_name": "people/cPeer", "source_id": "peer-source"}],
                "access_token": "synthetic-peer-token",
                "expires_at": NOW + 3600,
            },
        )
        prior = self.peer.load(ACCOUNT)
        self.assertEqual(self.publish(course_ids=[OTHER, COURSE]), 1)
        grant = self.open_manager().load(ACCOUNT)
        self.assertEqual(
            (grant.namespace, grant.subject, grant.revision, grant.account_epoch, grant.course_ids),
            (p.NAMESPACE, SUBJECT, 1, 1, tuple(sorted([OTHER, COURSE]))),
        )
        self.assertEqual(grant.scopes, p.SCOPES)
        self.assertEqual(grant.access_token, TOKEN)
        self.assertNotIn(TOKEN, repr(grant))
        for private in (TOKEN, SUBJECT, COURSE, OTHER):
            self.assertNotIn(private, repr(self.manager.status(ACCOUNT)))
            self.assertNotIn(private.encode(), self.manager.path.read_bytes())
        self.assertFalse(self.open_manager(Fernet.generate_key()).status(ACCOUNT)["connected"])
        self.assertEqual(self.peer.load(ACCOUNT), prior)
        self.assertEqual(self.manager.revoke(ACCOUNT, expected_revision=1, expected_epoch=1), 2)
        self.assertIsNone(self.manager.load(ACCOUNT))
        self.assertEqual(self.peer.load(ACCOUNT), prior)
        with self.assertRaises(ProviderError):
            self.manager.publish(
                ACCOUNT, expected_revision=1, expected_epoch=1, credentials=self.credentials()
            )

    def test_credential_validation_rejects_alias_broad_scope_and_invalid_id(self):
        for changes in (
            {
                "scopes": sorted(
                    p.SCOPES | {"https://www.googleapis.com/auth/classroom.coursework.students.readonly"}
                )
            },
            {"scopes": sorted(p.SCOPES | {contacts.CONTACTS_READ_SCOPE})},
            {"scopes": sorted(p.SCOPES - {p.COURSEWORK_ME_READ_SCOPE})},
            {"course_ids": []},
            {"course_ids": ["d:alias"]},
            {"course_ids": ["p:alias"]},
            {"course_ids": ["0" + COURSE]},
            {"course_ids": [COURSE, COURSE]},
            {"course_ids": ["https://invalid.test/"]},
            {"course_ids": ["bad/id"]},
            {"course_ids": [str(i + 1000) for i in range(21)]},
            {"access_token": "bad\nsecret"},
            {"expires_at": True},
            {"expires_at": None},
            {"refresh_token": "unapproved"},
        ):
            with self.subTest(changes=changes), self.assertRaises(ProviderError):
                self.publish(**changes)
        self.assertEqual(self.manager.revision(ACCOUNT), 0)
        self.assertEqual(self.epochs[p.NAMESPACE], 0)

    def test_expiry_and_owner_epoch_never_rebind_existing_task_grant(self):
        self.publish()
        self.now = NOW + 601
        self.assertIsNone(self.manager.load(ACCOUNT))
        self.assertEqual(self.manager.status(ACCOUNT)["reason"], "expired")
        self.now = NOW
        self.epochs[p.NAMESPACE] += 1
        self.assertIsNone(self.manager.load(ACCOUNT))
        self.assertEqual(self.manager.status(ACCOUNT)["reason"], "owner-epoch-changed")


if __name__ == "__main__":
    unittest.main()
