"""Actual disposable GraphQL HTTP for closed Linear read-only queries."""

from contextlib import contextmanager
from copy import deepcopy
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import threading
import unittest
from urllib.parse import urlsplit

import requests
from imperium.pilot import linear_provider as p, linear_plan as plan
from imperium.pilot.contracts import ProviderError

ACCOUNT = "owner-fixture"
SUBJECT = "11111111-1234-4abc-8def-111111111111"
ORGANIZATION = "22222222-1234-4abc-8def-222222222222"
WRONG = "33333333-1234-4abc-8def-333333333333"
PROJECT = "44444444-1234-4abc-8def-444444444444"
OTHER = "55555555-1234-4abc-8def-555555555555"
STATUS = "66666666-1234-4abc-8def-666666666666"
STATE = "77777777-1234-4abc-8def-777777777777"
ISSUE = "88888888-1234-4abc-8def-888888888888"
SECOND = "99999999-1234-4abc-8def-999999999999"
TOKEN = "synthetic-linear-user-oauth-fixture-token"
NOW = 1795824000.0
UPDATED = "2026-11-28T14:32:03.123456789Z"
PRIVATE_PROJECT = "Private project <img src=x>"
PRIVATE_TITLE = "Handle assignment <script>literal</script>"
REQUEST_ID = "abcdabcd-1234-4abc-8def-abcdefabcdef"
META_ARGS = {"project_id": PROJECT}
PAGE_ARGS = META_ARGS | {"max_results": 2}


def viewer(**changes):
    return {
        "id": SUBJECT,
        "active": True,
        "app": False,
        "isMe": True,
        "archivedAt": None,
        "organization": {"id": ORGANIZATION},
    } | changes


def identity(user=None, *, organization=ORGANIZATION, **kwargs):
    return response(
        "identity",
        {"viewer": viewer() if user is None else user, "organization": {"id": organization}},
        **kwargs,
    )


def project(**changes):
    return {
        "id": PROJECT,
        "name": PRIVATE_PROJECT,
        "archivedAt": None,
        "trashed": None,
        "updatedAt": UPDATED,
        "status": {"id": STATUS, "name": "In progress", "type": "started"},
    } | changes


def issue(issue_id=ISSUE, **changes):
    return {
        "id": issue_id,
        "identifier": "ENG-12",
        "title": PRIVATE_TITLE,
        "archivedAt": None,
        "trashed": None,
        "updatedAt": UPDATED,
        "priority": 2.0,
        "dueDate": "2026-12-01",
        "state": {"id": STATE, "name": "In progress", "type": "started"},
        "project": {"id": PROJECT},
    } | changes


def response(kind, data, *, variables=None, status=200, headers=None, hook=None, raw=None):
    query = {"identity": p.IDENTITY_QUERY, "project": p.PROJECT_QUERY, "issues": p.ISSUES_QUERY}[kind]
    if variables is None:
        variables = (
            {}
            if kind == "identity"
            else {"projectId": PROJECT}
            if kind == "project"
            else {"projectId": PROJECT, "first": 2}
        )
    value = json.dumps({"data": data}).encode() if raw is None else raw
    return {"query": query, "variables": variables}, value, status, headers or {}, hook


def project_response(value=None, **kwargs):
    return response("project", {"project": project() if value is None else value}, **kwargs)


def page_response(rows, *, continuation=False, limit=2, parent=None, **kwargs):
    resource = project() if parent is None else parent
    return response(
        "issues",
        {"project": resource | {"issues": {"nodes": rows, "pageInfo": {"hasNextPage": continuation}}}},
        variables={"projectId": PROJECT, "first": limit},
        **kwargs,
    )


def metadata_reads(value=None):
    return [identity(), project_response(value), identity()]


def page_reads(rows, *, continuation=False, limit=2):
    return [
        identity(),
        project_response(),
        page_response(rows, continuation=continuation, limit=limit, headers={"x-request-id": REQUEST_ID}),
        project_response(),
        identity(),
    ]


