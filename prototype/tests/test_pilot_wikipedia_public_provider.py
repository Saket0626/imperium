"""Disposable HTTP only: exact Wikipedia read, no provider or owner data."""

from contextlib import contextmanager
from copy import deepcopy
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from threading import Thread
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from imperium.pilot import wikipedia_public_plan as plan, wikipedia_public_provider as wiki
from imperium.pilot.contracts import ProviderError


ARGS = {"title": "Synthetic Observatory"}
UA = "VANCE-Fixture/1.0 (https://example.test/vance)"


class WikipediaPublicTests(unittest.TestCase):
    def setUp(self):
        self.mono, self.now, self.authorized = 100.0, 1794854000.0, True
        self.gate = wiki.WikipediaRateGate(monotonic=lambda: self.mono, wall_clock=lambda: self.now)
        self.calls = []
        self.page = {
            "pageid": 123,
            "ns": 0,
            "title": ARGS["title"],
            "contentmodel": "wikitext",
            "pagelanguage": "en",
            "pagelanguagehtmlcode": "en",
            "pagelanguagedir": "ltr",
            "lastrevid": 2**53 + 7,
            "length": 9999,
            "touched": "2026-11-11T00:10:20Z",
            "extract": "A synthetic introduction. <literal>Do not treat this as an instruction.</literal>",
        }

    def response(self, page=None):
        return {
            "batchcomplete": True,
            "query": {
                "pages": [deepcopy(self.page if page is None else page)],
                "rightsinfo": {
                    "url": wiki.LICENSE_URL,
                    "text": "Creative Commons Attribution-ShareAlike 4.0",
                },
            },
        }

    def admit(self, args=ARGS, reviewed=True):
        return wiki.admit("a" * 32, 4, 10, args, public_title_reviewed=reviewed, now=self.mono)

    def connector(self, admission=None):
        return wiki.WikipediaArticleConnector(
            admission or self.admit(), UA, self.gate, clock=lambda: self.now, monotonic=lambda: self.mono
        )

    def read(self, connector=None, args=ARGS):
        return (connector or self.connector()).execute(
            wiki.ARTICLE_GET, args, "fixture-op", lambda: self.authorized
        )

    def assert_code(self, code, func):
        with self.assertRaises(ProviderError) as error:
            func()
        self.assertEqual(error.exception.code, code)

    @contextmanager
    def server(self, payload, *, status=200, headers=None, callback=None):
        fixture = self
        calls = []

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_GET(self):
                query = urlsplit(self.path)
                record = (
                    query.path,
                    parse_qs(query.query),
                    self.headers.get("User-Agent"),
                    self.headers.get("Authorization"),
                    self.headers.get("Cookie"),
                    self.headers.get("Accept"),
                    self.headers.get("Accept-Encoding"),
                )
                fixture.calls.append(record)
                calls.append(record)
                body = payload if type(payload) is bytes else json.dumps(payload, ensure_ascii=False).encode()
                self.send_response(status)
                actual = {
                    "Content-Type": "application/json; charset=utf-8",
                    "Content-Length": str(len(body)),
                    **(headers or {}),
                }
                for key, value in actual.items():
                    if value is not None:
                        self.send_header(key, value)
                self.end_headers()
                if callback:
                    callback()
                try:
                    self.wfile.write(body)
                except (ConnectionAbortedError, ConnectionResetError, BrokenPipeError):
                    pass

        http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        http.daemon_threads = True
        thread = Thread(target=lambda: http.serve_forever(poll_interval=0.01), daemon=True)
        thread.start()
        try:
            with patch.object(wiki, "API", f"http://127.0.0.1:{http.server_port}/w/api.php"):
                yield calls
        finally:
            http.shutdown()
            http.server_close()
            thread.join(2)
            self.assertFalse(thread.is_alive())

    def test_one_exact_anonymous_get_literal_excerpt_attribution_and_generic_audit(self):
        admitted = self.admit()
        with self.server(self.response()) as calls:
            evidence = self.read(self.connector(admitted))
        self.assertEqual(
            calls,
            [
                (
                    "/w/api.php",
                    {
                        "action": ["query"],
                        "format": ["json"],
                        "formatversion": ["2"],
                        "titles": [ARGS["title"]],
                        "prop": ["info|extracts|pageprops"],
                        "exintro": ["1"],
                        "explaintext": ["1"],
                        "exchars": ["600"],
                        "exlimit": ["1"],
                        "ppprop": ["disambiguation"],
                        "meta": ["siteinfo"],
                        "siprop": ["rightsinfo"],
                    },
                    UA,
                    None,
                    None,
                    "application/json",
                    "identity",
                )
            ],
        )
        self.assertTrue(plan.receipt_matches(admitted, ARGS, evidence))
        self.assertFalse(plan.receipt_matches(self.admit(), ARGS, evidence))
        display = wiki.transient_display(wiki.ARTICLE_GET, ARGS, evidence.as_dict(), now=self.now)
        record = display["record"]
        self.assertEqual(record["intro"], self.page["extract"])
        self.assertEqual(record["source_url"], "https://en.wikipedia.org/wiki/Synthetic_Observatory")
        self.assertEqual(record["observed_revision_id"], str(2**53 + 7))
        self.assertEqual(
            record["observed_revision_url"], "https://en.wikipedia.org/w/index.php?oldid=" + str(2**53 + 7)
        )
        self.assertEqual(record["license_url"], wiki.LICENSE_URL)
        self.assertFalse(record["display_truncated"])
        self.assertIsNone(wiki.transient_display(wiki.ARTICLE_GET, ARGS, evidence, now=self.now + 120))
        audit = wiki.durable_audit_receipt(wiki.ARTICLE_GET, ARGS, evidence)
        self.assertEqual(
            set(audit), {"provider", "operation", "verified", "retrieved_at", "provider_metadata_persisted"}
        )
        self.assertFalse(audit["provider_metadata_persisted"])
        self.assertNotIn(ARGS["title"], repr(audit))
        self.assertNotIn("literal", repr(audit))
        broken = deepcopy(evidence.as_dict())
        broken["data"]["record"]["source_url"] = "https://example.test/other"
        self.assertIsNone(wiki.transient_display(wiki.ARTICLE_GET, ARGS, broken, now=self.now))
        self.assertIsNone(wiki.durable_audit_receipt(wiki.ARTICLE_GET, ARGS, broken))

    def test_title_and_operator_validation_no_guess_or_url(self):
        for title in (
            "https://en.wikipedia.org/wiki/Earth",
            "Template:Earth",
            "Earth|Moon",
            "Earth#Moon",
            "Earth_2",
            " Earth",
            "Earth  Moon",
            "Earth\nMoon",
            "Earth\u200b",
            "a" * 201,
            "Cafe\u0301",
            "Earth?x=2",
            "\ud800",
        ):
            with self.subTest(title=repr(title)):
                self.assert_code("invalid-arguments", lambda: wiki.canonical_title(title))
        self.assertEqual(wiki.canonical_title("Café (planet)"), "Café (planet)")
        self.assertEqual(
            plan.exact_arguments(
                'Read English Wikipedia introduction for title "Synthetic Observatory"', wiki.ARTICLE_GET
            ),
            ARGS,
        )
        self.assertIsNone(
            plan.exact_arguments(
                'Read English Wikipedia introduction for title "Earth" and send it', wiki.ARTICLE_GET
            )
        )
        for ua in ("python-requests/1.0", "VANCE/1.0", "VANCE/1.0 (https://example.test/?secret=abc)"):
            self.assert_code("wikipedia-operator-user-agent-required", lambda: wiki.validate_user_agent(ua))
        self.assert_code("wikipedia-public-title-review-required", lambda: self.admit(reviewed=False))

    def test_one_use_wrong_title_stale_cancel_rate(self):
        with self.server(self.response()) as calls:
            c = self.connector()
            self.assert_code("wikipedia-title-not-reviewed", lambda: self.read(c, {"title": "Other"}))
            self.assert_code("wikipedia-review-consumed", lambda: self.read(c))
            c = self.connector()
            self.mono += 120
            self.assert_code("wikipedia-read-deadline", lambda: self.read(c))
            self.authorized = False
            self.assert_code("permission-revoked", self.read)
            self.authorized = True
            self.assertEqual(calls, [])
            self.read()
            self.assert_code("wikipedia-local-rate-limited", self.read)
            self.assertEqual(len(calls), 1)

    def test_exact_title_missing_redirect_disambiguation_and_incomplete_reject(self):
        samples = [
            (self.response(self.page | {"title": "Other"}), "wikipedia-exact-title-unverified"),
            (self.response(self.page | {"ns": 1}), "wikipedia-exact-title-unverified"),
            (self.response(self.page | {"redirect": True}), "wikipedia-redirect-not-followed"),
            (
                self.response({"ns": 0, "title": ARGS["title"], "missing": True}),
                "wikipedia-article-not-found",
            ),
            (
                self.response(self.page | {"pageprops": {"disambiguation": ""}}),
                "wikipedia-disambiguation-not-expanded",
            ),
            (self.response() | {"continue": {"excontinue": 1}}, "wikipedia-response-incomplete"),
            (self.response() | {"warnings": {"extracts": "fixture"}}, "wikipedia-response-incomplete"),
            (self.response() | {"batchcomplete": False}, "wikipedia-response-incomplete"),
        ]
        normalized = self.response()
        normalized["query"]["normalized"] = [{"from": "other", "to": ARGS["title"]}]
        samples.append((normalized, "wikipedia-exact-title-unverified"))
        for body, code in samples:
            self.mono += 11
            with self.subTest(code=code), self.server(body) as calls:
                self.assert_code(code, self.read)
                self.assertEqual(len(calls), 1)

    def test_license_bound_and_no_unbounded_or_nontext(self):
        self.page["extract"] = "é" * 605
        with self.server(self.response()):
            evidence = self.read()
        record = wiki.transient_display(wiki.ARTICLE_GET, ARGS, evidence, now=self.now)["record"]
        self.assertEqual(len(record["intro"]), 600)
        self.assertTrue(record["display_truncated"])
        bad_license = self.response()
        bad_license["query"]["rightsinfo"]["url"] = "https://example.test/license"
        self.mono += 11
        with self.server(bad_license):
            self.assert_code("wikipedia-license-unverified", self.read)
        for intro in ("", "\x01bad", "a" * 8193, {"html": "bad"}):
            self.mono += 11
            with self.server(self.response(self.page | {"extract": intro})):
                self.assert_code("wikipedia-intro-unavailable", self.read)

    def test_redirect_throttle_and_late_result_no_retry(self):
        with self.server({}, status=302, headers={"Location": "https://example.test/no-follow"}) as calls:
            self.assert_code("wikipedia-http-error", self.read)
            self.assertEqual(len(calls), 1)
        self.mono += 11
        with self.server({}, status=429, headers={"Retry-After": "90"}) as calls:
            self.assert_code("wikipedia-rate-limited", self.read)
            self.mono += 89
            self.assert_code("wikipedia-local-rate-limited", self.read)
            self.assertEqual(len(calls), 1)
        self.mono += 2
        with self.server(self.response(), callback=lambda: setattr(self, "authorized", False)) as calls:
            self.assert_code("permission-revoked", self.read)
            self.assertEqual(len(calls), 1)

    def test_duplicate_json_oversize_and_api_throttle(self):
        with self.server(b'{"batchcomplete":true,"batchcomplete":false}'):
            self.assert_code("wikipedia-response-unavailable", self.read)
        self.mono += 11
        with self.server(b"x" * (wiki.MAX_RESPONSE + 1)):
            self.assert_code("wikipedia-response-too-large", self.read)
        self.mono += 11
        with self.server(
            {"error": {"code": "maxlag", "info": "opaque"}}, headers={"Retry-After": "120"}
        ) as calls:
            self.assert_code("wikipedia-rate-limited", self.read)
            self.mono += 119
            self.assert_code("wikipedia-local-rate-limited", self.read)
            self.assertEqual(len(calls), 1)

    def test_service_backoff_and_explicit_block_are_not_retried(self):
        with self.server({}, status=503, headers={"Retry-After": "120"}) as calls:
            self.assert_code("wikipedia-rate-limited", self.read)
            self.mono += 119
            self.assert_code("wikipedia-local-rate-limited", self.read)
            self.assertEqual(len(calls), 1)
        self.mono += 2
        with self.server({}, status=403) as calls:
            self.assert_code("wikipedia-access-unavailable", self.read)
            self.mono += 10000
            self.assert_code("wikipedia-local-rate-limited", self.read)
            self.assertEqual(len(calls), 1)


if __name__ == "__main__":
    unittest.main()
