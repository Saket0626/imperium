"""Actual disposable HTTP Search Console, fixed encoded target and exact query."""

from contextlib import contextmanager
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit, quote
import json
import threading
import unittest
import requests
from cryptography.fernet import Fernet
from imperium.pilot import google_search_console_provider as p
from imperium.pilot.google_search_console_connection import GoogleSearchConsoleConnectionStore
from imperium.pilot.google_search_console_plan import exact_arguments

ACCOUNT = "fixture-owner"
SUBJECT = "fixture-google-sc-subject"
PROPERTY = "sc-domain:synthetic-site.example"
PREFIX = "https://prefix-site.example/"
TOKEN = "synthetic-search-console-oauth-example"
EMAIL = "private-owner@example.invalid"
NOW = 1795899600.0
EXACT = f'Read Google Search Console metadata for property "{PROPERTY}"'
REPORT_EXACT = f'Read Google Search Console web performance for property "{PROPERTY}" on 2026-10-01'
ARGS = {"site_property": PROPERTY}
REPORT_ARGS = ARGS | {"date": "2026-10-01"}
CLICKS = "721563108"
IMPRESSIONS = "9007199254740989"
PRIVATE = "siteOwner"
COUNT = IMPRESSIONS
IDENTITY = "/v1/userinfo"


def property_path(prop):
    return "/webmasters/v3/sites/" + quote(prop, safe="")


def report_path(prop):
    return property_path(prop) + "/searchAnalytics/query"


REPORT_BODY = {
    "startDate": "2026-10-01",
    "endDate": "2026-10-01",
    "dimensions": [],
    "type": "web",
    "aggregationType": "byProperty",
    "rowLimit": 1,
    "startRow": 0,
    "dataState": "final",
}


def identity(**changes):
    return IDENTITY, {"sub": SUBJECT, "email": EMAIL, "email_verified": True} | changes


def metadata(prop=PROPERTY, **changes):
    return property_path(prop), {"siteUrl": prop, "permissionLevel": PRIVATE} | changes


def report(prop=PROPERTY, **changes):
    return report_path(prop), {
        "rows": [
            {
                "clicks": int(CLICKS),
                "impressions": int(IMPRESSIONS),
                "ctr": int(CLICKS) / int(IMPRESSIONS),
                "position": 9.3,
            }
        ],
        "responseAggregationType": "byProperty",
    } | changes


def sequence(with_report=False, prop=PROPERTY):
    return (
        [identity(), metadata(prop)] + ([report(prop)] if with_report else []) + [metadata(prop), identity()]
    )