class FixtureServer:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []
        self.unexpected = False
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                return

            def do_GET(self):
                outer.unexpected = True
                self.send_error(405)

            def do_POST(self):
                try:
                    length = int(self.headers["Content-Length"])
                    assert length < 8192 and self.path == "/graphql"
                    assert self.headers.get("Authorization") == "Bearer " + TOKEN
                    assert self.headers.get("Content-Type") == "application/json"
                    assert (
                        self.headers.get("Accept-Encoding") == "identity"
                        and self.headers.get("Cookie") is None
                    )
                    body = json.loads(self.rfile.read(length))
                    outer.calls.append(body)
                    expected, raw, status, headers, hook = outer.responses.pop(0)
                    assert body == expected and set(body) == {"query", "variables"}
                    assert body["query"].startswith("query VanceLinear")
                    if hook:
                        hook()
                    self.send_response(status)
                    headers = dict(headers)
                    self.send_header("Content-Type", headers.pop("Content-Type", "application/json"))
                    self.send_header("Content-Length", str(len(raw)))
                    for key, value in headers.items():
                        self.send_header(key, value)
                    self.end_headers()
                    try:
                        self.wfile.write(raw)
                    except OSError:
                        pass
                except (AssertionError, ValueError, KeyError, IndexError, TypeError):
                    outer.unexpected = True
                    self.send_error(500)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(
            target=self.server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True
        )
        self.thread.start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(2)


class LocalSession(requests.Session):
    def __init__(self, fixture):
        super().__init__()
        self.fixture = fixture

    def request(self, method, url, **kwargs):
        parsed = urlsplit(url)
        if (
            method != "POST"
            or parsed.scheme != "https"
            or parsed.netloc != "api.linear.app"
            or parsed.path != "/graphql"
            or parsed.query
            or parsed.fragment
            or self.trust_env
            or not self.verify
            or kwargs.get("allow_redirects") is not False
            or kwargs.get("stream") is not True
            or set(kwargs["json"]) != {"query", "variables"}
            or any(key in kwargs for key in ("params", "data", "files"))
        ):
            self.fixture.unexpected = True
            raise AssertionError("unexpected Linear destination")
        return super().request(
            method, f"http://127.0.0.1:{self.fixture.server.server_port}/graphql", **kwargs
        )


