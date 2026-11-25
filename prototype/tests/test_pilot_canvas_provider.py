"""Actual disposable HTTP exercises of the portable read-only Canvas boundary."""

from contextlib import contextmanager, ExitStack
from dataclasses import replace
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import threading
import unittest
from unittest.mock import patch

from imperium.pilot import canvas_provider as canvas
from imperium.pilot.contracts import ProviderError


ORIGIN = "https://campus.example.test"
ACCOUNT = "local-test-account"
PRINCIPAL = "888"
TOKEN = "fixture-access-token-never-real"
COURSE_PATH = "/api/v1/courses?enrollment_type=student&per_page=10"
ASSIGNMENT_PATH = "/api/v1/courses/42/assignments?per_page=10"


def course(identifier=42, name="Physics"):
    return {
        "id": identifier,
        "name": name,
        "course_code": "PHYS",
        "sis_course_id": "not-returned",
        "syllabus_body": "not-returned",
    }


def assignment(identifier=7, course_id=42, **extra):
    return {"id": identifier, "course_id": course_id, "name": "Worksheet", **extra}


def response(path, body, status=200, headers=None, hook=None):
    payload = body if isinstance(body, bytes) else json.dumps(body).encode()
    return path, status, payload, headers or {}, hook


def next_link(path, **extra):
    return {"Link": f'<{ORIGIN}{path}>; rel="next"', **extra}


class ServerFixture:
    def __init__(self, responses):
        self.responses = list(responses)
        self.requests = []
        self.unexpected = False
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass  # Never print even synthetic Authorization values.

            def do_GET(self):
                outer.requests.append(
                    (
                        self.command,
                        self.path,
                        self.headers.get("Authorization"),
                        self.headers.get("Accept"),
                        self.headers.get("Accept-Encoding"),
                    )
                )
                if not outer.responses:
                    outer.unexpected = True
                    self.send_error(500)
                    return
                path, status, body, headers, hook = outer.responses.pop(0)
                if self.path != path:
                    outer.unexpected = True
                    self.send_error(500)
                    return
                if hook:
                    hook()
                self.send_response(status)
                self.send_header("Content-Type", headers.pop("Content-Type", "application/json"))
                self.send_header("Content-Length", str(len(body)))
                for key, value in headers.items():
                    self.send_header(key, value)
                self.end_headers()
                try:
                    self.wfile.write(body)
                except (OSError, ConnectionError):
                    pass

            def do_POST(self):
                outer.unexpected = True
                self.send_error(405)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(
            target=self.server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True
        )

    def connect(self, host, *, port, timeout, context):
        # Exercise the production request code, but substitute the final
        # socket constructor with this explicit fixture. No DNS/TLS to a school.
        if host != "campus.example.test" or port != 443 or not context.check_hostname:
            self.unexpected = True
            raise ValueError("incorrect fixture origin")
        return HTTPConnection("127.0.0.1", self.server.server_port, timeout=timeout)

    def close(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)


