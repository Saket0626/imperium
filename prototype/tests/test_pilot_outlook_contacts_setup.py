"""Signed synthetic Microsoft PKCE consent and exact immutable Contacts admission."""

from contextlib import contextmanager
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import patch
from urllib.parse import urlsplit
from cryptography.fernet import Fernet
from imperium.pilot import (
    outlook_contacts_provider as contacts,
    outlook_contacts_setup as setup,
    microsoft_todo_setup as shared,
    microsoft_todo_provider as todo,
    read_providers,
    store as store_module,
)
from imperium.pilot.contracts import ProviderError
from imperium.pilot.outlook_contacts_connection import OutlookContactsConnectionStore
from imperium.pilot.microsoft_todo_connection import MicrosoftTodoConnectionStore
from imperium.pilot.store import Store
from imperium.pilot.supervision import RuntimeLock
from test_pilot_microsoft_todo_setup import OAuthFixture, ACCOUNT
import test_pilot_microsoft_todo_provider as graph
import test_pilot_outlook_contacts_provider as cf

CLIENT = "a3a3a3a3-2345-8765-2345-abcdefabcdef"
PEER_CLIENT = "b3b3b3b3-2345-8765-2345-abcdefabcdef"
KEY_REF = "VANCE_OUTLOOK_CONTACTS_SETUP_FIXTURE_ENCRYPTION_KEY"
PEER_REF = "VANCE_MICROSOFT_TODO_SETUP_FIXTURE_ENCRYPTION_KEY"
SPEC = read_providers.ReadProvider(
    contacts.NAMESPACE,
    contacts.PROVIDER,
    "outlook_contacts",
    "outlook_contacts",
    "outlook_contacts_provider",
    "OutlookContactsConnector",
    "outlook_contacts_connection",
    "OutlookContactsConnectionStore",
    frozenset(contacts.CAPABILITIES),
    (("outlook-contacts", "Outlook Contacts"),),
    "Connected Outlook Contacts account",
    ("outlook contacts account",),
    "outlook-contacts",
    "microsoft_subject",
    (contacts.PROVIDER, contacts.NAMESPACE),
    ("outlook-contacts:%", "outlook-contacts-read:%"),
    "outlook_contacts_plan",
    ("subject", "tenant_id"),
    metadata_retention="transient-only",
)