class LinearProviderTests(unittest.TestCase):
    def setUp(self):
        self.grant = p.LinearGrant(
            p.NAMESPACE, ACCOUNT, SUBJECT, ORGANIZATION, 7, 3, p.SCOPES, (PROJECT,), "user", TOKEN, NOW + 600
        )
        self.now = NOW
        self.allowed = True

    @contextmanager
    def fixture(self, responses):
        server = FixtureServer(responses)
        try:
            with LocalSession(server) as session:
                connector = p.LinearReadConnector(
                    ACCOUNT,
                    SUBJECT,
                    ORGANIZATION,
                    7,
                    3,
                    lambda _: self.grant,
                    session=session,
                    clock=lambda: self.now,
                    monotonic=lambda: 10.0,
                )
                try:
                    yield connector, server
                finally:
                    connector.close()
            self.assertFalse(server.unexpected)
            self.assertEqual(server.responses, [])
        finally:
            server.close()

    def execute(self, connector, operation=p.ISSUES_LIST, args=PAGE_ARGS):
        return connector.execute(operation, args, "reviewed-fixture", lambda: self.allowed)

    def refused(self, responses, code, *, operation=p.ISSUES_LIST, args=PAGE_ARGS):
        with self.fixture(responses) as (connector, server):
            with self.assertRaisesRegex(ProviderError, "^" + code + "$"):
                self.execute(connector, operation, args)
            return server.calls

    def test_exact_project_identity_metadata_and_no_raw_reply(self):
        with self.fixture(metadata_reads()) as (connector, server):
            evidence = self.execute(connector, p.PROJECT_GET, META_ARGS)
            self.assertEqual(
                [call["query"] for call in server.calls],
                [p.IDENTITY_QUERY, p.PROJECT_QUERY, p.IDENTITY_QUERY],
            )
        self.assertEqual(evidence.data["project"]["name"]["text"], PRIVATE_PROJECT)
        self.assertFalse(evidence.data["issue_metadata_retrieved"])
        self.assertNotIn("issues", evidence.data)
        self.assertTrue(plan.receipt_matches(self.grant, META_ARGS, evidence.data))
        reply = p.render_linear_receipt(p.PROJECT_GET, META_ARGS, evidence)
        self.assertIn("metadata", reply)
        for secret in (PRIVATE_PROJECT, PROJECT, SUBJECT, ORGANIZATION, TOKEN):
            self.assertNotIn(secret, reply)

    def test_bounded_first_page_visible_exact_membership_and_literal_fields(self):
        rows = [
            issue(title=PRIVATE_TITLE + "X" * 700),
            issue(
                SECOND,
                identifier="ENG-13",
                dueDate=None,
                state={"id": STATE, "name": "Done", "type": "completed"},
                priority=0,
            ),
        ]
        with self.fixture(page_reads(rows, continuation=True)) as (connector, server):
            evidence = self.execute(connector)
            self.assertEqual(
                [call["query"] for call in server.calls],
                [p.IDENTITY_QUERY, p.PROJECT_QUERY, p.ISSUES_QUERY, p.PROJECT_QUERY, p.IDENTITY_QUERY],
            )
            self.assertEqual(server.calls[2]["variables"], {"projectId": PROJECT, "first": 2})
        data = evidence.data
        self.assertEqual(data["coverage"], p._coverage(True))
        self.assertFalse(data["complete"])
        self.assertEqual(data["partial_reason"], "additional-page-reported")
        self.assertEqual(data["issue_count"], 2)
        first, second = data["issues"]
        self.assertEqual(first["project_id"], PROJECT)
        self.assertTrue(first["title"]["truncated"])
        self.assertEqual(first["due_date"], "2026-12-01")
        self.assertEqual(first["priority"], 2)
        self.assertEqual(type(first["priority"]), int)
        self.assertIsNone(second["due_date"])
        self.assertEqual(second["status"]["type"], "completed")
        self.assertEqual(data["page_response"]["request_id"], REQUEST_ID)
        self.assertTrue(plan.receipt_matches(self.grant, PAGE_ARGS, data))
        reply = p.render_linear_receipt(p.ISSUES_LIST, PAGE_ARGS, evidence)
        self.assertIn("2 Linear issues", reply)
        self.assertIn("partial", reply)
        for secret in (PRIVATE_TITLE, PRIVATE_PROJECT, PROJECT, TOKEN, ISSUE):
            self.assertNotIn(secret, reply)

    def test_empty_page_no_complete_inventory_claim(self):
        with self.fixture(page_reads([])) as (connector, _):
            evidence = self.execute(connector)
        self.assertFalse(evidence.data["complete"])
        self.assertEqual(evidence.data["partial_reason"], "bounded-metadata-only")
        self.assertEqual(evidence.data["issues"], [])
        reply = p.render_linear_receipt(p.ISSUES_LIST, PAGE_ARGS, evidence)
        self.assertIn("no additional page", reply)
        self.assertIn("not a complete", reply.replace("isn't", "is not"))

    def test_exact_owner_plan_arguments_admission_and_scope_before_http(self):
        exact = f'Read Linear issues from project UUID "{PROJECT}" limit 2'
        self.assertEqual(plan.exact_arguments(exact, p.ISSUES_LIST), PAGE_ARGS)
        self.assertEqual(
            plan.exact_arguments(f"Show Linear metadata for project ID {PROJECT}.", p.PROJECT_GET), META_ARGS
        )
        self.assertNotIn(PROJECT, plan.mask_literals(exact))
        for text in (
            exact + " and update it",
            exact.replace(PROJECT, "slug"),
            exact.replace(PROJECT, PROJECT.upper()),
            exact.replace("limit 2", "limit 26"),
            exact.replace(PROJECT, "https://linear.app/project/x"),
        ):
            # Fixture UUID contains hex letters 4abc/8def; uppercase is unsupported.
            self.assertIsNone(plan.exact_arguments(text, p.ISSUES_LIST), text)
        self.refused([], "linear-not-admitted", args=PAGE_ARGS | {"project_id": OTHER})
        for args in (
            PAGE_ARGS | {"query": "query{viewer{id}}"},
            PAGE_ARGS | {"max_results": True},
            PAGE_ARGS | {"project_id": "00000000-0000-0000-0000-000000000000"},
        ):
            self.refused([], "invalid-arguments", args=args)
        self.grant = replace(self.grant, scopes=p.SCOPES | {"write"})
        self.refused([], "linear-scope-missing-or-unapproved")
        self.grant = replace(self.grant, scopes=p.SCOPES, actor="app")
        self.refused([], "linear-connection-changed")
        self.grant = replace(self.grant, actor="user", expires_at=NOW)
        self.refused([], "linear-reconnect-required")

    def test_identity_active_real_user_and_exact_workspace(self):
        for row in (
            viewer(app=True),
            viewer(active=False),
            viewer(isMe=False),
            viewer(id=WRONG),
            viewer(archivedAt=UPDATED),
            viewer(organization={"id": WRONG}),
            viewer(email="not-requested@example.test"),
        ):
            self.refused([identity(row)], "linear-identity-mismatch")
        self.refused([identity(organization=WRONG)], "linear-identity-mismatch")
        self.refused(
            [identity(), project_response(), identity(viewer(app=True))],
            "linear-identity-mismatch",
            operation=p.PROJECT_GET,
            args=META_ARGS,
        )

    def test_project_exact_active_metadata_and_consistency(self):
        for row in (
            project(id=OTHER),
            project(archivedAt=UPDATED),
            project(trashed=True),
            project(description="not requested"),
        ):
            self.refused([identity(), project_response(row)], "linear-project-mismatch")
        self.refused(
            [identity(), project_response(project(status={"id": STATUS, "type": "unknown", "name": "x"}))],
            "linear-status-invalid",
        )
        self.refused(
            [identity(), project_response(), page_response([issue()], parent=project(name="Changed"))],
            "linear-project-changed",
        )
        self.refused(
            [
                identity(),
                project_response(),
                page_response([issue()]),
                project_response(project(updatedAt="2026-11-28T15:00:00Z")),
            ],
            "linear-project-changed",
        )
        # A clipped title's invisible tail cannot conceal a changed parent.
        first = project(name="A" * 512 + "one")
        second = project(name="A" * 512 + "two")
        self.refused(
            [identity(), project_response(first), page_response([issue()], parent=second)],
            "linear-project-changed",
        )

    def test_issue_membership_and_nested_field_closure(self):
        prefix = [identity(), project_response()]
        for row in (
            issue(project={"id": OTHER}),
            issue(project=None),
            issue(archivedAt=UPDATED),
            issue(trashed=True),
            issue(description="body"),
            issue(assignee={"id": WRONG}),
            issue(comments={"nodes": []}),
            issue(url="https://example.test/"),
        ):
            expected = (
                "linear-identity-invalid" if row["project"] is None else "linear-issue-membership-mismatch"
            )
            self.refused(prefix + [page_response([row])], expected)
        self.refused(
            prefix
            + [
                page_response(
                    [
                        issue(
                            state={
                                "id": STATE,
                                "name": "Doing",
                                "type": "started",
                                "description": "not requested",
                            }
                        )
                    ]
                )
            ],
            "linear-status-invalid",
        )
        self.refused(prefix + [page_response([issue(), issue()])], "linear-page-mismatch")
        self.refused(prefix + [page_response([issue(), issue(SECOND)])], "linear-page-mismatch")
        self.refused(
            prefix
            + [
                page_response(
                    [issue(), issue(SECOND, identifier="ENG-13"), issue(WRONG, identifier="ENG-14")]
                )
            ],
            "linear-response-limit",
        )
        for row, code in (
            (issue(priority=True), "linear-issue-mismatch"),
            (issue(priority=1.5), "linear-issue-mismatch"),
            (issue(dueDate="2026-02-29"), "linear-response-invalid"),
            (issue(updatedAt="today"), "linear-response-invalid"),
        ):
            self.refused(prefix + [page_response([row])], code)

    def test_graphql_errors_partial_cursor_and_wire_bound(self):
        prefix = [identity(), project_response()]
        partial = json.dumps(
            {"data": {"project": project()}, "errors": [{"message": "PRIVATE ERROR MUST NOT LEAK"}]}
        ).encode()
        self.refused(prefix + [response("issues", None, raw=partial)], "linear-query-error")
        self.refused(
            prefix + [response("issues", None, raw=b'{"data":{},"data":{}}')], "linear-response-invalid"
        )
        self.refused(
            prefix + [response("issues", None, raw=b" " * (p.MAX_RESPONSE + 1))], "linear-response-limit"
        )
        bad = project() | {
            "issues": {"nodes": [issue()], "pageInfo": {"hasNextPage": True, "endCursor": "private-cursor"}}
        }
        self.refused(prefix + [response("issues", {"project": bad})], "linear-page-mismatch")
        for status, code in (
            (302, "linear-http-error"),
            (401, "linear-reconnect-required"),
            (403, "linear-access-denied"),
            (429, "linear-rate-limited"),
        ):
            self.refused(
                prefix
                + [page_response([], status=status, headers={"Location": "https://example.test/no-follow"})],
                code,
            )

    def test_late_revoke_before_release_and_changed_grant(self):
        self.refused(
            [
                identity(),
                project_response(),
                page_response([issue()], hook=lambda: setattr(self, "allowed", False)),
            ],
            "permission-revoked",
        )
        self.allowed = True

        def change():
            self.grant = replace(self.grant, revision=8)

        self.refused(
            [identity(), project_response(), page_response([issue()], hook=change)],
            "linear-connection-changed",
        )

    def test_serialized_receipt_host_epoch_and_forged_fields(self):
        with self.fixture(page_reads([issue()])) as (connector, _):
            evidence = self.execute(connector)
        data = evidence.as_dict()
        data["data"]["task_epoch"] = 4
        self.assertTrue(plan.receipt_matches(self.grant, PAGE_ARGS, data["data"]))
        self.assertIsNotNone(p.render_linear_receipt(p.ISSUES_LIST, PAGE_ARGS, data))
        for alter in (
            lambda d: d.pop("verified"),
            lambda d: d["data"].update(actor="app"),
            lambda d: d["data"].update(complete=True),
            lambda d: d["data"]["coverage"].update(total_project_issues_verified=True),
            lambda d: d["data"]["issues"][0].update(project_id=OTHER),
            lambda d: d["data"]["issues"][0].update(description="unexpected"),
            lambda d: d["data"]["project_after"]["status"].update(type="unverified"),
            lambda d: d["data"].update(task_epoch=True),
        ):
            forged = deepcopy(data)
            alter(forged)
            self.assertIsNone(p.render_linear_receipt(p.ISSUES_LIST, PAGE_ARGS, forged))
        self.assertFalse(
            plan.receipt_matches(replace(self.grant, organization_id=WRONG), PAGE_ARGS, data["data"])
        )
        self.assertFalse(plan.receipt_matches(self.grant, PAGE_ARGS | {"project_id": OTHER}, data["data"]))


if __name__ == "__main__":
    unittest.main()
