"""Actual disposable OAuth callback/token + Linear metadata HTTP, no live access."""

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

from imperium.pilot import linear_provider as p, linear_setup as setup, microsoft_todo_provider as todo
from imperium.pilot.contracts import ProviderError
from imperium.pilot.linear_connection import LinearConnectionStore
from imperium.pilot.microsoft_todo_connection import MicrosoftTodoConnectionStore
from imperium.pilot.store import Store
from test_pilot_linear_provider import (
    ACCOUNT,
    SUBJECT,
    ORGANIZATION,
    WRONG,
    PROJECT,
    OTHER,
    TOKEN,
    NOW,
    PRIVATE_PROJECT,
    FixtureServer,
    identity,
    project,
    project_response,
    viewer,
)
from test_pilot_microsoft_todo_provider import SUBJECT as TODO_SUBJECT, TENANT as TODO_TENANT

CLIENT_ID = "syntheticLinearAppKey"
CODE = "synthetic-authorization-code"
REFRESH = "synthetic-linear-refresh-fixture-secret"
TOKEN_PATH = "/oauth/token"


def free_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def picker(rows, *, more=False):
    return (
        {"query": setup.PICKER_QUERY, "variables": {"first": setup.PICKER_LIMIT}},
        json.dumps({"data": {"projects": {"nodes": rows, "pageInfo": {"hasNextPage": more}}}}).encode(),
        200,
        {},
        None,
    )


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
        self.client = setup.PublicClient(CLIENT_ID, free_port())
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
                        "redirect_uri",
                        "code_verifier",
                    }
                    assert all(len(items) == 1 for items in args.values())
                    assert args["grant_type"] == ["authorization_code"] and args["code"] == [CODE]
                    assert args["client_id"] == [CLIENT_ID] and args["redirect_uri"] == [
                        outer.client.redirect_uri
                    ]
                    assert (
                        setup._b64(sha256(args["code_verifier"][0].encode()).digest())
                        == outer.auth["code_challenge"][0]
                    )
                    payload = {
                        "access_token": TOKEN,
                        "expires_in": 3600,
                        "token_type": "bearer",
                        "scope": setup.SCOPE_TEXT,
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
                    method != "POST"
                    or parsed.scheme != "https"
                    or parsed.netloc != "api.linear.app"
                    or parsed.path not in {TOKEN_PATH, "/graphql"}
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
            "actor",
            "state",
            "code_challenge",
            "code_challenge_method",
            "prompt",
        }
        assert self.auth["client_id"] == [CLIENT_ID] and self.auth["redirect_uri"] == [
            self.client.redirect_uri
        ]
        assert self.auth["response_type"] == ["code"] and self.auth["scope"] == [setup.SCOPE_TEXT]
        assert self.auth["actor"] == ["user"] and self.auth["code_challenge_method"] == ["S256"]
        assert self.auth["prompt"] == ["consent"]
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


