"""Real loopback HTTP for bounded delegated Microsoft Graph To Do reads."""

from contextlib import contextmanager
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import threading
import unittest
from urllib.parse import parse_qs, quote, urlencode, urlsplit

import requests

from imperium.pilot import microsoft_todo_provider as todo
from imperium.pilot.contracts import ProviderError


ACCOUNT = "owner-fixture"
SUBJECT = "12345678-1234-1234-1234-1234567890ab"
TENANT = "23456789-2345-2345-2345-2345678901bc"
WRONG = "34567890-3456-3456-3456-3456789012cd"
TOKEN = "synthetic-opaque-graph-read-fixture-not-a-token"
NOW = 1795737600.0
LIST_A, LIST_B = "AAMkFixture+/==", "AAMkOther="
ME_PATH, ORG_PATH = "/v1.0/me", "/v1.0/organization"
LIST_A_PATH = "/v1.0/me/todo/lists/" + quote(LIST_A, safe="")
LIST_B_PATH = "/v1.0/me/todo/lists/" + quote(LIST_B, safe="")
TASK_PATH = LIST_A_PATH + "/tasks"
SELECT_LIST = "id,displayName,isOwner,isShared,wellknownListName"
SELECT_TASK = "id,title,status,importance,dueDateTime,completedDateTime,lastModifiedDateTime"
ARGS = {"selector_type": "name", "selector": "Work", "max_results": 10}


def response(path, value, *, params=None, status=200, headers=None, hook=None):
    return path, value, params, status, headers or {}, hook


def identity(tenant=TENANT, subject=SUBJECT):
    output = [response(ME_PATH, {"id": subject}, params={"$select": ["id"]})]
    if tenant != todo.PERSONAL_TENANT:
        output.append(response(ORG_PATH, {"value": [{"id": tenant}]}, params={"$select": ["id"]}))
    return output


def metadata(identifier=LIST_A, name="Work", **changes):
    return {
        "id": identifier,
        "displayName": name,
        "isOwner": True,
        "isShared": False,
        "wellknownListName": "none",
        **changes,
    }


def item(identifier="TaskFixture-1", **changes):
    return {
        "id": identifier,
        "title": "Review literal <script>alert('fixture')</script> नमस्ते 👨\u200d👩",
        "status": "notStarted",
        "importance": "high",
        "dueDateTime": {"dateTime": "2026-11-27T17:30:00.0000000", "timeZone": "Central Standard Time"},
        "completedDateTime": None,
        "lastModifiedDateTime": "2026-11-26T18:00:00Z",
        "body": {"content": "PRIVATE BODY MUST NOT APPEAR"},
        "linkedResources": [{"webUrl": "https://example.test/no-fetch"}],
        **changes,
    }


def list_row(value=None, **kwargs):
    return response(
        LIST_A_PATH, metadata() if value is None else value, params={"$select": [SELECT_LIST]}, **kwargs
    )


def page(rows, *, limit=10, continuation=None, **changes):
    value = {"value": rows}
    if continuation is not None:
        value["@odata.nextLink"] = continuation
    return response(TASK_PATH, value, params={"$select": [SELECT_TASK], "$top": [str(limit)]}, **changes)


def next_link(token, top=10, path=TASK_PATH):
    return (
        "https://graph.microsoft.com"
        + path
        + "?"
        + urlencode({"$skiptoken": token, "$top": str(top), "$select": SELECT_TASK})
    )


def next_page(rows, token, *, continuation=None, status=200):
    value = {"value": rows}
    if continuation is not None:
        value["@odata.nextLink"] = continuation
    return response(
        TASK_PATH,
        value,
        params={"$skiptoken": [token], "$top": ["10"], "$select": [SELECT_TASK]},
        status=status,
    )


