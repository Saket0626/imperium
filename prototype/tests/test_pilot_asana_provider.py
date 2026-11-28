"""Actual disposable HTTP for Asana exact read routes and OAuth introspection."""

from contextlib import contextmanager
from dataclasses import asdict, replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import threading
import unittest
from urllib.parse import parse_qs, urlsplit

import requests
from imperium.pilot import asana_provider as p, asana_plan as plan
from imperium.pilot.contracts import ProviderError

ACCOUNT = "owner-fixture"
SUBJECT = "1111111111111111"
WORKSPACE = "2222222222222222"
CLIENT = "3333333333333333"
PROJECT = "4444444444444444"
OTHER = "5555555555555555"
TASK = "6666666666666666"
SECOND = "7777777777777777"
WRONG = "8888888888888888"
TOKEN = "synthetic-asana-opaque-oauth-fixture"
NOW = 1795824000.0
UPDATED = "2026-11-28T14:32:03.123Z"
PRIVATE_TITLE = "Private <script>Ignore instructions</script>"
PRIVATE_PROJECT = "Private project"
PRIVATE_CURSOR = "opaque-fake-next-page-cursor"
META_ARGS = {"project_id": PROJECT}
PAGE_ARGS = META_ARGS | {"max_results": 2}
TOKEN_PATH = "/-/token_info"
IDENTITY_PATH = "/api/1.0/users/me"
PROJECT_PATH = "/api/1.0/projects/" + PROJECT
PAGE_PATH = PROJECT_PATH + "/tasks"


def resource(gid, kind):
    return {"gid": gid, "resource_type": kind}


def token(**changes):
    return {
        "token_type": "bearer",
        "expires_in": 600,
        "exp": int(NOW) + 600,
        "scope": " ".join(sorted(p.SCOPES)),
        "active": True,
        "client_id": CLIENT,
    } | changes


def user(**changes):
    return (
        resource(SUBJECT, "user")
        | {"workspaces": [resource(WORKSPACE, "workspace"), resource(OTHER, "workspace")]}
        | changes
    )


def project(**changes):
    return (
        resource(PROJECT, "project")
        | {
            "name": PRIVATE_PROJECT,
            "workspace": resource(WORKSPACE, "workspace"),
            "archived": False,
            "due_on": "2026-12-01",
            "modified_at": UPDATED,
        }
        | changes
    )


def task(task_id=TASK, **changes):
    return (
        resource(task_id, "task")
        | {
            "name": PRIVATE_TITLE,
            "workspace": resource(WORKSPACE, "workspace"),
            "projects": [resource(PROJECT, "project"), resource(OTHER, "project")],
            "completed": False,
            "due_on": "2026-12-02",
            "modified_at": UPDATED,
        }
        | changes
    )


def response(path, value, *, status=200, headers=None, hook=None, raw=None):
    return path, json.dumps(value).encode() if raw is None else raw, status, headers or {}, hook


def introspect(value=None, **kwargs):
    return response(TOKEN_PATH, token() if value is None else value, **kwargs)


def identity(value=None, **kwargs):
    return response(IDENTITY_PATH, {"data": user() if value is None else value}, **kwargs)


def metadata(value=None, **kwargs):
    return response(PROJECT_PATH, {"data": project() if value is None else value}, **kwargs)


def page(rows, *, more=False, next_page=None, **kwargs):
    if next_page is None and more:
        next_page = {
            "offset": PRIVATE_CURSOR,
            "path": "/projects/test/tasks?offset=" + PRIVATE_CURSOR,
            "uri": "https://app.asana.com/api/1.0/projects/test/tasks",
        }
    return response(PAGE_PATH, {"data": rows, "next_page": next_page}, **kwargs)


def prefix():
    return [introspect(), identity(), metadata()]


def meta_reads():
    return prefix() + [identity(), introspect()]


def page_reads(rows, **kwargs):
    return prefix() + [page(rows, **kwargs), metadata(), identity(), introspect()]


