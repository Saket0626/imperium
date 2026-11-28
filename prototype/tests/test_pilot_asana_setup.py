"""Actual disposable OAuth callback/token + Asana metadata HTTP, no live access."""

from contextlib import contextmanager
from unittest.mock import patch
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import socket
from tempfile import TemporaryDirectory
import threading
import unittest
from urllib.parse import parse_qs, urlencode, urlsplit

import requests
from cryptography.fernet import Fernet

from imperium.pilot import asana_provider as p, asana_setup as setup, microsoft_todo_provider as todo
from imperium.pilot.contracts import ProviderError
from imperium.pilot.asana_connection import AsanaConnectionStore
from imperium.pilot.microsoft_todo_connection import MicrosoftTodoConnectionStore
from imperium.pilot.store import Store
from test_pilot_asana_provider import (
    ACCOUNT,
    SUBJECT,
    WORKSPACE,
    CLIENT,
    WRONG,
    PROJECT,
    OTHER,
    TOKEN,
    NOW,
    PRIVATE_PROJECT,
    PRIVATE_CURSOR,
    introspect,
    identity,
    project,
    user,
    resource,
    token,
    response,
    TOKEN_PATH as INTROSPECT_PATH,
    IDENTITY_PATH,
    PROJECT_PATH,
)
from test_pilot_microsoft_todo_provider import SUBJECT as TODO_SUBJECT, TENANT as TODO_TENANT
import os

CLIENT_ID = CLIENT
CODE = "synthetic-authorization-code"
REFRESH = "synthetic-asana-refresh-fixture-secret"
APP_SECRET = "synthetic-only-app-secret"
PRIVATE_NAME = "synthetic-private-name"
PRIVATE_EMAIL = "private@example.test"
TOKEN_PATH = "/-/oauth_token"
PICKER_PATH = "/api/1.0/workspaces/" + WORKSPACE + "/projects"
OTHER_PROJECT_PATH = "/api/1.0/projects/" + OTHER


def free_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def picker(rows, *, more=False):
    return response(
        PICKER_PATH,
        {
            "data": rows,
            "next_page": {
                "offset": PRIVATE_CURSOR,
                "path": "/unused",
                "uri": "https://example.test/not-followed",
            }
            if more
            else None,
        },
    )


def project_response(value=None, *, selected=PROJECT, **kwargs):
    return response(
        "/api/1.0/projects/" + selected, {"data": project(gid=selected) if value is None else value}, **kwargs
    )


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
                    if parsed.path == INTROSPECT_PATH:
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
                            OTHER_PROJECT_PATH: {"opt_fields": [p.PROJECT_FIELDS]},
                            PICKER_PATH: {
                                "opt_fields": [p.PROJECT_FIELDS],
                                "limit": [str(setup.PICKER_LIMIT)],
                                "archived": ["false"],
                            },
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


