"""Signed fixture Outlook OAuth plus exact setup-only calendar admission."""

from contextlib import contextmanager
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import patch

from cryptography.fernet import Fernet

from imperium.pilot import outlook_calendar_provider as outlook, outlook_calendar_setup as setup
from imperium.pilot import microsoft_todo_provider as todo, microsoft_todo_setup as shared
from imperium.pilot.contracts import ProviderError
from imperium.pilot.outlook_calendar_connection import OutlookCalendarConnectionStore
from imperium.pilot.microsoft_todo_connection import MicrosoftTodoConnectionStore
from imperium.pilot.store import Store
from test_pilot_microsoft_todo_setup import OAuthFixture, ACCOUNT, CLIENT
import test_pilot_microsoft_todo_provider as graph
import test_pilot_outlook_calendar_provider as cal
from imperium.pilot import read_providers, store as store_module, outlook_mail_provider as mail
from imperium.pilot.outlook_mail_connection import OutlookMailConnectionStore


OUTLOOK_CLIENT = "cfcfcfcf-2345-8765-2345-abcdefabcdef"
MAIL_CLIENT = "bfbfbfbf-2345-8765-2345-abcdefabcdef"
KEY_REF = "VANCE_OUTLOOK_CALENDAR_SETUP_FIXTURE_ENCRYPTION_KEY"
MAIL_KEY_REF = "VANCE_OUTLOOK_MAIL_SETUP_FIXTURE_ENCRYPTION_KEY"
SPEC = read_providers.ReadProvider(
    outlook.NAMESPACE,
    outlook.PROVIDER,
    "outlook_calendar",
    "outlook_calendar",
    "outlook_calendar_provider",
    "OutlookCalendarConnector",
    "outlook_calendar_connection",
    "OutlookCalendarConnectionStore",
    frozenset(outlook.CAPABILITIES),
    (("outlook-calendar", "Outlook Calendar"),),
    "Connected Outlook Calendar account",
    ("outlook calendar account",),
    "outlook-calendar",
    "microsoft_subject",
    ("outlook-calendar", outlook.NAMESPACE),
    ("outlook-calendar:%", "outlook-calendar-read:%"),
    "outlook_calendar_plan",
    ("subject", "tenant_id"),
)

ROOT_PATH = "/v1.0/me/calendars"


