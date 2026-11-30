"""Sentry exact owner-organization and accepted aggregate through real disposable HTTP."""

from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit
import json
import unittest
import requests
from cryptography.fernet import Fernet
from imperium.pilot import sentry_provider as p
from imperium.pilot.sentry_connection import SentryConnectionStore
from imperium.pilot.sentry_plan import exact_arguments
from test_pilot_google_workspace_provider import FixtureServer, provider

ACCOUNT = "fixture-owner"
SUBJECT = "721563108"
ORG = "318937528"
CLIENT = "synthetic-sentry-app"
REGION = "us"
PROJECT = "8327691432"
TOKEN = "synthetic-sentry-oauth-example"
PRIVATE = "Private organization <img src=x onerror=forbidden()>"
EMAIL = "private-owner@example.invalid"
ORG_LINK = "https://synthetic-org.sentry.io"
STAMP = "2026-11-12T18:36:49.240798Z"
NOW = 1795899600.0
COUNT = "9007199254740993"
SLUG = "private-project-slug"
ARGS = {"organization_id": ORG}
REPORT_ARGS = ARGS | {"project_id": PROJECT, "date": "2026-10-01"}
EXACT = f'Read Sentry metadata for organization ID "{ORG}"'
REPORT_EXACT = (
    f'Read Sentry accepted error count for organization ID "{ORG}" project ID "{PROJECT}" on 2026-10-01'
)
SELF = "/api/0/"
ORGS = "/api/0/organizations/"
REPORT = ORGS + ORG + "/stats-summary/"
LINK = f'<https://us.sentry.io{ORGS}?owner=true&query=id%3A{ORG}&per_page=1&cursor=0:0:1>; rel="previous"; results="false"; cursor="0:0:1", <https://us.sentry.io{ORGS}?owner=true&query=id%3A{ORG}&per_page=1&cursor=0:1:0>; rel="next"; results="false"; cursor="0:1:0"'
ORG_PARAMS = {"owner": ["true"], "query": ["id:" + ORG], "per_page": ["1"]}
REPORT_PARAMS = {
    "project": [PROJECT],
    "category": ["error"],
    "outcome": ["accepted"],
    "field": ["sum(quantity)"],
    "start": ["2026-10-01T00:00:00Z"],
    "end": ["2026-10-01T23:59:59Z"],
    "interval": ["1d"],
}


def identity(**changes):
    return provider(
        SELF,
        {
            "version": "0",
            "auth": {"scopes": ["org:read"]},
            "user": {
                "id": SUBJECT,
                "name": "Private fixture actor",
                "email": EMAIL,
                "username": EMAIL,
                "avatarUrl": "https://avatar.example/private",
                "isActive": True,
                "isSuspended": False,
                "isSuperuser": False,
                "isStaff": False,
                "emails": [{"id": "2", "email": EMAIL, "is_verified": True}],
                "options": {"timezone": "UTC"},
            },
        }
        | changes,
    )


def organization(link=LINK, **changes):
    return provider(
        ORGS,
        [
            {
                "id": ORG,
                "name": PRIVATE,
                "slug": "synthetic-org",
                "dateCreated": STAMP,
                "status": {"id": "active", "name": "active"},
                "links": {"organizationUrl": ORG_LINK, "regionUrl": p.REGIONS[REGION]},
                "features": ["fixture"],
                "allowMemberInvite": False,
            }
            | changes
        ],
        headers={"Link": link} if link is not None else {},
    )


def report(**changes):
    return provider(
        REPORT,
        {
            "start": "2026-10-01T00:00:00Z",
            "end": "2026-10-01T23:59:59Z",
            "projects": [
                {
                    "id": int(PROJECT),
                    "slug": SLUG,
                    "stats": [
                        {
                            "category": "error",
                            "outcomes": {"accepted": int(COUNT), "filtered": 0},
                            "totals": {"dropped": 0, "sum(quantity)": int(COUNT)},
                        }
                    ],
                }
            ],
        }
        | changes,
    )


def sequence(with_report=False):
    return [identity(), organization()] + ([report()] if with_report else []) + [organization(), identity()]


def credentials(now=NOW):
    return {
        "subject": SUBJECT,
        "organization_id": ORG,
        "client_id": CLIENT,
        "region": REGION,
        "scopes": ["org:read"],
        "project_ids": [PROJECT],
        "access_token": TOKEN,
        "expires_at": now + 1800,
    }