class OAuthFixture:
    def __init__(
        self,
        case,
        *,
        mode="ok",
        token_change=None,
        token_status=200,
        token_headers=None,
        callback_hook=None,
    ):
        self.case = case
        self.port = free_port()
        self.port_patch = patch.object(setup, "DEFAULT_CALLBACK_PORT", self.port)
        self.port_patch.start()
        self.client = setup.RegisteredClient(CLIENT_ID, self.port)
        self.mode = mode
        self.token_change = token_change or {}
        self.token_status = token_status
        self.token_headers = token_headers or {}
        self.callback_hook = callback_hook
        self.auth = None
        self.callback_status = []
        self.token_calls = []
        self.failed = False
        self.browser_thread = None
        self.provider = FixtureServer([])
        outer = self

        class TokenPeer(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_POST(self):
                try:
                    length = int(self.headers.get("Content-Length", 0))
                    assert 0 < length < 4096
                    args = parse_qs(self.rfile.read(length).decode(), keep_blank_values=True)
                    outer.token_calls.append(self.path)
                    assert self.path == TOKEN_PATH
                    assert self.headers.get("Authorization") is None
                    assert self.headers.get("Cookie") is None
                    assert self.headers.get("Content-Type") == "application/x-www-form-urlencoded"
                    assert outer.auth is not None and set(args) == {
                        "grant_type",
                        "code",
                        "client_id",
                        "client_secret",
                        "redirect_uri",
                        "code_verifier",
                    }
                    assert all(len(items) == 1 for items in args.values())
                    assert args["grant_type"] == ["authorization_code"] and args["code"] == [CODE]
                    assert args["client_secret"] == [APP_SECRET]
                    assert args["client_id"] == [CLIENT_ID] and args["redirect_uri"] == [
                        outer.client.redirect_uri
                    ]
                    assert (
                        setup._b64(sha256(args["code_verifier"][0].encode()).digest())
                        == outer.auth["code_challenge"][0]
                    )
                    payload = {
                        "access_token": TOKEN,
                        "expires_in": 600,
                        "token_type": "bearer",
                        "data": {
                            "id": int(SUBJECT),
                            "gid": SUBJECT,
                            "name": PRIVATE_NAME,
                            "email": PRIVATE_EMAIL,
                        },
                        "refresh_token": REFRESH,
                    } | outer.token_change
                    raw = json.dumps(payload).encode()
                    headers = dict(outer.token_headers)
                    self.send_response(outer.token_status)
                    self.send_header("Content-Type", headers.pop("Content-Type", "application/json"))
                    self.send_header("Content-Length", str(len(raw)))
                    for key, value in headers.items():
                        self.send_header(key, value)
                    self.end_headers()
                    self.wfile.write(raw)
                except (AssertionError, ValueError, TypeError, KeyError):
                    outer.failed = True
                    self.send_error(500)

        self.token_server = ThreadingHTTPServer(("127.0.0.1", 0), TokenPeer)
        self.token_thread = threading.Thread(
            target=self.token_server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True
        )
        self.token_thread.start()

        class LocalSession(requests.Session):
            def request(self, method, url, **kwargs):
                parsed = urlsplit(url)
                if (
                    parsed.scheme != "https"
                    or parsed.netloc != "app.asana.com"
                    or parsed.path
                    not in {
                        TOKEN_PATH,
                        INTROSPECT_PATH,
                        IDENTITY_PATH,
                        PROJECT_PATH,
                        OTHER_PROJECT_PATH,
                        PICKER_PATH,
                    }
                    or parsed.query
                    or parsed.fragment
                    or self.trust_env
                    or not self.verify
                    or kwargs.get("allow_redirects") is not False
                    or kwargs.get("stream") is not True
                ):
                    outer.failed = True
                    raise AssertionError("unexpected provider request")
                port = (
                    outer.token_server.server_port
                    if parsed.path == TOKEN_PATH
                    else outer.provider.server.server_port
                )
                return super().request(method, f"http://127.0.0.1:{port}" + parsed.path, **kwargs)

        self.session = LocalSession()

    def launch(self, url):
        parsed = urlsplit(url)
        assert parsed.scheme + "://" + parsed.netloc + parsed.path == setup.AUTHORIZE
        self.auth = parse_qs(parsed.query)
        assert set(self.auth) == {
            "client_id",
            "response_type",
            "redirect_uri",
            "scope",
            "state",
            "code_challenge",
            "code_challenge_method",
        }
        assert self.auth["client_id"] == [CLIENT_ID] and self.auth["redirect_uri"] == [
            self.client.redirect_uri
        ]
        assert self.auth["response_type"] == ["code"] and self.auth["scope"] == [setup.SCOPE_TEXT]
        assert self.auth["code_challenge_method"] == ["S256"]
        assert APP_SECRET not in url
        assert len(self.auth["state"][0].split(".")) == 2 and ACCOUNT not in self.auth["state"][0]

        def callback():
            try:
                actual_state = self.auth["state"][0]
                with requests.Session() as local:
                    local.trust_env = False

                    def hit(params, host=self.client.host, path=setup.CALLBACK_PATH):
                        response = local.get(
                            f"http://127.0.0.1:{self.client.callback_port}" + path + "?" + urlencode(params),
                            headers={"Host": host},
                            timeout=3,
                        )
                        self.callback_status.append(response.status_code)
                        assert (
                            CODE not in response.text
                            and actual_state not in response.text
                            and "PRIVATE ERROR" not in response.text
                        )
                        assert response.headers["Cache-Control"] == "no-store"

                    if self.mode == "bad-then-ok":
                        hit({"state": "wrong", "code": CODE})
                        hit([("state", actual_state), ("state", actual_state), ("code", CODE)])
                        hit({"state": actual_state, "code": CODE}, "example.invalid")
                        hit({"state": actual_state, "code": CODE}, path="/other")
                    if self.callback_hook:
                        self.callback_hook()
                    if self.mode == "denied":
                        hit(
                            {
                                "state": actual_state,
                                "error": "access_denied",
                                "error_description": "PRIVATE ERROR",
                            }
                        )
                    else:
                        hit({"state": actual_state, "code": CODE})
            except Exception:
                self.failed = True

        self.browser_thread = threading.Thread(target=callback, daemon=True)
        self.browser_thread.start()
        return True

    def close(self):
        if self.browser_thread:
            self.browser_thread.join(4)
        self.session.close()
        self.token_server.shutdown()
        self.token_server.server_close()
        self.token_thread.join(2)
        self.provider.close()
        self.port_patch.stop()


class AsanaSetupTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.now = NOW
        self.monotonic = 10.0
        self.store = Store(self.root / "pilot.sqlite3", clock=lambda: self.now)
        self.store.register(ACCOUNT, "+15555550101", "+15555550202", "AC" + "a" * 32, "America/Chicago")
        self.store.set_provisioned(ACCOUNT, verified=True)
        with self.store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id=?", (ACCOUNT,))
        self.manager = AsanaConnectionStore(
            self.root / "asana",
            Fernet.generate_key(),
            current_epoch=lambda owner: self.store.read_admission_epoch(p.NAMESPACE, owner),
            on_change=self.store.apply_external_read_connection_change,
            clock=lambda: self.now,
        )
        self.peer = MicrosoftTodoConnectionStore(
            self.root / "microsoft-todo",
            Fernet.generate_key(),
            current_epoch=lambda owner: self.store.read_admission_epoch(todo.NAMESPACE, owner),
            on_change=self.store.apply_external_read_connection_change,
            clock=lambda: self.now,
        )

    @contextmanager
    def fixture(self, **kwargs):
        fixture = OAuthFixture(self, **kwargs)
        try:
            yield fixture
        finally:
            fixture.close()
            self.assertFalse(fixture.failed)
            self.assertFalse(fixture.provider.unexpected)
            self.assertEqual(fixture.provider.pending, [])

    def pending(self, fixture, **kwargs):
        return setup.AsanaSetup(
            self.store,
            self.manager,
            ACCOUNT,
            fixture.client,
            session=fixture.session,
            clock=lambda: self.now,
            monotonic=lambda: self.monotonic,
            launch_browser=fixture.launch,
            client_secret=APP_SECRET,
            **({"expected_workspace_id": WORKSPACE} | kwargs),
        )

    def sign_in(self, fixture, pending):
        fixture.provider.pending.extend([introspect(), identity(), introspect(), identity()])
        result = pending.start()
        pending.confirm_account(result["digest"])
        return result

    def exact(self, fixture, *, selected=PROJECT, row=None):
        fixture.provider.pending.extend(
            [introspect(), identity(), project_response(row, selected=selected), introspect(), identity()]
        )

    def peer_grant(self):
        self.peer.publish(
            ACCOUNT,
            expected_revision=0,
            expected_epoch=self.store.read_admission_epoch(todo.NAMESPACE, ACCOUNT),
            credentials={
                "subject": TODO_SUBJECT,
                "tenant_id": TODO_TENANT,
                "scopes": sorted(todo.SCOPES),
                "lists": [{"id": "AAMkPeer=", "display_name": "Peer"}],
                "access_token": "synthetic-peer-todo-token",
                "expires_at": NOW + 600,
            },
        )
        return self.peer.load(ACCOUNT)

    def test_actual_callback_pkce_exact_review_and_independent_peer(self):
        prior = self.peer_grant()
        with self.fixture(mode="bad-then-ok") as fixture, self.pending(fixture) as pending:
            fixture.provider.pending.extend([introspect(), identity()])
            account = pending.start()
            self.assertEqual(fixture.callback_status, [400, 400, 400, 400, 200])
            self.assertEqual(fixture.token_calls, [TOKEN_PATH])
            self.assertEqual((account["subject"], account["workspace_id"]), (SUBJECT, WORKSPACE))
            self.assertEqual(account["client_id"], CLIENT)
            self.assertIsNone(pending._secret)
            self.assertNotIn(PRIVATE_NAME, json.dumps(account))
            self.assertNotIn(PRIVATE_EMAIL, json.dumps(account))
            self.assertNotIn(TOKEN, json.dumps(account))
            self.assertNotIn(REFRESH, repr(pending))
            with self.assertRaisesRegex(ProviderError, "review-unavailable"):
                pending.prepare([PROJECT])
            with self.assertRaisesRegex(ProviderError, "discovery-unavailable"):
                pending.discover_projects()
            fixture.provider.pending.extend([introspect(), identity()])
            pending.confirm_account(account["digest"])
            with self.assertRaisesRegex(ProviderError, "account-review-unavailable"):
                pending.confirm_account(account["digest"])
            self.exact(fixture)
            review = pending.prepare([PROJECT])
            self.assertIsNone(self.manager.load(ACCOUNT))
            review["projects"][0]["name"]["text"] = "tampered copy"
            self.exact(fixture)
            self.assertEqual(
                pending.confirm(review["digest"]),
                {
                    "connected": True,
                    "revision": 1,
                    "admitted_projects": 1,
                    "identity_and_project_metadata_verified": True,
                    "provider_task_page_read_verified": False,
                },
            )
            current = self.manager.load(ACCOUNT)
            self.assertEqual(current.project_ids, (PROJECT,))
            self.assertEqual(current.expires_at, NOW + 600)
            self.assertEqual(self.peer.load(ACCOUNT), prior)
            self.assertTrue(
                self.store.read_connection_current(
                    p.NAMESPACE, ACCOUNT, current.revision, current.account_epoch
                )
            )
            protected = self.manager.path.read_bytes()
            for value in (TOKEN, REFRESH, APP_SECRET, PRIVATE_PROJECT, PRIVATE_NAME, PRIVATE_EMAIL):
                self.assertNotIn(value.encode(), protected)
            self.assertNotIn(REFRESH, json.dumps(review))
            self.assertFalse(any(call.endswith("/tasks") for call in fixture.provider.calls))
            with self.assertRaisesRegex(ProviderError, "review-unavailable"):
                pending.confirm(review["digest"])

    def test_bounded_picker_selection_and_no_cursor(self):
        with self.fixture() as fixture, self.pending(fixture) as pending:
            self.sign_in(fixture, pending)
            other = project(gid=OTHER, name="Other project")
            fixture.provider.pending.extend(
                [introspect(), identity(), picker([project(), other], more=True), introspect(), identity()]
            )
            page = pending.discover_projects()
            self.assertEqual(len(page["projects"]), 2)
            self.assertTrue(page["single_metadata_page"])
            self.assertTrue(page["continuation_reported"])
            self.assertFalse(page["exhaustive"])
            page["projects"][1]["name"]["text"] = "caller mutation"
            self.assertIsNone(self.manager.load(ACCOUNT))
            with self.assertRaisesRegex(ProviderError, "discovery-unavailable"):
                pending.discover_projects()
            self.exact(fixture, selected=OTHER, row=other)
            review = pending.prepare([OTHER])
            self.exact(fixture, selected=OTHER, row=other)
            pending.confirm(review["digest"])
            self.assertEqual(self.manager.load(ACCOUNT).project_ids, (OTHER,))
            calls = fixture.provider.calls
            self.assertEqual(calls.count(PICKER_PATH), 1)
            self.assertNotIn(PRIVATE_CURSOR, json.dumps(page))
            self.assertFalse(any(call.endswith("/tasks") for call in calls))

    def test_token_expiry_refresh_identity_and_extra_field_refuse_before_identity(self):
        for change in (
            {"expires_in": True},
            {"expires_in": 3601},
            {"expires_in": 0},
            {"token_type": "basic"},
            {"refresh_token": TOKEN},
            {"refresh_token": None},
            {"id_token": "forbidden"},
            {"data": {"id": int(WRONG), "gid": SUBJECT, "name": PRIVATE_NAME, "email": PRIVATE_EMAIL}},
        ):
            with (
                self.subTest(change=list(change)),
                self.fixture(token_change=change) as fixture,
                self.pending(fixture) as pending,
            ):
                with self.assertRaisesRegex(ProviderError, "token-response-invalid"):
                    pending.start()
                self.assertEqual(fixture.token_calls, [TOKEN_PATH])
                self.assertEqual(fixture.provider.calls, [])
                self.assertIsNone(self.manager.load(ACCOUNT))
        for bad in (
            token(scope="tasks:read"),
            token(scope=setup.SCOPE_TEXT + " tasks:write"),
            token(client_id=WRONG),
            token(active=False),
            {k: v for k, v in token().items() if k != "client_id"},
        ):
            with self.fixture() as fixture, self.pending(fixture) as pending:
                fixture.provider.pending.append(introspect(bad))
                with self.assertRaisesRegex(ProviderError, "token-scope-or-client-mismatch"):
                    pending.start()
                self.assertIsNone(self.manager.load(ACCOUNT))

    def test_wrong_identity_workspace_and_extra_profile_refuse(self):
        for bad in (
            identity(user(gid=WRONG)),
            identity(user(workspaces=[resource(OTHER, "workspace")])),
            identity(user(email=PRIVATE_EMAIL)),
        ):
            with self.fixture() as fixture, self.pending(fixture, expected_subject=SUBJECT) as pending:
                fixture.provider.pending.extend([introspect(), bad])
                with self.assertRaisesRegex(ProviderError, "identity-mismatch"):
                    pending.start()
                self.assertIsNone(self.manager.load(ACCOUNT))

    def test_callback_denial_and_bad_account_review_never_get_project(self):
        with self.fixture(mode="denied") as fixture, self.pending(fixture) as pending:
            with self.assertRaises(ProviderError):
                pending.start()
            self.assertEqual(fixture.token_calls, [])
            self.assertEqual(fixture.provider.calls, [])
        with self.fixture() as fixture, self.pending(fixture) as pending:
            fixture.provider.pending.extend([introspect(), identity()])
            pending.start()
            with self.assertRaisesRegex(ProviderError, "review-changed-or-expired"):
                pending.confirm_account("0" * 64)
            with self.assertRaisesRegex(ProviderError, "review-unavailable"):
                pending.prepare([PROJECT])
            self.assertIsNone(self.manager.load(ACCOUNT))

    def test_picker_duplicate_rows_and_unselected_project(self):
        with self.fixture() as fixture, self.pending(fixture) as pending:
            self.sign_in(fixture, pending)
            fixture.provider.pending.extend([introspect(), identity(), picker([project(), project()])])
            with self.assertRaisesRegex(ProviderError, "discovery-invalid"):
                pending.discover_projects()
        with self.fixture() as fixture, self.pending(fixture) as pending:
            self.sign_in(fixture, pending)
            fixture.provider.pending.extend(
                [introspect(), identity(), picker([project()]), introspect(), identity()]
            )
            pending.discover_projects()
            with self.assertRaisesRegex(ProviderError, "selection-invalid"):
                pending.prepare([OTHER])
        self.assertIsNone(self.manager.load(ACCOUNT))

    def test_changed_full_metadata_after_confirmation_rejects_even_if_preview_same(self):
        with self.fixture() as fixture, self.pending(fixture) as pending:
            self.sign_in(fixture, pending)
            self.exact(fixture, row=project(name="X" * 512 + "old"))
            review = pending.prepare([PROJECT])
            self.exact(fixture, row=project(name="X" * 512 + "new"))
            with self.assertRaisesRegex(ProviderError, "selected-project-changed"):
                pending.confirm(review["digest"])
        self.assertIsNone(self.manager.load(ACCOUNT))

    def test_review_expiry_before_dispatch(self):
        with self.fixture() as fixture, self.pending(fixture) as pending:
            self.sign_in(fixture, pending)
            self.exact(fixture)
            review = pending.prepare([PROJECT])
            self.monotonic += setup.REVIEW_SECONDS + 1
            with self.assertRaisesRegex(ProviderError, "expired"):
                pending.confirm(review["digest"])
        self.assertIsNone(self.manager.load(ACCOUNT))

    def test_revoke_during_final_metadata_read_preserves_peer(self):
        prior = self.peer_grant()
        with self.fixture() as fixture, self.pending(fixture) as pending:
            self.sign_in(fixture, pending)
            self.exact(fixture)
            review = pending.prepare([PROJECT])

            def revoke():
                self.manager.revoke(
                    ACCOUNT,
                    expected_revision=0,
                    expected_epoch=self.store.read_admission_epoch(p.NAMESPACE, ACCOUNT),
                )

            fixture.provider.pending.extend([introspect(), identity(), project_response(hook=revoke)])
            with self.assertRaisesRegex(ProviderError, "owner-or-grant-changed"):
                pending.confirm(review["digest"])
            self.assertIsNone(self.manager.load(ACCOUNT))
            self.assertEqual(self.manager.revision(ACCOUNT), 1)
            self.assertEqual(self.peer.load(ACCOUNT), prior)

    def test_prior_grant_requires_explicit_replace_and_no_identity_rebind(self):
        self.manager.publish(
            ACCOUNT,
            expected_revision=0,
            expected_epoch=self.store.read_admission_epoch(p.NAMESPACE, ACCOUNT),
            credentials={
                "subject": SUBJECT,
                "workspace_id": WORKSPACE,
                "client_id": CLIENT,
                "scopes": sorted(p.SCOPES),
                "project_ids": [PROJECT],
                "access_token": TOKEN,
                "expires_at": NOW + 600,
            },
        )
        prior = self.manager.load(ACCOUNT)
        with self.fixture() as fixture:
            with self.assertRaisesRegex(ProviderError, "explicit-replacement-required"):
                self.pending(fixture)
            self.assertEqual(fixture.token_calls, [])
        with self.fixture() as fixture, self.pending(fixture, replace_existing=True) as pending:
            fixture.provider.pending.extend([introspect(), identity(user(gid=WRONG))])
            with self.assertRaisesRegex(ProviderError, "identity-mismatch"):
                pending.start()
            self.assertEqual(self.manager.load(ACCOUNT), prior)
        with self.fixture() as fixture, self.pending(fixture, replace_existing=True) as pending:
            self.sign_in(fixture, pending)
            self.exact(fixture, selected=OTHER)
            review = pending.prepare([OTHER])
            self.exact(fixture, selected=OTHER)
            receipt = pending.confirm(review["digest"])
            self.assertEqual(receipt["revision"], 2)
            self.assertEqual(self.manager.load(ACCOUNT).project_ids, (OTHER,))

    def test_private_terminal_config_and_owner_worker_lock(self):
        from imperium.pilot.supervision import RuntimeLock
        from imperium.pilot import config as host_config

        profile = {
            "enabled": True,
            "client_id": CLIENT_ID,
            "callback_port": 3334,
            "encryption_key_env": "VANCE_ASANA_FIXTURE_ENCRYPTION_KEY",
            "oauth_client_secret_env": "VANCE_ASANA_FIXTURE_CLIENT_SECRET",
            "expected_workspace_id": WORKSPACE,
            "operations": [p.PROJECT_GET, p.TASKS_LIST],
        }
        config = {"version": 1, "state_directory": str(self.root), "asana": profile}
        client = setup.RegisteredClient(CLIENT_ID, 3334)
        self.enterContext(
            patch.dict(
                os.environ,
                {
                    profile["oauth_client_secret_env"]: APP_SECRET,
                    profile["encryption_key_env"]: Fernet.generate_key().decode(),
                },
            )
        )
        self.assertEqual(set(setup._client_config(config, client)[2]), set(profile["operations"]))
        for malformed in (
            config | {"google": {"client_id": CLIENT_ID}},
            config | {"google": {"encryption_key_env": profile["encryption_key_env"].lower()}},
            config | {"asana": profile | {"refresh_token": "forbidden"}},
            config | {"asana": profile | {"expected_workspace_id": 123}},
        ):
            with self.assertRaisesRegex(ProviderError, "configuration-unavailable"):
                setup._client_config(malformed, client)
        lock = RuntimeLock(self.root / "runtime/worker.lock")
        self.assertTrue(lock.claim())
        try:
            with (
                patch.object(host_config, "read_config", return_value=config),
                patch.object(host_config, "build_asana_services") as build,
            ):
                for tty, reason in ((False, "private-terminal-required"), (True, "owner-worker-active")):
                    with self.assertRaisesRegex(ProviderError, reason):
                        setup.interactive_setup(
                            "ignored",
                            ACCOUNT,
                            client,
                            discover=True,
                            replace_existing=False,
                            read=lambda _: self.fail("unexpected prompt"),
                            write=lambda _: self.fail("unexpected output"),
                            tty=tty,
                        )
                build.assert_not_called()
        finally:
            lock.close()

    def test_registered_fixed_callback_and_private_cli_secret_removed_before_browser(self):
        from imperium.pilot import config as host_config

        self.assertEqual(
            setup.RegisteredClient(CLIENT, 3334).redirect_uri, "http://localhost:3334/oauth/callback"
        )
        with self.assertRaisesRegex(ProviderError, "client-configuration"):
            setup.RegisteredClient(CLIENT, 3335)
        cls = setup.AsanaSetup
        profile = {
            "enabled": True,
            "client_id": CLIENT,
            "operations": [p.PROJECT_GET, p.TASKS_LIST],
            "encryption_key_env": "VANCE_ASANA_FIXTURE_ENCRYPTION_KEY",
            "oauth_client_secret_env": "VANCE_ASANA_FIXTURE_CLIENT_SECRET",
            "expected_workspace_id": WORKSPACE,
        }
        with self.fixture() as fixture:
            config = {
                "version": 1,
                "state_directory": str(self.root),
                "asana": profile | {"callback_port": fixture.client.callback_port},
            }
            fixture.provider.pending.extend([introspect(), identity(), introspect(), identity()])
            fixture.provider.pending.extend(
                [introspect(), identity(), picker([project()], more=True), introspect(), identity()]
            )
            self.exact(fixture)
            self.exact(fixture)
            secret_ref = profile["oauth_client_secret_env"]
            key_ref = profile["encryption_key_env"]
            messages = []

            def launch(url):
                self.assertNotIn(secret_ref, os.environ)
                self.assertNotIn(APP_SECRET, url)
                return fixture.launch(url)

            def pending(*args, **kwargs):
                self.assertNotIn(secret_ref, os.environ)
                self.assertEqual(kwargs["client_secret"], APP_SECRET)
                return cls(
                    *args,
                    **kwargs,
                    session=fixture.session,
                    clock=lambda: self.now,
                    monotonic=lambda: self.monotonic,
                    launch_browser=launch,
                )

            def read(prompt):
                if "READ ONLY" in prompt:
                    return "READ ONLY"
                if "LIST PROJECTS" in prompt:
                    return "LIST PROJECTS"
                if "project numbers" in prompt:
                    return "1"
                if "USE ACCOUNT" in prompt:
                    return "USE ACCOUNT " + prompt.split("USE ACCOUNT ", 1)[1].split(" ", 1)[0]
                if "ADMIT" in prompt:
                    return "ADMIT " + prompt.split("ADMIT ", 1)[1].split(" ", 1)[0]
                self.fail("Unexpected terminal prompt")

            with (
                patch.dict(os.environ, {secret_ref: APP_SECRET, key_ref: Fernet.generate_key().decode()}),
                patch.object(host_config, "read_config", return_value=config),
                patch.object(
                    host_config, "build_asana_services", return_value=(self.manager, None, p.CAPABILITIES)
                ),
                patch.object(setup, "AsanaSetup", side_effect=pending),
            ):
                result = setup.interactive_setup(
                    "ignored",
                    ACCOUNT,
                    fixture.client,
                    discover=True,
                    replace_existing=False,
                    read=read,
                    write=messages.append,
                    tty=True,
                )
                self.assertNotIn(secret_ref, os.environ)
            self.assertTrue(result["connected"])
            self.assertEqual(self.manager.load(ACCOUNT).project_ids, (PROJECT,))
            for private in (APP_SECRET, TOKEN, REFRESH, PRIVATE_NAME, PRIVATE_EMAIL, PRIVATE_CURSOR):
                self.assertNotIn(private, " ".join(messages))

    def test_callback_port_collision_refuses_before_browser_or_exchange(self):
        with self.fixture() as fixture, self.pending(fixture) as pending:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as blocker:
                if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                    blocker.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
                blocker.bind(("127.0.0.1", fixture.client.callback_port))
                blocker.listen(1)
                with self.assertRaisesRegex(ProviderError, "registered-callback-unavailable"):
                    pending.start()
            self.assertIsNone(fixture.auth)
            self.assertEqual(fixture.token_calls, [])
            self.assertEqual(fixture.provider.calls, [])
            self.assertIsNone(self.manager.load(ACCOUNT))


if __name__ == "__main__":
    unittest.main()
