"""Protected independent OneNote grant, exact notebook/section pins and CAS."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from cryptography.fernet import Fernet
from imperium.pilot import microsoft_onenote_provider as p, microsoft_todo_provider as todo
from imperium.pilot.microsoft_onenote_connection import OneNoteConnectionStore
from imperium.pilot.microsoft_todo_connection import MicrosoftTodoConnectionStore
from imperium.pilot.contracts import ProviderError
from test_pilot_microsoft_onenote_provider import (
    ACCOUNT,
    SUBJECT,
    TENANT,
    TOKEN,
    NOTEBOOK,
    SECOND_NOTEBOOK,
    SECTION,
    SECOND_SECTION,
    NOW,
)


class OneNoteConnectionTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.key = Fernet.generate_key()
        self.now = NOW
        self.epochs = {p.NAMESPACE: 0, todo.NAMESPACE: 0}
        self.manager = self.open_manager()
        self.peer = MicrosoftTodoConnectionStore(
            self.root / "todo", Fernet.generate_key(), **self.hooks(todo.NAMESPACE)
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
        return OneNoteConnectionStore(
            self.root / "onenote", self.key if key is None else key, **self.hooks(p.NAMESPACE)
        )

    def credentials(self, **changes):
        return {
            "subject": SUBJECT,
            "tenant_id": TENANT,
            "scopes": sorted(p.SCOPES),
            "notebooks": [NOTEBOOK],
            "sections": [{"notebook_id": NOTEBOOK, "section_id": SECTION}],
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

    def test_roundtrip_peer_survives_and_revoked_grant_not_rebound(self):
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
        self.assertEqual(
            self.publish(
                notebooks=[SECOND_NOTEBOOK, NOTEBOOK],
                sections=[
                    {"notebook_id": SECOND_NOTEBOOK, "section_id": SECOND_SECTION},
                    {"notebook_id": NOTEBOOK, "section_id": SECTION},
                ],
            ),
            1,
        )
        grant = self.open_manager().load(ACCOUNT)
        self.assertEqual(
            (grant.namespace, grant.subject, grant.tenant_id, grant.revision, grant.account_epoch),
            (p.NAMESPACE, SUBJECT, TENANT, 1, 1),
        )
        self.assertEqual(grant.notebooks, (NOTEBOOK, SECOND_NOTEBOOK))
        self.assertEqual(
            grant.sections,
            (p.SectionBinding(NOTEBOOK, SECTION), p.SectionBinding(SECOND_NOTEBOOK, SECOND_SECTION)),
        )
        self.assertEqual(grant.scopes, p.SCOPES)
        self.assertEqual(grant.access_token, TOKEN)
        self.assertNotIn(TOKEN, repr(grant))
        for private in (TOKEN, SUBJECT, TENANT, NOTEBOOK, SECOND_NOTEBOOK, SECTION, SECOND_SECTION):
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

    def test_no_broad_or_write_scope_arbitrary_target_or_raw_names(self):
        for changes in (
            {"scopes": sorted(p.SCOPES | {"Notes.Read.All"})},
            {"scopes": sorted(p.SCOPES | {"Notes.Create"})},
            {"scopes": sorted(p.SCOPES | {"Notes.ReadWrite"})},
            {"scopes": sorted(todo.SCOPES)},
            {"scopes": sorted(p.SCOPES - {"User.Read"})},
            {"subject": "mail@example.test"},
            {"tenant_id": "consumer"},
            {"notebooks": []},
            {"notebooks": [NOTEBOOK, NOTEBOOK]},
            {"notebooks": ["root"]},
            {"notebooks": ["https://example.test"]},
            {"sections": [{"notebook_id": SECOND_NOTEBOOK, "section_id": SECTION}]},
            {"sections": [{"notebook_id": NOTEBOOK, "section_id": "pages"}]},
            {"sections": [{"notebook_id": NOTEBOOK, "section_id": SECTION, "name": "private"}]},
            {"sections": [{"notebook_id": NOTEBOOK, "section_id": SECTION}] * 2},
            {"sections": [{"notebook_id": NOTEBOOK, "section_id": "Section" + str(i)} for i in range(21)]},
            {"expires_at": True},
            {"access_token": "bad\\nsecret"},
            {"refresh_token": "not allowed"},
        ):
            with self.subTest(changes=changes), self.assertRaises(ProviderError):
                self.publish(**changes)
        self.assertEqual(self.manager.revision(ACCOUNT), 0)
        self.assertEqual(self.epochs[p.NAMESPACE], 0)

    def test_notebook_only_personal_expiry_and_owner_epoch(self):
        self.publish(tenant_id=p.PERSONAL_TENANT, sections=[])
        self.assertEqual(self.manager.load(ACCOUNT).tenant_id, p.PERSONAL_TENANT)
        self.assertEqual(self.manager.load(ACCOUNT).sections, ())
        self.now = NOW + 601
        self.assertIsNone(self.manager.load(ACCOUNT))
        self.assertEqual(self.manager.status(ACCOUNT)["reason"], "expired")
        self.now = NOW
        self.epochs[p.NAMESPACE] += 1
        self.assertIsNone(self.manager.load(ACCOUNT))
        self.assertEqual(self.manager.status(ACCOUNT)["reason"], "owner-epoch-changed")
