"""Independent encrypted exact Slides presentation/page lifecycle."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from cryptography.fernet import Fernet
from imperium.pilot import google_slides_provider as p, google_tasks_provider as tasks
from imperium.pilot.contracts import ProviderError
from imperium.pilot.google_slides_connection import GoogleSlidesConnectionStore
from imperium.pilot.google_tasks_connection import GoogleTasksConnectionStore
from test_pilot_google_slides_provider import ACCOUNT, SUBJECT, PRESENTATION, OTHER, PAGE, SECOND, TOKEN, NOW


class SlidesConnectionTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.now = NOW
        self.key = Fernet.generate_key()
        self.epochs = {p.NAMESPACE: 0, tasks.NAMESPACE: 0}
        self.manager = self.open_manager()
        self.peer = GoogleTasksConnectionStore(
            self.root / "tasks", Fernet.generate_key(), **self.hooks(tasks.NAMESPACE)
        )

    def hooks(self, namespace):
        def epoch(account):
            return self.epochs[namespace] if account == ACCOUNT else None

        def change(actual, account, prior, revision, event):
            if actual != namespace or account != ACCOUNT or prior != self.epochs[namespace]:
                return None
            self.epochs[namespace] += 1
            return self.epochs[namespace]

        return {"current_epoch": epoch, "on_change": change, "clock": lambda: self.now}

    def open_manager(self, key=None):
        return GoogleSlidesConnectionStore(
            self.root / "slides", self.key if key is None else key, **self.hooks(p.NAMESPACE)
        )

    def credentials(self, **changes):
        return {
            "subject": SUBJECT,
            "scopes": sorted(p.SCOPES),
            "presentations": [
                {"presentation_id": PRESENTATION, "page_ids": [PAGE]},
                {"presentation_id": OTHER, "page_ids": []},
            ],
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

    def test_exact_page_pair_protected_roundtrip_and_independent_peer_revoke(self):
        self.peer.publish(
            ACCOUNT,
            expected_revision=0,
            expected_epoch=0,
            credentials={
                "subject": SUBJECT,
                "scopes": sorted(tasks.SCOPES),
                "tasklist_ids": ["PeerTaskList"],
                "access_token": "synthetic-peer-tasks-token",
                "expires_at": NOW + 600,
            },
        )
        prior = self.peer.load(ACCOUNT)
        self.assertEqual(self.publish(), 1)
        grant = self.open_manager().load(ACCOUNT)
        self.assertEqual(
            (grant.subject, grant.revision, grant.account_epoch, grant.scopes), (SUBJECT, 1, 1, p.SCOPES)
        )
        self.assertEqual(
            p.admitted_presentations(grant.presentations),
            {PRESENTATION: frozenset({PAGE}), OTHER: frozenset()},
        )
        self.assertNotIn(TOKEN, repr(grant))
        for private in (TOKEN, SUBJECT, PRESENTATION, OTHER, PAGE):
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
        # Page IDs are presentation-local; same opaque ID may legally be in
        # two separately admitted decks and never grants an unpinned pair.
        self.assertEqual(
            self.publish(
                presentations=[
                    {"presentation_id": PRESENTATION, "page_ids": [PAGE]},
                    {"presentation_id": OTHER, "page_ids": [PAGE, SECOND]},
                ]
            ),
            3,
        )

    def test_broad_scope_bad_ids_and_excessive_admissions_refused(self):
        for changes in (
            {"scopes": sorted(p.SCOPES | {"https://www.googleapis.com/auth/presentations"})},
            {"scopes": sorted(p.SCOPES | {"https://www.googleapis.com/auth/drive.readonly"})},
            {"scopes": sorted(tasks.SCOPES)},
            {"subject": "email@example.test"},
            {"presentations": []},
            {"presentations": [{"presentation_id": "https://example.invalid", "page_ids": [PAGE]}]},
            {"presentations": [{"presentation_id": PRESENTATION, "page_ids": ["slide/notes"]}]},
            {"presentations": [{"presentation_id": PRESENTATION, "page_ids": [PAGE, PAGE]}]},
            {
                "presentations": [
                    {"presentation_id": PRESENTATION, "page_ids": [PAGE]},
                    {"presentation_id": PRESENTATION, "page_ids": []},
                ]
            },
            {
                "presentations": [
                    {"presentation_id": PRESENTATION, "page_ids": [f"page:{i:03d}" for i in range(21)]}
                ]
            },
            {
                "presentations": [
                    {"presentation_id": f"Deck_{j}", "page_ids": [f"page:{i:03d}" for i in range(20)]}
                    for j in range(6)
                ]
            },
            {"access_token": "invalid\ntoken"},
            {"expires_at": NOW},
            {"expires_at": float("inf")},
            {"refresh_token": "synthetic"},
        ):
            with self.subTest(changes=changes.keys()), self.assertRaises(ProviderError):
                self.publish(**changes)
            self.assertEqual(self.manager.revision(ACCOUNT), 0)
            self.assertIsNone(self.manager.load(ACCOUNT))

    def test_expiry_and_epoch_change_cannot_revive(self):
        self.publish()
        self.now = NOW + 600
        self.assertIsNone(self.manager.load(ACCOUNT))
        self.assertEqual(self.manager.revision(ACCOUNT), 1)
        self.assertFalse(self.manager.status(ACCOUNT)["connected"])
        self.epochs[p.NAMESPACE] += 1
        self.assertIsNone(self.manager.load(ACCOUNT))
