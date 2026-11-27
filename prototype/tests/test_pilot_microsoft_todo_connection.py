"""Encrypted Microsoft read-grant attestation, expiry and real HTTP revoke fence."""

from contextlib import closing
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from cryptography.fernet import Fernet

from imperium.pilot import microsoft_todo_provider as todo
from imperium.pilot.contracts import ProviderError
from imperium.pilot.microsoft_todo_connection import MicrosoftTodoConnectionStore
import test_pilot_microsoft_todo_provider as fixture


class MicrosoftTodoConnectionTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)
        self.key = Fernet.generate_key()
        self.epoch = 4
        self.now = fixture.NOW
        self.pending = False
        self.events = []
        self.creds = {
            "subject": fixture.SUBJECT.upper(),
            "tenant_id": fixture.TENANT.upper(),
            "scopes": [todo.TASKS_READ, todo.USER_READ],
            "lists": [
                {"id": fixture.LIST_A, "display_name": "Work"},
                {"id": fixture.LIST_B, "display_name": "Home"},
            ],
            "access_token": fixture.TOKEN,
            "expires_at": self.now + 1000,
        }
        self.manager = self.make()

    def make(self):
        return MicrosoftTodoConnectionStore(
            self.directory,
            self.key,
            current_epoch=lambda account: self.epoch if account == fixture.ACCOUNT else None,
            on_change=self.change,
            clock=lambda: self.now,
        )

    def change(self, namespace, account, expected_epoch, revision, event):
        self.assertEqual((namespace, account, expected_epoch), (todo.NAMESPACE, fixture.ACCOUNT, self.epoch))
        if self.pending:
            raise ValueError("fixture-publication-fault")
        self.epoch += 1
        self.events.append((namespace, account, revision, event))
        return self.epoch

    def publish(self):
        return self.manager.publish(
            fixture.ACCOUNT, expected_revision=0, expected_epoch=self.epoch, credentials=self.creds
        )

    def test_encrypted_attestation_canonical_guid_and_private_status(self):
        self.assertEqual(self.publish(), 1)
        grant = self.manager.load(fixture.ACCOUNT)
        self.assertEqual(grant.subject, fixture.SUBJECT)
        self.assertEqual(grant.tenant_id, fixture.TENANT)
        self.assertEqual(grant.account_epoch, 5)
        self.assertEqual(
            grant.lists,
            (todo.TodoListBinding(fixture.LIST_A, "Work"), todo.TodoListBinding(fixture.LIST_B, "Home")),
        )
        self.assertEqual(self.make().load(fixture.ACCOUNT), grant)
        self.assertEqual(grant.access_token, fixture.TOKEN)
        self.assertNotIn(fixture.TOKEN, repr(grant))
        status = self.manager.status(fixture.ACCOUNT)
        self.assertTrue(status["connected"])
        for value in (fixture.TOKEN, fixture.SUBJECT, fixture.TENANT, fixture.LIST_A, "Work"):
            self.assertNotIn(value, repr(status))
            self.assertNotIn(value.encode(), self.manager.path.read_bytes())

    def test_reject_broad_or_application_scopes_wrong_ids_and_unbounded_access(self):
        cases = [
            {"subject": "mutable@example.test"},
            {"tenant_id": "common"},
            {"tenant_id": "00000000-0000-0000-0000-000000000000"},
            {"scopes": [todo.USER_READ]},
            {"scopes": [todo.USER_READ, "Tasks.ReadWrite"]},
            {"scopes": [todo.USER_READ, "Tasks.Read.All"]},
            {"scopes": [todo.USER_READ, todo.TASKS_READ, "offline_access"]},
            {"lists": []},
            {"lists": [{"id": "../bad", "display_name": "Work"}]},
            {
                "lists": [
                    {"id": fixture.LIST_A, "display_name": "Work"},
                    {"id": fixture.LIST_A, "display_name": "Duplicate"},
                ]
            },
            {"access_token": "not valid Bearer"},
            {"expires_at": None},
            {"refresh_token": "forbidden"},
            {"origin": "https://example.test"},
        ]
        for update in cases:
            with (
                self.subTest(field=next(iter(update))),
                self.assertRaisesRegex(ProviderError, "read-grant-credential-invalid"),
            ):
                self.manager.publish(
                    fixture.ACCOUNT,
                    expected_revision=0,
                    expected_epoch=self.epoch,
                    credentials=self.creds | update,
                )
        with self.assertRaisesRegex(ProviderError, "read-grant-expired"):
            self.manager.publish(
                fixture.ACCOUNT,
                expected_revision=0,
                expected_epoch=self.epoch,
                credentials=self.creds | {"expires_at": self.now},
            )
        self.assertEqual(self.events, [])
        self.assertIsNone(self.manager.load(fixture.ACCOUNT))

    def test_duplicate_display_names_admitted_only_by_distinct_id(self):
        self.creds["lists"][1]["display_name"] = "work"
        self.publish()
        grant = self.manager.load(fixture.ACCOUNT)
        with self.assertRaisesRegex(ProviderError, "name-ambiguous"):
            todo.resolve_list(grant, "name", "Work")
        self.assertEqual(todo.resolve_list(grant, "id", fixture.LIST_B).list_id, fixture.LIST_B)

    def test_pending_and_revoked_payload_never_available_and_expiry_fenced(self):
        self.pending = True
        with self.assertRaisesRegex(ProviderError, "publication-pending"):
            self.publish()
        self.assertIsNone(self.manager.load(fixture.ACCOUNT))
        self.pending = False
        reopened = self.make()
        self.assertEqual(reopened.recover(fixture.ACCOUNT), 1)
        self.now = self.creds["expires_at"]
        self.assertIsNone(reopened.load(fixture.ACCOUNT))
        self.assertEqual(reopened.status(fixture.ACCOUNT)["reason"], "expired")
        self.now = fixture.NOW
        self.assertEqual(reopened.revoke(fixture.ACCOUNT, expected_revision=1, expected_epoch=5), 2)
        self.assertIsNone(reopened.load(fixture.ACCOUNT))
        with closing(sqlite3.connect(self.manager.path)) as db:
            self.assertEqual(
                db.execute("SELECT state,payload FROM read_grants").fetchone(), ("revoked", None)
            )

    def test_actual_loopback_task_read_revoked_inside_handler_does_not_publish(self):
        self.publish()
        grant = self.manager.load(fixture.ACCOUNT)

        def revoke():
            self.manager.revoke(
                fixture.ACCOUNT, expected_revision=grant.revision, expected_epoch=grant.account_epoch
            )

        server = fixture.FixtureServer(
            fixture.identity() + [fixture.list_row(), fixture.page([fixture.item()], hook=revoke)]
        )
        self.addCleanup(server.close)
        session = fixture.LocalOnlySession(server)
        self.addCleanup(session.close)
        connector = todo.MicrosoftTodoConnector(
            fixture.ACCOUNT,
            grant.subject,
            grant.tenant_id,
            grant.revision,
            grant.account_epoch,
            self.manager.load,
            session=session,
            clock=lambda: self.now,
        )
        self.addCleanup(connector.close)
        with self.assertRaisesRegex(ProviderError, "connection-changed"):
            connector.execute(todo.TASKS_LIST, fixture.ARGS, "fixture-op", lambda: True)
        self.assertIsNone(self.manager.load(fixture.ACCOUNT))
        self.assertEqual(
            [call["path"] for call in server.calls],
            [fixture.ME_PATH, fixture.ORG_PATH, fixture.LIST_A_PATH, fixture.TASK_PATH],
        )
        self.assertFalse(server.unexpected)
        self.assertEqual(server.responses, [])


if __name__ == "__main__":
    unittest.main()