def credentials(now=NOW):
    return {
        "subject": SUBJECT,
        "property_ids": [PROPERTY, PREFIX],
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
                    outer.calls.append((self.command, path, body))
                    assert (
                        path == expected
                        and self.command == ("POST" if path.endswith("/searchAnalytics/query") else "GET")
                        and not parsed.query
                        and not parsed.fragment
                        and self.headers.get("Authorization") == "Bearer " + TOKEN
                        and self.headers.get("Cookie") is None
                    )
                    assert body == (REPORT_BODY if self.command == "POST" else None)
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
        paths = {
            IDENTITY: "openidconnect.googleapis.com",
            **{
                path: "www.googleapis.com"
                for pr in (PROPERTY, PREFIX)
                for path in (property_path(pr), report_path(pr))
            },
        }
        if (
            split.scheme != "https"
            or paths.get(split.path) != split.netloc
            or split.query
            or split.fragment
            or method != ("POST" if split.path.endswith("/searchAnalytics/query") else "GET")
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


def check_calls(calls, with_report=False, prop=PROPERTY):
    assert [c[1] for c in calls] == [r[0] for r in sequence(with_report, prop)]


class SearchConsoleProviderTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.epoch = 0

        def change(*_):
            self.epoch += 1
            return self.epoch

        self.manager = GoogleSearchConsoleConnectionStore(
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
            connector = p.GoogleSearchConsoleConnector(
                ACCOUNT,
                SUBJECT,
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

    def test_exact_both_property_kinds_and_report(self):
        for op, args, prop in (
            (p.PROPERTY_GET, ARGS, PROPERTY),
            (p.PROPERTY_GET, {"site_property": PREFIX}, PREFIX),
            (p.PERFORMANCE_GET, REPORT_ARGS, PROPERTY),
            (p.PERFORMANCE_GET, REPORT_ARGS | {"site_property": PREFIX}, PREFIX),
        ):
            with self.fixture(sequence(op == p.PERFORMANCE_GET, prop)) as (server, connector):
                evidence = connector.execute(op, args, "fixture", lambda: True)
                check_calls(server.calls, op == p.PERFORMANCE_GET, prop)
                display = p.transient_display(op, args, evidence)
                self.assertEqual(
                    display["property"],
                    {
                        "property_kind": "domain" if prop == PROPERTY else "https-prefix",
                        "permission": PRIVATE,
                    },
                )
                self.assertEqual(
                    display["report"]["impressions"] if display["report"] else None,
                    IMPRESSIONS if op == p.PERFORMANCE_GET else None,
                )
                self.assertNotIn(IMPRESSIONS, json.dumps(p.durable_audit_receipt(op, args, evidence)))
                self.assertNotIn(prop, json.dumps(p.durable_audit_receipt(op, args, evidence)))
        self.assertEqual(self.manager.revoke(ACCOUNT, expected_revision=1, expected_epoch=self.epoch), 2)
        self.assertIsNone(self.manager.load(ACCOUNT))

    def test_invalid_grants(self):
        for change in (
            {"subject": "wrong"},
            {"scopes": self.grant.scopes | {"https://www.googleapis.com/auth/webmasters"}},
            {"expires_at": NOW - 1},
            {"property_ids": ("sc-domain:other.example",)},
        ):
            with (
                self.fixture([], replace(self.grant, **change)) as (_, connector),
                self.assertRaises(p.ProviderError),
            ):
                connector.execute(p.PERFORMANCE_GET, REPORT_ARGS, "fixture", lambda: True)

    def test_invalid_property_or_identity(self):
        for responses in (
            [identity(sub="wrong")],
            [identity(email_verified=False)],
            [identity(), metadata(siteUrl=PREFIX)],
            [identity(), metadata(permissionLevel="siteUnverifiedUser")],
            [identity(), metadata(permissionLevel="siteRestrictedUser")],
            [identity(), metadata(), metadata(permissionLevel="siteFullUser")],
            [identity(), metadata(), metadata(), identity(sub="wrong")],
        ):
            with self.fixture(responses) as (_, connector), self.assertRaises(p.ProviderError):
                connector.execute(p.PROPERTY_GET, ARGS, "fixture", lambda: True)

    def test_uncertain_or_malformed_aggregate(self):
        bad_rows = [
            [],
            [{"clicks": 1, "impressions": 2, "ctr": 0.5, "position": 1, "keys": ["private-query"]}],
            [{"clicks": 9007199254740992, "impressions": 9007199254740992, "ctr": 1, "position": 1}],
            [{"clicks": 1.2, "impressions": 2, "ctr": 0.6, "position": 1}],
            [{"clicks": 3, "impressions": 2, "ctr": 1, "position": 1}],
        ]
        for change in ({"rows": rows} for rows in bad_rows):
            with (
                self.fixture([identity(), metadata(), report(**change)]) as (_, connector),
                self.assertRaises(p.ProviderError),
            ):
                connector.execute(p.PERFORMANCE_GET, REPORT_ARGS, "fixture", lambda: True)
        for change in (
            {"responseAggregationType": "byPage"},
            {"metadata": {"first_incomplete_date": "2026-10-01"}},
            {"rows": [{"clicks": 1, "impressions": 2, "ctr": 0.9, "position": 1}]},
        ):
            with (
                self.fixture([identity(), metadata(), report(**change)]) as (_, connector),
                self.assertRaises(p.ProviderError),
            ):
                connector.execute(p.PERFORMANCE_GET, REPORT_ARGS, "fixture", lambda: True)

    def test_exact_grammar_and_future_day(self):
        self.assertEqual(exact_arguments(EXACT, p.PROPERTY_GET), ARGS)
        self.assertEqual(exact_arguments(REPORT_EXACT, p.PERFORMANCE_GET), REPORT_ARGS)
        for target in (
            "https://synthetic-site.example/path",
            "http://synthetic-site.example/",
            "https://user@synthetic-site.example/",
            "https://synthetic-site.example/?x=1",
            "sc-domain:../other",
            "sc-domain:127.0.0.1",
            "sc-domain:UPPER.example",
            "sc-domain:a..example",
        ):
            self.assertIsNone(
                exact_arguments(
                    f'Read Google Search Console metadata for property "{target}"', p.PROPERTY_GET
                )
            )
        self.assertIsNone(
            exact_arguments(REPORT_EXACT.replace("2026-10-01", "2026-02-29"), p.PERFORMANCE_GET)
        )
        with self.fixture([identity(), metadata()]) as (_, connector), self.assertRaises(p.ProviderError):
            connector.execute(p.PERFORMANCE_GET, ARGS | {"date": "2027-01-01"}, "fixture", lambda: True)
