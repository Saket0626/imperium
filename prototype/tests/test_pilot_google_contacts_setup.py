"""Owner-local admission review and exact metadata proof; no real OAuth or provider."""

from contextlib import closing, contextmanager
from dataclasses import replace
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from cryptography.fernet import Fernet

from imperium.pilot import google_contacts_provider as p, google_contacts_setup as setup
from imperium.pilot.google_contacts_connection import GoogleContactsConnectionStore
from imperium.pilot.google_sheets_oauth import TokenCandidate
from imperium.pilot.contracts import ProviderError
from imperium.pilot.supervision import RuntimeLock
from test_pilot_google_contacts_provider import (
    ACCOUNT,
    SUBJECT,
    RESOURCE,
    PIN,
    TOKEN,
    NOW,
    PATH,
    record,
    provider,
    verified_identity,
    FixtureServer,
    LocalOnlySession,
)


EMAIL = "owner@example.test"
CONTACTS = (p.ContactBinding(RESOURCE, PIN),)


def metadata(**changes):
    return {
        key: value for key, value in record().items() if key in {"resourceName", "metadata", "etag"}
    } | changes


def verify_responses():
    return [verified_identity(email=EMAIL), provider(PATH, metadata()), verified_identity(email=EMAIL)]


class Journal:
    """Disposable exact journal contract, independent of registry admission."""

    def __init__(self, root):
        self.path = root / "pilot.sqlite3"
        self.admission, self.owner = 4, 7
        self.eligible = True
        self.now = NOW
        with self.read_db() as db:
            db.execute(
                "CREATE TABLE external_read_connections(namespace,account_id,revision,epoch,event,PRIMARY KEY(namespace,account_id))"
            )

    @contextmanager
    def read_db(self):
        with closing(sqlite3.connect(self.path)) as db:
            db.row_factory = sqlite3.Row
            with db:
                yield db

    def account(self, owner):
        if owner != ACCOUNT:
            raise ValueError()
        return {"enabled": self.eligible, "provisioned": True, "sms_provider": "fixture", "epoch": self.owner}

    def read_admission_epoch(self, namespace, account):
        return self.admission if namespace == p.NAMESPACE and account == ACCOUNT and self.eligible else None

    def read_connection_current(self, namespace, account, revision, epoch):
        if self.read_admission_epoch(namespace, account) != epoch:
            return False
        with self.read_db() as db:
            return (
                db.execute(
                    "SELECT 1 FROM external_read_connections WHERE namespace=? AND account_id=? AND revision=? AND epoch=? AND event='connected'",
                    (namespace, account, revision, epoch),
                ).fetchone()
                is not None
            )

    def change(self, namespace, account, prior, revision, event):
        if self.read_admission_epoch(namespace, account) != prior:
            return None
        self.admission += 1
        self.owner += 1
        with self.read_db() as db:
            db.execute(
                "INSERT OR REPLACE INTO external_read_connections VALUES(?,?,?,?,?)",
                (namespace, account, revision, self.admission, event),
            )
        return self.admission

    def clock(self):
        return self.now


class SetupTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.journal = Journal(self.root)
        self.manager = GoogleContactsConnectionStore(
            self.root / "google-contacts",
            Fernet.generate_key(),
            current_epoch=lambda account: self.journal.read_admission_epoch(p.NAMESPACE, account),
            on_change=self.journal.change,
            clock=self.journal.clock,
        )
        self.events = []
        self.candidate = TokenCandidate(TOKEN, p.SCOPES, NOW + 300)

    def initial(self, review):
        self.events.append(("initial", review))
        return True

    def acquire(self, review):
        self.events.append(("consent", review))
        return self.candidate

    def confirmed(self, review):
        self.events.append(("admission", review))
        return True

    @contextmanager
    def fixture(self, responses):
        server = FixtureServer(responses)
        server.thread.start()
        try:
            with LocalOnlySession(server) as session:
                yield session, server
            self.assertEqual(server.responses, [])
            self.assertFalse(server.unexpected)
            for call in server.calls:
                if call["path"] == PATH:
                    self.assertEqual(
                        call["params"], {"personFields": ["metadata"], "sources": [p.SOURCE_TYPE]}
                    )
        finally:
            server.close()

    def run_setup(self, session, **changes):
        return setup.setup_owner_contacts(
            self.journal,
            self.manager,
            ACCOUNT,
            CONTACTS,
            EMAIL,
            **(
                {
                    "session": session,
                    "confirm_initial": self.initial,
                    "acquire_candidate": self.acquire,
                    "confirm_admission": self.confirmed,
                }
                | changes
            ),
        )

    def test_metadata_review_reverify_and_protected_publish(self):
        with self.fixture(verify_responses() * 2) as (session, server):
            result = self.run_setup(session)
            self.assertEqual(len(server.calls), 6)
            self.assertEqual([event for event, _ in self.events], ["initial", "consent", "admission"])
            initial = self.events[0][1]
            admission = self.events[-1][1]
            self.assertEqual(initial.contacts, CONTACTS)
            self.assertEqual(set(initial.scopes), p.SCOPES)
            self.assertEqual(admission.verified_subject, SUBJECT)
            self.assertEqual(admission.contacts, CONTACTS)
            self.assertEqual(
                result,
                {
                    "connected": True,
                    "revision": 1,
                    "contact_count": 1,
                    "expires_at": NOW + 300,
                    "identity_and_contact_metadata_verified": True,
                    "provider_contact_fields_read_verified": False,
                    "recipient_authorized": False,
                },
            )
            self.assertEqual(self.manager.load(ACCOUNT).contacts, CONTACTS)
            self.assertNotIn(TOKEN, repr(self.events))
            self.assertNotIn(TOKEN, repr(result))

    def test_initial_cancel_bad_scope_held_lock_and_replacement_block_consent(self):
        with self.fixture([]) as (session, _):
            with self.assertRaisesRegex(ProviderError, "setup-cancelled$"):
                self.run_setup(session, confirm_initial=lambda _: False)
            self.assertEqual(self.events, [])
            lock = RuntimeLock(self.root / "runtime/worker.lock")
            self.assertTrue(lock.claim())
            try:
                with self.assertRaisesRegex(ProviderError, "worker-active$"):
                    self.run_setup(session)
                self.assertEqual(self.events, [])
            finally:
                lock.close()
            self.candidate = replace(
                self.candidate, scopes=p.SCOPES | {"https://www.googleapis.com/auth/contacts"}
            )
            with self.assertRaisesRegex(ProviderError, "token-unavailable$"):
                self.run_setup(session)
            self.assertEqual(self.manager.revision(ACCOUNT), 0)
            self.manager.publish(
                ACCOUNT,
                expected_revision=0,
                expected_epoch=self.journal.admission,
                credentials={
                    "subject": SUBJECT,
                    "scopes": sorted(p.SCOPES),
                    "contacts": [{"resource_name": RESOURCE, "source_id": PIN}],
                    "access_token": TOKEN,
                    "expires_at": NOW + 300,
                },
            )
            self.events.clear()
            with self.assertRaisesRegex(ProviderError, "replacement-required$"):
                self.run_setup(session)
            self.assertEqual(self.events, [])

    def test_decline_expiry_route_change_or_source_change_after_review_never_publish(self):
        with self.fixture(verify_responses()) as (session, _):
            with self.assertRaisesRegex(ProviderError, "cancelled-after-consent$"):
                self.run_setup(session, confirm_admission=lambda _: False)
        with self.fixture(verify_responses()) as (session, _):

            def route_changed(_):
                self.journal.owner += 1
                return True

            with self.assertRaisesRegex(ProviderError, "connection-changed$"):
                self.run_setup(session, confirm_admission=route_changed)
        with self.fixture(verify_responses()) as (session, _):

            def expires(_):
                self.journal.now += 301
                return True

            with self.assertRaisesRegex(ProviderError, "connection-changed$"):
                self.run_setup(session, confirm_admission=expires)
        self.journal.now = NOW
        changed = verify_responses() + [
            verified_identity(email=EMAIL),
            provider(PATH, metadata(metadata={"sources": [{"type": "CONTACT", "id": "new-source"}]})),
        ]
        with self.fixture(changed) as (session, _):
            with self.assertRaisesRegex(ProviderError, "source-mismatch$"):
                self.run_setup(session)
        self.assertEqual(self.manager.revision(ACCOUNT), 0)

    def test_wrong_identity_and_unrequested_content_fail_closed_before_review(self):
        for responses, code in (
            ([verified_identity(email="wrong@example.test")], "setup-identity-mismatch$"),
            ([verified_identity(email=EMAIL), provider(PATH, record())], "result-mismatch$"),
        ):
            with self.fixture(responses) as (session, _):
                with self.assertRaisesRegex(ProviderError, code):
                    self.run_setup(session)
        self.assertEqual(self.manager.revision(ACCOUNT), 0)
        self.assertNotIn("admission", [event for event, _ in self.events])


if __name__ == "__main__":
    unittest.main()
