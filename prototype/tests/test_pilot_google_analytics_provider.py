"""GA4 exact bounded metadata and aggregate actual disposable HTTP."""

from contextlib import contextmanager
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit, parse_qs
import json
import threading
import unittest
import requests
from cryptography.fernet import Fernet
from imperium.pilot import google_analytics_provider as p
from imperium.pilot.google_analytics_connection import GoogleAnalyticsConnectionStore
from imperium.pilot.google_analytics_plan import exact_arguments

ACCOUNT = "fixture-owner"
SUBJECT = "fixture-google-analytics-subject"
TENANT = "318937528"
PROPERTY = "8327691432"
TOKEN = "synthetic-analytics-oauth-example"
PRIVATE = "Private property <img src=x onerror=forbidden()>"
EMAIL = "private-owner@example.invalid"
NOW = 1795899600.0
EXACT = f'Read Google Analytics metadata for property ID "{PROPERTY}"'
REPORT_EXACT = (
    f'Read Google Analytics active users for property ID "{PROPERTY}" from 2026-10-01 through 2026-10-31'
)
ARGS = {"property_id": PROPERTY}
REPORT_ARGS = ARGS | {"start_date": "2026-10-01", "end_date": "2026-10-31"}
COUNT = "9007199254740993"
IDENTITY = "/v1/userinfo"
ADMIN_ACCOUNT = "/v1beta/accounts/" + TENANT
ADMIN_PROPERTY = "/v1beta/properties/" + PROPERTY
DATA = ADMIN_PROPERTY + ":runReport"
REPORT_BODY = {
    "metrics": [{"name": "activeUsers"}],
    "dateRanges": [{"startDate": "2026-10-01", "endDate": "2026-10-31"}],
    "limit": "1",
    "keepEmptyRows": True,
}


def identity(**changes):
    return (IDENTITY, {"sub": SUBJECT, "email": EMAIL, "email_verified": True} | changes)


def account(**changes):
    return (ADMIN_ACCOUNT, {"name": "accounts/" + TENANT, "deleted": False} | changes)


def metadata(**changes):
    return (
        ADMIN_PROPERTY,
        {
            "name": "properties/" + PROPERTY,
            "parent": "accounts/" + TENANT,
            "account": "accounts/" + TENANT,
            "propertyType": "PROPERTY_TYPE_ORDINARY",
            "displayName": PRIVATE,
            "timeZone": "America/Chicago",
            "currencyCode": "USD",
            "serviceLevel": "GOOGLE_ANALYTICS_STANDARD",
        }
        | changes,
    )


def report(**changes):
    return (
        DATA,
        {
            "metricHeaders": [{"name": "activeUsers", "type": "TYPE_INTEGER"}],
            "rows": [{"metricValues": [{"value": COUNT}]}],
            "rowCount": 1,
            "metadata": {"timeZone": "America/Chicago", "currencyCode": "USD"},
            "kind": "analyticsData#runReport",
        }
        | changes,
    )


def sequence(with_report=False):
    return (
        [identity(), account(), metadata()]
        + ([report()] if with_report else [])
        + [metadata(), account(), identity()]
    )


def credentials(now=NOW):
    return {
        "subject": SUBJECT,
        "analytics_account_id": TENANT,
        "property_ids": [PROPERTY],
        "scopes": sorted(p.SCOPES),
        "access_token": TOKEN,
        "expires_at": now + 1800,
    }


