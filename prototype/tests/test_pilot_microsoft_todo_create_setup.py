"""Synthetic signed Microsoft To Do create consent and exact private list admission."""

from contextlib import contextmanager, redirect_stderr
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import shutil
import subprocess
import sys
import time
import unittest

from cryptography.fernet import Fernet
from imperium.pilot import microsoft_todo_create_provider as create, microsoft_todo_create_setup as setup
from imperium.pilot import microsoft_todo_setup as shared, microsoft_todo_provider as read
from imperium.pilot import todo_create_admission as admission
from imperium.pilot.contracts import ProviderError
from imperium.pilot.microsoft_todo_create_connection import MicrosoftTodoCreateConnectionStore
from imperium.pilot.microsoft_todo_connection import MicrosoftTodoConnectionStore
from imperium.pilot.store import Store
from imperium.pilot.supervision import RuntimeLock
from test_pilot_microsoft_todo_setup import OAuthFixture, ACCOUNT
import test_pilot_microsoft_todo_provider as graph

TOKEN = "synthetic-todo-create-fixture-never-real"
CLIENT = setup.FIXTURE_CLIENT
PEER_CLIENT = "bcbcbcbc-1234-5678-1234-abcdefabcdef"
KEY_REF = setup.FIXTURE_KEY_REF
PEER_REF = "VANCE_MICROSOFT_TODO_FIXTURE_ENCRYPTION_KEY"


class TodoCreateSetupTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory(prefix=setup.FIXTURE_PREFIX)
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name)
        self.now = float(int(time.time()))
        self.monotonic_offset = 0
        self.store = Store(self.directory / "pilot.sqlite3", clock=lambda: self.now)
        self.store.register(ACCOUNT, "+15555550101", "+15555550202", "AC" + "a" * 32, "America/Chicago")
        self.store.set_provisioned(ACCOUNT, verified=True)
        with self.store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id=?", (ACCOUNT,))
            admission.migrate(db)
        self.owner_epoch = admission.current_fence(self.store, ACCOUNT).owner_epoch
        self.manager = MicrosoftTodoCreateConnectionStore(
            self.directory / "microsoft-todo-create",
            Fernet.generate_key(),
            current_epoch=lambda owner: admission.admission_epoch(self.store, owner),
            on_change=lambda *args: admission.apply_change(
                self.store, *args, expected_owner_epoch=self.owner_epoch
            ),
            clock=lambda: self.now,
        )
        self.peer = MicrosoftTodoConnectionStore(
            self.directory / "microsoft-todo",
            Fernet.generate_key(),
            current_epoch=lambda owner: self.store.read_admission_epoch(read.NAMESPACE, owner),
            on_change=self.store.apply_external_read_connection_change,
            clock=lambda: self.now,
        )

    @contextmanager
    def fixture(self, tenant=graph.TENANT, **changes):
        client = shared.PublicClient(CLIENT, tenant, setup.PROFILE)
        f = OAuthFixture(self, client=client, access_token=TOKEN, **changes)
        try:
            yield f
        finally:
            f.close()
            self.assertFalse(f.failed)
            self.assertEqual(f.pending, [])
            for method, path in f.calls:
                if path.startswith("/v1.0/"):
                    self.assertEqual(method, "GET")
                    self.assertIn(path, (graph.ME_PATH, graph.ORG_PATH, graph.LIST_A_PATH))

    def pending(self, f, **changes):
        self.owner_epoch = admission.current_fence(self.store, ACCOUNT).owner_epoch
        return setup.MicrosoftTodoCreateSetup(
            self.store,
            self.manager,
            ACCOUNT,
            f.client,
            session=f.session,
            clock=lambda: self.now,
            monotonic=lambda: time.monotonic() + self.monotonic_offset,
            launch_browser=f.launch,
            **({"fixture_only": True, "expected_subject": graph.SUBJECT} | changes),
        )

    def initial(self, pending, f):
        review = pending.initial_review([graph.LIST_A])
        self.assertEqual(review["scopes"], sorted(create.SCOPES))
        self.assertTrue(review["broader_provider_write_scope_disclosed"])
        self.assertTrue(review["local_create_only"])
        self.assertFalse(f.calls)
        f.pending.extend(f.identity())
        return pending.start(review["digest"])

    def metadata(self, f, row=None):
        f.pending.extend([*f.identity(), graph.list_row(row), *f.identity()])

    def peer_grant(self):
        self.peer.publish(
            ACCOUNT,
            expected_revision=0,
            expected_epoch=self.store.read_admission_epoch(read.NAMESPACE, ACCOUNT),
            credentials={
                "subject": graph.SUBJECT,
                "tenant_id": graph.TENANT,
                "scopes": sorted(read.SCOPES),
                "lists": [{"id": graph.LIST_A, "display_name": "Read peer"}],
                "access_token": "synthetic-read-peer",
                "expires_at": self.now + 3600,
            },
        )
        return self.peer.load(ACCOUNT)

    def config(self, tenant=graph.TENANT):
        return {
            "microsoft_todo_create": {
                "enabled": True,
                "operations": [create.CREATE],
                "client_id": CLIENT,
                "tenant_id": tenant,
                "expected_subject": graph.SUBJECT,
                "encryption_key_env": KEY_REF,
            }
        }

    def test_signed_work_school_consent_exact_private_list_and_peer_cas(self):
        peer = self.peer_grant()
        with self.fixture(mode="bad-then-ok") as f, self.pending(f) as pending:
            self.assertEqual(self.initial(pending, f)["scopes"], sorted(create.SCOPES))
            self.assertEqual(f.callback_status, [400, 400, 400, 200])
            self.metadata(f)
            review = pending.prepare()
            self.assertEqual(review["lists"][0]["list_id"], graph.LIST_A)
            self.assertNotIn(TOKEN, json.dumps(review))
            self.assertIsNone(self.manager.load(ACCOUNT))
            review["lists"][0]["display_name"] = "Changed caller copy"
            self.metadata(f)
            final = pending.confirm(review["digest"])
            self.assertEqual(
                final,
                {
                    "connected": True,
                    "fixture_only": True,
                    "live_provider_verified": False,
                    "revision": 1,
                    "admitted_lists": 1,
                    "identity_and_private_list_metadata_verified": True,
                    "runtime_write_verified": False,
                },
            )
            self.assertEqual(self.peer.load(ACCOUNT), peer)
            grant = self.manager.load(ACCOUNT)
            self.assertEqual(grant.scopes, create.SCOPES)
            self.assertEqual(grant.list_ids, (graph.LIST_A,))
            self.assertEqual(grant.subject, graph.SUBJECT)
            with self.assertRaises(ProviderError):
                pending.confirm(review["digest"])
        self.assertNotIn(TOKEN.encode(), self.manager.path.read_bytes())
        self.assertNotIn(b"Work", self.manager.path.read_bytes())

    def test_personal_account_exact_read_only_setup_requests(self):
        with self.fixture(tenant=read.PERSONAL_TENANT) as f, self.pending(f) as pending:
            self.initial(pending, f)
            self.metadata(f)
            review = pending.prepare()
            self.metadata(f)
            self.assertTrue(pending.confirm(review["digest"])["connected"])
            self.assertFalse(any(path == graph.ORG_PATH for _, path in f.calls))
        self.assertEqual(self.manager.load(ACCOUNT).tenant_id, read.PERSONAL_TENANT)

    def test_initial_digest_even_before_browser_and_stale_confirm(self):
        with self.fixture() as f, self.pending(f) as pending:
            with self.assertRaisesRegex(ProviderError, "initial-review-required"):
                pending.start()
            review = pending.initial_review([graph.LIST_A])
            with self.assertRaisesRegex(ProviderError, "review-changed-or-expired"):
                pending.start("0" * 64)
            self.assertNotEqual(review["digest"], "0" * 64)
            self.assertEqual(f.calls, [])
        with self.fixture() as f, self.pending(f) as pending:
            self.initial(pending, f)
            self.metadata(f)
            review = pending.prepare()
            self.monotonic_offset = shared.MAX_REVIEW_SECONDS + 1
            before = len(f.calls)
            with self.assertRaises(ProviderError):
                pending.confirm(review["digest"])
            self.assertEqual(len(f.calls), before)
        self.assertIsNone(self.manager.load(ACCOUNT))

    def test_wrong_scope_subject_and_nonfixture_token_no_graph_access(self):
        for changes in (
            {"token_change": {"scope": "openid profile User.Read Tasks.Read"}},
            {"claims_change": {"oid": graph.WRONG}},
            {"token_change": {"access_token": "not-a-fixture-credential"}},
        ):
            with self.subTest(changes=changes), self.fixture(**changes) as f, self.pending(f) as pending:
                first = pending.initial_review([graph.LIST_A])
                with self.assertRaises(ProviderError):
                    pending.start(first["digest"])
                self.assertFalse(any(path.startswith("/v1.0/") for _, path in f.calls))
        self.assertIsNone(self.manager.load(ACCOUNT))

    def test_shared_flagged_and_changed_list_fail_closed(self):
        for value in (
            graph.metadata(isShared=True),
            graph.metadata(wellknownListName="flaggedEmails"),
            graph.metadata(isOwner=False),
        ):
            with self.fixture() as f, self.pending(f) as pending:
                self.initial(pending, f)
                f.pending.extend([*f.identity(), graph.list_row(value)])
                with self.assertRaises(ProviderError):
                    pending.prepare()
        with self.fixture() as f, self.pending(f) as pending:
            self.initial(pending, f)
            self.metadata(f)
            review = pending.prepare()
            self.metadata(f, graph.metadata(name="Renamed"))
            with self.assertRaisesRegex(ProviderError, "selected-list-changed"):
                pending.confirm(review["digest"])
        self.assertIsNone(self.manager.load(ACCOUNT))

    def test_revoke_owner_change_and_private_scope_never_publish(self):
        with self.fixture() as f, self.pending(f) as pending:
            self.initial(pending, f)
            self.metadata(f)
            review = pending.prepare()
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
        with self.store.db() as db:
            db.execute("UPDATE company_state SET enabled=0,generation=2 WHERE account_id=?", (ACCOUNT,))
        with self.fixture() as f, self.pending(f) as pending:
            self.initial(pending, f)
            self.metadata(f)
            review = pending.prepare()
            fence = admission.current_fence(self.store, ACCOUNT)
            self.manager.revoke(
                ACCOUNT, expected_revision=fence.revision, expected_epoch=fence.admission_epoch
            )
            before = len(f.calls)
            with self.assertRaises(ProviderError):
                pending.confirm(review["digest"])
            self.assertEqual(len(f.calls), before)
        self.assertIsNone(self.manager.load(ACCOUNT))

    def test_existing_replacement_and_read_peer_identity_not_rebound(self):
        peer = self.peer_grant()
        with self.fixture() as f, self.pending(f) as pending:
            self.initial(pending, f)
            self.metadata(f)
            final = pending.prepare()
            self.metadata(f)
            pending.confirm(final["digest"])
        with self.fixture() as f:
            with self.assertRaisesRegex(ProviderError, "explicit-replacement-required"):
                self.pending(f)
            self.assertEqual(f.calls, [])
        with self.fixture(tenant=read.PERSONAL_TENANT) as f:
            with self.assertRaisesRegex(ProviderError, "prior-identity-mismatch"):
                self.pending(f, replace_existing=True)
            self.assertEqual(f.calls, [])
        self.assertEqual(self.peer.load(ACCOUNT), peer)

    def test_fixture_only_and_worker_requirement_before_consent(self):
        with self.fixture() as f:
            with self.assertRaisesRegex(ProviderError, "fixture-only-required"):
                self.pending(f, fixture_only=False)
            guard = RuntimeLock(self.directory / "runtime/worker.lock")
            self.assertTrue(guard.claim())
            try:
                with self.assertRaisesRegex(ProviderError, "owner-worker-active"):
                    self.pending(f)
            finally:
                guard.close()
            self.assertEqual(f.calls, [])
            with self.pending(f) as pending:
                self.assertIsNotNone(pending.initial_review([graph.LIST_A]))
            self.assertEqual(f.calls, [])

    def test_closed_profile_and_reverse_peer_collisions(self):
        config = self.config()
        client = shared.PublicClient(CLIENT, graph.TENANT, setup.PROFILE)
        self.assertEqual(setup.validate_profile(config, client), graph.SUBJECT)
        for invalid in (
            {"operations": [read.TASKS_LIST]},
            {"encryption_key_env": PEER_REF},
            {"client_id": PEER_CLIENT},
            {"access_token": "synthetic"},
        ):
            with self.assertRaises(ProviderError):
                setup.validate_profile(
                    config | {"microsoft_todo_create": config["microsoft_todo_create"] | invalid}, client
                )
        for peer in (
            {"enabled": True, "client_id": CLIENT},
            {"enabled": True, "client_id": PEER_CLIENT, "encryption_key_env": KEY_REF.lower()},
        ):
            with self.assertRaises(ProviderError):
                setup.validate_profile(config | {"microsoft_todo": peer}, client)
        with self.assertRaises(ProviderError):
            shared._independent_setup_config(
                config | {"microsoft_todo": {"client_id": CLIENT}},
                shared.PublicClient(CLIENT, graph.TENANT, "todo"),
                "todo",
            )
        self.assertEqual(client.callback_path, "/vance-microsoft-todo-create")
        self.assertNotIn("Tasks.Read ", client.scope_text)
        self.assertIn("Tasks.ReadWrite", client.scope_text)

    def test_runtime_profile_strict_canonical_own_and_independent_peer_config(self):
        config = self.config()
        profile = config["microsoft_todo_create"]
        runtime = setup.validate_runtime_profile(config)
        self.assertEqual(
            (
                runtime.client_id,
                runtime.tenant_id,
                runtime.expected_subject,
                runtime.key_ref,
                runtime.operations,
            ),
            (CLIENT, graph.TENANT, graph.SUBJECT, KEY_REF, (create.CREATE,)),
        )
        uppercase = profile | {
            "client_id": CLIENT.upper(),
            "tenant_id": graph.TENANT.upper(),
            "expected_subject": graph.SUBJECT.upper(),
        }
        self.assertEqual(
            setup.validate_runtime_profile(config | {"microsoft_todo_create": uppercase}), runtime
        )
        for invalid in (
            {"enabled": 1},
            {"operations": [create.CREATE, read.TASKS_LIST]},
            {"tenant_id": "consumer"},
            {"expected_subject": "name@example.test"},
            {"client_id": "not-guid"},
            {"encryption_key_env": "VANCE_OTHER_KEY"},
            {"access_token": "fixture"},
            {"client_secret": "fixture"},
            {"refresh_token": "fixture"},
            {"client_secrets_file": "file"},
        ):
            with self.subTest(invalid=invalid), self.assertRaises(ProviderError):
                setup.validate_runtime_profile(config | {"microsoft_todo_create": profile | invalid})
        for peer in (
            {"enabled": True},
            {"enabled": True, "client_id": CLIENT.upper()},
            {"enabled": True, "client_id": PEER_CLIENT, "encryption_key_env": KEY_REF.lower()},
        ):
            with self.assertRaises(ProviderError):
                setup.validate_runtime_profile(config | {"microsoft_todo": peer})
        for peer in ({"client_id": CLIENT}, {"encryption_key_env": KEY_REF.lower()}):
            with self.assertRaises(ProviderError):
                setup.validate_runtime_profile(config | {"google": peer})
        self.assertEqual(
            setup.validate_runtime_profile(
                config
                | {
                    "microsoft_todo": {
                        "enabled": True,
                        "client_id": PEER_CLIENT,
                        "encryption_key_env": PEER_REF,
                    }
                }
            ),
            runtime,
        )

    def test_unavailable_entry_without_access(self):
        with redirect_stderr(StringIO()) as output:
            self.assertEqual(setup.main(["--not-real"]), 1)
        self.assertIn("setup unavailable", output.getvalue())
        if sys.platform == "win32" and shutil.which("pwsh"):
            wrapper = Path(__file__).resolve().parents[2] / "ops/vance-microsoft-todo-create-setup.ps1"
            result = subprocess.run(
                ["pwsh", "-NoProfile", "-NonInteractive", "-File", str(wrapper)],
                capture_output=True,
                text=True,
                timeout=10,
            )
            self.assertEqual(result.returncode, 1)
            self.assertIn("setup unavailable", result.stderr)


if __name__ == "__main__":
    unittest.main()