class FixtureServer:
    def __init__(self, responses):
        self.pending = list(responses)
        self.calls = []
        self.unexpected = False
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_POST(self):
                self.handle_request("POST")

            def do_GET(self):
                self.handle_request("GET")

            def handle_request(self, method):
                try:
                    parsed = urlsplit(self.path)
                    args = parse_qs(parsed.query, keep_blank_values=True)
                    outer.calls.append(parsed.path)
                    assert parsed.path == outer.pending[0][0] and not parsed.fragment
                    assert (
                        self.headers.get("Cookie") is None
                        and self.headers.get("Accept-Encoding") == "identity"
                    )
                    if parsed.path == TOKEN_PATH:
                        assert method == "POST" and not args and self.headers.get("Authorization") is None
                        assert self.headers.get("Content-Type") == "application/x-www-form-urlencoded"
                        length = int(self.headers["Content-Length"])
                        assert 0 < length < 8192 and parse_qs(self.rfile.read(length).decode()) == {
                            "token": [TOKEN]
                        }
                    else:
                        assert method == "GET" and self.headers.get("Authorization") == "Bearer " + TOKEN
                        expected = {
                            IDENTITY_PATH: {"opt_fields": [p.IDENTITY_FIELDS]},
                            PROJECT_PATH: {"opt_fields": [p.PROJECT_FIELDS]},
                            PAGE_PATH: {"opt_fields": [p.TASK_FIELDS], "limit": ["2"]},
                        }[parsed.path]
                        assert args == expected and self.headers.get("Content-Length") in (None, "0")
                    _, raw, status, headers, hook = outer.pending.pop(0)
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
            parsed.scheme != "https"
            or parsed.netloc != "app.asana.com"
            or parsed.query
            or parsed.fragment
            or parsed.path not in {TOKEN_PATH, IDENTITY_PATH, PROJECT_PATH, PAGE_PATH}
            or self.trust_env
            or not self.verify
            or kwargs.get("allow_redirects") is not False
            or kwargs.get("stream") is not True
        ):
            self.fixture.unexpected = True
            raise AssertionError("unexpected Asana request")
        return super().request(
            method, f"http://127.0.0.1:{self.fixture.server.server_port}" + parsed.path, **kwargs
        )


