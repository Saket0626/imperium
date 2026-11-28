"""Actual disposable GitLab.com token info and fixed GraphQL metadata queries."""

from contextlib import contextmanager
from dataclasses import asdict, replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import threading
from urllib.parse import urlsplit
import unittest
from unittest.mock import Mock
import requests
from imperium.pilot import gitlab_provider as p, gitlab_plan as plan
from imperium.pilot.contracts import ProviderError
from test_pilot_microsoft_todo_provider import ACCOUNT, NOW

SUBJECT = "gid://gitlab/User/1234"
CLIENT = "a" * 64
OTHER_CLIENT = "b" * 64
PROJECT = "gid://gitlab/Project/12345"
OTHER_PROJECT = "gid://gitlab/Project/99999"
PATH = "fixture-group/subgroup/exact-project"
OTHER_PATH = "fixture-other/unadmitted"
ISSUE = "gid://gitlab/Issue/34567"
SECOND = "gid://gitlab/Issue/45678"
TOKEN = "synthetic-gitlab-oauth-fixture-bearer-token"
TOKEN_PATH = "/oauth/token/info"
GRAPH_PATH = "/api/graphql"
META_ARGS = {"project_path": PATH}
PAGE_ARGS = META_ARGS | {"max_results": 2}
PRIVATE_PROJECT = "Private project <img src=x>"
PRIVATE_ISSUE = "Private <script>literal</script> issue"
ACTIVITY = "2026-11-28T12:00:00.123Z"
DUE = "2026-12-03"
CREATED = int(NOW) - 6600


def token_value(**changes):
    return {
        "resource_owner_id": 1234,
        "scope": ["read_api"],
        "expires_in": 600,
        "application": {"uid": CLIENT},
        "created_at": CREATED,
    } | changes


def identity(**changes):
    return {"id": SUBJECT, "bot": False, "human": True, "state": "active"} | changes


def metadata(**changes):
    return {
        "id": PROJECT,
        "fullPath": PATH,
        "name": PRIVATE_PROJECT,
        "archived": False,
        "lastActivityAt": ACTIVITY,
    } | changes


def issue(identifier=ISSUE, iid="1", **changes):
    return {
        "id": identifier,
        "iid": iid,
        "projectId": 12345,
        "title": PRIVATE_ISSUE,
        "state": "opened",
        "type": "ISSUE",
        "confidential": False,
        "hidden": False,
        "moved": False,
        "dueDate": DUE,
        "updatedAt": ACTIVITY,
    } | changes


def response(method, path, payload, value, *, status=200, headers=None, hook=None):
    return method, path, payload, value, status, headers or {}, hook


def token(value=None, **kwargs):
    return response("GET", TOKEN_PATH, None, token_value() if value is None else value, **kwargs)


def graph_data(node, user=None, *, project_page=False, **changes):
    return {
        "data": {
            "currentUser": identity() if user is None else user,
            "projects": {"nodes": [node], "pageInfo": {"hasNextPage": project_page}},
        }
    } | changes


def project(value=None, user=None, *, raw=None, **kwargs):
    body = graph_data(metadata() if value is None else value, user) if raw is None else raw
    return response(
        "POST", GRAPH_PATH, {"query": p.PROJECT_QUERY, "variables": {"path": PATH}}, body, **kwargs
    )


def page(rows, *, continuation=False, parent=None, raw=None, **kwargs):
    node = (metadata() if parent is None else parent) | {
        "issues": {"nodes": rows, "pageInfo": {"hasNextPage": continuation}}
    }
    body = graph_data(node) if raw is None else raw
    return response(
        "POST", GRAPH_PATH, {"query": p.ISSUES_QUERY, "variables": {"path": PATH, "first": 2}}, body, **kwargs
    )


def reads(rows=None, continuation=False):
    return [
        token(),
        project(),
        page([] if rows is None else rows, continuation=continuation),
        project(),
        token(),
    ]