class LocalSession(requests.Session):
    def __init__(self, fixture):
        super().__init__()
        self.fixture = fixture

    def request(self, method, url, **kwargs):
        split = urlsplit(url)
        hosts = {SELF: "sentry.io", ORGS: "us.sentry.io", REPORT: "us.sentry.io"}
        if (
            method != "GET"
            or split.scheme != "https"
            or hosts.get(split.path) != split.netloc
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


def check_calls(calls, with_report=False):
    assert [c["path"] for c in calls] == [x[0] for x in sequence(with_report)]
    for call in calls:
        assert (
            call["params"]
            == (ORG_PARAMS if call["path"] == ORGS else REPORT_PARAMS if call["path"] == REPORT else {})
            and call["method"] == "GET"
            and call["authorization"] == "Bearer " + TOKEN
            and call["cookie"] is None
        )


class SentryProviderTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.epoch = 0

        def change(*_):
            self.epoch += 1
            return self.epoch

        self.manager = SentryConnectionStore(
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
            connector = p.SentryConnector(
                ACCOUNT,
                SUBJECT,
                ORG,
                CLIENT,
                REGION,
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

    def test_exact_metadata_and_aggregate(self):
        for op, args, exact in ((p.ORG_GET, ARGS, EXACT), (p.ERROR_COUNT, REPORT_ARGS, REPORT_EXACT)):
            self.assertEqual(exact_arguments(exact, op), args)
            with self.fixture(sequence(op == p.ERROR_COUNT)) as (server, connector):
                evidence = connector.execute(op, args, "fixture", lambda: True)
                check_calls(server.calls, op == p.ERROR_COUNT)
                result = p.transient_display(op, args, evidence)
                self.assertEqual(
                    result["organization"], {"title": PRIVATE, "created_at": STAMP, "status": "active"}
                )
                self.assertEqual(
                    result["report"]["accepted_errors"] if result["report"] else None,
                    COUNT if op == p.ERROR_COUNT else None,
                )
                for v in (PRIVATE, EMAIL, ORG_LINK, SLUG, COUNT, SUBJECT, ORG, CLIENT, PROJECT):
                    self.assertNotIn(v, json.dumps(p.durable_audit_receipt(op, args, evidence)))
        self.assertEqual(self.manager.revoke(ACCOUNT, expected_revision=1, expected_epoch=self.epoch), 2)
        self.assertIsNone(self.manager.load(ACCOUNT))
        self.assertEqual(self.manager._row(ACCOUNT)[2:], ("revoked", None))

    def test_wrong_actor_actual_scope_and_owner_page(self):
        base = identity()[1]["user"]
        wrong = [
            identity(user=None),
            identity(auth=None),
            identity(auth={"scopes": ["org:read", "project:read"]}),
            identity(auth={"scopes": ["org:read", "org:read"]}),
            identity(user=base | {"id": "999"}),
            identity(user=base | {"isActive": False}),
            identity(user=base | {"isSuspended": True}),
            identity(user=base | {"isSuperuser": True}),
            identity(user=base | {"isStaff": True}),
        ]
        for resp in wrong:
            with self.fixture([resp]) as (_, connector), self.assertRaises(p.ProviderError):
                connector.execute(p.ORG_GET, ARGS, "fixture", lambda: True)
        for resp in (
            organization(id="999"),
            organization(status={"id": "pending_deletion", "name": "pending_deletion"}),
            organization(links={"regionUrl": "https://de.sentry.io"}),
            organization(link=None),
            organization(link=LINK.replace('rel="next"; results="false"', 'rel="next"; results="true"')),
            organization(link="malformed"),
            provider(ORGS, [], headers={"Link": LINK}),
            provider(ORGS, organization()[1] * 2, headers={"Link": LINK}),
            organization(projects=[{"securityToken": "unexpected"}]),
        ):
            with self.fixture([identity(), resp]) as (_, connector), self.assertRaises(p.ProviderError):
                connector.execute(p.ORG_GET, ARGS, "fixture", lambda: True)

    def test_wrong_coverage_and_report(self):
        proj = report()[1]["projects"][0]
        stat = proj["stats"][0]
        changes = (
            {"start": "2026-10-02T00:00:00Z"},
            {"end": "2026-10-02T00:00:00Z"},
            {"projects": []},
            {"projects": [proj, proj]},
            {"projects": [proj | {"id": 999}]},
            {"projects": [proj | {"stats": [stat | {"category": "transaction"}]}]},
            {"projects": [proj | {"stats": [stat | {"outcomes": {"accepted": int(COUNT), "filtered": 1}}]}]},
            {"projects": [proj | {"stats": [stat | {"outcomes": {"accepted": True}}]}]},
            {"projects": [proj | {"stats": [stat | {"totals": {"dropped": 0, "sum(quantity)": 1}}]}]},
            {"projects": [proj | {"stats": [stat | {"outcomes": {"accepted": 2**63}}]}]},
        )
        for change in changes:
            with (
                self.fixture([identity(), organization(), report(**change)]) as (_, connector),
                self.assertRaises(p.ProviderError),
            ):
                connector.execute(p.ERROR_COUNT, REPORT_ARGS, "fixture", lambda: True)
        for responses in (
            [identity(), organization(), organization(name="changed")],
            [identity(), organization(), organization(), identity(auth={"scopes": ["org:write"]})],
        ):
            with self.fixture(responses) as (_, connector), self.assertRaises(p.ProviderError):
                connector.execute(p.ORG_GET, ARGS, "fixture", lambda: True)

    def test_expired_scope_wrong_target_no_http_and_date(self):
        for change in (
            {"subject": "999"},
            {"organization_id": "999"},
            {"client_id": "wrong"},
            {"region": "de"},
            {"scopes": self.grant.scopes | {"org:write"}},
            {"expires_at": NOW - 1},
            {"project_ids": ("999",)},
        ):
            with (
                self.fixture([], replace(self.grant, **change)) as (_, connector),
                self.assertRaises(p.ProviderError),
            ):
                connector.execute(p.ERROR_COUNT, REPORT_ARGS, "fixture", lambda: True)
        with self.fixture([]) as (_, connector), self.assertRaises(p.ProviderError):
            connector.execute(p.ORG_GET, {"organization_id": "999"}, "fixture", lambda: True)
        with self.fixture([identity(), organization()]) as (_, connector), self.assertRaises(p.ProviderError):
            connector.execute(p.ERROR_COUNT, REPORT_ARGS | {"date": "2027-01-01"}, "fixture", lambda: True)
        for value in ("https://invalid.example", "999,123", "01", "../999"):
            self.assertIsNone(exact_arguments(EXACT.replace(ORG, value), p.ORG_GET))
