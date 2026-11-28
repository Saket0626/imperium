"""Actual loopback Microsoft OAuth/PKCE/OIDC and bounded exact OneDrive metadata setup."""

from contextlib import contextmanager
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import patch

from cryptography.fernet import Fernet
from imperium.pilot import onedrive_provider as p, onedrive_setup as setup
from imperium.pilot import microsoft_todo_provider as todo, microsoft_todo_setup as shared
from imperium.pilot import outlook_mail_provider as mail
from imperium.pilot.contracts import ProviderError
from imperium.pilot.onedrive_connection import OneDriveConnectionStore
from imperium.pilot.microsoft_todo_connection import MicrosoftTodoConnectionStore
from imperium.pilot.outlook_mail_connection import OutlookMailConnectionStore
from imperium.pilot.store import Store
from test_pilot_microsoft_todo_setup import OAuthFixture, ACCOUNT, CLIENT
import test_pilot_microsoft_todo_provider as graph
import test_pilot_onedrive_provider as fixture_data

ONEDRIVE_CLIENT = "cfcfcfcf-2345-8765-2345-abcdefabcdea"
MAIL_CLIENT = "bfbfbfbf-2345-8765-2345-abcdefabcdea"
CALENDAR_CLIENT = "dfdfdfdf-2345-8765-2345-abcdefabcdea"
KEY_REF = "VANCE_ONEDRIVE_SETUP_FIXTURE_ENCRYPTION_KEY"
DRIVE = fixture_data.DRIVE
FOLDER = fixture_data.FOLDER
FILE = fixture_data.FILE
TOKEN = fixture_data.TOKEN


class OneDriveSetupTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)
        self.now = float(int(time.time()))
        self.monotonic_offset = 0.0
        self.store = Store(self.directory / "pilot.sqlite3", clock=lambda: self.now)
        self.store.register(ACCOUNT, "+15555550101", "+15555550202", "AC" + "a" * 32, "America/Chicago")
        self.store.set_provisioned(ACCOUNT, verified=True)
        with self.store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id=?", (ACCOUNT,))
        self.manager = OneDriveConnectionStore(
            self.directory / "onedrive",
            Fernet.generate_key(),
            current_epoch=lambda owner: self.store.read_admission_epoch(p.NAMESPACE, owner),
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
        self.mail = OutlookMailConnectionStore(
            self.directory / "outlook-mail",
            Fernet.generate_key(),
            current_epoch=lambda owner: self.store.read_admission_epoch(mail.NAMESPACE, owner),
            on_change=self.store.apply_external_read_connection_change,
            clock=lambda: self.now,
        )

    @contextmanager
    def fixture(self, *, tenant=graph.TENANT, **kwargs):
        client = shared.PublicClient(ONEDRIVE_CLIENT, tenant, "onedrive")
        fixture = OAuthFixture(self, client=client, access_token=TOKEN, **kwargs)
        try:
            yield fixture
        finally:
            fixture.close()
            self.assertFalse(fixture.failed)
            self.assertEqual(fixture.pending, [])
            self.assertFalse(
                any(
                    path.startswith("/v1.0/")
                    and path
                    not in {
                        graph.ME_PATH,
                        graph.ORG_PATH,
                        fixture_data.DRIVE_PATH,
                        fixture_data.FOLDER_PATH,
                        fixture_data.FILE_PATH,
                    }
                    for _, path in fixture.calls
                )
            )

    def pending(self, fixture, **kwargs):
        return setup.OneDriveSetup(
            self.store,
            self.manager,
            ACCOUNT,
            fixture.client,
            session=fixture.session,
            clock=lambda: self.now,
            monotonic=lambda: time.monotonic() + self.monotonic_offset,
            launch_browser=fixture.launch,
            **({"expected_drive_id": DRIVE} | kwargs),
        )

    def sign_in(self, fixture, pending):
        fixture.pending.extend(fixture.identity())
        account = pending.start()
        fixture.pending.extend(fixture.identity())
        pending.confirm_account(account["digest"])
        return account

    def exact(self, fixture, *, ids=(FOLDER,), rows=None):
        tenant = fixture.client.tenant_id
        fixture.pending.extend(fixture.identity())
        fixture.pending.append(fixture_data.drive_response(tenant=tenant))
        for index, identifier in enumerate(sorted(ids)):
            fixture.pending.append(
                fixture_data.item_response(
                    None if rows is None else rows[index], tenant=tenant, identifier=identifier
                )
            )
        fixture.pending.append(fixture_data.drive_response(tenant=tenant))
        fixture.pending.extend(fixture.identity())

    def publish_prior(self):
        self.manager.publish(
            ACCOUNT,
            expected_revision=0,
            expected_epoch=self.store.read_admission_epoch(p.NAMESPACE, ACCOUNT),
            credentials={
                "subject": graph.SUBJECT,
                "tenant_id": graph.TENANT,
                "drive_id": DRIVE,
                "scopes": sorted(p.SCOPES),
                "items": [{"item_id": FOLDER, "kind": "folder"}],
                "access_token": TOKEN,
                "expires_at": self.now + 600,
            },
        )
        return self.manager.load(ACCOUNT)

    def peer_grants(self):
        self.peer.publish(
            ACCOUNT,
            expected_revision=0,
            expected_epoch=self.store.read_admission_epoch(todo.NAMESPACE, ACCOUNT),
            credentials={
                "subject": graph.SUBJECT,
                "tenant_id": graph.TENANT,
                "scopes": sorted(todo.SCOPES),
                "lists": [{"id": "TodoPeerFixture=", "display_name": "Peer"}],
                "access_token": "synthetic-todo-peer-token",
                "expires_at": self.now + 600,
            },
        )
        self.mail.publish(
            ACCOUNT,
            expected_revision=0,
            expected_epoch=self.store.read_admission_epoch(mail.NAMESPACE, ACCOUNT),
            credentials={
                "subject": graph.SUBJECT,
                "tenant_id": graph.TENANT,
                "scopes": sorted(mail.SCOPES),
                "folder_ids": ["MailPeerFixture="],
                "access_token": "synthetic-mail-peer-token",
                "expires_at": self.now + 600,
            },
        )
        return self.peer.load(ACCOUNT), self.mail.load(ACCOUNT)

    def test_actual_callback_signed_account_exact_review_and_independent_peers(self):
        peer_before, mail_before = self.peer_grants()
        with self.fixture(mode="bad-then-ok") as fixture, self.pending(fixture) as pending:
            fixture.pending.extend(fixture.identity())
            account = pending.start()
            self.assertEqual(account["expected_drive_id"], DRIVE)
            self.assertEqual(account["scopes"], sorted(p.SCOPES))
            self.assertEqual(fixture.callback_status, [400, 400, 400, 200])
            self.assertNotIn(TOKEN, json.dumps(account))
            with self.assertRaisesRegex(ProviderError, "review-unavailable"):
                pending.prepare([FOLDER])
            self.assertFalse(any(path == fixture_data.DRIVE_PATH for _, path in fixture.calls))
            fixture.pending.extend(fixture.identity())
            pending.confirm_account(account["digest"])
            with self.assertRaisesRegex(ProviderError, "account-review-unavailable"):
                pending.confirm_account(account["digest"])
            self.exact(fixture, ids=(FOLDER, FILE))
            review = pending.prepare([FILE, FOLDER])
            self.assertEqual(review["drive"]["owner_subject"], graph.SUBJECT)
            self.assertEqual({row["kind"] for row in review["items"]}, {"folder", "file"})
            self.assertEqual(review["items"][0]["size_bytes"], "123")
            self.assertIsNone(self.manager.load(ACCOUNT))
            review["items"][0]["name"]["text"] = "tampered caller copy"
            self.exact(fixture, ids=(FOLDER, FILE))
            receipt = pending.confirm(review["digest"])
            self.assertEqual(
                receipt,
                {
                    "connected": True,
                    "revision": 1,
                    "admitted_items": 2,
                    "identity_owned_drive_and_item_metadata_verified": True,
                    "provider_child_page_read_verified": False,
                    "file_content_retrieved": False,
                },
            )
            current = self.manager.load(ACCOUNT)
            self.assertEqual(p.admitted_items(current.items), {FILE: "file", FOLDER: "folder"})
            self.assertEqual(current.drive_id, DRIVE)
            self.assertEqual(self.peer.load(ACCOUNT), peer_before)
            self.assertEqual(self.mail.load(ACCOUNT), mail_before)
            self.assertTrue(
                self.store.read_connection_current(
                    p.NAMESPACE, ACCOUNT, current.revision, current.account_epoch
                )
            )
            for private in (
                TOKEN,
                fixture_data.PRIVATE_OWNER,
                fixture_data.PRIVATE_HASH,
                fixture_data.PRIVATE_PATH,
                fixture_data.PRIVATE_PARENT,
            ):
                self.assertNotIn(private, json.dumps(review))
                self.assertNotIn(private.encode(), self.manager.path.read_bytes())
            with self.assertRaisesRegex(ProviderError, "review-unavailable"):
                pending.confirm(review["digest"])

    def test_personal_exact_owner_and_large_integer_metadata(self):
        with self.fixture(tenant=p.PERSONAL_TENANT) as fixture, self.pending(fixture) as pending:
            self.sign_in(fixture, pending)
            row = fixture_data.file(tenant=p.PERSONAL_TENANT, size=2**53 + 1)
            self.exact(fixture, ids=(FILE,), rows=[row])
            review = pending.prepare([FILE])
            self.assertEqual(review["items"][0]["size_bytes"], "9007199254740993")
            self.exact(fixture, ids=(FILE,), rows=[row])
            pending.confirm(review["digest"])
            self.assertEqual(self.manager.load(ACCOUNT).tenant_id, p.PERSONAL_TENANT)
            self.assertNotIn(("GET", graph.ORG_PATH), fixture.calls)

    def test_scope_wrong_audience_nonce_and_refresh_refuse_before_graph(self):
        for kwargs in (
            {"token_change": {"scope": "User.Read Files.ReadWrite"}},
            {"token_change": {"scope": "User.Read Files.Read Files.Read.All"}},
            {"token_change": {"scope": "User.Read Mail.ReadBasic"}},
            {"token_change": {"refresh_token": "unexpected"}},
            {"claims_change": {"aud": CLIENT}},
            {"claims_change": {"nonce": "wrong"}},
        ):
            with (
                self.subTest(kwargs=kwargs),
                self.fixture(**kwargs) as fixture,
                self.pending(fixture) as pending,
            ):
                with self.assertRaises(ProviderError):
                    pending.start()
                self.assertEqual(len(fixture.calls), 2)
                self.assertIsNone(self.manager.load(ACCOUNT))

    def test_owner_proof_refuses_shared_library_mismatched_personal_owner(self):
        for tenant, bad in (
            (graph.TENANT, fixture_data.drive(owner={"user": {"id": graph.WRONG}})),
            (graph.TENANT, fixture_data.drive(driveType="documentLibrary")),
            (
                p.PERSONAL_TENANT,
                fixture_data.drive(p.PERSONAL_TENANT, owner={"user": {"id": "Abc1234567890DEF"}}),
            ),
        ):
            with self.fixture(tenant=tenant) as fixture, self.pending(fixture) as pending:
                self.sign_in(fixture, pending)
                fixture.pending.extend(fixture.identity())
                fixture.pending.append(fixture_data.drive_response(bad))
                with self.assertRaises(ProviderError):
                    pending.prepare([FOLDER])
                self.assertFalse(any(path == fixture_data.FOLDER_PATH for _, path in fixture.calls))
                self.assertIsNone(self.manager.load(ACCOUNT))

    def test_remote_package_and_wrong_parent_and_opaque_input_refuse(self):
        for row in (
            fixture_data.folder(remoteItem={"id": "Other"}),
            fixture_data.folder(package={"type": "oneNote"}),
            fixture_data.folder(parentReference=fixture_data.parent(driveId=fixture_data.OTHER_DRIVE)),
            fixture_data.folder(**{"@microsoft.graph.downloadUrl": "https://example.test/private"}),
        ):
            with self.fixture() as fixture, self.pending(fixture) as pending:
                self.sign_in(fixture, pending)
                fixture.pending.extend(fixture.identity())
                fixture.pending.extend([fixture_data.drive_response(), fixture_data.item_response(row)])
                with self.assertRaises(ProviderError):
                    pending.prepare([FOLDER])
                self.assertIsNone(self.manager.load(ACCOUNT))
        for ids in (["root"], [FOLDER, FOLDER], ["https://example.test/item"], []):
            with self.fixture() as fixture, self.pending(fixture) as pending:
                self.sign_in(fixture, pending)
                with self.assertRaises(ProviderError):
                    pending.prepare(ids)
                self.assertFalse(any(path == fixture_data.DRIVE_PATH for _, path in fixture.calls))

    def test_account_digest_and_final_review_expiry(self):
        with self.fixture() as fixture, self.pending(fixture) as pending:
            fixture.pending.extend(fixture.identity())
            pending.start()
            with self.assertRaisesRegex(ProviderError, "review-changed-or-expired"):
                pending.confirm_account("0" * 64)
            self.assertFalse(any(path == fixture_data.DRIVE_PATH for _, path in fixture.calls))
        with self.fixture() as fixture, self.pending(fixture) as pending:
            self.sign_in(fixture, pending)
            self.exact(fixture)
            review = pending.prepare([FOLDER])
            self.monotonic_offset += shared.MAX_REVIEW_SECONDS + 1
            with self.assertRaisesRegex(ProviderError, "review-changed-or-expired"):
                pending.confirm(review["digest"])
        self.assertIsNone(self.manager.load(ACCOUNT))

    def test_full_metadata_drift_and_late_revoke_refuse(self):
        with self.fixture() as fixture, self.pending(fixture) as pending:
            self.sign_in(fixture, pending)
            self.exact(fixture, rows=[fixture_data.folder(name="X" * 512 + "old")])
            review = pending.prepare([FOLDER])
            self.exact(fixture, rows=[fixture_data.folder(name="X" * 512 + "new")])
            with self.assertRaisesRegex(ProviderError, "selected-item-changed"):
                pending.confirm(review["digest"])
        with self.fixture() as fixture, self.pending(fixture) as pending:
            self.sign_in(fixture, pending)
            self.exact(fixture)
            review = pending.prepare([FOLDER])

            def revoke():
                self.manager.revoke(
                    ACCOUNT,
                    expected_revision=0,
                    expected_epoch=self.store.read_admission_epoch(p.NAMESPACE, ACCOUNT),
                )

            fixture.pending.extend(fixture.identity())
            fixture.pending.extend([fixture_data.drive_response(), fixture_data.item_response(hook=revoke)])
            with self.assertRaisesRegex(ProviderError, "owner-or-grant-changed"):
                pending.confirm(review["digest"])
        self.assertIsNone(self.manager.load(ACCOUNT))

    def test_prior_revision_replace_same_owner_drive_only(self):
        prior = self.publish_prior()
        with self.fixture() as fixture:
            with self.assertRaisesRegex(ProviderError, "explicit-replacement-required"):
                self.pending(fixture)
            with self.assertRaisesRegex(ProviderError, "prior-identity-or-drive-mismatch"):
                self.pending(fixture, replace_existing=True, expected_drive_id=fixture_data.OTHER_DRIVE)
            self.assertEqual(fixture.calls, [])
        with self.fixture() as fixture, self.pending(fixture, replace_existing=True) as pending:
            self.sign_in(fixture, pending)
            self.exact(fixture, ids=(FILE,))
            review = pending.prepare([FILE])
            self.exact(fixture, ids=(FILE,))
            self.assertEqual(pending.confirm(review["digest"])["revision"], 2)
        self.assertNotEqual(self.manager.load(ACCOUNT), prior)
        self.assertEqual(self.manager.load(ACCOUNT).items, (p.ItemBinding(FILE, "file"),))

    def profile(self):
        return {
            "enabled": True,
            "client_id": ONEDRIVE_CLIENT,
            "expected_drive_id": DRIVE,
            "operations": [p.ITEM_GET, p.FOLDER_LIST],
            "encryption_key_env": KEY_REF,
        }

    def test_closed_scope_profile_and_symmetric_peer_app_key(self):
        client = shared.PublicClient(ONEDRIVE_CLIENT, graph.TENANT, "onedrive")
        self.assertEqual(client.callback_path, "/vance-onedrive")
        self.assertEqual(client.read_scopes, tuple(sorted(p.SCOPES)))
        self.assertNotIn("offline_access", client.scope_text)
        self.assertEqual(setup.REDIRECT_REGISTRATION, "http://localhost/vance-onedrive")
        profile = self.profile()
        config = {"onedrive": profile}
        self.assertEqual(setup._client_config(config, client)[0], DRIVE)
        for name, peer_profile, peer_client in (
            ("microsoft_todo", "todo", CLIENT),
            ("outlook_mail", "outlook-mail", MAIL_CLIENT),
            ("outlook_calendar", "outlook-calendar", CALENDAR_CLIENT),
        ):
            peer_ref = "VANCE_" + name.upper() + "_OTHER_ENCRYPTION_KEY"
            distinct = {"enabled": True, "client_id": peer_client, "encryption_key_env": peer_ref}
            good = config | {name: distinct}
            setup._client_config(good, client)
            shared._independent_setup_config(
                good, shared.PublicClient(peer_client, graph.TENANT, peer_profile), peer_profile
            )
            for bad in (
                distinct | {"client_id": ONEDRIVE_CLIENT},
                distinct | {"encryption_key_env": KEY_REF.lower()},
                distinct | {"client_id": None},
            ):
                with self.assertRaises(ProviderError):
                    setup._client_config(config | {name: bad}, client)
            for bad in (
                profile | {"client_id": peer_client},
                profile | {"encryption_key_env": peer_ref.lower()},
                profile | {"client_id": None},
            ):
                with self.assertRaises(ProviderError):
                    shared._independent_setup_config(
                        {"onedrive": bad, name: distinct},
                        shared.PublicClient(peer_client, graph.TENANT, peer_profile),
                        peer_profile,
                    )
            key = Fernet.generate_key().decode()
            with patch.dict(os.environ, {KEY_REF: key, peer_ref: key}):
                with self.assertRaisesRegex(ProviderError, "key-configuration"):
                    setup._client_config(good, client)
        for bad in (
            profile | {"expected_drive_id": "root"},
            profile | {"refresh_token": "forbidden"},
            profile | {"operations": ["onedrive.download"]},
        ):
            with self.assertRaises(ProviderError):
                setup._client_config({"onedrive": bad}, client)

    def test_private_terminal_success_two_reviews_and_no_provider_content(self):
        from imperium.pilot import config as host_config

        profile = self.profile()
        config = {"version": 1, "state_directory": str(self.directory), "onedrive": profile}
        cls = setup.OneDriveSetup
        with self.fixture() as fixture:
            fixture.pending.extend(fixture.identity())
            fixture.pending.extend(fixture.identity())
            self.exact(fixture, ids=(FILE,))
            self.exact(fixture, ids=(FILE,))
            output = []

            def factory(*args, **kwargs):
                return cls(
                    *args,
                    **kwargs,
                    session=fixture.session,
                    clock=lambda: self.now,
                    monotonic=lambda: time.monotonic() + self.monotonic_offset,
                    launch_browser=fixture.launch,
                )

            def read(prompt):
                if "exact item IDs" in prompt:
                    return FILE
                if "READ ONLY" in prompt:
                    return "READ ONLY"
                if "USE ACCOUNT" in prompt:
                    return "USE ACCOUNT " + prompt.split("USE ACCOUNT ", 1)[1].split(" ", 1)[0]
                if "ADMIT" in prompt:
                    return "ADMIT " + prompt.split("ADMIT ", 1)[1].split(" ", 1)[0]
                self.fail("Unexpected prompt")

            with (
                patch.object(host_config, "read_config", return_value=config),
                patch.object(
                    host_config, "build_onedrive_services", return_value=(self.manager, None, p.CAPABILITIES)
                ),
                patch.object(setup, "OneDriveSetup", side_effect=factory),
            ):
                receipt = setup.interactive_setup(
                    "ignored",
                    ACCOUNT,
                    fixture.client,
                    replace_existing=False,
                    read=read,
                    write=output.append,
                    tty=True,
                )
                self.assertTrue(receipt["connected"])
                self.assertNotIn(TOKEN, " ".join(output))
                self.assertNotIn(fixture_data.PRIVATE_HASH, " ".join(output))
        self.assertEqual(self.manager.load(ACCOUNT).items, (p.ItemBinding(FILE, "file"),))

    def test_active_owner_worker_and_nonprivate_terminal_refuse_before_callback(self):
        from imperium.pilot import config as host_config
        from imperium.pilot.supervision import RuntimeLock

        config = {"version": 1, "state_directory": str(self.directory), "onedrive": self.profile()}
        client = shared.PublicClient(ONEDRIVE_CLIENT, graph.TENANT, "onedrive")
        guard = RuntimeLock(self.directory / "runtime/worker.lock")
        self.assertTrue(guard.claim())
        try:
            with (
                patch.object(host_config, "read_config", return_value=config),
                patch.object(host_config, "build_onedrive_services") as build,
            ):
                for tty, reason in ((False, "private-terminal-required"), (True, "owner-worker-active")):
                    with self.assertRaisesRegex(ProviderError, reason):
                        setup.interactive_setup(
                            "ignored",
                            ACCOUNT,
                            client,
                            replace_existing=False,
                            read=lambda _: self.fail("unexpected"),
                            write=lambda _: self.fail("unexpected"),
                            tty=tty,
                        )
                build.assert_not_called()
        finally:
            guard.close()


if __name__ == "__main__":
    unittest.main()
