"""Microsoft Planner exact reviewed group plan, actual disposable HTTP."""

from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit
import json
import unittest
import requests
from cryptography.fernet import Fernet
from imperium.pilot import microsoft_planner_provider as p
from imperium.pilot.microsoft_planner_connection import MicrosoftPlannerConnectionStore
from imperium.pilot.microsoft_planner_plan import exact_arguments
from test_pilot_google_workspace_provider import FixtureServer, provider

ACCOUNT = "fixture-owner"
SUBJECT = "11111111-1111-1111-1111-111111111111"
TENANT = "22222222-2222-2222-2222-222222222222"
GROUP = "33333333-3333-3333-3333-333333333333"
CLIENT = "44444444-4444-4444-4444-444444444444"
APP = "55555555-5555-5555-5555-555555555555"
PLAN = "xqQg5FS2LkCp935s-FIFm2QAFkHM"
TOKEN = "synthetic-planner-oauth-example"
PRIVATE = "Private plan <img src=x onerror=forbidden()>"
GROUP_URL = p.API + "/groups/" + GROUP
STAMP = "2026-11-12T18:36:49.240798Z"
NOW = 1795899600.0
EXACT = f'Read Microsoft Planner metadata for plan ID "{PLAN}"'
ARGS = {"plan_id": PLAN}
ME = "/v1.0/me"
ORGANIZATION = "/v1.0/organization"
PLAN_PATH = "/v1.0/planner/plans/" + PLAN


def identity(**changes):
    return provider(
        ME,
        {"id": SUBJECT, "@odata.context": "https://graph.microsoft.com/v1.0/$metadata#users/$entity"}
        | changes,
    )


def organization(**changes):
    return provider(
        ORGANIZATION,
        {
            "value": [{"id": TENANT}],
            "@odata.context": "https://graph.microsoft.com/v1.0/$metadata#organization",
        }
        | changes,
    )


def metadata(**changes):
    return provider(
        PLAN_PATH,
        {
            "id": PLAN,
            "createdBy": {"application": {"id": APP}, "user": {"id": SUBJECT}},
            "createdDateTime": "2026-11-12T18:36:49.240798Z",
            "container": {
                "@odata.type": "microsoft.graph.plannerPlanContainer",
                "url": GROUP_URL,
                "containerId": GROUP,
                "type": "group",
            },
            "title": PRIVATE,
            "@odata.etag": "fixture-etag",
        }
        | changes,
    )


def sequence():
    return [identity(), organization(), metadata(), metadata(), identity(), organization()]


def credentials(now=NOW):
    return {
        "subject": SUBJECT,
        "tenant_id": TENANT,
        "group_id": GROUP,
        "client_id": CLIENT,
        "plan_ids": [PLAN],
        "scopes": sorted(p.SCOPES),
        "access_token": TOKEN,
        "expires_at": now + 1800,
    }


class LocalSession(requests.Session):
    def __init__(self, fixture):
        super().__init__()
        self.fixture = fixture

    def request(self, method, url, **kwargs):
        split = urlsplit(url)
        if (
            method != "GET"
            or split.scheme != "https"
            or split.netloc != "graph.microsoft.com"
            or split.path not in (ME, ORGANIZATION, PLAN_PATH)
            or split.query
            or split.fragment
            or self.trust_env
            or self.verify is not True
            or kwargs.get("allow_redirects") is not False
            or kwargs.get("stream") is not True
            or any(k in kwargs for k in ("json", "data", "files"))
        ):
            self.fixture.unexpected = True
            raise AssertionError("unexpected fixture request")
        return super().request(
            method, f"http://127.0.0.1:{self.fixture.server.server_port}" + split.path, **kwargs
        )


def check_calls(calls):
    assert [c["path"] for c in calls] == [x[0] for x in sequence()]
    for call in calls:
        assert (
            call["params"] == ({"$select": ["id"]} if call["path"] in (ME, ORGANIZATION) else {})
            and call["method"] == "GET"
            and call["authorization"] == "Bearer " + TOKEN
            and call["cookie"] is None
        )


class PlannerProviderTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.epoch = 0

        def change(*_):
            self.epoch += 1
            return self.epoch

        self.manager = MicrosoftPlannerConnectionStore(
            Path(tmp.name),
            Fernet.generate_key(),
            current_epoch=lambda _: self.epoch,
            on_change=change,
            clock=lambda: NOW,
        )
        self.manager.publish(ACCOUNT, expected_revision=0, expected_epoch=0, credentials=credentials())
        self.grant = self.manager.load(ACCOUNT)

    @contextmanager
    def fixture(self, responses, grant=None):
        server = FixtureServer(responses)
        server.thread.start()
        with LocalSession(server) as session:
            connector = p.MicrosoftPlannerConnector(
                ACCOUNT,
                SUBJECT,
                TENANT,
                GROUP,
                CLIENT,
                self.grant.revision,
                self.grant.account_epoch,
                lambda _: self.grant if grant is None else grant,
                transient_output=True,
                session=session,
                clock=lambda: NOW,
            )
            try:
                yield server, connector
            finally:
                connector.close()
                server.close()
                self.assertFalse(server.unexpected)
                self.assertFalse(server.responses)

    def test_exact_plan_metadata_and_independent_revoke(self):
        self.assertEqual(exact_arguments(EXACT, p.PLAN_GET), ARGS)
        with self.fixture(sequence()) as (server, connector):
            evidence = connector.execute(p.PLAN_GET, ARGS, "fixture", lambda: True)
            check_calls(server.calls)
            display = p.transient_display(p.PLAN_GET, ARGS, evidence)
            self.assertEqual(
                display,
                {
                    "metadata_retention": "transient-only",
                    "plan": {"title": PRIVATE, "created_at": STAMP},
                    "ownership_verified": False,
                    "group_membership_verified": False,
                },
            )
            audit = p.durable_audit_receipt(p.PLAN_GET, ARGS, evidence)
            for v in (PRIVATE, GROUP_URL, SUBJECT, TENANT, GROUP, CLIENT, APP, PLAN):
                self.assertNotIn(v, json.dumps(audit))
        self.assertEqual(self.manager.revoke(ACCOUNT, expected_revision=1, expected_epoch=self.epoch), 2)
        self.assertIsNone(self.manager.load(ACCOUNT))
        self.assertEqual(self.manager._row(ACCOUNT)[2:], ("revoked", None))

    def test_wrong_identity_tenant_creator_or_group(self):
        base = metadata()[1]
        bad_group = "66666666-6666-6666-6666-666666666666"
        for responses in (
            [identity(id=bad_group)],
            [identity(), organization(value=[{"id": bad_group}])],
            [identity(), organization(value=[{"id": TENANT}, {"id": bad_group}])],
            [identity(), organization(**{"@odata.nextLink": "https://invalid.example"})],
            [identity(), organization(), metadata(id="a" * 28)],
            [identity(), organization(), metadata(createdBy={"user": {"id": bad_group}})],
            [identity(), organization(), metadata(createdBy={"application": {"id": APP}})],
            [identity(), organization(), metadata(container=base["container"] | {"containerId": bad_group})],
            [identity(), organization(), metadata(container=base["container"] | {"type": "roster"})],
            [
                identity(),
                organization(),
                metadata(container=base["container"] | {"url": "https://invalid.example"}),
            ],
            [identity(), organization(), metadata(), metadata(title="changed")],
            [identity(), organization(), metadata(), metadata(**{"@odata.etag": "changed"})],
            [identity(), organization(), metadata(), metadata(), identity(id=bad_group)],
            [
                identity(),
                organization(),
                metadata(),
                metadata(),
                identity(),
                organization(value=[{"id": bad_group}]),
            ],
        ):
            with self.fixture(responses) as (_, connector), self.assertRaises(p.ProviderError):
                connector.execute(p.PLAN_GET, ARGS, "fixture", lambda: True)

    def test_unselected_or_malformed_fields_denied(self):
        for change in (
            {"details": {"description": "private"}},
            {"tasks": [{"title": "private"}]},
            {"container": {"type": "group", "url": GROUP_URL}},
            {"createdDateTime": "bad"},
            {"createdBy": {"user": {"id": SUBJECT, "email": "private@example.invalid"}}},
            {"owner": TENANT},
        ):
            with (
                self.fixture([identity(), organization(), metadata(**change)]) as (_, connector),
                self.assertRaises(p.ProviderError),
            ):
                connector.execute(p.PLAN_GET, ARGS, "fixture", lambda: True)

    def test_invalid_grants_and_target_no_http(self):
        for change in (
            {"subject": TENANT},
            {"tenant_id": p.PERSONAL_TENANT},
            {"group_id": CLIENT},
            {"client_id": GROUP},
            {"scopes": self.grant.scopes | {"Tasks.ReadWrite"}},
            {"expires_at": NOW - 1},
            {"plan_ids": ("a" * 28,)},
        ):
            with (
                self.fixture([], replace(self.grant, **change)) as (_, connector),
                self.assertRaises(p.ProviderError),
            ):
                connector.execute(p.PLAN_GET, ARGS, "fixture", lambda: True)
        for target in ("https://invalid.example/" + PLAN, "../" + PLAN, "a,b", "a" * 29):
            self.assertIsNone(
                exact_arguments(f'Read Microsoft Planner metadata for plan ID "{target}"', p.PLAN_GET)
            )