class OutlookContactsSetupTests(unittest.TestCase):
    def setUp(self):
        if contacts.NAMESPACE not in read_providers.BY_NAMESPACE:
            self.enterContext(patch.dict(read_providers.BY_NAMESPACE, {contacts.NAMESPACE: SPEC}))
            self.enterContext(
                patch.dict(store_module._READ_PROVIDER_OPERATIONS, {contacts.NAMESPACE: SPEC.operations})
            )
            self.enterContext(
                patch.dict(store_module._READ_PROVIDER_NAMES, {contacts.NAMESPACE: contacts.PROVIDER})
            )
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)
        self.now = float(int(time.time()))
        self.monotonic_offset = 0
        self.store = Store(self.directory / "pilot.sqlite3", clock=lambda: self.now)
        self.store.register(ACCOUNT, "+15555550101", "+15555550202", "AC" + "a" * 32, "America/Chicago")
        self.store.set_provisioned(ACCOUNT, verified=True)
        with self.store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id=?", (ACCOUNT,))
        self.manager = OutlookContactsConnectionStore(
            self.directory / "outlook-contacts",
            Fernet.generate_key(),
            current_epoch=lambda owner: self.store.read_admission_epoch(contacts.NAMESPACE, owner),
            on_change=self.store.apply_external_read_connection_change,
            clock=lambda: self.now,
        )
        self.peer = MicrosoftTodoConnectionStore(
            self.directory / "microsoft-todo",
            Fernet.generate_key(),
            current_epoch=lambda owner: self.store.read_admission_epoch(todo.NAMESPACE, owner),
            on_change=self.store.apply_external_read_connection_change,
            clock=lambda: self.now,
        )

    @contextmanager
    def fixture(self, *, tenant=graph.TENANT, **kw):
        client = shared.PublicClient(CLIENT, tenant, "outlook-contacts")
        f = OAuthFixture(self, client=client, access_token=cf.TOKEN, **kw)
        seen = []
        original = f.session.request

        def check(method, url, **kwargs):
            path = urlsplit(url).path
            self.assertEqual(
                kwargs["headers"].get("Prefer"), contacts.IMMUTABLE_PREFERENCE if path == cf.PATH else None
            )
            seen.append(path)
            return original(method, url, **kwargs)

        try:
            with patch.object(f.session, "request", side_effect=check):
                yield f
        finally:
            f.close()
            self.assertFalse(f.failed)
            self.assertEqual(f.pending, [])
            self.assertFalse(any(path.startswith("/v1.0/me/contacts") and path != cf.PATH for path in seen))

    def pending(self, f, **kw):
        return setup.OutlookContactsSetup(
            self.store,
            self.manager,
            ACCOUNT,
            f.client,
            session=f.session,
            clock=lambda: self.now,
            monotonic=lambda: time.monotonic() + self.monotonic_offset,
            launch_browser=f.launch,
            **({"expected_subject": graph.SUBJECT} | kw),
        )

    def exact(self, f, row=None):
        f.pending.extend([*f.identity(), cf.result(row), *f.identity()])

    def peer_grant(self):
        self.peer.publish(
            ACCOUNT,
            expected_revision=0,
            expected_epoch=self.store.read_admission_epoch(todo.NAMESPACE, ACCOUNT),
            credentials={
                "subject": graph.SUBJECT,
                "tenant_id": graph.TENANT,
                "scopes": sorted(todo.SCOPES),
                "lists": [{"id": graph.LIST_A, "display_name": "Peer list"}],
                "access_token": graph.TOKEN,
                "expires_at": self.now + 3600,
            },
        )
        return self.peer.load(ACCOUNT)

    def config(self, tenant=graph.TENANT):
        return {
            "version": 1,
            "state_directory": str(self.directory),
            "outlook_contacts": {
                "enabled": True,
                "client_id": CLIENT,
                "tenant_id": tenant,
                "expected_subject": graph.SUBJECT,
                "encryption_key_env": KEY_REF,
                "metadata_retention": "transient-only",
                "operations": [contacts.CONTACT_GET],
            },
        }

    def test_actual_signed_loopback_and_exact_local_review_cas_peer_preserved(self):
        peer = self.peer_grant()
        with self.fixture(mode="bad-then-ok") as f, self.pending(f) as pending:
            f.pending.extend(f.identity())
            self.assertEqual(pending.start()["scopes"], sorted(contacts.SCOPES))
            self.assertEqual(f.callback_status, [400, 400, 400, 200])
            self.exact(f)
            review = pending.prepare([cf.CONTACT])
            self.assertEqual(review["contacts"][0]["display_name"], cf.NAME)
            self.assertNotIn(cf.TOKEN, json.dumps(review))
            self.assertIsNone(self.manager.load(ACCOUNT))
            review["contacts"][0]["company_name"] = "Changed caller copy"
            self.exact(f)
            final = pending.confirm(review["digest"])
            self.assertEqual(
                final,
                {
                    "connected": True,
                    "revision": 1,
                    "admitted_contacts": 1,
                    "identity_and_contact_metadata_verified": True,
                    "runtime_contact_read_verified": False,
                },
            )
            grant = self.manager.load(ACCOUNT)
            self.assertEqual(grant.contact_ids, (cf.CONTACT,))
            self.assertEqual(grant.subject, graph.SUBJECT)
            self.assertEqual(grant.scopes, contacts.SCOPES)
            self.assertEqual(self.peer.load(ACCOUNT), peer)
            with self.assertRaises(ProviderError):
                pending.confirm(review["digest"])
        # Protected publication stores pins/credentials, not reviewed metadata.
        with self.manager._db() as db:
            row = db.execute(
                "SELECT revision,epoch,state,payload FROM read_grants WHERE account=?", (ACCOUNT,)
            ).fetchone()
            data = self.manager._decode(ACCOUNT, row)
        self.assertEqual(
            set(data), {"subject", "tenant_id", "scopes", "contact_ids", "access_token", "expires_at"}
        )
        self.assertNotIn(cf.NAME, str(data))
        self.assertNotIn(cf.COMPANY, str(data))

    def test_personal_grant_and_wrong_signed_principal_no_graph(self):
        with self.fixture(tenant=contacts.PERSONAL_TENANT) as f, self.pending(f) as pending:
            f.pending.extend(f.identity())
            pending.start()
            self.exact(f)
            review = pending.prepare([cf.CONTACT])
            self.exact(f)
            self.assertTrue(pending.confirm(review["digest"])["connected"])
            self.assertFalse(any(path == graph.ORG_PATH for _, path in f.calls))
        with (
            self.fixture(tenant=contacts.PERSONAL_TENANT, claims_change={"oid": graph.WRONG}) as f,
            self.pending(f, replace_existing=True) as pending,
        ):
            with self.assertRaisesRegex(ProviderError, "expected-principal-mismatch"):
                pending.start()
            self.assertFalse(any(path.startswith("/v1.0/") for _, path in f.calls))
        self.assertEqual(self.manager.revision(ACCOUNT), 1)

    def test_scope_drift_no_graph_or_saved_grant(self):
        with (
            self.fixture(token_change={"scope": "openid profile User.Read Contacts.ReadWrite"}) as f,
            self.pending(f) as pending,
        ):
            with self.assertRaises(ProviderError):
                pending.start()
            self.assertFalse(any(path.startswith("/v1.0/") for _, path in f.calls))
        self.assertIsNone(self.manager.load(ACCOUNT))

    def test_stale_exact_metadata_and_unexpected_contact_field_never_publish(self):
        with self.fixture() as f, self.pending(f) as pending:
            f.pending.extend(f.identity())
            pending.start()
            self.exact(f)
            review = pending.prepare([cf.CONTACT])
            self.exact(f, cf.contact(companyName="Changed elsewhere"))
            with self.assertRaisesRegex(ProviderError, "selected-contact-changed"):
                pending.confirm(review["digest"])
        with self.fixture() as f, self.pending(f) as pending:
            f.pending.extend(f.identity())
            pending.start()
            f.pending.extend(
                [*f.identity(), cf.result(cf.contact(emailAddresses=[{"address": "private@example.test"}]))]
            )
            with self.assertRaises(ProviderError):
                pending.prepare([cf.CONTACT])
        self.assertIsNone(self.manager.load(ACCOUNT))

    def test_expired_review_and_changed_owner_scope_no_additional_reads(self):
        with self.fixture() as f, self.pending(f) as pending:
            f.pending.extend(f.identity())
            pending.start()
            self.exact(f)
            review = pending.prepare([cf.CONTACT])
            self.monotonic_offset = shared.MAX_REVIEW_SECONDS + 1
            before = len(f.calls)
            with self.assertRaises(ProviderError):
                pending.confirm(review["digest"])
            self.assertEqual(len(f.calls), before)
        self.monotonic_offset = 0
        with self.fixture() as f, self.pending(f) as pending:
            f.pending.extend(f.identity())
            pending.start()
            self.exact(f)
            review = pending.prepare([cf.CONTACT])
            with self.store.db() as db:
                db.execute(
                    "INSERT OR REPLACE INTO company_state(account_id,context,enabled,generation,muted,updated) VALUES(?,'personal',1,1,0,?)",
                    (ACCOUNT, self.now),
                )
            before = len(f.calls)
            with self.assertRaises(ProviderError):
                pending.confirm(review["digest"])
            self.assertEqual(len(f.calls), before)
        self.assertIsNone(self.manager.load(ACCOUNT))

    def test_explicit_replacement_and_admission_change_never_replay(self):
        with self.fixture() as f, self.pending(f) as pending:
            f.pending.extend(f.identity())
            pending.start()
            self.exact(f)
            review = pending.prepare([cf.CONTACT])
            self.exact(f)
            pending.confirm(review["digest"])
        with self.fixture() as f:
            with self.assertRaisesRegex(ProviderError, "explicit-replacement-required"):
                self.pending(f)
            self.assertEqual(f.calls, [])
        with self.fixture() as f, self.pending(f, replace_existing=True) as pending:
            f.pending.extend(f.identity())
            pending.start()
            self.exact(f)
            review = pending.prepare([cf.CONTACT])
            self.manager.revoke(
                ACCOUNT,
                expected_revision=1,
                expected_epoch=self.store.read_admission_epoch(contacts.NAMESPACE, ACCOUNT),
            )
            before = len(f.calls)
            with self.assertRaises(ProviderError):
                pending.confirm(review["digest"])
            self.assertEqual(len(f.calls), before)
        self.assertIsNone(self.manager.load(ACCOUNT))

    def test_config_exact_profile_and_reverse_client_key_independence(self):
        client = shared.PublicClient(CLIENT, graph.TENANT, "outlook-contacts")
        config = self.config()
        self.assertEqual(setup._client_config(config, client), graph.SUBJECT)
        for changes in (
            {"metadata_retention": "durable"},
            {"expected_subject": "email@example.test"},
            {"tenant_id": graph.WRONG},
            {"operations": [contacts.CONTACT_GET, "contacts.list"]},
            {"client_id": PEER_CLIENT},
            {"access_token": "fake"},
            {"encryption_key_env": PEER_REF},
        ):
            with self.subTest(changes=changes), self.assertRaises(ProviderError):
                setup._client_config(
                    config | {"outlook_contacts": config["outlook_contacts"] | changes}, client
                )
        peer = {"enabled": True, "client_id": CLIENT, "encryption_key_env": PEER_REF}
        with self.assertRaises(ProviderError):
            setup._client_config(config | {"microsoft_todo": peer}, client)
        other = shared.PublicClient(PEER_CLIENT, graph.TENANT, "todo")
        with self.assertRaises(ProviderError):
            shared._independent_setup_config(
                config
                | {
                    "microsoft_todo": peer | {"client_id": PEER_CLIENT},
                    "outlook_contacts": config["outlook_contacts"] | {"client_id": PEER_CLIENT},
                },
                other,
                "todo",
            )
        with self.assertRaises(ProviderError):
            setup._client_config(
                config | {"microsoft_todo": peer | {"client_id": PEER_CLIENT, "encryption_key_env": KEY_REF}},
                client,
            )

    def test_private_terminal_exact_ids_and_explicit_consent_and_cancel(self):
        path = self.directory / "owner.json"
        path.write_text(json.dumps(self.config()), encoding="utf8")
        with self.fixture() as f, self.pending(f) as pending:
            f.pending.extend(f.identity())
            self.exact(f)
            answers = iter([cf.CONTACT, "READ ONLY", "cancel"])
            output = []
            with (
                patch(
                    "imperium.pilot.config.build_outlook_contacts_services",
                    return_value=(self.manager, None, contacts.CAPABILITIES),
                    create=True,
                ),
                patch.object(setup, "OutlookContactsSetup", return_value=pending),
            ):
                with self.assertRaises(ProviderError):
                    setup.interactive_setup(
                        path,
                        ACCOUNT,
                        f.client,
                        replace_existing=False,
                        tty=False,
                        read=lambda _: self.fail("no prompt"),
                        write=output.append,
                    )
                lock = RuntimeLock(self.directory / "runtime/worker.lock")
                self.assertTrue(lock.claim())
                try:
                    with self.assertRaises(ProviderError):
                        setup.interactive_setup(
                            path,
                            ACCOUNT,
                            f.client,
                            replace_existing=False,
                            tty=True,
                            read=lambda _: self.fail("worker active"),
                            write=output.append,
                        )
                finally:
                    lock.close()
                result = setup.interactive_setup(
                    path,
                    ACCOUNT,
                    f.client,
                    replace_existing=False,
                    tty=True,
                    read=lambda _: next(answers),
                    write=output.append,
                )
            self.assertTrue(result["cancelled"])
            self.assertIsNone(self.manager.load(ACCOUNT))
            self.assertNotIn(cf.TOKEN, " ".join(output))
            self.assertIn(cf.CONTACT, " ".join(output))


if __name__ == "__main__":
    unittest.main()