class FixtureServer:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []
        self.unexpected = False
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def serve(self):
                try:
                    parsed = urlsplit(self.path)
                    path = parsed.path
                    expected, value = outer.responses.pop(0)
                    body = (
                        json.loads(self.rfile.read(int(self.headers.get("Content-Length", "0"))))
                        if self.command == "POST"
                        else None
                    )
                    params = parse_qs(parsed.query)
                    outer.calls.append((self.command, path, params, body))
                    assert (
                        path == expected
                        and self.command == ("POST" if path == DATA else "GET")
                        and self.headers.get("Authorization") == "Bearer " + TOKEN
                        and self.headers.get("Cookie") is None
                    )
                    assert params == (
                        {"fields": ["name,deleted"]}
                        if path == ADMIN_ACCOUNT
                        else {"fields": [p.PROPERTY_FIELDS]}
                        if path == ADMIN_PROPERTY
                        else {}
                    )
                    assert body == (REPORT_BODY if path == DATA else None)
                    raw = json.dumps(value).encode()
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(raw)))
                    self.end_headers()
                    self.wfile.write(raw)
                except Exception:
                    outer.unexpected = True
                    self.send_error(500)

            do_GET = serve
            do_POST = serve

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(
            target=self.server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True
        )

    def close(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(2)


class LocalSession(requests.Session):
    def __init__(self, fixture):
        super().__init__()
        self.fixture = fixture

    def request(self, method, url, **kwargs):
        split = urlsplit(url)
        expected = {
            IDENTITY: "openidconnect.googleapis.com",
            ADMIN_ACCOUNT: "analyticsadmin.googleapis.com",
            ADMIN_PROPERTY: "analyticsadmin.googleapis.com",
            DATA: "analyticsdata.googleapis.com",
        }
        if (
            split.scheme != "https"
            or expected.get(split.path) != split.netloc
            or split.query
            or split.fragment
            or method != ("POST" if split.path == DATA else "GET")
            or self.trust_env
            or self.verify is not True
            or kwargs.get("allow_redirects") is not False
            or kwargs.get("stream") is not True
        ):
            self.fixture.unexpected = True
            raise AssertionError("unexpected request")
        return super().request(
            method, f"http://127.0.0.1:{self.fixture.server.server_port}" + split.path, **kwargs
        )


def check_calls(calls, with_report=False):
    assert [c[1] for c in calls] == [r[0] for r in sequence(with_report)]


class AnalyticsProviderTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.epoch = 0

        def change(*_):
            self.epoch += 1
            return self.epoch

        self.manager = GoogleAnalyticsConnectionStore(
            Path(temp.name),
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
            connector = p.GoogleAnalyticsConnector(
                ACCOUNT,
                SUBJECT,
                TENANT,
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

    def test_metadata_and_report(self):
        for op, args, exact in ((p.PROPERTY_GET, ARGS, EXACT), (p.ACTIVE_USERS, REPORT_ARGS, REPORT_EXACT)):
            self.assertEqual(exact_arguments(exact, op), args)
            with self.fixture(sequence(op == p.ACTIVE_USERS)) as (server, connector):
                evidence = connector.execute(op, args, "fixture", lambda: True)
                check_calls(server.calls, op == p.ACTIVE_USERS)
                display = p.transient_display(op, args, evidence)
                self.assertEqual(display["property"]["title"], PRIVATE)
                self.assertEqual(
                    display["report"]["active_users"] if display["report"] else None,
                    COUNT if op == p.ACTIVE_USERS else None,
                )
                self.assertNotIn(PRIVATE, json.dumps(p.durable_audit_receipt(op, args, evidence)))
                self.assertNotIn(COUNT, json.dumps(p.durable_audit_receipt(op, args, evidence)))
        self.assertEqual(self.manager.revoke(ACCOUNT, expected_revision=1, expected_epoch=self.epoch), 2)
        self.assertIsNone(self.manager.load(ACCOUNT))

    def test_negative_grants(self):
        for change in (
            {"analytics_account_id": "999"},
            {"subject": "wrong"},
            {"scopes": frozenset({"https://www.googleapis.com/auth/analytics.edit"})},
            {"expires_at": NOW - 1},
            {"property_ids": ("999",)},
        ):
            with (
                self.fixture([], replace(self.grant, **change)) as (_, connector),
                self.assertRaises(p.ProviderError),
            ):
                connector.execute(p.ACTIVE_USERS, REPORT_ARGS, "fixture", lambda: True)

    def test_negative_account_property(self):
        for responses in (
            [identity(sub="wrong")],
            [identity(), account(deleted=True)],
            [identity(), account(name="accounts/999")],
            [identity(), account(), metadata(parent="accounts/999")],
            [identity(), account(), metadata(deleteTime="2026-01-01T00:00:00Z")],
            [identity(), account(), metadata(propertyType="PROPERTY_TYPE_ROLLUP")],
            [identity(), account(), metadata(serviceLevel="GOOGLE_ANALYTICS_360")],
            [identity(), account(), metadata(timeZone="wrong")],
            [identity(), account(), metadata(), metadata(timeZone="America/New_York")],
        ):
            with (
                self.subTest(responses=len(responses)),
                self.fixture(responses) as (_, connector),
                self.assertRaises(p.ProviderError),
            ):
                connector.execute(p.PROPERTY_GET, ARGS, "fixture", lambda: True)

    def test_negative_coverage(self):
        for changes in (
            {"rowCount": 0},
            {"dimensionHeaders": [{"name": "userId"}]},
            {"rows": [{"metricValues": [{"value": "-1"}]}]},
            {"metadata": {"timeZone": "America/New_York"}},
            *(
                {"metadata": {"timeZone": "America/Chicago", **warning}}
                for warning in (
                    {"subjectToThresholding": True},
                    {"dataLossFromOtherRow": True},
                    {"samplingMetadatas": [{}]},
                    {"dataTruncationReasons": [{}]},
                    {"schemaRestrictionResponse": {"activeMetricRestrictions": [{}]}},
                    {"emptyReason": "no data"},
                )
            ),
        ):
            with (
                self.fixture([identity(), account(), metadata(), report(**changes)]) as (_, connector),
                self.assertRaises(p.ProviderError),
            ):
                connector.execute(p.ACTIVE_USERS, REPORT_ARGS, "fixture", lambda: True)

    def test_date_and_exact_review(self):
        for start, end in (
            ("2026-02-29", "2026-03-01"),
            ("2026-10-01", "2026-11-01"),
            ("2026-10-31", "2026-10-01"),
        ):
            self.assertIsNone(
                exact_arguments(
                    f'Read Google Analytics active users for property ID "{PROPERTY}" from {start} through {end}',
                    p.ACTIVE_USERS,
                )
            )
        with (
            self.fixture([identity(), account(), metadata()]) as (_, connector),
            self.assertRaises(p.ProviderError),
        ):
            connector.execute(
                p.ACTIVE_USERS,
                ARGS | {"start_date": "2027-01-01", "end_date": "2027-01-01"},
                "fixture",
                lambda: True,
            )
