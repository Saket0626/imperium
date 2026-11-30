"""Exact selected Wrike metadata and own channel proof using actual disposable HTTP."""

from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit
import unittest
import requests
from cryptography.fernet import Fernet
from imperium.pilot import wrike_provider as p
from imperium.pilot.wrike_connection import WrikeConnectionStore
from imperium.pilot.wrike_plan import exact_arguments
from test_pilot_google_workspace_provider import FixtureServer, provider

ACCOUNT = "fixture-owner"
SUBJECT = "KUAJ25LC"
WRIKE_ACCOUNT = "ZZAGIITR"
CLIENT = "synthetic-wrike-app"
HOST = "www.wrike.com"
SCHEDULE = "IEAGIITRABCD1234"
TOKEN = "synthetic-wrike-oauth-example"
PRIVATE = "Private schedule <img src=x onerror=forbidden()>"
EMAIL = "private-owner@example.invalid"
NOW = 1795899600.0
EXACT = f'Read Wrike base work schedule ID "{SCHEDULE}"'
ARGS = {"schedule_id": SCHEDULE}
IDENTITY = "/api/v4/contacts"
SCHEDULE_PATH = "/api/v4/workschedules/" + SCHEDULE
DAYS = [
    {"day": day, "capacity_minutes": 480 if day in ("Mon", "Tue", "Wed") else None}
    for day in ("Mon", "Tue", "Wed", "Thu", "Fri")
]


def identity(profile=None, **changes):
    profile = (
        profile
        if profile is not None
        else {
            "accountId": WRIKE_ACCOUNT,
            "active": True,
            "admin": True,
            "email": EMAIL,
            "external": False,
            "owner": True,
            "role": "User",
        }
    )
    return provider(
        IDENTITY,
        {
            "kind": "contacts",
            "data": [
                {
                    "id": SUBJECT,
                    "type": "Person",
                    "me": True,
                    "deleted": False,
                    "workScheduleId": SCHEDULE,
                    "profiles": [profile],
                    "primaryEmail": EMAIL,
                }
                | changes
            ],
        },
    )


def schedule(**changes):
    return provider(
        SCHEDULE_PATH,
        {
            "kind": "workschedules",
            "data": [
                {
                    "id": SCHEDULE,
                    "title": PRIVATE,
                    "scheduleType": "Custom",
                    "workweek": [
                        {"workDays": ["Mon", "Tue", "Wed"], "capacityMinutes": 480},
                        {"workDays": ["Thu", "Fri"]},
                    ],
                }
                | changes
            ],
        },
    )


def sequence():
    return [identity(), schedule(), schedule(), identity()]


def credentials(now=NOW):
    return {
        "subject": SUBJECT,
        "wrike_account_id": WRIKE_ACCOUNT,
        "client_id": CLIENT,
        "api_host": HOST,
        "schedule_id": SCHEDULE,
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
        paths = {IDENTITY: HOST, SCHEDULE_PATH: HOST}
        if (
            method != "GET"
            or split.scheme != "https"
            or paths.get(split.path) != split.netloc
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
    for c in calls:
        assert c["params"] == (
            {"me": ["true"], "fields": ['["workScheduleId"]']} if c["path"] == IDENTITY else {}
        )
        assert c["method"] == "GET" and c["authorization"] == "Bearer " + TOKEN and c["cookie"] is None


class WrikeProviderTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.epoch = 0

        def change(*_):
            self.epoch += 1
            return self.epoch

        self.manager = WrikeConnectionStore(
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
            connector = p.WrikeConnector(
                ACCOUNT,
                SUBJECT,
                WRIKE_ACCOUNT,
                CLIENT,
                HOST,
                SCHEDULE,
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

    def test_exact_schedule_and_revoke(self):
        self.assertEqual(exact_arguments(EXACT, p.SCHEDULE_GET), ARGS)
        with self.fixture(sequence()) as (server, connector):
            e = connector.execute(p.SCHEDULE_GET, ARGS, "fixture", lambda: True)
            check_calls(server.calls)
            self.assertEqual(
                p.transient_display(p.SCHEDULE_GET, ARGS, e),
                {
                    "metadata_retention": "transient-only",
                    "schedule": {"title": PRIVATE, "schedule_type": "Custom", "workdays": DAYS},
                    "actual_availability_verified": False,
                },
            )
            audit = p.durable_audit_receipt(p.SCHEDULE_GET, ARGS, e)
            self.assertNotIn(PRIVATE, str(audit))
            self.assertNotIn(EMAIL, str(e))
        self.manager.revoke(ACCOUNT, expected_revision=self.grant.revision, expected_epoch=self.epoch)
        self.assertIsNone(self.manager.load(ACCOUNT))

    def test_reject_grant_scope_target_host_and_expiry(self):
        for changes in (
            {"scopes": frozenset({"wsReadWrite", "amReadOnlyWorkSchedule"})},
            {"api_host": "evil.example"},
            {"subject": "XXXXXXXX"},
            {"wrike_account_id": "XXXXXXXX"},
            {"client_id": "changed-app"},
            {"schedule_id": "X" * 16},
            {"expires_at": NOW - 1},
            {"expires_at": NOW + 3601},
        ):
            with (
                self.subTest(changes=changes),
                self.fixture([], replace(self.grant, **changes)) as (server, connector),
            ):
                with self.assertRaises(p.ProviderError):
                    connector.execute(p.SCHEDULE_GET, ARGS, "fixture", lambda: True)
                self.assertFalse(server.calls)

    def test_reject_bad_current_owner_or_assignment(self):
        for response in (
            identity(me=False),
            identity(deleted=True),
            identity(id="XXXXXXXX"),
            identity(workScheduleId="X" * 16),
            identity(profiles=[]),
            identity(
                profile={
                    "accountId": WRIKE_ACCOUNT,
                    "active": True,
                    "admin": True,
                    "email": EMAIL,
                    "external": False,
                    "owner": False,
                    "role": "User",
                }
            ),
            identity(currentCostRate=100),
        ):
            with self.fixture([response]) as (_, c):
                with self.assertRaises(p.ProviderError):
                    c.execute(p.SCHEDULE_GET, ARGS, "fixture", lambda: True)

    def test_reject_bad_schedule_or_late_drift(self):
        for response in (
            schedule(id="X" * 16),
            schedule(userIds=["XXXXXXXX"]),
            schedule(scheduleType="unknown"),
            schedule(workweek=[]),
            schedule(workweek=[{"workDays": ["Mon", "Mon"]}]),
            schedule(workweek=[{"workDays": ["Mon"], "capacityMinutes": True}]),
            schedule(workweek=[{"workDays": ["Mon"], "capacityMinutes": 0.5}]),
            schedule(workweek=[{"workDays": ["Mon"], "capacityMinutes": 1441}]),
        ):
            with self.fixture([identity(), response]) as (_, c):
                with self.assertRaises(p.ProviderError):
                    c.execute(p.SCHEDULE_GET, ARGS, "fixture", lambda: True)
        for responses in (
            [identity(), schedule(), schedule(title="changed")],
            [identity(), schedule(), schedule(), identity(me=False)],
        ):
            with self.fixture(responses) as (_, c):
                with self.assertRaises(p.ProviderError):
                    c.execute(p.SCHEDULE_GET, ARGS, "fixture", lambda: True)