class FixtureServer:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []
        self.unexpected = False
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def dispatch(self):
                try:
                    parsed = urlsplit(self.path)
                    assert parsed.path in (TOKEN_PATH, GRAPH_PATH) and not parsed.query
                    assert self.headers.get("Authorization") == "Bearer " + TOKEN
                    assert (
                        self.headers.get("Accept-Encoding") == "identity"
                        and self.headers.get("Cookie") is None
                    )
                    payload = None
                    if self.command == "POST":
                        assert self.headers.get("Content-Type") == "application/json"
                        length = int(self.headers["Content-Length"])
                        assert length <= 8192
                        payload = json.loads(self.rfile.read(length))
                    else:
                        assert self.headers.get("Content-Length") in (None, "0")
                    outer.calls.append((self.command, parsed.path, payload))
                    method, path, body, value, status, headers, hook = outer.responses.pop(0)
                    assert (self.command, parsed.path, payload) == (method, path, body)
                    if hook:
                        hook()
                    raw = value if isinstance(value, bytes) else json.dumps(value).encode("utf-8")
                    self.send_response(status)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(raw)))
                    for key, val in headers.items():
                        self.send_header(key, val)
                    self.end_headers()
                    try:
                        self.wfile.write(raw)
                    except OSError:
                        pass
                except (AssertionError, ValueError, TypeError, KeyError, IndexError):
                    outer.unexpected = True
                    self.send_error(500)

            def do_GET(self):
                self.dispatch()

            def do_POST(self):
                self.dispatch()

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
            parsed.scheme != "https"
            or parsed.netloc != "gitlab.com"
            or (method, parsed.path) not in {("GET", TOKEN_PATH), ("POST", GRAPH_PATH)}
            or parsed.query
            or parsed.fragment
            or self.trust_env
            or not self.verify
            or kwargs.get("allow_redirects") is not False
            or kwargs.get("stream") is not True
            or any(key in kwargs for key in ("params", "data", "files"))
            or (method == "GET" and "json" in kwargs)
            or (method == "POST" and set(kwargs.get("json", {})) != {"query", "variables"})
        ):
            self.fixture.unexpected = True
            raise AssertionError("unexpected GitLab destination or nonread request")
        return super().request(
            method, "http://127.0.0.1:" + str(self.fixture.server.server_port) + parsed.path, **kwargs
        )