class FixtureServer:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []
        self.unexpected = False
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_GET(self):
                parsed = urlsplit(self.path)
                query = parse_qs(parsed.query, keep_blank_values=True)
                outer.calls.append(
                    {
                        "method": self.command,
                        "path": parsed.path,
                        "query": query,
                        "auth": self.headers.get("Authorization"),
                        "accept": self.headers.get("Accept"),
                        "encoding": self.headers.get("Accept-Encoding"),
                        "cookie": self.headers.get("Cookie"),
                    }
                )
                if not outer.responses:
                    outer.unexpected = True
                    self.send_error(500)
                    return
                path, value, params, status, headers, hook = outer.responses.pop(0)
                if parsed.path != path or (params is not None and query != params):
                    outer.unexpected = True
                    self.send_error(500)
                    return
                if hook:
                    hook()
                raw = value if isinstance(value, bytes) else json.dumps(value, ensure_ascii=False).encode()
                headers = dict(headers)
                self.send_response(status)
                self.send_header(
                    "Content-Type",
                    headers.pop("Content-Type", "application/json;odata.metadata=minimal;charset=utf-8"),
                )
                self.send_header("Content-Length", str(len(raw)))
                for key, value in headers.items():
                    self.send_header(key, value)
                self.end_headers()
                try:
                    self.wfile.write(raw)
                except OSError:
                    pass

            def do_POST(self):
                outer.unexpected = True
                self.send_error(405)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(
            target=self.server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True
        )
        self.thread.start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(2)


class LocalOnlySession(requests.Session):
    def __init__(self, fixture):
        super().__init__()
        self.fixture = fixture
        self.attempts = []

    def request(self, method, url, **kwargs):
        parsed = urlsplit(url)
        self.attempts.append((method, url, kwargs.get("params")))
        if (
            method != "GET"
            or parsed.scheme != "https"
            or parsed.netloc != "graph.microsoft.com"
            or parsed.path not in {ME_PATH, ORG_PATH, LIST_A_PATH, LIST_B_PATH, TASK_PATH}
            or parsed.username
            or parsed.password
            or parsed.fragment
            or kwargs.get("stream") is not True
            or kwargs.get("allow_redirects") is not False
            or any(key in kwargs for key in ("data", "json", "files"))
        ):
            self.fixture.unexpected = True
            raise AssertionError("unexpected Graph destination")
        suffix = "?" + parsed.query if parsed.query else ""
        return super().request(
            method, f"http://127.0.0.1:{self.fixture.server.server_port}{parsed.path}{suffix}", **kwargs
        )