class OutlookSetupTests(unittest.TestCase):
    def setUp(self):
        if outlook.NAMESPACE not in read_providers.BY_NAMESPACE:
            self.enterContext(patch.dict(read_providers.BY_NAMESPACE, {outlook.NAMESPACE: SPEC}))
            self.enterContext(
                patch.dict(store_module._READ_PROVIDER_OPERATIONS, {outlook.NAMESPACE: SPEC.operations})
            )
            self.enterContext(
                patch.dict(store_module._READ_PROVIDER_NAMES, {outlook.NAMESPACE: outlook.PROVIDER})
            )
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
        self.manager = OutlookCalendarConnectionStore(
            self.directory / "outlook-calendar",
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

        self.mail = OutlookMailConnectionStore(
            self.directory / "outlook-mail",
            Fernet.generate_key(),
            current_epoch=lambda account: self.store.read_admission_epoch(mail.NAMESPACE, account),
            on_change=self.store.apply_external_read_connection_change,
            clock=lambda: self.now,
        )

    @contextmanager
    def fixture(self, *, tenant=graph.TENANT, **kwargs):
        client = shared.PublicClient(OUTLOOK_CLIENT, tenant, "outlook-calendar")
        fixture = OAuthFixture(self, client=client, access_token=cal.TOKEN, **kwargs)
        try:
            yield fixture
        finally:
            fixture.close()
            self.assertFalse(fixture.failed)
            self.assertEqual(fixture.pending, [])
            self.assertFalse(
                any(
                    "/calendarView" in path or "/todo/" in path or "/mailFolders" in path
                    for _, path in fixture.calls
                )
            )

    def pending(self, fixture, **kwargs):
        return setup.OutlookCalendarSetup(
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
        fixture.pending.extend([*fixture.identity(), cal.calendar_response(row), *fixture.identity()])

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
                        "$select": [outlook.CALENDAR_FIELDS],
                        "$top": ["20"],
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
        mail_before = self.mail.load(ACCOUNT)
        with self.fixture(mode="bad-then-ok") as fixture, self.pending(fixture) as pending:
            fixture.pending.extend(fixture.identity())
            self.assertEqual(pending.start()["scopes"], sorted(outlook.SCOPES))
            self.assertEqual(fixture.callback_status, [400, 400, 400, 200])
            self.exact(fixture)
            review = pending.prepare([cal.CALENDAR])
            self.assertNotIn(cal.TOKEN, json.dumps(review))
            self.assertIsNone(self.manager.load(ACCOUNT))
            review["calendars"][0]["name"] = "tampered caller copy"
            # Caller review copy cannot change the privately retained exact review.
            self.exact(fixture)
            result = pending.confirm(review["digest"])
            self.assertEqual(
                result,
                {
                    "connected": True,
                    "revision": 1,
                    "admitted_calendars": 1,
                    "identity_and_calendar_metadata_verified": True,
                    "provider_event_read_verified": False,
                },
            )
            self.assertEqual(self.manager.load(ACCOUNT).calendar_ids, (cal.CALENDAR,))
            self.assertEqual(self.peer.load(ACCOUNT).revision, peer_revision)
            self.assertEqual(self.mail.load(ACCOUNT), mail_before)
            with self.assertRaises(ProviderError):
                pending.confirm(review["digest"])

    def test_picker_partial_filters_shared_without_retaining_continuation(self):
        with self.fixture(tenant=outlook.PERSONAL_TENANT) as fixture, self.pending(fixture) as pending:
            fixture.pending.extend(fixture.identity())
            pending.start()
            self.discover(
                fixture,
                [
                    cal.calendar(),
                    cal.calendar(id="shared-calendar", name="Private shared", isSharedWithMe=True),
                ],
                continuation="https://not-a-provider.example/secret-continuation",
            )
            found = pending.discover_calendars()
            self.assertEqual(len(found["calendars"]), 1)
            self.assertEqual(found["excluded_shared"], 1)
            self.assertTrue(found["continuation_reported"])
            self.assertNotIn("secret-continuation", json.dumps(found))
            self.assertNotIn("shared-calendar", json.dumps(found))
            self.assertIsNone(self.manager.load(ACCOUNT))
            self.exact(fixture)
            review = pending.prepare([cal.CALENDAR])
            self.exact(fixture)
            pending.confirm(review["digest"])
            self.assertEqual(self.manager.load(ACCOUNT).tenant_id, outlook.PERSONAL_TENANT)
            self.assertNotIn(("GET", graph.ORG_PATH), fixture.calls)

    def test_scope_drift_and_wrong_audience_refuse_before_graph(self):
        for kwargs in (
            {"token_change": {"scope": "User.Read Tasks.Read"}},
            {"token_change": {"scope": "User.Read Mail.ReadBasic"}},
            {"token_change": {"scope": "User.Read Calendars.Read.Shared"}},
            {"token_change": {"refresh_token": "unexpected"}},
            {"token_change": {"scope": "User.Read Calendars.Read"}},
            {"token_change": {"scope": "User.Read Calendars.ReadBasic offline_access"}},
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

    def test_stale_calendar_never_publish(self):
        with self.fixture() as fixture, self.pending(fixture) as pending:
            fixture.pending.extend(fixture.identity())
            pending.start()
            self.exact(fixture)
            review = pending.prepare([cal.CALENDAR])
            self.exact(fixture, cal.calendar(name="Renamed"))
            with self.assertRaisesRegex(ProviderError, "selected-calendar-changed"):
                pending.confirm(review["digest"])
            self.assertIsNone(self.manager.load(ACCOUNT))

    def test_metadata_only_operation_review_and_expired_confirmation(self):
        with self.fixture() as fixture, self.pending(fixture, operations=(outlook.CALENDAR_GET,)) as pending:
            fixture.pending.extend(fixture.identity())
            pending.start()
            self.exact(fixture)
            review = pending.prepare([cal.CALENDAR])
            self.assertEqual(review["operations"], [outlook.CALENDAR_GET])
            self.assertEqual(review["calendars"][0]["calendar_id"], cal.CALENDAR)
            calls = len(fixture.calls)
            self.monotonic_offset += shared.MAX_REVIEW_SECONDS + 1
            with self.assertRaisesRegex(ProviderError, "review-changed-or-expired"):
                pending.confirm(review["digest"])
            self.assertEqual(len(fixture.calls), calls)
            self.assertIsNone(self.manager.load(ACCOUNT))
        self.monotonic_offset = 0.0
        with self.fixture() as fixture, self.pending(fixture) as pending:
            fixture.pending.extend(fixture.identity())
            pending.start()
            self.exact(fixture)
            review = pending.prepare([cal.CALENDAR])
            fixture.pending.extend(
                [*fixture.identity(), cal.calendar_response(cal.calendar(isSharedWithMe=True))]
            )
            with self.assertRaisesRegex(ProviderError, "resource-mismatch"):
                pending.confirm(review["digest"])
            self.assertIsNone(self.manager.load(ACCOUNT))

    def test_picker_malformed_shared_metadata_and_duplicate_ids_refuse(self):
        for rows in (
            [cal.calendar(), cal.calendar()],
            [
                cal.calendar(
                    id="SharedFixture=", isSharedWithMe=True, owner={"address": "private@example.test"}
                )
            ],
        ):
            with self.subTest(rows=rows), self.fixture() as fixture, self.pending(fixture) as pending:
                fixture.pending.extend(fixture.identity())
                pending.start()
                fixture.pending.extend(
                    [
                        *fixture.identity(),
                        graph.response(
                            ROOT_PATH,
                            {"value": rows},
                            params={"$select": [outlook.CALENDAR_FIELDS], "$top": ["20"]},
                        ),
                    ]
                )
                with self.assertRaisesRegex(ProviderError, "discovery-invalid"):
                    pending.discover_calendars()
                self.assertIsNone(self.manager.load(ACCOUNT))

    def test_revoke_after_review_never_publish(self):
        with self.fixture() as fixture, self.pending(fixture) as pending:
            fixture.pending.extend(fixture.identity())
            pending.start()
            self.exact(fixture)
            review = pending.prepare([cal.CALENDAR])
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
        for bad in (["default"], [cal.OTHER]):
            with self.subTest(bad=bad), self.fixture() as fixture, self.pending(fixture) as pending:
                fixture.pending.extend(fixture.identity())
                pending.start()
                self.discover(fixture, [cal.calendar()])
                pending.discover_calendars()
                with self.assertRaises(ProviderError):
                    pending.prepare(bad)
                self.assertIsNone(self.manager.load(ACCOUNT))

    def test_cross_profile_code_not_consumed_and_one_use(self):
        todo_client = shared.PublicClient(CLIENT, graph.TENANT)
        mail_client = shared.PublicClient(MAIL_CLIENT, graph.TENANT, "outlook-mail")
        outlook_client = shared.PublicClient(OUTLOOK_CLIENT, graph.TENANT, "outlook-calendar")
        self.assertEqual(outlook_client.callback_path, "/vance-outlook-calendar")
        self.assertEqual(set(outlook_client.read_scopes), outlook.SCOPES)
        self.assertNotIn("Mail.ReadBasic", outlook_client.scope_text)
        self.assertNotIn("Tasks.Read", outlook_client.scope_text)
        proof = shared._Code(
            "fixture-code",
            "fixture-verifier",
            "fixture-nonce",
            setup.REDIRECT_REGISTRATION.replace("localhost", "localhost:43210"),
            self.now,
            "outlook-calendar",
            OUTLOOK_CLIENT,
            graph.TENANT,
        )
        for peer in (todo_client, mail_client):
            with self.assertRaises(ProviderError):
                proof.consume(peer)
        self.assertEqual(proof.consume(outlook_client), ("fixture-code", "fixture-verifier"))
        with self.assertRaises(ProviderError):
            proof.consume(outlook_client)
        with self.assertRaises(ProviderError):
            setup.OutlookCalendarSetup(self.store, self.manager, ACCOUNT, todo_client)

    def test_existing_revision_explicit_replace_and_current_subject_pin(self):
        self.manager.publish(
            ACCOUNT,
            expected_revision=0,
            expected_epoch=self.store.read_admission_epoch(outlook.NAMESPACE, ACCOUNT),
            credentials={
                "subject": graph.SUBJECT,
                "tenant_id": graph.TENANT,
                "scopes": sorted(outlook.SCOPES),
                "calendar_ids": [cal.CALENDAR],
                "access_token": cal.TOKEN,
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

    def test_distinct_client_configuration_and_reverse_key_checks(self):
        from imperium.pilot import outlook_mail_setup

        client = shared.PublicClient(OUTLOOK_CLIENT, graph.TENANT, "outlook-calendar")
        own = {"client_id": OUTLOOK_CLIENT, "encryption_key_env": KEY_REF}
        setup._client_config(
            {
                "outlook_calendar": own,
                "microsoft_todo": {"enabled": True, "client_id": CLIENT},
                "outlook_mail": {
                    "enabled": True,
                    "client_id": MAIL_CLIENT,
                    "encryption_key_env": MAIL_KEY_REF,
                },
            },
            client,
        )
        for name in ("microsoft_todo", "outlook_mail"):
            for peer in (
                {"enabled": True},
                {"enabled": True, "client_id": OUTLOOK_CLIENT},
                {"enabled": True, "client_id": CLIENT, "encryption_key_env": KEY_REF.lower()},
            ):
                with self.assertRaises(ProviderError):
                    setup._client_config({"outlook_calendar": own, name: peer}, client)
        with patch.dict("os.environ", {KEY_REF: "synthetic-key-value", MAIL_KEY_REF: "synthetic-key-value"}):
            with self.assertRaises(ProviderError):
                setup._client_config(
                    {
                        "outlook_calendar": own,
                        "outlook_mail": {"client_id": MAIL_CLIENT, "encryption_key_env": MAIL_KEY_REF},
                    },
                    client,
                )
        for name, profile, peer_client in (
            ("microsoft_todo", "todo", CLIENT),
            ("outlook_mail", "outlook-mail", MAIL_CLIENT),
        ):
            caller = shared.PublicClient(peer_client, graph.TENANT, profile)
            for bad in (
                {"enabled": True},
                {"enabled": True, "client_id": peer_client},
                {"enabled": True, "client_id": OUTLOOK_CLIENT, "encryption_key_env": MAIL_KEY_REF.lower()},
            ):
                config = {
                    name: {"enabled": True, "client_id": peer_client, "encryption_key_env": MAIL_KEY_REF},
                    "outlook_calendar": bad,
                }
                with self.assertRaises(ProviderError):
                    if profile == "todo":
                        shared._independent_setup_config(config, caller, "todo", require_own=False)
                    else:
                        outlook_mail_setup._client_config(config, caller)

    def test_private_terminal_consent_review_and_final_cancellation(self):
        config = self.directory / "owner.json"
        config.write_text(
            json.dumps(
                {
                    "version": 1,
                    "state_directory": str(self.directory),
                    "outlook_calendar": {
                        "enabled": True,
                        "client_id": OUTLOOK_CLIENT,
                        "encryption_key_env": KEY_REF,
                    },
                }
            ),
            encoding="utf-8",
        )
        with self.fixture() as fixture, self.pending(fixture) as pending:
            fixture.pending.extend(fixture.identity())
            self.discover(fixture, [cal.calendar()])
            self.exact(fixture)
            answers = iter(["READ ONLY", "LIST CALENDARS", "1", ""])
            display = []
            with (
                patch(
                    "imperium.pilot.config.build_outlook_calendar_services",
                    return_value=(self.manager, None, outlook.CAPABILITIES),
                    create=True,
                ),
                patch.object(setup, "OutlookCalendarSetup", return_value=pending),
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
            self.assertIn(cal.CALENDAR, visible)
            self.assertIn("bounded metadata page", visible)
            self.assertNotIn(cal.TOKEN, visible)

    def test_terminal_requires_explicit_signin_and_private_tty(self):
        config = self.directory / "owner.json"
        config.write_text(
            json.dumps(
                {
                    "version": 1,
                    "state_directory": str(self.directory),
                    "outlook_calendar": {
                        "enabled": True,
                        "client_id": OUTLOOK_CLIENT,
                        "encryption_key_env": KEY_REF,
                    },
                }
            ),
            encoding="utf-8",
        )
        with self.fixture() as fixture, self.pending(fixture) as pending:
            with (
                patch(
                    "imperium.pilot.config.build_outlook_calendar_services",
                    return_value=(self.manager, None, outlook.CAPABILITIES),
                    create=True,
                ),
                patch.object(setup, "OutlookCalendarSetup", return_value=pending),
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
