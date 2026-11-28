"""Protected independent Trello grant, exact notebook/section pins and CAS."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from cryptography.fernet import Fernet
from imperium.pilot import trello_provider as p, microsoft_todo_provider as todo
from imperium.pilot.trello_connection import TrelloConnectionStore
from imperium.pilot.microsoft_todo_connection import MicrosoftTodoConnectionStore
from imperium.pilot.contracts import ProviderError
from test_pilot_trello_provider import (
    ACCOUNT,
    SUBJECT,
    WORKSPACE,
    TOKEN,
    BOARD,
    SECOND_BOARD,
    CARD,
    SECOND_CARD,
    LIST,
    OTHER,
    NOW,
)


class TrelloConnectionTests(unittest.TestCase):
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
        return TrelloConnectionStore(
            self.root / "trello", self.key if key is None else key, **self.hooks(p.NAMESPACE)
        )

    def credentials(self, **changes):
        return {
            "subject": SUBJECT,
            "workspace_id": WORKSPACE,
            "scopes": sorted(p.SCOPES),
            "boards": [BOARD],
            "cards": [{"board_id": BOARD, "card_id": CARD, "list_id": LIST}],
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

    def test_protected_scope_peer_revoke_and_stale_cas(self):
        # Peer subject/tenant are Microsoft GUIDs, not Trello Mongo IDs.
        from test_pilot_microsoft_todo_provider import SUBJECT as PEER_SUBJECT, TENANT as PEER_TENANT

        self.peer.publish(
            ACCOUNT,
            expected_revision=0,
            expected_epoch=0,
            credentials={
                "subject": PEER_SUBJECT,
                "tenant_id": PEER_TENANT,
                "scopes": sorted(todo.SCOPES),
                "lists": [{"id": "AAMkPeerList=", "display_name": "Peer list"}],
                "access_token": "synthetic-todo-peer-token",
                "expires_at": NOW + 3600,
            },
        )
        prior = self.peer.load(ACCOUNT)
        self.assertEqual(
            self.publish(
                boards=[SECOND_BOARD, BOARD],
                cards=[
                    {"board_id": SECOND_BOARD, "card_id": SECOND_CARD, "list_id": OTHER},
                    {"board_id": BOARD, "card_id": CARD, "list_id": LIST},
                ],
            ),
            1,
        )
        grant = self.open_manager().load(ACCOUNT)
        self.assertEqual(
            (grant.namespace, grant.subject, grant.workspace_id, grant.revision, grant.account_epoch),
            (p.NAMESPACE, SUBJECT, WORKSPACE, 1, 1),
        )
        self.assertEqual(grant.boards, (BOARD, SECOND_BOARD))
        self.assertEqual(
            grant.cards, (p.CardBinding(BOARD, CARD, LIST), p.CardBinding(SECOND_BOARD, SECOND_CARD, OTHER))
        )
        self.assertEqual(grant.scopes, p.SCOPES)
        self.assertEqual(grant.access_token, TOKEN)
        self.assertNotIn(TOKEN, repr(grant))
        for private in (TOKEN, SUBJECT, WORKSPACE, BOARD, SECOND_BOARD, CARD, SECOND_CARD, LIST):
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

    def test_reject_write_scope_alias_duplicate_target_and_raw_metadata(self):
        for changes in (
            {"scopes": sorted(p.SCOPES | {"write:board:trello"})},
            {"scopes": sorted(p.SCOPES | {"offline_access"})},
            {"scopes": ["read"]},
            {"scopes": sorted(p.SCOPES - {"read:member:trello"})},
            {"subject": "me"},
            {"workspace_id": "https://example.test"},
            {"boards": []},
            {"boards": [BOARD, BOARD]},
            {"boards": ["short123"]},
            {"cards": [{"board_id": SECOND_BOARD, "card_id": CARD, "list_id": LIST}]},
            {"cards": [{"board_id": BOARD, "card_id": "alias", "list_id": LIST}]},
            {"cards": [{"board_id": BOARD, "card_id": CARD, "list_id": LIST, "name": "private"}]},
            {"cards": [{"board_id": BOARD, "card_id": CARD, "list_id": LIST}] * 2},
            {"cards": [{"board_id": BOARD, "card_id": f"{i:024x}", "list_id": LIST} for i in range(21)]},
            {"expires_at": True},
            {"expires_at": NOW + p.MAX_ACCESS_SECONDS + 1},
            {"access_token": "bad\\nsecret"},
            {"refresh_token": "not allowed"},
        ):
            with self.subTest(changes=changes), self.assertRaises(ProviderError):
                self.publish(**changes)
        self.assertEqual(self.manager.revision(ACCOUNT), 0)
        self.assertEqual(self.epochs[p.NAMESPACE], 0)

    def test_board_only_expiry_epoch_cannot_rebind(self):
        self.publish(cards=[])
        self.assertEqual(self.manager.load(ACCOUNT).cards, ())
        self.now = NOW + 601
        self.assertIsNone(self.manager.load(ACCOUNT))
        self.assertEqual(self.manager.status(ACCOUNT)["reason"], "expired")
        self.now = NOW
        self.epochs[p.NAMESPACE] += 1
        self.assertIsNone(self.manager.load(ACCOUNT))
        self.assertEqual(self.manager.status(ACCOUNT)["reason"], "owner-epoch-changed")
