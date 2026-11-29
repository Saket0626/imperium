"""Actual disposable HTTP fixtures, no live Crossref requests or owner data."""

from contextlib import contextmanager
from copy import deepcopy
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from threading import Thread
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from imperium.pilot import crossref_public_provider as cr, crossref_public_plan as plan
from imperium.pilot.contracts import ProviderError


ARGS = {"doi": "10.5555/fixture.2026/a-1"}
UA = "VANCE-Reference-Fixture/1.0"


class CrossrefPublicTests(unittest.TestCase):
    def setUp(self):
        self.mono, self.now, self.authorized = 100.0, 1794854000.0, True
        self.gate = cr.CrossrefRateGate(monotonic=lambda: self.mono, wall_clock=lambda: self.now)
        self.calls = []
        self.item = {
            "DOI": "10.5555/FIXTURE.2026/A-1",
            "title": ["A literal <i>synthetic title</i>", "Alternate title"],
            "author": [
                {
                    "given": "Zoë",
                    "family": "Example",
                    "ORCID": "https://orcid.invalid/not-projected",
                    "affiliation": [{"name": "Omitted institution"}],
                },
                {"name": "Synthetic group"},
                *({"family": f"Fixture {i}"} for i in range(8)),
            ],
            "issued": {"date-parts": [[2024, 2, 29]]},
            "container-title": ["Synthetic Journal"],
            "publisher": "Synthetic Publisher",
        }

    def response(self, item=None):
        return {
            "status": "ok",
            "message-type": "work-list",
            "message-version": "1.0.0",
            "message": {
                "total-results": 1,
                "items-per-page": 1,
                "items": [deepcopy(self.item if item is None else item)],
                "facets": {},
                "query": {"start-index": 0, "search-terms": None},
            },
        }

    def admission(self, args=ARGS, reviewed=True):
        return cr.admit("a" * 32, 2, 7, args, public_doi_reviewed=reviewed, now=self.mono)

    def connector(self, admission=None):
        return cr.CrossrefDoiConnector(
            admission or self.admission(), UA, self.gate, clock=lambda: self.now, monotonic=lambda: self.mono
        )

    def read(self, connector=None, args=ARGS):
        return (connector or self.connector()).execute(
            cr.DOI_GET, args, "fixture-operation", lambda: self.authorized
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
                    "Content-Type": "application/vnd.crossref-api-message+json; charset=utf-8",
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
            with patch.object(cr, "API", f"http://127.0.0.1:{http.server_port}"):
                yield calls
        finally:
            http.shutdown()
            http.server_close()
            thread.join(2)
            self.assertFalse(thread.is_alive())

    def test_exact_single_filtered_get_bounded_projection_and_audit(self):
        admitted = self.admission({"doi": ARGS["doi"].upper()})
        with self.server(
            self.response(),
            headers={
                "Set-Cookie": "ignore=fixture",
                "X-Rate-Limit-Limit": "1",
                "X-Rate-Limit-Interval": "1s",
            },
        ) as calls:
            result = self.read(self.connector(admitted))
        self.assertEqual(
            calls,
            [
                (
                    "/v1/works",
                    {"filter": ["doi:" + ARGS["doi"]], "rows": ["1"], "select": [cr.SELECT]},
                    UA,
                    None,
                    None,
                    "application/json",
                    "identity",
                )
            ],
        )
        self.assertEqual(result.provider, cr.PROVIDER)
        self.assertIsNone(result.external_id)
        self.assertTrue(plan.receipt_matches(admitted, ARGS, result.as_dict()))
        self.assertFalse(plan.receipt_matches(self.admission(), ARGS, result))
        display = cr.transient_display(cr.DOI_GET, ARGS, result, now=self.now)
        record = display["record"]
        self.assertEqual(record["title"], "A literal <i>synthetic title</i>")
        self.assertEqual(record["titles_reported"], 2)
        self.assertEqual(record["issued_year"], 2024)
        self.assertEqual(record["container_title"], "Synthetic Journal")
        self.assertEqual(record["publisher"], "Synthetic Publisher")
        self.assertEqual(record["authors"][0], {"given": "Zoë", "family": "Example", "name": None})
        self.assertEqual(record["authors"][1], {"given": None, "family": None, "name": "Synthetic group"})
        self.assertEqual(
            (record["authors_reported"], len(record["authors"]), record["authors_omitted"]), (10, 8, 2)
        )
        serialized = json.dumps(display)
        for forbidden in (
            "ORCID",
            "Omitted institution",
            "orcid.invalid",
            admitted.review_id,
            "Alternate title",
            "Fixture 7",
        ):
            self.assertNotIn(forbidden, serialized)
        self.assertFalse(display["paper_content_retrieved"])
        audit = cr.durable_audit_receipt(cr.DOI_GET, ARGS, result.as_dict())
        self.assertEqual(
            set(audit), {"provider", "operation", "verified", "retrieved_at", "provider_metadata_persisted"}
        )
        self.assertNotIn(ARGS["doi"], json.dumps(audit))
        self.assertNotIn("title", cr.render_crossref_receipt(cr.DOI_GET, ARGS, result))
        self.assertIsNone(cr.transient_display(cr.DOI_GET, ARGS, result, now=self.now + cr.DISPLAY_SECONDS))

    def test_exact_literal_admission_and_no_reuse_or_wrong_query(self):
        self.assertEqual(
            plan.exact_arguments('Read Crossref metadata for DOI "10.5555/FIXTURE.2026/A-1"', cr.DOI_GET),
            ARGS,
        )
        for literal in (
            "Read the paper",
            "Read Crossref metadata for DOI https://doi.org/10.5555/fixture.2026/a-1",
            'Read Crossref metadata for DOI "10.5555/fixture" and download it',
        ):
            self.assertIsNone(plan.exact_arguments(literal, cr.DOI_GET))
        for bad in (
            "https://doi.org/10.5555/x",
            "10.5555/../x",
            "10.5555/a?x=1",
            "10.5555/a,doi:10.4444/b",
            "10.5555/a%2Fb",
            "10.5555/a#b",
            "10.5555/a//b",
            "10.5555/☃",
        ):
            self.assert_code("invalid-arguments", lambda: cr.canonical_arguments(cr.DOI_GET, {"doi": bad}))
        self.assert_code("crossref-public-doi-review-required", lambda: self.admission(reviewed=False))
        self.assert_code(
            "crossref-app-user-agent-required", lambda: cr.validate_user_agent("private@example.test")
        )
        admission = self.admission()
        with self.server(self.response()) as calls:
            self.assert_code(
                "crossref-doi-not-reviewed",
                lambda: self.read(self.connector(admission), {"doi": "10.5555/other"}),
            )
            self.assert_code("crossref-review-consumed", lambda: self.read(self.connector(admission)))
            self.assertEqual(calls, [])
            self.authorized = False
            self.assert_code("permission-revoked", self.read)
            self.assertEqual(calls, [])

    def test_wrong_count_wrong_doi_unexpected_fields_and_not_found(self):
        wrong = deepcopy(self.item)
        wrong["DOI"] = "10.5555/other"
        for response, code in (
            (self.response(wrong), "crossref-exact-record-unverified"),
            (self.response(self.item | {"abstract": "Not requested"}), "crossref-response-invalid"),
            (
                self.response(self.item | {"link": [{"URL": "https://never-follow.invalid"}]}),
                "crossref-response-invalid",
            ),
            (self.response() | {"message-type": "work"}, "crossref-response-invalid"),
            (
                self.response() | {"message": {"total-results": 2, "items": [self.item]}},
                "crossref-exact-record-unverified",
            ),
            (self.response() | {"message": {"total-results": 0, "items": []}}, "crossref-record-not-found"),
            (
                self.response()
                | {"message": {"total-results": 1, "items": [self.item], "next-cursor": "ignored"}},
                "crossref-response-invalid",
            ),
        ):
            self.mono += 10
            with self.subTest(code=code), self.server(response) as calls:
                self.assert_code(code, self.read)
            self.assertEqual(len(calls), 1)

    def test_missing_and_invalid_optional_metadata(self):
        with self.server(self.response({"DOI": ARGS["doi"]})):
            result = self.read()
        record = result.data["record"]
        self.assertEqual(
            record,
            {
                "title": None,
                "titles_reported": None,
                "container_title": None,
                "container_titles_reported": None,
                "publisher": None,
                "issued_year": None,
                "authors": [],
                "authors_reported": None,
                "authors_omitted": None,
            },
        )
        for field, malformed in (
            ("title", "not array"),
            ("author", ["not object"]),
            ("issued", {"date-parts": [[2026, 2, 30]]}),
            ("issued", {"date-parts": [[True]]}),
            ("publisher", "x" * 513),
            ("title", ["é" * 385]),
            ("author", [{"given": "\x00"}]),
        ):
            self.mono += 10
            with self.subTest(field=field), self.server(self.response(self.item | {field: malformed})):
                self.assert_code("crossref-response-invalid", self.read)

    def test_redirect_size_content_encoding_and_duplicate_json(self):
        for data, status, headers, code in (
            ({}, 302, {"Location": "https://never-follow.invalid"}, "crossref-http-error"),
            ({}, 200, {"Content-Type": "text/html"}, "crossref-response-invalid"),
            ({}, 200, {"Content-Encoding": "gzip"}, "crossref-response-invalid"),
            (b"x" * (cr.MAX_RESPONSE + 1), 200, {}, "crossref-response-too-large"),
            (b"x" * (cr.MAX_RESPONSE + 1), 200, {"Content-Length": None}, "crossref-response-too-large"),
            (b'{"status":"ok","status":"error"}', 200, {}, "crossref-response-unavailable"),
        ):
            self.mono += 10
            with self.subTest(code=code), self.server(data, status=status, headers=headers) as calls:
                self.assert_code(code, self.read)
            self.assertEqual(len(calls), 1)

    def test_rate_limit_deadline_and_mid_response_revoke(self):
        with self.server({}, status=429, headers={"Retry-After": "120"}) as calls:
            self.assert_code("crossref-rate-limited", self.read)
            self.mono += 119
            self.assert_code("crossref-local-rate-limited", self.read)
            self.assertEqual(len(calls), 1)
        self.mono += 1
        with self.server(
            self.response(), headers={"X-Rate-Limit-Limit": "1", "X-Rate-Limit-Interval": "20s"}
        ) as calls:
            self.read()
            self.mono += 10
            self.assert_code("crossref-local-rate-limited", self.read)
            self.assertEqual(len(calls), 1)
        self.mono += 10
        expired = self.admission()
        self.mono += cr.REVIEW_SECONDS
        with self.server(self.response()) as calls:
            self.assert_code("crossref-read-deadline", lambda: self.read(self.connector(expired)))
            self.assertEqual(calls, [])
        with self.server(self.response(), callback=lambda: setattr(self, "authorized", False)) as calls:
            self.assert_code("permission-revoked", self.read)
            self.assertEqual(len(calls), 1)
        self.authorized = True
        self.mono += 5
        with self.server(self.response(), callback=lambda: setattr(self, "mono", self.mono + cr.MAX_SECONDS)):
            self.assert_code("crossref-read-deadline", self.read)

    def test_tampered_projection_and_review_are_not_admitted(self):
        admission = self.admission()
        with self.server(self.response()):
            result = self.read(self.connector(admission))
        for alter in (
            lambda e: e["data"].update(doi="10.5555/other"),
            lambda e: e["data"]["record"].update(authors_omitted=100),
            lambda e: e["data"]["record"]["authors"][0].update(ORCID="https://invalid.test"),
            lambda e: e["data"]["record"].update(issued_year=True),
            lambda e: e["data"].update(paper_content_retrieved=True),
        ):
            bad = deepcopy(result.as_dict())
            alter(bad)
            self.assertFalse(plan.receipt_matches(admission, ARGS, bad))
            self.assertIsNone(cr.durable_audit_receipt(cr.DOI_GET, ARGS, bad))
            self.assertIsNone(cr.transient_display(cr.DOI_GET, ARGS, bad, now=self.now))
        bad = deepcopy(result.as_dict())
        bad["data"]["review_id"] = "b" * 32
        self.assertFalse(plan.receipt_matches(admission, ARGS, bad))

    def test_active_request_serialized_and_forbidden_blocks_process(self):
        self.gate.reserve()
        self.mono += 10
        with self.server(self.response()) as calls:
            self.assert_code("crossref-local-rate-limited", self.read)
            self.assertEqual(calls, [])
        self.gate.release()
        with self.server({}, status=403) as calls:
            self.assert_code("crossref-access-unavailable", self.read)
            self.mono += 86400
            self.assert_code("crossref-local-rate-limited", self.read)
            self.assertEqual(len(calls), 1)


if __name__ == "__main__":
    unittest.main()