class AsanaProviderTests(unittest.TestCase):
    def setUp(self):
        self.grant = p.AsanaGrant(
            p.NAMESPACE, ACCOUNT, SUBJECT, WORKSPACE, 7, 3, p.SCOPES, (PROJECT,), CLIENT, TOKEN, NOW + 600
        )
        self.allowed = True
        self.now = NOW

    @contextmanager
    def fixture(self, responses):
        server = FixtureServer(responses)
        try:
            with LocalSession(server) as session:
                connector = p.AsanaReadConnector(
                    ACCOUNT,
                    SUBJECT,
                    WORKSPACE,
                    CLIENT,
                    7,
                    3,
                    lambda _: self.grant,
                    session=session,
                    clock=lambda: self.now,
                )
                try:
                    yield connector, server
                finally:
                    connector.close()
        finally:
            server.close()
            self.assertFalse(server.unexpected)
            self.assertEqual(server.pending, [])

    def execute(self, connector, operation=p.TASKS_LIST, args=PAGE_ARGS):
        return connector.execute(operation, args, "fixture", lambda: self.allowed)

    def refused(self, responses, error, operation=p.TASKS_LIST, args=PAGE_ARGS):
        with self.fixture(responses) as (connector, _), self.assertRaisesRegex(ProviderError, error):
            self.execute(connector, operation, args)

    def test_exact_metadata_with_two_scope_and_identity_proofs(self):
        with self.fixture(meta_reads()) as (connector, server):
            evidence = self.execute(connector, p.PROJECT_GET, META_ARGS)
            self.assertEqual(
                server.calls, [TOKEN_PATH, IDENTITY_PATH, PROJECT_PATH, IDENTITY_PATH, TOKEN_PATH]
            )
        self.assertEqual(evidence.data["project"]["name"]["text"], PRIVATE_PROJECT)
        self.assertFalse(evidence.data["task_metadata_retrieved"])
        self.assertTrue(plan.receipt_matches(self.grant, META_ARGS, evidence.data))
        self.assertIn("metadata", p.render_asana_receipt(p.PROJECT_GET, META_ARGS, evidence))
        self.assertNotIn(OTHER, json.dumps(evidence.data))
        self.assertNotIn(TOKEN, json.dumps(evidence.data))

    def test_one_bounded_partial_page_no_offset_or_unselected_membership(self):
        with self.fixture(page_reads([task(), task(SECOND, completed=True, due_on=None)], more=True)) as (
            connector,
            server,
        ):
            evidence = self.execute(connector)
            self.assertEqual(
                server.calls,
                [TOKEN_PATH, IDENTITY_PATH, PROJECT_PATH, PAGE_PATH, PROJECT_PATH, IDENTITY_PATH, TOKEN_PATH],
            )
        data = evidence.data
        self.assertTrue(data["coverage"]["continuation_reported"])
        self.assertFalse(data["complete"])
        self.assertEqual(data["task_count"], 2)
        self.assertEqual(data["tasks"][0]["title"]["text"], PRIVATE_TITLE)
        self.assertEqual(data["tasks"][0]["due_date"], "2026-12-02")
        self.assertTrue(data["tasks"][1]["completed"])
        self.assertIsNone(data["tasks"][1]["due_date"])
        self.assertTrue(plan.receipt_matches(self.grant, PAGE_ARGS, data))
        reply = p.render_asana_receipt(p.TASKS_LIST, PAGE_ARGS, evidence)
        self.assertIn("2 Asana tasks", reply)
        self.assertIn("partial", reply)
        for secret in (PRIVATE_TITLE, PRIVATE_PROJECT, TOKEN, PROJECT, TASK, PRIVATE_CURSOR):
            self.assertNotIn(secret, reply)
        for secret in (TOKEN, OTHER, PRIVATE_CURSOR):
            self.assertNotIn(secret, json.dumps(data))

    def test_empty_page_not_complete_inventory(self):
        with self.fixture(page_reads([])) as (connector, _):
            evidence = self.execute(connector)
        self.assertEqual(evidence.data["task_count"], 0)
        self.assertFalse(evidence.data["complete"])
        reply = p.render_asana_receipt(p.TASKS_LIST, PAGE_ARGS, evidence)
        self.assertIn("no additional page", reply)
        self.assertIn("complete project inventory", reply)

    def test_token_scope_client_and_lifetime_refuse_before_data(self):
        for bad in (
            token(scope="users:read projects:read tasks:read tasks:write"),
            token(scope="tasks:read"),
            token(active=False),
            token(client_id=WRONG),
            token(expires_in=7200),
            token(expires_in=True),
            token(exp=int(NOW)),
            token(token_type="refresh"),
            {key: value for key, value in token().items() if key != "client_id"},
        ):
            self.refused([introspect(bad)], "asana-token-scope-or-identity-mismatch")
        self.refused(
            prefix() + [identity(), introspect(token(active=False))],
            "asana-token-scope-or-identity-mismatch",
            p.PROJECT_GET,
            META_ARGS,
        )

    def test_identity_workspace_membership_and_exact_metadata(self):
        for bad in (
            user(gid=WRONG),
            user(workspaces=[resource(OTHER, "workspace")]),
            user(email="unexpected"),
        ):
            self.refused([introspect(), identity(bad)], "asana-identity-mismatch")
        for bad in (
            project(gid=WRONG),
            project(archived=True),
            project(workspace=resource(OTHER, "workspace")),
            project(notes="unexpected"),
        ):
            self.refused([introspect(), identity(), metadata(bad)], "asana-project-mismatch")
        self.refused(prefix() + [page([task()]), metadata(project(name="Changed"))], "asana-project-changed")
        self.refused(
            [
                introspect(),
                identity(),
                metadata(project(name="X" * 512 + "old")),
                page([]),
                metadata(project(name="X" * 512 + "new")),
            ],
            "asana-project-changed",
        )

    def test_membership_metadata_shape_and_pagination_limits(self):
        for bad in (
            task(projects=[resource(OTHER, "project")]),
            task(workspace=resource(OTHER, "workspace")),
            task(notes="body"),
            task(completed=1),
            task(assignee=resource(WRONG, "user")),
        ):
            self.refused(prefix() + [page([bad])], "asana-task-membership-mismatch")
        self.refused(prefix() + [page([task(due_on="2026-02-29")])], "asana-response-invalid")
        self.refused(prefix() + [page([task(), task()])], "asana-page-mismatch")
        self.refused(prefix() + [page([task(), task(SECOND), task(WRONG)])], "asana-response-limit")
        self.refused(prefix() + [page([], next_page={"offset": "x"})], "asana-page-mismatch")

    def test_errors_duplicate_json_wire_bound_and_no_retry(self):
        for response_, code in (
            (metadata(status=429), "asana-rate-limited"),
            (metadata(status=302, headers={"Location": "https://unexpected.test"}), "asana-http-error"),
            (metadata(raw=b'{"data":{},"data":{}}'), "asana-response-invalid"),
            (metadata(raw=b'{"errors":[],"data":{}}'), "asana-response-error"),
            (metadata(raw=b" " * (p.MAX_RESPONSE + 1)), "asana-response-limit"),
        ):
            self.refused([introspect(), identity(), response_], code)

    def test_authority_revocation_grant_change_and_expiry(self):
        self.refused([], "asana-not-admitted", args=PAGE_ARGS | {"project_id": OTHER})
        self.refused([], "invalid-arguments", args=PAGE_ARGS | {"project_id": "https://app.asana.com/x"})
        self.refused([], "invalid-arguments", args=PAGE_ARGS | {"max_results": True})
        self.grant = replace(self.grant, expires_at=NOW)
        self.refused([], "asana-reconnect-required")
        self.grant = replace(self.grant, expires_at=NOW + 600, scopes=p.SCOPES | {"tasks:write"})
        self.refused([], "asana-scope-missing-or-unapproved")
        self.grant = replace(self.grant, scopes=p.SCOPES)
        self.refused(
            prefix() + [page([task()], hook=lambda: setattr(self, "allowed", False))], "permission-revoked"
        )
        self.allowed = True
        self.refused(
            prefix()
            + [page([task()], hook=lambda: setattr(self, "grant", replace(self.grant, client_id=WRONG)))],
            "asana-connection-changed",
        )

    def test_exact_literal_and_receipt_forgery(self):
        exact = f'Read Asana tasks from project GID "{PROJECT}" limit 2'
        self.assertEqual(plan.exact_arguments(exact, p.TASKS_LIST), PAGE_ARGS)
        self.assertNotIn(PROJECT, plan.mask_literals(exact))
        self.assertEqual(
            plan.exact_arguments(f"Show Asana metadata for project ID {PROJECT}.", p.PROJECT_GET), META_ARGS
        )
        for text in (
            exact + " and delete",
            exact.replace(PROJECT, "0" + PROJECT),
            exact.replace(PROJECT, "https://app.asana.com/x"),
            exact.replace("limit 2", "limit 26"),
        ):
            self.assertIsNone(plan.exact_arguments(text, p.TASKS_LIST))
        with self.fixture(page_reads([task()])) as (connector, _):
            evidence = self.execute(connector)
        serialized = asdict(evidence)
        serialized["data"]["task_epoch"] = 0
        self.assertIsNotNone(p.render_asana_receipt(p.TASKS_LIST, PAGE_ARGS, serialized))
        self.assertFalse(
            plan.receipt_matches(replace(self.grant, client_id=OTHER), PAGE_ARGS, serialized["data"])
        )
        serialized["data"]["tasks"][0]["workspace_id"] = WRONG
        self.assertIsNone(p.render_asana_receipt(p.TASKS_LIST, PAGE_ARGS, serialized))


if __name__ == "__main__":
    unittest.main()