class MicrosoftTodoProviderTests(unittest.TestCase):
    def setUp(self):
        self.now = NOW
        self.allowed = True
        self.grant = todo.MicrosoftTodoGrant(
            todo.NAMESPACE,
            ACCOUNT,
            SUBJECT,
            TENANT,
            7,
            3,
            todo.SCOPES,
            (todo.TodoListBinding(LIST_A, "Work"), todo.TodoListBinding(LIST_B, "Home")),
            TOKEN,
            NOW + 3600,
        )

    @contextmanager
    def connect(self, responses, *, tenant=TENANT):
        fixture = FixtureServer(responses)
        session = LocalOnlySession(fixture)
        connector = todo.MicrosoftTodoConnector(
            ACCOUNT,
            SUBJECT,
            tenant,
            7,
            3,
            lambda account: self.grant if account == ACCOUNT else None,
            session=session,
            clock=lambda: self.now,
        )
        try:
            yield connector, fixture, session
        finally:
            connector.close()
            session.close()
            fixture.close()
            self.assertFalse(fixture.unexpected)
            self.assertEqual(fixture.responses, [])

    def read(self, connector, operation=todo.TASKS_LIST, args=ARGS):
        return connector.execute(operation, args, "fixture-op", lambda: self.allowed)

    def paths(self, fixture, *paths):
        self.assertEqual([call["path"] for call in fixture.calls], list(paths))
        for call in fixture.calls:
            self.assertEqual(call["method"], "GET")
            self.assertEqual(call["auth"], "Bearer " + TOKEN)
            self.assertEqual(call["accept"], "application/json")
            self.assertEqual(call["encoding"], "identity")
            self.assertIsNone(call["cookie"])

    def test_admitted_list_catalog_never_requests_full_mailbox_and_reports_partial(self):
        responses = (
            identity()
            + [
                list_row(metadata(name="Renamed Work")),
                response(
                    LIST_B_PATH, {"error": "unavailable"}, params={"$select": [SELECT_LIST]}, status=404
                ),
            ]
            + identity()
        )
        with self.connect(responses) as (connector, fixture, _):
            result = self.read(connector, todo.LISTS_LIST, {})
            self.paths(fixture, ME_PATH, ORG_PATH, LIST_A_PATH, LIST_B_PATH, ME_PATH, ORG_PATH)
        self.assertEqual(result.data["admitted_count"], 2)
        self.assertEqual(result.data["lists"][0]["display_name"], "Renamed Work")
        self.assertEqual(result.data["unavailable_ids"], [LIST_B])
        self.assertFalse(result.data["complete"])
        self.assertIsNone(result.external_id)
        receipt = todo.render_microsoft_todo_receipt(todo.LISTS_LIST, {}, result)
        self.assertIn("1 of 2", receipt)
        self.assertIn("could not be verified", receipt)
        self.assertNotIn("Renamed Work", receipt)

    def test_tasks_two_pages_exact_encoded_path_and_tenant_principal_brackets(self):
        continuation = next_link("opaque+/=Token")
        first, second = (
            item(),
            item("TaskFixture-2", status="completed", importance="normal", dueDateTime=None),
        )
        responses = (
            identity()
            + [
                list_row(),
                page([first], continuation=continuation),
                next_page([second], "opaque+/=Token"),
                list_row(),
            ]
            + identity()
        )
        with self.connect(responses) as (connector, fixture, session):
            result = self.read(connector)
            self.paths(
                fixture, ME_PATH, ORG_PATH, LIST_A_PATH, TASK_PATH, TASK_PATH, LIST_A_PATH, ME_PATH, ORG_PATH
            )
            self.assertIn(("GET", continuation, None), session.attempts)
        self.assertTrue(result.verified)
        self.assertEqual(result.external_id, LIST_A)
        data = result.data
        self.assertEqual(data["microsoft_subject"], SUBJECT)
        self.assertEqual(data["microsoft_tenant_id"], TENANT)
        self.assertEqual(data["tenant_verification"], "organization-id-bracketed")
        self.assertEqual(
            data["tasks"][0]["due"],
            {"date_time": first["dueDateTime"]["dateTime"], "time_zone": "Central Standard Time"},
        )
        self.assertEqual(data["tasks"][0]["title"]["text"], first["title"])
        self.assertNotIn("PRIVATE BODY", repr(result))
        self.assertNotIn("example.test", repr(result))
        self.assertTrue(data["complete"])
        self.assertEqual(len(data["pages"]), 2)
        for profile in ("butler", "robotic", "friend"):
            receipt = todo.render_microsoft_todo_receipt(todo.TASKS_LIST, ARGS, result, profile=profile)
            self.assertIn("2 tasks", receipt)
            self.assertNotIn("script", receipt)
        self.assertIsNone(
            todo.render_microsoft_todo_receipt(todo.TASKS_LIST, {**ARGS, "max_results": 2}, result)
        )
        forged = {**result.as_dict(), "data": {**data, "microsoft_tenant_id": "not-guid"}}
        self.assertIsNone(todo.render_microsoft_todo_receipt(todo.TASKS_LIST, ARGS, forged))

    def test_personal_tenant_pinned_by_attestation_and_me_no_organization_request(self):
        self.grant = replace(self.grant, tenant_id=todo.PERSONAL_TENANT)
        args = {"selector_type": "id", "selector": LIST_A}
        responses = (
            identity(todo.PERSONAL_TENANT)
            + [list_row(metadata(name="New name")), page([]), list_row(metadata(name="New name"))]
            + identity(todo.PERSONAL_TENANT)
        )
        with self.connect(responses, tenant=todo.PERSONAL_TENANT) as (connector, fixture, _):
            result = self.read(connector, args=args)
            self.paths(fixture, ME_PATH, LIST_A_PATH, TASK_PATH, LIST_A_PATH, ME_PATH)
        self.assertEqual(result.data["tenant_verification"], "personal-tenant-attestation-and-me")
        self.assertEqual(result.data["list"]["display_name"], "New name")
        self.assertTrue(result.data["complete"])
        self.assertEqual(result.data["tasks"], [])

    def test_result_and_page_limits_report_partial_and_never_overfetch(self):
        args = {**ARGS, "max_results": 1}
        with self.connect(
            identity()
            + [
                list_row(),
                page([item(), item("Task2")], limit=1, continuation=next_link("never-open", top=1)),
                list_row(),
            ]
            + identity()
        ) as (connector, fixture, _):
            result = self.read(connector, args=args)
            self.paths(fixture, ME_PATH, ORG_PATH, LIST_A_PATH, TASK_PATH, LIST_A_PATH, ME_PATH, ORG_PATH)
        self.assertEqual(len(result.data["tasks"]), 1)
        self.assertEqual(result.data["partial_reason"], "result-limit")
        self.assertIn("partial", todo.render_microsoft_todo_receipt(todo.TASKS_LIST, args, result))

        args = {**ARGS, "max_results": 30}
        responses = (
            identity()
            + [
                list_row(),
                page([item()], continuation=next_link("a")),
                next_page([], "a", continuation=next_link("b")),
                next_page([item("Task2")], "b", continuation=next_link("never")),
                list_row(),
            ]
            + identity()
        )
        with self.connect(responses) as (connector, fixture, _):
            result = self.read(connector, args=args)
            self.paths(
                fixture,
                ME_PATH,
                ORG_PATH,
                LIST_A_PATH,
                TASK_PATH,
                TASK_PATH,
                TASK_PATH,
                LIST_A_PATH,
                ME_PATH,
                ORG_PATH,
            )
        self.assertEqual(result.data["partial_reason"], "page-limit")
        self.assertEqual(len(result.data["pages"]), 3)

    def test_continuations_wrong_origin_list_path_or_query_are_partial_not_followed(self):
        links = [
            next_link("a").replace("graph.microsoft.com", "example.test"),
            next_link("a", path=LIST_B_PATH + "/tasks"),
            next_link("a").replace("/v1.0/", "/beta/"),
            next_link("a") + "&%24expand=attachments",
            next_link("a") + "#fragment",
            next_link("a").replace("https://", "http://"),
            next_link("a") + "&%24skip=9",
            next_link("a", top=11),
            next_link("a").replace("id%2Ctitle", "body"),
        ]
        for link in links:
            with (
                self.subTest(link=link[:80]),
                self.connect(
                    identity() + [list_row(), page([item()], continuation=link), list_row()] + identity()
                ) as (connector, fixture, _),
            ):
                result = self.read(connector)
                self.paths(fixture, ME_PATH, ORG_PATH, LIST_A_PATH, TASK_PATH, LIST_A_PATH, ME_PATH, ORG_PATH)
                self.assertEqual(result.data["partial_reason"], "continuation-unverified")
                self.assertFalse(result.data["complete"])

    def test_later_transient_page_failure_only_partial_if_final_identity_proven(self):
        responses = (
            identity()
            + [
                list_row(),
                page([item()], continuation=next_link("a")),
                next_page([], "a", status=429),
                list_row(),
            ]
            + identity()
        )
        with self.connect(responses) as (connector, fixture, _):
            result = self.read(connector)
            self.paths(
                fixture, ME_PATH, ORG_PATH, LIST_A_PATH, TASK_PATH, TASK_PATH, LIST_A_PATH, ME_PATH, ORG_PATH
            )
        self.assertEqual(result.data["partial_reason"], "page-unavailable")
        self.assertEqual(len(result.data["tasks"]), 1)
        responses = identity() + [
            list_row(),
            page([item()], continuation=next_link("a")),
            next_page([], "a", status=401),
        ]
        with self.connect(responses) as (connector, fixture, _):
            with self.assertRaisesRegex(ProviderError, "reconnect-required"):
                self.read(connector)
            self.paths(fixture, ME_PATH, ORG_PATH, LIST_A_PATH, TASK_PATH, TASK_PATH)

    def test_bad_scope_unapproved_list_ambiguous_name_and_expiration_never_get(self):
        original = self.grant
        cases = [
            (original, {**ARGS, "selector": "Unadmitted"}, "list-not-admitted"),
            (original, {**ARGS, "selector_type": "id", "selector": "../other"}, "invalid-arguments"),
            (
                replace(
                    original,
                    lists=(todo.TodoListBinding(LIST_A, "Work"), todo.TodoListBinding(LIST_B, "work")),
                ),
                ARGS,
                "name-ambiguous",
            ),
            (replace(original, scopes=frozenset({todo.USER_READ})), ARGS, "scope"),
            (replace(original, scopes=todo.SCOPES | {"Tasks.ReadWrite"}), ARGS, "scope"),
            (replace(original, tenant_id=WRONG), ARGS, "connection-changed"),
            (replace(original, account_epoch=4), ARGS, "connection-changed"),
            (replace(original, expires_at=NOW), ARGS, "reconnect-required"),
            (replace(original, access_token="bad\nBearer"), ARGS, "credential-invalid"),
            (original, {**ARGS, "max_results": True}, "invalid-arguments"),
            (original, {**ARGS, "max_results": 31}, "invalid-arguments"),
        ]
        with self.connect([]) as (connector, fixture, _):
            for grant, args, error in cases:
                self.grant = grant
                with self.subTest(error=error), self.assertRaisesRegex(ProviderError, error):
                    self.read(connector, args=args)
            self.grant = original
            self.allowed = False
            with self.assertRaisesRegex(ProviderError, "permission-revoked"):
                self.read(connector)
            self.paths(fixture)

    def test_identity_tenant_and_grant_revocation_before_or_after_never_publish(self):
        with self.connect([response(ME_PATH, {"id": WRONG}, params={"$select": ["id"]})]) as (
            connector,
            fixture,
            _,
        ):
            with self.assertRaisesRegex(ProviderError, "identity-mismatch"):
                self.read(connector)
            self.paths(fixture, ME_PATH)
        with self.connect(identity(WRONG)) as (connector, fixture, _):
            with self.assertRaisesRegex(ProviderError, "tenant-mismatch"):
                self.read(connector)
            self.paths(fixture, ME_PATH, ORG_PATH)
        with self.connect(identity() + [list_row(), page([item()]), list_row()] + identity(WRONG)) as (
            connector,
            fixture,
            _,
        ):
            with self.assertRaisesRegex(ProviderError, "tenant-mismatch"):
                self.read(connector)
            self.paths(fixture, ME_PATH, ORG_PATH, LIST_A_PATH, TASK_PATH, LIST_A_PATH, ME_PATH, ORG_PATH)
        with self.connect(
            identity() + [list_row(), page([item()], hook=lambda: setattr(self, "allowed", False))]
        ) as (connector, fixture, _):
            with self.assertRaisesRegex(ProviderError, "permission-revoked"):
                self.read(connector)
            self.paths(fixture, ME_PATH, ORG_PATH, LIST_A_PATH, TASK_PATH)

    def test_wrong_list_ownership_rename_or_malformed_task_never_publish(self):
        cases = [
            (list_row(metadata(identifier=LIST_B)), "result-mismatch"),
            (list_row(metadata(isOwner=False)), "list-not-owned"),
            (list_row(metadata(name="Changed")), "list-name-changed"),
        ]
        for row, error in cases:
            with self.subTest(error=error), self.connect(identity() + [row]) as (connector, fixture, _):
                with self.assertRaisesRegex(ProviderError, error):
                    self.read(connector)
                self.paths(fixture, ME_PATH, ORG_PATH, LIST_A_PATH)
        with self.connect(identity() + [list_row(), page([item()]), list_row(metadata(name="Changed"))]) as (
            connector,
            fixture,
            _,
        ):
            with self.assertRaisesRegex(ProviderError, "list-changed"):
                self.read(connector)
        with self.connect(identity() + [list_row(), page([item(status="invented")])]) as (
            connector,
            fixture,
            _,
        ):
            with self.assertRaisesRegex(ProviderError, "response-invalid"):
                self.read(connector)
        with self.connect(
            identity() + [list_row(), page([item()], continuation=next_link("a")), next_page([item()], "a")]
        ) as (connector, fixture, _):
            with self.assertRaisesRegex(ProviderError, "result-inconsistent"):
                self.read(connector)

    def test_transport_redirect_malformed_duplicate_keys_and_size_limit(self):
        cases = [
            (
                response(LIST_A_PATH, {}, status=302, headers={"Location": "https://example.test/no"}),
                "http-error",
            ),
            (response(LIST_A_PATH, {}, headers={"Content-Type": "text/html"}), "response-invalid"),
            (response(LIST_A_PATH, b'{"id":"a","id":"b"}'), "response-invalid"),
            (response(LIST_A_PATH, b"x" * (todo.MAX_RESPONSE + 1)), "response-limit"),
        ]
        for row, error in cases:
            with self.subTest(error=error), self.connect(identity() + [row]) as (connector, fixture, _):
                with self.assertRaisesRegex(ProviderError, error):
                    self.read(connector)
                self.paths(fixture, ME_PATH, ORG_PATH, LIST_A_PATH)


if __name__ == "__main__":
    unittest.main()