class CanvasProviderTests(unittest.TestCase):
    def setUp(self):
        self.grant = canvas.CanvasGrant(
            ACCOUNT, ORIGIN, PRINCIPAL, 1, frozenset({canvas.COURSES_SCOPE, canvas.ASSIGNMENTS_SCOPE}), TOKEN
        )
        self.allowed = True
        self.loaded = []

    def load(self, account):
        self.loaded.append(account)
        return self.grant

    @contextmanager
    def fixture(self, responses):
        with ExitStack() as guards:
            server = ServerFixture(responses)
            server.thread.start()
            guards.callback(server.close)
            guards.enter_context(patch.object(canvas.http.client, "HTTPSConnection", server.connect))
            connector = canvas.CanvasConnector(ACCOUNT, ORIGIN, PRINCIPAL, self.load)
            guards.callback(connector.close)
            yield connector, server
            self.assertFalse(server.unexpected)
            self.assertFalse(server.responses)
            self.assertTrue(
                all(
                    method == "GET"
                    and auth == "Bearer " + TOKEN
                    and accept == "application/json"
                    and encoding == "identity"
                    for method, _, auth, accept, encoding in server.requests
                )
            )
            self.assertTrue(all(account == ACCOUNT for account in self.loaded))

    def execute(self, connector, operation=canvas.COURSES, args=None):
        return connector.execute(
            operation, {} if args is None else args, "fixture-operation", lambda: self.allowed
        )

    def test_two_page_courses_and_receipt_provenance(self):
        more = COURSE_PATH + "&page=opaque_2"
        with self.fixture(
            [
                response(COURSE_PATH, [course()], headers=next_link(more)),
                response(more, [course("9223372036854775807", "Art")]),
            ]
        ) as (connector, server):
            evidence = self.execute(connector)
            self.assertEqual([row["id"] for row in evidence.data["items"]], ["42", "9223372036854775807"])
            self.assertEqual(evidence.provider, "canvas")
            self.assertEqual(evidence.operation, canvas.COURSES)
            self.assertIsNone(evidence.external_id)
            self.assertTrue(evidence.verified)
            self.assertEqual(evidence.data["institution"], ORIGIN)
            self.assertEqual(evidence.data["canvas_user_id"], PRINCIPAL)
            self.assertEqual(evidence.data["account_id"], ACCOUNT)
            self.assertEqual(evidence.data["connection_revision"], 1)
            self.assertTrue(evidence.data["coverage_complete"])
            self.assertEqual(len(evidence.data["pages"]), 2)
            self.assertTrue(
                all(
                    len(page["sha256"]) == 64 and page["retrieved_at"].endswith("Z")
                    for page in evidence.data["pages"]
                )
            )
            self.assertNotIn("not-returned", repr(evidence))
            self.assertNotIn(TOKEN, repr(evidence))
            self.assertNotIn(TOKEN, repr(self.grant))
            self.assertEqual(len(server.requests), 2)

    def test_assignment_lists_confirm_course_and_project_due_metadata(self):
        more = ASSIGNMENT_PATH + "&page=2"
        with self.fixture(
            [
                response(COURSE_PATH, [course()]),
                response(
                    ASSIGNMENT_PATH,
                    [
                        assignment(
                            due_at="2026-12-01T09:00:00-06:00",
                            description="not-returned",
                            submission={"score": 2},
                        )
                    ],
                    headers=next_link(more),
                ),
                response(
                    more,
                    [
                        assignment(8, "42", due_at=None),
                        assignment(9, due_at="2026-12-02T09:00:00-00:00"),
                        assignment(10),
                    ],
                ),
            ]
        ) as (connector, server):
            evidence = self.execute(connector, canvas.ASSIGNMENTS, {"course_id": "42"})
            self.assertEqual(evidence.external_id, "42")
            self.assertEqual(evidence.data["course"]["name"], "Physics")
            self.assertEqual(len(evidence.data["course_enrollment_pages"]), 1)
            self.assertEqual(
                evidence.data["items"],
                [
                    {
                        "id": "7",
                        "course_id": "42",
                        "title": "Worksheet",
                        "due_state": "value",
                        "due_at": "2026-12-01T09:00:00-06:00",
                        "due_offset_semantics": "explicit-offset-claim",
                    },
                    {"id": "8", "course_id": "42", "title": "Worksheet", "due_state": "null"},
                    {
                        "id": "9",
                        "course_id": "42",
                        "title": "Worksheet",
                        "due_state": "value",
                        "due_at": "2026-12-02T09:00:00-00:00",
                        "due_offset_semantics": "unknown-local-offset",
                    },
                    {"id": "10", "course_id": "42", "title": "Worksheet", "due_state": "missing"},
                ],
            )
            self.assertIn("not independently verified", evidence.data["date_authority"])
            self.assertNotIn("not-returned", repr(evidence))
            self.assertEqual(len(server.requests), 3)

    def test_maximum_pages_is_partial_not_complete(self):
        pages = []
        for number in range(1, canvas.MAX_PAGES + 1):
            path = COURSE_PATH if number == 1 else COURSE_PATH + f"&page={number}"
            pages.append(
                response(path, [course(number)], headers=next_link(COURSE_PATH + f"&page={number + 1}"))
            )
        with self.fixture(pages) as (connector, server):
            data = self.execute(connector).data
            self.assertEqual(data["count"], canvas.MAX_PAGES)
            self.assertFalse(data["coverage_complete"])
            self.assertEqual(len(server.requests), canvas.MAX_PAGES)

    def test_wrong_account_institution_principal_revision_or_scope_never_contacts_server(self):
        original = self.grant
        for replacement in (
            replace(original, account_id="other"),
            replace(original, origin="https://other.example.test"),
            replace(original, canvas_user_id="999"),
            replace(original, revision=0),
            replace(original, scopes=frozenset()),
            replace(original, access_token="invalid\r\nsecret"),
            replace(original, expires_at=1.0),
            None,
        ):
            with self.subTest(replacement=replacement), self.fixture([]) as (connector, server):
                self.grant = replacement
                with self.assertRaises(ProviderError) as error:
                    self.execute(connector)
                self.assertNotIn(TOKEN, str(error.exception))
                self.assertEqual(server.requests, [])

    def test_wrong_course_is_never_read_and_course_id_has_closed_profile(self):
        with self.fixture([response(COURSE_PATH, [course(99)])]) as (connector, server):
            with self.assertRaisesRegex(ProviderError, "course-not-confirmed"):
                self.execute(connector, canvas.ASSIGNMENTS, {"course_id": "42"})
            self.assertEqual(len(server.requests), 1)
        with self.fixture([]) as (connector, server):
            for args in (
                {"course_id": "42/assignments"},
                {"course_id": "00042"},
                {"course_id": 42},
                {"course_id": "9223372036854775808"},
                {},
                {"course_id": "42", "url": "other"},
            ):
                with self.assertRaises(ProviderError):
                    self.execute(connector, canvas.ASSIGNMENTS, args)
            with self.assertRaisesRegex(ProviderError, "unsupported-capability"):
                self.execute(connector, "canvas.assignment.submit", {})
            self.assertEqual(server.requests, [])

    def test_revocation_before_after_dispatch_and_replacement_between_pages(self):
        self.allowed = False
        with self.fixture([]) as (connector, server):
            with self.assertRaisesRegex(ProviderError, "permission-revoked"):
                self.execute(connector)
            self.assertEqual(server.requests, [])
        self.allowed = True
        original = self.grant
        changes = [
            lambda: setattr(self, "grant", None),
            lambda: setattr(self, "grant", replace(original, revision=2)),
            lambda: setattr(self, "allowed", False),
        ]
        for change in changes:
            self.grant, self.allowed = original, True
            with self.fixture(
                [response(COURSE_PATH, [course()], headers=next_link(COURSE_PATH + "&page=2"), hook=change)]
            ) as (connector, server):
                with self.assertRaises(ProviderError):
                    self.execute(connector)
                self.assertEqual(len(server.requests), 1)

    def test_next_link_never_changes_origin_route_filters_or_authentication(self):
        links = [
            '<https://other.example.test/api/v1/courses?enrollment_type=student&per_page=10&page=2>; rel="next"',
            f'<{ORIGIN}/api/v1/users/other/courses?enrollment_type=student&per_page=10&page=2>; rel="next"',
            f'<{ORIGIN}/api/v1/courses?enrollment_type=teacher&per_page=10&page=2>; rel="next"',
            f'<{ORIGIN}{COURSE_PATH}&page=2&access_token={TOKEN}>; rel="next"',
            f'<{ORIGIN}{COURSE_PATH}&page=2>; rel="next", <{ORIGIN}{COURSE_PATH}&page=3>; rel="next"',
        ]
        for link in links:
            with (
                self.subTest(link=link),
                self.fixture([response(COURSE_PATH, [course()], headers={"Link": link})]) as (
                    connector,
                    server,
                ),
            ):
                with self.assertRaisesRegex(ProviderError, "pagination-invalid") as error:
                    self.execute(connector)
                self.assertNotIn(TOKEN, str(error.exception))
                self.assertEqual(len(server.requests), 1)

    def test_duplicate_identifiers_and_cross_course_rows_refuse_all_evidence(self):
        more = COURSE_PATH + "&page=2"
        with self.fixture(
            [response(COURSE_PATH, [course()], headers=next_link(more)), response(more, [course("42")])]
        ) as (connector, _):
            with self.assertRaisesRegex(ProviderError, "response-invalid"):
                self.execute(connector)
        with self.fixture(
            [response(COURSE_PATH, [course()]), response(ASSIGNMENT_PATH, [assignment(course_id=99)])]
        ) as (connector, _):
            with self.assertRaisesRegex(ProviderError, "response-invalid"):
                self.execute(connector, canvas.ASSIGNMENTS, {"course_id": "42"})

    def test_credential_rejection_redirect_rate_limit_and_bounded_payload(self):
        for status, body, headers, expected in [
            (401, {"error": TOKEN}, {}, "reconnect-required"),
            (403, {"error": TOKEN}, {}, "access-denied"),
            (302, b"", {"Location": "https://other.example.test"}, "read-unavailable"),
            (429, {"error": TOKEN}, {}, "read-unavailable"),
            (200, b"[" + b" " * canvas.CAP + b"]", {}, "response-invalid"),
            (200, b'[{"id":42,"id":99,"name":"Course"}]', {}, "response-invalid"),
            (200, [], {"Content-Type": "text/html"}, "response-invalid"),
            (200, [], {"Content-Encoding": "gzip"}, "response-invalid"),
        ]:
            with (
                self.subTest(status=status, expected=expected),
                self.fixture([response(COURSE_PATH, body, status, headers)]) as (connector, server),
            ):
                with self.assertRaisesRegex(ProviderError, expected) as error:
                    self.execute(connector)
                self.assertEqual(error.exception.retryable, status == 429)
                self.assertFalse(error.exception.uncertain)
                self.assertNotIn(TOKEN, str(error.exception))
                self.assertEqual(len(server.requests), 1)

    def test_disallowed_origin_and_closing(self):
        for invalid in (
            "http://campus.example.test",
            "https://campus.example.test:443",
            "https://campus.example.test/path",
            "https://user@campus.example.test",
        ):
            with self.assertRaisesRegex(ProviderError, "institution-invalid"):
                canvas.CanvasConnector(ACCOUNT, invalid, PRINCIPAL, self.load)
        with self.fixture([]) as (connector, server):
            connector.close()
            with self.assertRaisesRegex(ProviderError, "permission-revoked"):
                self.execute(connector)
            self.assertEqual(server.requests, [])


if __name__ == "__main__":
    unittest.main()