class LinearSetupTests(unittest.TestCase):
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
        self.manager = LinearConnectionStore(
            self.root / "linear",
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
            self.assertEqual(fixture.provider.responses, [])

    def pending(self, fixture, **kwargs):
        return setup.LinearSetup(
            self.store,
            self.manager,
            ACCOUNT,
            fixture.client,
            session=fixture.session,
            clock=lambda: self.now,
            monotonic=lambda: self.monotonic,
            launch_browser=fixture.launch,
            **kwargs,
        )

    def sign_in(self, fixture, pending):
        fixture.provider.responses.extend([identity(), identity()])
        result = pending.start()
        pending.confirm_account(result["digest"])
        return result

    def exact(self, fixture, *, selected=PROJECT, row=None):
        fixture.provider.responses.extend(
            [
                identity(),
                project_response(
                    project(id=selected) if row is None else row, variables={"projectId": selected}
                ),
                identity(),
            ]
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
            fixture.provider.responses.append(identity())
            account = pending.start()
            self.assertEqual(fixture.callback_status, [400, 400, 400, 400, 200])
            self.assertEqual(fixture.token_calls, [TOKEN_PATH])
            self.assertEqual((account["subject"], account["organization_id"]), (SUBJECT, ORGANIZATION))
            self.assertEqual(account["actor"], "user")
            self.assertNotIn(TOKEN, json.dumps(account))
            self.assertNotIn(REFRESH, repr(pending))
            with self.assertRaisesRegex(ProviderError, "review-unavailable"):
                pending.prepare([PROJECT])
            with self.assertRaisesRegex(ProviderError, "discovery-unavailable"):
                pending.discover_projects()
            fixture.provider.responses.append(identity())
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
                    "provider_issue_page_read_verified": False,
                },
            )
            current = self.manager.load(ACCOUNT)
            self.assertEqual(current.project_ids, (PROJECT,))
            self.assertEqual(current.expires_at, NOW + 3600)
            self.assertEqual(self.peer.load(ACCOUNT), prior)
            self.assertTrue(
                self.store.read_connection_current(
                    p.NAMESPACE, ACCOUNT, current.revision, current.account_epoch
                )
            )
            protected = self.manager.path.read_bytes()
            for value in (TOKEN, REFRESH, PRIVATE_PROJECT):
                self.assertNotIn(value.encode(), protected)
            self.assertNotIn(REFRESH, json.dumps(review))
            self.assertFalse(any(call["query"] == p.ISSUES_QUERY for call in fixture.provider.calls))
            with self.assertRaisesRegex(ProviderError, "review-unavailable"):
                pending.confirm(review["digest"])

    def test_bounded_picker_selection_and_no_cursor(self):
        with self.fixture(token_change={"scope": ["read"]}) as fixture, self.pending(fixture) as pending:
            self.sign_in(fixture, pending)
            other = project(id=OTHER, name="Other project")
            fixture.provider.responses.extend([identity(), picker([project(), other], more=True), identity()])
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
            self.assertEqual(sum(c["query"] == setup.PICKER_QUERY for c in calls), 1)
            self.assertFalse(any("after" in c["variables"] for c in calls))
            self.assertFalse(any(c["query"] == p.ISSUES_QUERY for c in calls))

    def test_token_scope_expiry_refresh_and_extra_field_refuse_before_identity(self):
        for change in (
            {"scope": "read write"},
            {"scope": ["read", "read"]},
            {"scope": " read"},
            {"scope": []},
            {"expires_in": True},
            {"expires_in": 86401},
            {"expires_in": 0},
            {"token_type": "basic"},
            {"refresh_token": TOKEN},
            {"refresh_token": None},
            {"id_token": "synthetic-forbidden"},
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

    def test_wrong_identity_app_actor_archive_and_workspace_refuse(self):
        for bad in (
            identity(viewer(app=True)),
            identity(viewer(active=False)),
            identity(viewer(isMe=False)),
            identity(viewer(id=WRONG)),
            identity(organization=WRONG),
        ):
            with (
                self.subTest(),
                self.fixture() as fixture,
                self.pending(
                    fixture, expected_subject=SUBJECT, expected_organization_id=ORGANIZATION
                ) as pending,
            ):
                fixture.provider.responses.append(bad)
                with self.assertRaises(ProviderError):
                    pending.start()
                self.assertIsNone(self.manager.load(ACCOUNT))

    def test_callback_denial_and_bad_account_review_never_get_project(self):
        with self.fixture(mode="denied") as fixture, self.pending(fixture) as pending:
            with self.assertRaises(ProviderError):
                pending.start()
            self.assertEqual(fixture.token_calls, [])
            self.assertEqual(fixture.provider.calls, [])
        with self.fixture() as fixture, self.pending(fixture) as pending:
            fixture.provider.responses.append(identity())
            pending.start()
            with self.assertRaisesRegex(ProviderError, "review-changed-or-expired"):
                pending.confirm_account("0" * 64)
            with self.assertRaisesRegex(ProviderError, "review-unavailable"):
                pending.prepare([PROJECT])
            self.assertIsNone(self.manager.load(ACCOUNT))

    def test_picker_duplicate_rows_and_unselected_project(self):
        with self.fixture() as fixture, self.pending(fixture) as pending:
            self.sign_in(fixture, pending)
            fixture.provider.responses.extend([identity(), picker([project(), project()])])
            with self.assertRaisesRegex(ProviderError, "discovery-invalid"):
                pending.discover_projects()
        with self.fixture() as fixture, self.pending(fixture) as pending:
            self.sign_in(fixture, pending)
            fixture.provider.responses.extend([identity(), picker([project()]), identity()])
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

            fixture.provider.responses.extend([identity(), project_response(hook=revoke)])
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
                "organization_id": ORGANIZATION,
                "actor": "user",
                "scopes": ["read"],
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
            fixture.provider.responses.append(identity(viewer(id=WRONG)))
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
            "callback_port": 8798,
            "encryption_key_env": "VANCE_LINEAR_FIXTURE_ENCRYPTION_KEY",
            "operations": [p.PROJECT_GET, p.ISSUES_LIST],
        }
        config = {"version": 1, "state_directory": str(self.root), "linear": profile}
        client = setup.PublicClient(CLIENT_ID, 8798)
        self.assertEqual(set(setup._client_config(config, client)[2]), set(profile["operations"]))
        for malformed in (
            config | {"google": {"client_id": CLIENT_ID}},
            config | {"google": {"encryption_key_env": profile["encryption_key_env"].lower()}},
            config | {"linear": profile | {"refresh_token": "forbidden"}},
            config | {"linear": profile | {"expected_organization_id": 123}},
        ):
            with self.assertRaisesRegex(ProviderError, "configuration-unavailable"):
                setup._client_config(malformed, client)
        lock = RuntimeLock(self.root / "runtime/worker.lock")
        self.assertTrue(lock.claim())
        try:
            with (
                patch.object(host_config, "read_config", return_value=config),
                patch.object(host_config, "build_linear_services") as build,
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


if __name__ == "__main__":
    unittest.main()
