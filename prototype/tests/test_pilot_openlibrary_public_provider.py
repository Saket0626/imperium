"""Disposable loopback HTTP evidence for one narrowly reviewed public ISBN lookup."""

from contextlib import contextmanager
from copy import deepcopy
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from threading import Thread
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from imperium.pilot import openlibrary_public_provider as ol, openlibrary_public_plan as plan
from imperium.pilot.contracts import ProviderError

ARGS = {"isbn": "9780140328721"}
UA = "VANCE-Reference-Fixture/1.0"


class OpenLibraryPublicTests(unittest.TestCase):
    def setUp(self):
        self.mono, self.now, self.authorized = 100.0, 1794854000.0, True
        self.gate = ol.OpenLibraryRateGate(monotonic=lambda: self.mono, wall_clock=lambda: self.now)
        self.calls = []
        self.item = {
            "url": "https://openlibrary.org/books/OL7353617M/Book",
            "identifiers": {
                "isbn_13": [ARGS["isbn"]],
                "isbn_10": ["0140328726"],
                "openlibrary": ["OL7353617M"],
            },
            "title": "Synthetic <i>literal book title</i>",
            "subtitle": "Fixture subtitle",
            "authors": [{"name": "Zoë Example", "url": "https://never-follow.invalid/a"}]
            + [{"name": f"Synthetic {i}"} for i in range(9)],
            "publishers": [{"name": "Example Publisher"}],
            "publish_date": "October 1, 1988",
            "number_of_pages": 96,
            "excerpts": [{"text": "Unrequested body text; discard."}],
            "ebooks": [{"preview_url": "https://never-follow.invalid/book"}],
            "cover": {"large": "https://never-follow.invalid/cover"},
        }

    def response(self, item=None):
        return {"ISBN:" + ARGS["isbn"]: deepcopy(self.item if item is None else item)}

    def admission(self, args=ARGS, reviewed=True):
        return ol.admit("a" * 32, 2, 7, args, public_isbn_reviewed=reviewed, now=self.mono)

    def connector(self, admission=None):
        return ol.OpenLibraryIsbnConnector(
            admission or self.admission(), UA, self.gate, clock=lambda: self.now, monotonic=lambda: self.mono
        )

    def read(self, connector=None, args=ARGS):
        return (connector or self.connector()).execute(
            ol.ISBN_GET, args, "fixture-operation", lambda: self.authorized
        )

    def assert_code(self, code, func):
        with self.assertRaises(ProviderError) as checked:
            func()
        self.assertEqual(checked.exception.code, code)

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
                for key, val in actual.items():
                    if val is not None:
                        self.send_header(key, val)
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
            with patch.object(ol, "API", f"http://127.0.0.1:{http.server_port}"):
                yield calls
        finally:
            http.shutdown()
            http.server_close()
            thread.join(2)
            self.assertFalse(thread.is_alive())

    def test_exact_one_get_and_bounded_projection(self):
        admitted = self.admission({"isbn": "978-0-14-032872-1"})
        with self.server(self.response(), headers={"Set-Cookie": "ignore=fixture"}) as calls:
            receipt = self.read(self.connector(admitted))
        self.assertEqual(
            calls,
            [
                (
                    "/api/books",
                    {"bibkeys": ["ISBN:" + ARGS["isbn"]], "jscmd": ["data"], "format": ["json"]},
                    UA,
                    None,
                    None,
                    "application/json",
                    "identity",
                )
            ],
        )
        self.assertTrue(plan.receipt_matches(admitted, ARGS, receipt.as_dict()))
        self.assertFalse(plan.receipt_matches(self.admission(), ARGS, receipt))
        view = ol.transient_display(ol.ISBN_GET, ARGS, receipt, now=self.now)
        record = view["record"]
        self.assertEqual(record["title"], self.item["title"])
        self.assertEqual(record["edition_id"], "OL7353617M")
        self.assertEqual(record["publication_date"], "October 1, 1988")
        self.assertEqual(record["number_of_pages"], 96)
        self.assertEqual(
            (len(record["authors"]), record["authors_reported"], record["authors_omitted"]), (8, 10, 2)
        )
        self.assertEqual(record["authors"][0], "Zoë Example")
        self.assertEqual(record["publishers"], ["Example Publisher"])
        self.assertFalse(view["book_content_requested"])
        raw = json.dumps(view)
        for forbidden in ("Unrequested body text", "never-follow.invalid", admitted.review_id, "Synthetic 8"):
            self.assertNotIn(forbidden, raw)
        audit = ol.durable_audit_receipt(ol.ISBN_GET, ARGS, receipt)
        self.assertEqual(
            set(audit), {"provider", "operation", "verified", "retrieved_at", "provider_metadata_persisted"}
        )
        self.assertNotIn(ARGS["isbn"], json.dumps(audit))
        self.assertIsNone(ol.transient_display(ol.ISBN_GET, ARGS, receipt, now=self.now + ol.DISPLAY_SECONDS))
        tamper = deepcopy(receipt.as_dict())
        tamper["data"]["record"]["authors_omitted"] = 7
        self.assertIsNone(ol.transient_display(ol.ISBN_GET, ARGS, tamper, now=self.now))

    def test_checksum_and_exact_review_no_reuse(self):
        for canonical, typed in (
            ("9780140328721", "978-0-14-032872-1"),
            ("0140328726", "0 140 32872 6"),
            ("080442957X", "0-8044-2957-x"),
        ):
            self.assertEqual(ol.canonical_isbn(typed), canonical)
        for bad in (
            "https://openlibrary.org/isbn/9780140328721",
            "9780140328722",
            "0140328727",
            "978--0140328721",
            "9780140328721\n",
            "9780140328721,ISBN:0140328726",
            "ISBN:9780140328721",
            "０140328726",
            "ISBN",
            "97801403X8721",
        ):
            self.assert_code("invalid-arguments", lambda: ol.canonical_arguments(ol.ISBN_GET, {"isbn": bad}))
        self.assertEqual(
            plan.exact_arguments('Read Open Library metadata for ISBN "978-0-14-032872-1"', ol.ISBN_GET), ARGS
        )
        self.assertIsNone(
            plan.exact_arguments(
                'Read Open Library metadata for ISBN "9780140328721" and download it', ol.ISBN_GET
            )
        )
        self.assert_code("openlibrary-public-isbn-review-required", lambda: self.admission(reviewed=False))
        with self.server(self.response()) as calls:
            admission = self.admission()
            connector = self.connector(admission)
            self.assert_code(
                "openlibrary-isbn-not-reviewed", lambda: self.read(connector, {"isbn": "0140328726"})
            )
            self.assert_code("openlibrary-review-consumed", lambda: self.read(self.connector(admission)))
            self.authorized = False
            self.assert_code("permission-revoked", self.read)
            self.assertEqual(calls, [])

    def test_wrong_key_wrong_isbn_wrong_edition_and_invalid_projection(self):
        cases = [
            ({"ISBN:0140328726": self.item}, "openlibrary-response-invalid"),
            (
                self.response(self.item | {"identifiers": {"isbn_13": ["9780140328722"]}}),
                "openlibrary-isbn-mismatch",
            ),
            (
                self.response(self.item | {"url": "https://never-follow.invalid/books/OL7353617M"}),
                "openlibrary-response-invalid",
            ),
            (
                self.response(
                    self.item | {"identifiers": {"isbn_13": [ARGS["isbn"]], "openlibrary": ["OL2M"]}}
                ),
                "openlibrary-edition-mismatch",
            ),
            (self.response(self.item | {"title": "é" * 385}), "openlibrary-response-invalid"),
            (self.response(self.item | {"authors": [{"name": "a\u0085b"}]}), "openlibrary-response-invalid"),
            (self.response(self.item | {"number_of_pages": True}), "openlibrary-response-invalid"),
            ({}, "openlibrary-record-not-found"),
        ]
        for payload, code in cases:
            self.mono += 61
            with self.subTest(code=code), self.server(payload) as calls:
                self.assert_code(code, self.read)
                self.assertEqual(len(calls), 1)

    def test_transport_failures_bounded_and_no_follow(self):
        cases = [
            (302, b"", {"Location": "/books/OL7353617M.json"}, "openlibrary-http-error"),
            (200, b"{}", {"Content-Type": "text/html"}, "openlibrary-response-invalid"),
            (200, b"{}", {"Content-Encoding": "gzip"}, "openlibrary-response-invalid"),
            (200, b"{}", {"Content-Length": str(ol.MAX_RESPONSE + 1)}, "openlibrary-response-too-large"),
            (200, b'{"a": 1, "a": 2}', {}, "openlibrary-response-unavailable"),
        ]
        for status, data, headers, code in cases:
            self.mono += 61
            with self.subTest(code=code), self.server(data, status=status, headers=headers) as calls:
                self.assert_code(code, self.read)
                self.assertEqual(len(calls), 1)

    def test_rate_quota_and_revoke_during_read_never_publish(self):
        with self.server(self.response()) as calls:
            self.read()
            self.assert_code("openlibrary-local-rate-limited", self.read)
            self.mono += 59
            self.assert_code("openlibrary-local-rate-limited", self.read)
            self.mono += 1
            self.read()
            self.assertEqual(len(calls), 2)
        self.mono += 61
        with self.server({}, status=429, headers={"Retry-After": "120"}) as calls:
            self.assert_code("openlibrary-rate-limited", self.read)
            self.mono += 119
            self.assert_code("openlibrary-local-rate-limited", self.read)
            self.assertEqual(len(calls), 1)
        self.mono += 1
        with self.server(self.response(), callback=lambda: setattr(self, "authorized", False)) as calls:
            self.assert_code("permission-revoked", self.read)
            self.assertEqual(len(calls), 1)


if __name__ == "__main__":
    unittest.main()
