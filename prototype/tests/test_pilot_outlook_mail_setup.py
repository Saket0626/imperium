"""Signed fixture Outlook OAuth plus exact setup-only folder admission."""

from contextlib import contextmanager
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import patch

from cryptography.fernet import Fernet

from imperium.pilot import outlook_mail_provider as outlook, outlook_mail_setup as setup
from imperium.pilot import microsoft_todo_provider as todo, microsoft_todo_setup as shared
from imperium.pilot.contracts import ProviderError
from imperium.pilot.outlook_mail_connection import OutlookMailConnectionStore
from imperium.pilot.microsoft_todo_connection import MicrosoftTodoConnectionStore
from imperium.pilot.store import Store
from test_pilot_microsoft_todo_setup import OAuthFixture, ACCOUNT, CLIENT
import test_pilot_microsoft_todo_provider as graph
import test_pilot_outlook_mail_provider as mail

OUTLOOK_CLIENT = "bfbfbfbf-2345-8765-2345-abcdefabcdef"
ROOT_PATH = "/v1.0/me/mailFolders"


class OutlookSetupTests(unittest.TestCase):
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
        self.manager = OutlookMailConnectionStore(
            self.directory / "outlook-mail",
            Fernet.generate_key(),
            current_epoch=lambda account: self.store.read_admission_epoch(outlook.NAMESPACE, account),
            on_change=self.store.apply_external_read_connection_change,
            clock=lambda: self.now,
        )
        self.peer = MicrosoftTodoConnectionStore(
            self.directory / "microsoft-todo",
            Fernet.generate_key(),
            current_epoch=lambda account: self.store.read_admission_epoch(todo.NAMESPACE, account),
            on_change=self.store.apply_external_read_connection_change,
            clock=lambda: self.now,
        )

    @contextmanager
    def fixture(self, *, tenant=graph.TENANT, **kwargs):
        client = shared.PublicClient(OUTLOOK_CLIENT, tenant, "outlook-mail")
        fixture = OAuthFixture(self, client=client, access_token=mail.TOKEN, **kwargs)
        try:
            yield fixture
        finally:
            fixture.close()
            self.assertFalse(fixture.failed)
            self.assertEqual(fixture.pending, [])
            self.assertFalse(any("/messages" in path or "/todo/" in path for _, path in fixture.calls))

    def pending(self, fixture, **kwargs):
        return setup.OutlookMailSetup(
            self.store,
            self.manager,
            ACCOUNT,
            fixture.client,
            session=fixture.session,
            clock=lambda: self.now,
            monotonic=lambda: time.monotonic() + self.monotonic_offset,
            launch_browser=fixture.launch,
            **kwargs,
        )

    def exact(self, fixture, row=None):
        fixture.pending.extend([*fixture.identity(), mail.folder_response(row), *fixture.identity()])

    def discover(self, fixture, rows, *, continuation=None):
        page = {"value": rows}
        if continuation is not None:
            page["@odata.nextLink"] = continuation
        fixture.pending.extend(
            [
                *fixture.identity(),
                graph.response(
                    ROOT_PATH,
                    page,
                    params={
                        "$select": [outlook.FOLDER_FIELDS],
                        "$top": ["20"],
                        "includeHiddenFolders": ["false"],
                    },
                ),
                *fixture.identity(),
            ]
        )

    def peer_grant(self):
        return self.peer.publish(
            ACCOUNT,
            expected_revision=0,
            expected_epoch=self.store.read_admission_epoch(todo.NAMESPACE, ACCOUNT),
            credentials={
                "subject": graph.SUBJECT,
                "tenant_id": graph.TENANT,
                "scopes": sorted(todo.SCOPES),
                "lists": [{"id": graph.LIST_A, "display_name": "Work"}],
                "access_token": graph.TOKEN,
                "expires_at": self.now + 3600,
            },
        )

    def test_actual_callback_exact_admission_recheck_and_peer(self):
        peer_revision = self.peer_grant()
        with self.fixture(mode="bad-then-ok") as fixture, self.pending(fixture) as pending:
            fixture.pending.extend(fixture.identity())
            self.assertEqual(pending.start()["scopes"], sorted(outlook.SCOPES))
            self.assertEqual(fixture.callback_status, [400, 400, 400, 200])
            self.exact(fixture)
            review = pending.prepare([mail.FOLDER])
            self.assertNotIn(mail.TOKEN, json.dumps(review))
            self.assertIsNone(self.manager.load(ACCOUNT))
            review["folders"][0]["display_name"] = "tampered caller copy"
            # Inbox count drift does not change the reviewed folder identity.
            self.exact(fixture, mail.folder(totalItemCount=11))
            result = pending.confirm(review["digest"])
            self.assertEqual(
                result,
                {
                    "connected": True,
                    "revision": 1,
                    "admitted_folders": 1,
                    "provider_message_read_verified": False,
                },
            )
            self.assertEqual(self.manager.load(ACCOUNT).folder_ids, (mail.FOLDER,))
            self.assertEqual(self.peer.load(ACCOUNT).revision, peer_revision)
            with self.assertRaises(ProviderError):
                pending.confirm(review["digest"])

    def test_picker_partial_filters_hidden_and_search_without_retaining_continuation(self):
        with self.fixture(tenant=outlook.PERSONAL_TENANT) as fixture, self.pending(fixture) as pending:
            fixture.pending.extend(fixture.identity())
            pending.start()
            self.discover(
                fixture,
                [
                    mail.folder(),
                    mail.folder(id="hidden-folder", isHidden=True),
                    mail.folder(id="search-folder", **{"@odata.type": "#microsoft.graph.mailSearchFolder"}),
                ],
                continuation="https://not-a-provider.example/secret-continuation",
            )
            found = pending.discover_folders()
            self.assertEqual(len(found["folders"]), 1)
            self.assertEqual(found["excluded_hidden_or_search"], 2)
            self.assertTrue(found["continuation_reported"])
            self.assertNotIn("secret-continuation", json.dumps(found))
            self.assertNotIn("hidden-folder", json.dumps(found))
            self.assertIsNone(self.manager.load(ACCOUNT))
            self.exact(fixture)
            review = pending.prepare([mail.FOLDER])
            self.exact(fixture)
            pending.confirm(review["digest"])
            self.assertEqual(self.manager.load(ACCOUNT).tenant_id, outlook.PERSONAL_TENANT)
            self.assertNotIn(("GET", graph.ORG_PATH), fixture.calls)

    def test_scope_drift_and_wrong_audience_refuse_before_graph(self):
        for kwargs in (
            {"token_change": {"scope": "User.Read Tasks.Read"}},
            {"token_change": {"scope": "User.Read Mail.Read"}},
            {"token_change": {"scope": "User.Read Mail.ReadBasic offline_access"}},
            {"claims_change": {"aud": CLIENT}},
        ):
            with (
                self.subTest(kwargs=kwargs),
                self.fixture(**kwargs) as fixture,
                self.pending(fixture) as pending,
            ):
                with self.assertRaises(ProviderError):
                    pending.start()
                self.assertIsNone(self.manager.load(ACCOUNT))
                self.assertEqual(len(fixture.calls), 2)

    def test_stale_folder_and_revoke_never_publish(self):
        with self.fixture() as fixture, self.pending(fixture) as pending:
            fixture.pending.extend(fixture.identity())
            pending.start()
            self.exact(fixture)
            review = pending.prepare([mail.FOLDER])
            self.exact(fixture, mail.folder(displayName="Renamed"))
            with self.assertRaisesRegex(ProviderError, "selected-folder-changed"):
                pending.confirm(review["digest"])
            self.assertIsNone(self.manager.load(ACCOUNT))
        with self.fixture() as fixture, self.pending(fixture) as pending:
            fixture.pending.extend(fixture.identity())
            pending.start()
            self.exact(fixture)
            review = pending.prepare([mail.FOLDER])
            self.manager.revoke(
                ACCOUNT,
                expected_revision=0,
                expected_epoch=self.store.read_admission_epoch(outlook.NAMESPACE, ACCOUNT),
            )
            calls = len(fixture.calls)
            with self.assertRaises(ProviderError):
                pending.confirm(review["digest"])
            self.assertEqual(len(fixture.calls), calls)
            self.assertIsNone(self.manager.load(ACCOUNT))

    def test_picker_cannot_admit_unselected_reference_or_alias(self):
        for bad in (["inbox"], [mail.OTHER]):
            with self.subTest(bad=bad), self.fixture() as fixture, self.pending(fixture) as pending:
                fixture.pending.extend(fixture.identity())
                pending.start()
                self.discover(fixture, [mail.folder()])
                pending.discover_folders()
                with self.assertRaises(ProviderError):
                    pending.prepare(bad)
                self.assertIsNone(self.manager.load(ACCOUNT))

    def test_cross_profile_code_not_consumed_and_one_use(self):
        todo_client = shared.PublicClient(CLIENT, graph.TENANT)
        outlook_client = shared.PublicClient(OUTLOOK_CLIENT, graph.TENANT, "outlook-mail")
        proof = shared._Code(
            "fixture-code",
            "fixture-verifier",
            "fixture-nonce",
            setup.REDIRECT_REGISTRATION.replace("localhost", "localhost:43210"),
            self.now,
            "outlook-mail",
            OUTLOOK_CLIENT,
            graph.TENANT,
        )
        with self.assertRaises(ProviderError):
            proof.consume(todo_client)
        self.assertEqual(proof.consume(outlook_client), ("fixture-code", "fixture-verifier"))
        with self.assertRaises(ProviderError):
            proof.consume(outlook_client)
        with self.assertRaises(ProviderError):
            setup.OutlookMailSetup(self.store, self.manager, ACCOUNT, todo_client)

    def test_existing_revision_explicit_replace_and_current_subject_pin(self):
        self.manager.publish(
            ACCOUNT,
            expected_revision=0,
            expected_epoch=self.store.read_admission_epoch(outlook.NAMESPACE, ACCOUNT),
            credentials={
                "subject": graph.SUBJECT,
                "tenant_id": graph.TENANT,
                "scopes": sorted(outlook.SCOPES),
                "folder_ids": [mail.FOLDER],
                "access_token": mail.TOKEN,
                "expires_at": self.now + 3600,
            },
        )
        with self.fixture() as fixture:
            with self.assertRaisesRegex(ProviderError, "explicit-replacement"):
                self.pending(fixture)
            self.assertEqual(fixture.calls, [])
        with (
            self.fixture(claims_change={"oid": graph.WRONG}) as fixture,
            self.pending(fixture, replace_existing=True) as pending,
        ):
            with self.assertRaisesRegex(ProviderError, "prior-identity"):
                pending.start()
            self.assertEqual(self.manager.load(ACCOUNT).subject, graph.SUBJECT)

    def test_distinct_client_configuration(self):
        client = shared.PublicClient(OUTLOOK_CLIENT, graph.TENANT, "outlook-mail")
        own = {"client_id": OUTLOOK_CLIENT}
        setup._client_config(
            {"outlook_mail": own, "microsoft_todo": {"enabled": True, "client_id": CLIENT}}, client
        )
        for peer in ({"enabled": True}, {"enabled": True, "client_id": OUTLOOK_CLIENT}):
            with self.assertRaises(ProviderError):
                setup._client_config({"outlook_mail": own, "microsoft_todo": peer}, client)

    def test_private_terminal_consent_review_and_final_cancellation(self):
        config = self.directory / "owner.json"
        config.write_text(
            json.dumps(
                {
                    "version": 1,
                    "state_directory": str(self.directory),
                    "outlook_mail": {"enabled": True, "client_id": OUTLOOK_CLIENT},
                }
            ),
            encoding="utf-8",
        )
        with self.fixture() as fixture, self.pending(fixture) as pending:
            fixture.pending.extend(fixture.identity())
            self.discover(fixture, [mail.folder()])
            self.exact(fixture)
            answers = iter(["READ ONLY", "LIST FOLDERS", "1", ""])
            display = []
            with (
                patch(
                    "imperium.pilot.config.build_outlook_mail_services",
                    return_value=(self.manager, None, outlook.CAPABILITIES),
                ),
                patch.object(setup, "OutlookMailSetup", return_value=pending),
            ):
                result = setup.interactive_setup(
                    config,
                    ACCOUNT,
                    fixture.client,
                    discover=True,
                    replace_existing=False,
                    tty=True,
                    read=lambda _: next(answers),
                    write=display.append,
                )
            self.assertTrue(result["cancelled"])
            self.assertIsNone(self.manager.load(ACCOUNT))
            visible = " ".join(display)
            self.assertIn(mail.FOLDER, visible)
            self.assertIn("one root page", visible)
            self.assertNotIn(mail.TOKEN, visible)

    def test_terminal_requires_explicit_signin_and_private_tty(self):
        config = self.directory / "owner.json"
        config.write_text(
            json.dumps(
                {
                    "version": 1,
                    "state_directory": str(self.directory),
                    "outlook_mail": {"enabled": True, "client_id": OUTLOOK_CLIENT},
                }
            ),
            encoding="utf-8",
        )
        with self.fixture() as fixture, self.pending(fixture) as pending:
            with (
                patch(
                    "imperium.pilot.config.build_outlook_mail_services",
                    return_value=(self.manager, None, outlook.CAPABILITIES),
                ),
                patch.object(setup, "OutlookMailSetup", return_value=pending),
            ):
                with self.assertRaises(ProviderError):
                    setup.interactive_setup(
                        config,
                        ACCOUNT,
                        fixture.client,
                        discover=True,
                        replace_existing=False,
                        tty=False,
                        read=lambda _: "READ ONLY",
                        write=lambda _: None,
                    )
                result = setup.interactive_setup(
                    config,
                    ACCOUNT,
                    fixture.client,
                    discover=True,
                    replace_existing=False,
                    tty=True,
                    read=lambda _: "",
                    write=lambda _: None,
                )
            self.assertTrue(result["cancelled"])
            self.assertEqual(fixture.calls, [])
            self.assertIsNone(self.manager.load(ACCOUNT))