class GitLabProviderTests(unittest.TestCase):
    def setUp(self):
        self.grant = p.GitLabGrant(
            p.NAMESPACE,
            ACCOUNT,
            SUBJECT,
            CLIENT,
            7,
            3,
            p.SCOPES,
            (p.ProjectBinding(PATH, PROJECT),),
            TOKEN,
            NOW + 600,
        )
        self.now = NOW
        self.allowed = True

    @contextmanager
    def fixture(self, responses):
        server = FixtureServer(responses)
        try:
            with LocalSession(server) as session:
                connector = p.GitLabReadConnector(
                    ACCOUNT,
                    SUBJECT,
                    CLIENT,
                    7,
                    3,
                    lambda _: self.grant,
                    transient_output=True,
                    session=session,
                    clock=lambda: self.now,
                )
                try:
                    yield connector, server
                finally:
                    connector.close()
            self.assertFalse(server.unexpected)
            self.assertEqual(server.responses, [])
            for method, path, payload in server.calls:
                if method == "POST":
                    self.assertNotIn(TOKEN, repr(payload))
                    self.assertIn("membership: true", payload["query"])
                    self.assertIn("minAccessLevel: REPORTER", payload["query"])
                    self.assertIn("fullPaths: [$path]", payload["query"])
                    self.assertIn("active: true", payload["query"])
                    self.assertNotIn(PATH, payload["query"])
                    self.assertNotIn("mutation", payload["query"])
                    for forbidden in (
                        "description",
                        "notes",
                        "webUrl",
                        "repository",
                        "personalAccessTokens",
                        "vulnerabilities",
                        "accessToken",
                        "endCursor",
                    ):
                        self.assertNotIn(forbidden, payload["query"])
                    if payload["query"] == p.ISSUES_QUERY:
                        self.assertIn("confidential: false", payload["query"])
                        self.assertIn("types: [ISSUE]", payload["query"])
        finally:
            server.close()

    def execute(self, connector, operation=p.ISSUES_LIST, args=PAGE_ARGS):
        return connector.execute(operation, args, "fixture", lambda: self.allowed)

    def refused(self, responses, code, operation=p.ISSUES_LIST, args=PAGE_ARGS):
        with self.fixture(responses) as (connector, _), self.assertRaisesRegex(ProviderError, code):
            self.execute(connector, operation, args)

    def test_project_member_and_oauth_app_token_bracket(self):
        aliases = token_value(scopes=["read_api"], expires_in_seconds=600)
        with self.fixture([token(aliases), project(), project(), token()]) as (connector, server):
            evidence = self.execute(connector, p.PROJECT_GET, META_ARGS)
            self.assertEqual(
                [(method, path) for method, path, _ in server.calls],
                [("GET", TOKEN_PATH), ("POST", GRAPH_PATH), ("POST", GRAPH_PATH), ("GET", TOKEN_PATH)],
            )
        self.assertTrue(plan.receipt_matches(self.grant, META_ARGS, evidence.data))
        self.assertTrue(evidence.data["membership_verified"])
        self.assertEqual(
            p.transient_display(p.PROJECT_GET, META_ARGS, evidence)["project"]["name"]["text"],
            PRIVATE_PROJECT,
        )

    def test_bounded_issue_page_transient_and_audit_only(self):
        with self.fixture(reads([issue(), issue(SECOND, "2", state="closed", dueDate=None)], True)) as (
            connector,
            server,
        ):
            evidence = self.execute(connector)
            self.assertEqual(
                [method for method, _, _ in server.calls], ["GET", "POST", "POST", "POST", "GET"]
            )
            self.assertEqual(server.calls[2][2]["variables"], {"path": PATH, "first": 2})
        self.assertTrue(plan.receipt_matches(self.grant, PAGE_ARGS, evidence.data))
        self.assertEqual(evidence.data["issue_count"], 2)
        self.assertFalse(evidence.data["complete"])
        display = p.transient_display(p.ISSUES_LIST, PAGE_ARGS, asdict(evidence))
        self.assertEqual(display["issues"][0]["title"]["text"], PRIVATE_ISSUE)
        self.assertEqual(display["issues"][0]["due_at"], DUE)
        self.assertIsNone(display["issues"][1]["due_at"])
        for private in (ISSUE, SECOND, SUBJECT, PROJECT, PATH, CLIENT, "sha256", TOKEN):
            self.assertNotIn(private, json.dumps(display))
        display["issues"][0]["title"]["text"] = "changed"
        self.assertEqual(evidence.data["issues"][0]["title"]["text"], PRIVATE_ISSUE)
        audit = p.durable_audit_receipt(p.ISSUES_LIST, PAGE_ARGS, evidence)
        self.assertEqual(
            set(audit), {"provider", "operation", "verified", "retrieved_at", "provider_metadata_persisted"}
        )
        for private in (
            PRIVATE_PROJECT,
            PRIVATE_ISSUE,
            ISSUE,
            SUBJECT,
            PROJECT,
            PATH,
            CLIENT,
            DUE,
            "issue_count",
            "sha256",
        ):
            self.assertNotIn(private, repr(audit))

    def test_empty_page_not_complete(self):
        with self.fixture(reads()) as (connector, _):
            evidence = self.execute(connector)
        self.assertEqual(evidence.data["issue_count"], 0)
        self.assertFalse(evidence.data["complete"])
        self.assertIn("not a complete inventory", p.render_gitlab_receipt(p.ISSUES_LIST, PAGE_ARGS, evidence))

    def test_no_calls_unadmitted_path_and_nontransient_host(self):
        load = Mock(side_effect=AssertionError)
        with self.assertRaisesRegex(ProviderError, "transient-host-required"):
            p.GitLabReadConnector(ACCOUNT, SUBJECT, CLIENT, 7, 3, load)
        load.assert_not_called()
        self.refused([], "target-not-admitted", args=PAGE_ARGS | {"project_path": OTHER_PATH})
        for path in ("https://gitlab.com/x/y", "a/../b", "a/b.git", "a/b?x", "a//b", "a/./b", "a/%2f", "a"):
            self.refused([], "invalid-arguments", args=PAGE_ARGS | {"project_path": path})
        self.refused([], "invalid-arguments", args=PAGE_ARGS | {"max_results": True})
        self.assertEqual(
            plan.exact_arguments(f"Read GitLab issues from project path {PATH} limit 2", p.ISSUES_LIST),
            PAGE_ARGS,
        )
        self.assertEqual(
            plan.exact_arguments(
                f'Show my GitLab project metadata for project path "{PATH}".', p.PROJECT_GET
            ),
            META_ARGS,
        )
        self.assertIsNone(plan.exact_arguments(f"Read GitLab code from project path {PATH}", p.PROJECT_GET))
        self.assertNotIn(PATH, plan.mask_literals(f"Read GitLab issues from project path {PATH} limit 2"))

    def test_token_scope_owner_app_expiry_and_extra_fields_refuse(self):
        for changes in (
            {"scope": ["api"]},
            {"scope": ["read_api", "read_user"]},
            {"scope": ["read_api", "read_api"]},
            {"resource_owner_id": True},
            {"resource_owner_id": 1235},
            {"application": {"uid": OTHER_CLIENT}},
            {"application": {"uid": CLIENT, "secret": "private"}},
            {"expires_in": None},
            {"expires_in": 0},
            {"expires_in": 7201},
            {"expires_in": 1},
            {"created_at": int(NOW) + 100},
            {"created_at": int(NOW) - 7201},
            {"scopes": ["api"]},
            {"expires_in_seconds": 599},
            {"refresh_token": "private"},
        ):
            self.refused([token(token_value(**changes))], "token-scope-or-identity-mismatch")
        self.grant = replace(self.grant, scopes=frozenset({"api"}))
        self.refused([], "scope-missing-or-unapproved")

    def test_positive_member_project_and_active_human_required(self):
        for user in (
            identity(id="gid://gitlab/User/1235"),
            identity(bot=True),
            identity(human=False),
            identity(state="blocked"),
            identity(email="private@example.test"),
        ):
            self.refused([token(), project(user=user)], "identity-mismatch")
        for value in (metadata(id=OTHER_PROJECT), metadata(fullPath=OTHER_PATH), metadata(archived=True)):
            self.refused([token(), project(value)], "project-membership-mismatch")
        for value in (
            {"nodes": [], "pageInfo": {"hasNextPage": False}},
            {"nodes": [metadata()], "pageInfo": {"hasNextPage": True}},
            {"nodes": [metadata(), metadata()], "pageInfo": {"hasNextPage": False}},
            None,
        ):
            raw = {"data": {"currentUser": identity(), "projects": value}}
            self.refused([token(), project(raw=raw)], "membership-unverified")

    def test_wrong_issue_project_type_confidential_hidden_moved_refuse(self):
        for changes, code in (
            ({"projectId": 99999}, "issue-membership-mismatch"),
            ({"projectId": True}, "issue-membership-mismatch"),
            ({"type": "INCIDENT"}, "issue-type-unapproved"),
            ({"type": "TASK"}, "issue-type-unapproved"),
            ({"confidential": True}, "issue-type-unapproved"),
            ({"hidden": True}, "issue-type-unapproved"),
            ({"moved": True}, "issue-type-unapproved"),
            ({"hidden": None}, "issue-type-unapproved"),
            ({"description": "private body"}, "response-invalid"),
            ({"notes": []}, "response-invalid"),
            ({"webUrl": "https://example.test"}, "response-invalid"),
            ({"dueDate": "2026-02-30"}, "response-invalid"),
        ):
            self.refused([token(), project(), page([issue(**changes)])], code)
        self.refused([token(), project(), page([issue(), issue(SECOND, "1")])], "response-invalid")
        self.refused(
            [token(), project(), page([issue(), issue(SECOND, "2"), issue("gid://gitlab/Issue/99999", "3")])],
            "response-limit",
        )

    def test_partial_errors_and_extra_graphql_fields_refuse(self):
        for raw in (
            graph_data(metadata(), errors=[{"message": "private"}]),
            graph_data(metadata(), extensions={"private": "data"}),
            {"data": None},
            {
                "data": {
                    "currentUser": identity(),
                    "projects": {
                        "nodes": [metadata(description="private")],
                        "pageInfo": {"hasNextPage": False},
                    },
                }
            },
        ):
            self.refused([token(), project(raw=raw)], "graphql-response-invalid|response-invalid")
        raw = graph_data(
            metadata()
            | {"issues": {"nodes": [issue()], "pageInfo": {"hasNextPage": True, "endCursor": "private"}}}
        )
        self.refused([token(), project(), page([], raw=raw)], "response-invalid")
        self.refused([token(), project(raw=b'{"data":{},"data":{}}')], "response-invalid")

    def test_full_label_drift_late_member_revocation_and_token_change(self):
        before = metadata(name="x" * 600 + "A")
        after = metadata(name="x" * 600 + "B")
        self.refused([token(), project(before), page([issue()], parent=after)], "project-changed")
        self.refused(
            [
                token(),
                project(),
                page([issue()]),
                project(
                    raw={
                        "data": {
                            "currentUser": identity(),
                            "projects": {"nodes": [], "pageInfo": {"hasNextPage": False}},
                        }
                    }
                ),
            ],
            "membership-unverified",
        )
        self.refused(
            [token(), project(), page([issue()]), project(), token(token_value(created_at=CREATED + 1))],
            "token-changed",
        )

    def test_stream_revoke_rate_limit_and_no_retry_redirect(self):
        def revoke():
            self.allowed = False

        self.refused([token(), project(), page([issue()], hook=revoke)], "permission-revoked")
        self.allowed = True
        self.refused([token(), project(status=429)], "rate-limited")
        self.refused([token(status=302, headers={"Location": "https://example.test"})], "http-error")
        self.grant = replace(self.grant, expires_at=NOW + 7201)
        self.refused([], "reconnect-required")
        self.grant = replace(self.grant, expires_at=NOW - 1)
        self.refused([], "reconnect-required")

    def test_strict_receipt_serialized_and_forged_current_binding(self):
        with self.fixture(reads([issue()])) as (connector, _):
            evidence = self.execute(connector)
        serialized = evidence.as_dict()
        serialized["data"]["task_epoch"] = 5
        self.assertIsNotNone(p.durable_audit_receipt(p.ISSUES_LIST, PAGE_ARGS, serialized))
        self.assertIsNotNone(p.transient_display(p.ISSUES_LIST, PAGE_ARGS, serialized))
        for changes in (
            {"task_epoch": True},
            {"membership_verified": False},
            {"source": "wrong"},
            {"complete": True},
            {"issue_count": True},
            {"confidential_retrieved": True},
            {"project_id": OTHER_PROJECT},
            {"extra": "private"},
        ):
            invalid = serialized | {"data": serialized["data"] | changes}
            self.assertIsNone(p.durable_audit_receipt(p.ISSUES_LIST, PAGE_ARGS, invalid))
        self.assertFalse(plan.receipt_matches(replace(self.grant, revision=8), PAGE_ARGS, evidence.data))
        self.assertFalse(
            plan.receipt_matches(
                replace(self.grant, projects=(p.ProjectBinding(PATH, OTHER_PROJECT),)),
                PAGE_ARGS,
                evidence.data,
            )
        )
