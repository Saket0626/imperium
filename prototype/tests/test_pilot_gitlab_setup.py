"""Disposable GitLab public PKCE, exact local selections and protected CAS."""

from contextlib import contextmanager, redirect_stderr
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import StringIO
import json
import os
from pathlib import Path
import socket
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import threading
import time
import unittest
from urllib.parse import parse_qs, urlencode, urlsplit

import requests
from cryptography.fernet import Fernet
from imperium.pilot import gitlab_provider as p, gitlab_setup as setup
from imperium.pilot.contracts import ProviderError
from imperium.pilot.gitlab_connection import GitLabConnectionStore
from imperium.pilot.supervision import RuntimeLock
from imperium.pilot.store import Store
from test_pilot_google_tasks_setup import Journal as BaseJournal
from test_pilot_gitlab_provider import (
    ACCOUNT,
    SUBJECT,
    CLIENT,
    OTHER_CLIENT,
    PROJECT,
    OTHER_PROJECT,
    PATH,
    OTHER_PATH,
    TOKEN_PATH,
    GRAPH_PATH,
    PRIVATE_PROJECT,
    identity,
    metadata,
    project,
    token_value,
    response,
    graph_data,
)

CODE = "synthetic-gitlab-code-fixture123"
TOKEN = "synthetic-gitlab-token-fixture123"
REFRESH = "synthetic-gitlab-refresh-fixture123"
KEY_REF = "VANCE_GITLAB_FIXTURE_ENCRYPTION_KEY"


class Journal(BaseJournal):
    def read_admission_epoch(self, namespace, owner):
        return self.admission if namespace == p.NAMESPACE and owner == ACCOUNT and self.eligible else None


class OAuthFixture:
    def __init__(self, now, *, token_change=None, mode="ok"):
        with socket.socket() as tcp:
            tcp.bind(("127.0.0.1", 0))
            port = tcp.getsockname()[1]
        self.client = setup.FixtureClient(CLIENT, port)
        self.auth = None
        self.pending = []
        self.calls = []
        self.callback_status = []
        self.callback_thread = None
        self.failed = False
        self.mode = mode
        self.created = int(now)
        self.token_reply = {
            "access_token": TOKEN,
            "token_type": "bearer",
            "refresh_token": REFRESH,
            "created_at": self.created,
            "expires_in": 3600,
        } | (token_change or {})
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def send_json(self, value, status=200, headers=None):
                raw = value if isinstance(value, bytes) else json.dumps(value).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                for key, val in (headers or {}).items():
                    self.send_header(key, val)
                self.end_headers()
                self.wfile.write(raw)

            def dispatch(self):
                parsed = urlsplit(self.path)
                outer.calls.append((self.command, parsed.path))
                try:
                    assert not parsed.query and not parsed.fragment
                    if parsed.path == setup.TOKEN_FIXTURE_PATH:
                        assert self.command == "POST" and outer.auth is not None
                        assert self.headers.get("Authorization") is None
                        assert self.headers.get("Content-Type", "").startswith(
                            "application/x-www-form-urlencoded"
                        )
                        body = parse_qs(self.rfile.read(int(self.headers["Content-Length"])).decode())
                        assert set(body) == {
                            "client_id",
                            "grant_type",
                            "redirect_uri",
                            "code",
                            "code_verifier",
                        }
                        assert body["client_id"] == [CLIENT] and body["code"] == [CODE]
                        assert body["grant_type"] == ["authorization_code"]
                        assert body["redirect_uri"] == [outer.client.redirect_uri]
                        assert (
                            setup._b64(sha256(body["code_verifier"][0].encode()).digest())
                            == outer.auth["code_challenge"][0]
                        )
                        self.send_json(outer.token_reply)
                        return
                    assert self.headers.get("Authorization") == "Bearer " + TOKEN
                    assert (
                        self.headers.get("Cookie") is None
                        and self.headers.get("Accept-Encoding") == "identity"
                    )
                    assert parsed.path in (TOKEN_PATH, GRAPH_PATH) and outer.pending
                    body = None
                    if self.command == "POST":
                        assert self.headers.get("Content-Type", "").startswith("application/json")
                        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                        assert body["query"] in (setup.IDENTITY_QUERY, p.PROJECT_QUERY)
                    method, path, expected, value, status, headers, hook = outer.pending.pop(0)
                    assert (self.command, parsed.path, body) == (method, path, expected)
                    if hook:
                        hook()
                    self.send_json(value, status, headers)
                except (AssertionError, KeyError, ValueError, TypeError):
                    outer.failed = True
                    self.send_json({}, 500)

            do_GET = dispatch
            do_POST = dispatch

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        if self.server.server_port == port:
            self.server.server_close()
            raise RuntimeError("fixture port collision")
        self.thread = threading.Thread(
            target=self.server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True
        )
        self.thread.start()

    def launch(self, url):
        parsed = urlsplit(url)
        assert parsed.scheme + "://" + parsed.netloc + parsed.path == setup.AUTHORIZE
        query = parse_qs(parsed.query)
        assert set(query) == {
            "client_id",
            "response_type",
            "redirect_uri",
            "scope",
            "state",
            "code_challenge",
            "code_challenge_method",
        }
        assert query["client_id"] == [CLIENT] and query["redirect_uri"] == [self.client.redirect_uri]
        assert query["response_type"] == ["code"] and query["code_challenge_method"] == ["S256"]
        assert set(query["scope"][0].split()) == p.SCOPES
        self.auth = query

        def simulate():
            try:
                with requests.Session() as http:
                    http.trust_env = False
                    args = {"state": query["state"][0], "code": CODE}

                    def hit(values, host=None, path=None):
                        request = (path or self.client.redirect_uri) + "?" + urlencode(values)
                        reply = http.get(request, headers={"Host": host or self.client.host}, timeout=3)
                        self.callback_status.append(reply.status_code)
                        assert "no-store" in reply.headers["Cache-Control"]
                        assert CODE not in reply.text and query["state"][0] not in reply.text

                    if self.mode == "bad-then-ok":
                        hit(args | {"state": "wrong"})
                        hit([("state", args["state"]), ("state", args["state"]), ("code", CODE)])
                        hit(args, host="example.test")
                        hit(args, path=self.client.redirect_uri.replace(setup.CALLBACK_PATH, "/wrong"))
                    if self.mode == "denied":
                        hit(
                            {
                                "state": args["state"],
                                "error": "access_denied",
                                "error_description": "private fixture error",
                            }
                        )
                    else:
                        hit(args)
            except Exception:
                self.failed = True

        self.callback_thread = threading.Thread(target=simulate, daemon=True)
        self.callback_thread.start()
        return True

    def close(self):
        if self.callback_thread:
            self.callback_thread.join(4)
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(2)


class GitLabSetupTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory(prefix="vance-gitlab-setup-fixture-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.store = Journal(self.root)
        self.now = time.time()
        self.store.now = self.now
        self.monotonic_offset = 0
        self.host = True
        self.policy = True
        self.manager = GitLabConnectionStore(
            self.root / "gitlab",
            Fernet.generate_key(),
            current_epoch=lambda owner: self.store.read_admission_epoch(p.NAMESPACE, owner),
            on_change=self.store.change,
            clock=self.store.clock,
        )

    @contextmanager
    def fixture(self, **kwargs):
        fixture = OAuthFixture(self.now, **kwargs)
        try:
            yield fixture
            self.assertFalse(fixture.failed)
            self.assertEqual(fixture.pending, [])
            self.assertTrue(
                all(path in {setup.TOKEN_FIXTURE_PATH, TOKEN_PATH, GRAPH_PATH} for _, path in fixture.calls)
            )
        finally:
            fixture.close()

    def config(self, **changes):
        return {
            "gitlab": {
                "enabled": True,
                "client_kind": "user-owned-public-pkce",
                "metadata_retention": "transient-only",
                "client_id": CLIENT,
                "expected_subject": SUBJECT,
                "operations": list(p.CAPABILITIES),
                "encryption_key_env": KEY_REF,
            }
            | changes
        }

    def pending(self, fixture, **changes):
        kwargs = {
            "config": self.config(),
            "projects": (p.ProjectBinding(PATH, PROJECT),),
            "fixture_port": fixture.server.server_port,
            "simulate_browser": fixture.launch,
            "fixture_only": True,
            "transient_host_ready": lambda: self.host,
            "policy_ready": lambda: self.policy,
            "clock": lambda: self.now,
            "monotonic": lambda: time.monotonic() + self.monotonic_offset,
        }
        return setup.GitLabFixtureSetup(
            self.store, self.manager, ACCOUNT, fixture.client, **(kwargs | changes)
        )

    def info(self, **changes):
        return response(
            "GET",
            TOKEN_PATH,
            None,
            token_value(**({"created_at": int(self.now), "expires_in": 3600} | changes)),
        )

    def identity(self, value=None):
        return response(
            "POST",
            GRAPH_PATH,
            {"query": setup.IDENTITY_QUERY, "variables": {}},
            {"data": {"currentUser": identity() if value is None else value}},
        )

    def identity_round(self, fixture, value=None):
        fixture.pending.extend([self.info(), self.identity(value), self.info()])

    def sign_in(self, fixture, pending):
        initial = pending.initial()
        self.assertTrue(initial["scope_can_read_more_than_admitted_metadata"])
        self.assertFalse(initial["setup_reads_issue_or_repository_content"])
        self.assertTrue(initial["refresh_tokens_not_retained_or_used"])
        self.assertEqual(fixture.calls, [])
        self.identity_round(fixture)
        account = pending.start(initial["digest"])
        self.assertEqual(account["subject"], SUBJECT)
        self.assertEqual(
            [path for _, path in fixture.calls],
            [setup.TOKEN_FIXTURE_PATH, TOKEN_PATH, GRAPH_PATH, TOKEN_PATH],
        )
        self.identity_round(fixture)
        self.assertTrue(pending.confirm_account(account["digest"])["account_confirmed"])

    def exact(self, fixture, node=None):
        self.identity_round(fixture)
        fixture.pending.extend([project(node), project(node)])
        self.identity_round(fixture)

    def complete(self, fixture, pending):
        self.sign_in(fixture, pending)
        self.exact(fixture)
        review = pending.prepare()
        self.assertEqual(review["projects"][0]["name"]["text"], PRIVATE_PROJECT)
        self.assertFalse(review["content_retrieved"])
        self.exact(fixture)
        return pending.confirm(review["digest"])

    def test_actual_pkce_three_explicit_reviews_and_no_live_provider(self):
        with self.fixture(mode="bad-then-ok") as fixture:
            with self.pending(fixture) as pending:
                result = self.complete(fixture, pending)
                self.assertEqual(fixture.callback_status, [400, 400, 400, 400, 200])
                self.assertIsNone(pending._candidate)
                self.assertIsNone(pending._review)
                with self.assertRaisesRegex(ProviderError, "closed"):
                    pending.confirm("replay")
        self.assertTrue(result["fixture_only"])
        self.assertFalse(result["live_provider_verified"])
        self.assertFalse(result["provider_metadata_persisted"])
        current = self.manager.load(ACCOUNT)
        self.assertEqual(
            (current.subject, current.client_id, current.projects),
            (SUBJECT, CLIENT, (p.ProjectBinding(PATH, PROJECT),)),
        )
        self.assertEqual(current.scopes, p.SCOPES)
        for private in (PRIVATE_PROJECT, REFRESH, TOKEN):
            self.assertNotIn(private, repr(result))
            self.assertNotIn(private.encode(), self.manager.path.read_bytes())
            self.assertNotIn(private.encode(), self.store.path.read_bytes())
        lock = RuntimeLock(self.root / "runtime/worker.lock")
        try:
            self.assertTrue(lock.claim())
        finally:
            lock.close()

    def test_fixture_gate_profile_and_no_real_secret(self):
        with self.fixture() as fixture:
            for changes, error in (
                ({"fixture_only": False}, "fixture-policy-required"),
                ({"transient_host_ready": lambda: False}, "fixture-policy-required"),
                ({"policy_ready": lambda: False}, "fixture-policy-required"),
                ({"config": self.config(client_secret="potential-real-secret")}, "fixture-profile-invalid"),
                ({"config": self.config(client_kind="power-up")}, "fixture-profile-invalid"),
                ({"config": self.config(metadata_retention="durable")}, "fixture-profile-invalid"),
                ({"config": self.config(access_token="never-read")}, "fixture-profile-invalid"),
            ):
                with self.assertRaisesRegex(ProviderError, error):
                    self.pending(fixture, **changes)
            for peer in (
                {"client_id": CLIENT},
                {"encryption_key_env": KEY_REF.lower()},
                {"client_secret_env": KEY_REF.lower()},
            ):
                with self.assertRaisesRegex(ProviderError, "fixture-profile-invalid"):
                    self.pending(fixture, config=self.config() | {"peer": peer})
            self.assertEqual(fixture.calls, [])
        with redirect_stderr(StringIO()) as output:
            self.assertEqual(setup.main(["--live", "--password", "not-a-real-secret"]), 1)
        self.assertIn("exact redirect", output.getvalue())
        self.assertNotIn("not-a-real-secret", output.getvalue())

    def test_denied_and_wrong_initial_no_exchange(self):
        with self.fixture() as fixture:
            with self.pending(fixture) as pending:
                pending.initial()
                with self.assertRaisesRegex(ProviderError, "review-changed-or-expired"):
                    pending.start("wrong")
            self.assertIsNone(fixture.auth)
            self.assertEqual(fixture.calls, [])
        with self.fixture(mode="denied") as fixture:
            with self.pending(fixture) as pending:
                initial = pending.initial()
                with self.assertRaisesRegex(ProviderError, "sign-in-denied"):
                    pending.start(initial["digest"])
            self.assertEqual(fixture.calls, [])
        self.assertIsNone(self.manager.load(ACCOUNT))

    def test_scope_refresh_expiry_and_nonfixture_token_refused_before_identity(self):
        for changes, code in (
            ({"scope": "read_api api"}, "scope-unverified"),
            ({"scope": "read_api read_api"}, "scope-unverified"),
            ({"scope": "read_user"}, "scope-unverified"),
            ({"refresh_token": "unexpected"}, "token-invalid"),
            ({"access_token": "potential-real-token"}, "token-invalid"),
            ({"expires_in": 7201}, "token-expiry-invalid"),
            ({"created_at": int(self.now) - 60}, "token-expiry-invalid"),
        ):
            with self.fixture(token_change=changes) as fixture:
                with self.pending(fixture) as pending:
                    initial = pending.initial()
                    with self.assertRaisesRegex(ProviderError, code):
                        pending.start(initial["digest"])
                self.assertEqual([path for _, path in fixture.calls], [setup.TOKEN_FIXTURE_PATH])
        self.assertIsNone(self.manager.load(ACCOUNT))

    def test_token_info_subject_scope_app_and_creation(self):
        for changes in (
            {"resource_owner_id": 9},
            {"scope": ["read_api", "api"]},
            {"application": {"uid": OTHER_CLIENT}},
            {"scopes": ["api"]},
            {"created_at": int(self.now) - 2},
        ):
            with self.fixture() as fixture:
                with self.pending(fixture) as pending:
                    initial = pending.initial()
                    fixture.pending.append(self.info(**changes))
                    with self.assertRaises(ProviderError):
                        pending.start(initial["digest"])
                    self.assertIsNone(pending._candidate)
        self.assertIsNone(self.manager.load(ACCOUNT))

    def test_human_account_confirmation_and_exact_project_membership(self):
        with self.fixture() as fixture:
            with self.pending(fixture) as pending:
                initial = pending.initial()
                fixture.pending.extend([self.info(), self.identity(identity(bot=True))])
                with self.assertRaisesRegex(ProviderError, "identity-mismatch"):
                    pending.start(initial["digest"])
        for result, error in (
            (project(metadata(id=OTHER_PROJECT)), "membership-mismatch"),
            (project(metadata(fullPath=OTHER_PATH)), "membership-mismatch"),
            (project(metadata(archived=True)), "membership-mismatch"),
            (project(raw=graph_data(metadata(), project_page=True)), "membership-unverified"),
            (project(metadata(description="raw body rejected")), "response-invalid"),
        ):
            with self.fixture() as fixture:
                with self.pending(fixture) as pending:
                    self.sign_in(fixture, pending)
                    self.identity_round(fixture)
                    fixture.pending.append(result)
                    with self.assertRaisesRegex(ProviderError, error):
                        pending.prepare()
        self.assertIsNone(self.manager.load(ACCOUNT))

    def test_clipped_tail_changed_and_owner_policy_revoke_refuse(self):
        with self.fixture() as fixture:
            with self.pending(fixture) as pending:
                self.sign_in(fixture, pending)
                self.exact(fixture, node=metadata(name="x" * 600 + "A"))
                review = pending.prepare()
                self.exact(fixture, node=metadata(name="x" * 600 + "B"))
                with self.assertRaisesRegex(ProviderError, "selected-metadata-changed"):
                    pending.confirm(review["digest"])
        for change, code in (
            (
                lambda: setattr(self, "monotonic_offset", setup.REVIEW_SECONDS + 1),
                "review-changed-or-expired",
            ),
            (lambda: setattr(self, "policy", False), "fixture-policy-required"),
            (lambda: setattr(self.store, "owner", self.store.owner + 1), "owner-or-grant-changed"),
        ):
            self.policy = True
            self.monotonic_offset = 0
            with self.fixture() as fixture:
                with self.pending(fixture) as pending:
                    self.sign_in(fixture, pending)
                    self.exact(fixture)
                    review = pending.prepare()
                    change()
                    before = len(fixture.calls)
                    with self.assertRaisesRegex(ProviderError, code):
                        pending.confirm(review["digest"])
                    self.assertEqual(len(fixture.calls), before)
        self.assertIsNone(self.manager.load(ACCOUNT))

    def test_explicit_prior_replacement_and_worker_lock(self):
        with self.fixture() as fixture:
            lock = RuntimeLock(self.root / "runtime/worker.lock")
            try:
                self.assertTrue(lock.claim())
                with self.assertRaisesRegex(ProviderError, "owner-worker-active"):
                    self.pending(fixture)
            finally:
                lock.close()
            self.assertEqual(fixture.calls, [])
        with self.fixture() as fixture:
            with self.pending(fixture) as pending:
                self.complete(fixture, pending)
        prior = self.manager.load(ACCOUNT)
        with self.fixture() as fixture:
            with self.assertRaisesRegex(ProviderError, "explicit-replacement-required"):
                self.pending(fixture)
            with self.assertRaisesRegex(ProviderError, "prior-identity-mismatch"):
                self.pending(
                    fixture,
                    replace_existing=True,
                    config=self.config(expected_subject="gid://gitlab/User/9999"),
                )
            with self.assertRaisesRegex(ProviderError, "admission-invalid"):
                self.pending(
                    fixture,
                    replace_existing=True,
                    projects=(p.ProjectBinding(PATH, PROJECT), p.ProjectBinding(PATH, OTHER_PROJECT)),
                )
            self.assertEqual(fixture.calls, [])
        self.assertEqual(self.manager.load(ACCOUNT), prior)

    def test_fixture_temp_state_refuses_real_store_and_wrong_directory(self):
        with self.fixture() as fixture:
            original = self.store
            try:
                with TemporaryDirectory(prefix="vance-gitlab-setup-fixture-") as temp:
                    self.store = Store(Path(temp) / "pilot.sqlite3")
                    with self.assertRaisesRegex(ProviderError, "fixture-store-required"):
                        self.pending(fixture)
                with TemporaryDirectory(prefix="unrelated-test-state-") as temp:
                    self.store = Journal(Path(temp))
                    with self.assertRaisesRegex(ProviderError, "fixture-store-required"):
                        self.pending(fixture)
            finally:
                self.store = original
            self.assertEqual(fixture.calls, [])
        self.assertIsNone(self.manager.load(ACCOUNT))

    def test_policy_lost_mid_http_response_discards_review_and_grant(self):
        def revoke():
            self.policy = False

        with self.fixture() as fixture:
            with self.pending(fixture) as pending:
                self.sign_in(fixture, pending)
                self.identity_round(fixture)
                fixture.pending.append(project(hook=revoke))
                with self.assertRaisesRegex(ProviderError, "fixture-policy-required"):
                    pending.prepare()
                self.assertIsNone(pending._candidate)
                self.assertIsNone(pending._review)
        self.assertIsNone(self.manager.load(ACCOUNT))

    def test_exact_one_use_code_proof(self):
        with self.fixture() as fixture:
            binding = "a" * 64
            proof = setup._CodeProof(CODE, "V" * 64, fixture.client, binding, 10.0)
            with self.assertRaisesRegex(ProviderError, "code-binding-invalid"):
                proof.consume(fixture.client, "b" * 64, 1.0)
            self.assertEqual(proof.consume(fixture.client, binding, 1.0), (CODE, "V" * 64))
            with self.assertRaisesRegex(ProviderError, "code-binding-invalid"):
                proof.consume(fixture.client, binding, 1.0)

    def test_review_order_refresh_discard_and_sentinel_client(self):
        with self.fixture() as fixture:
            with self.assertRaisesRegex(ProviderError, "fixture-client-invalid"):
                setup.FixtureClient(OTHER_CLIENT, fixture.client.callback_port)
            sample = fixture.token_reply.copy()
            candidate = setup._token_candidate(sample, self.now, self.now)
            self.assertNotIn("refresh_token", sample)
            self.assertFalse(hasattr(candidate, "refresh_token"))
            self.assertNotIn(TOKEN, repr(candidate))
            self.assertNotIn(REFRESH, repr(candidate))
            with self.pending(fixture) as pending:
                initial = pending.initial()
                self.identity_round(fixture)
                pending.start(initial["digest"])
                before = list(fixture.calls)
                with self.assertRaisesRegex(ProviderError, "request-invalid"):
                    pending._request("project", selected=PATH)
                self.assertEqual(fixture.calls, before)
                self.assertIsNone(self.manager.load(ACCOUNT))

    @unittest.skipUnless(sys.platform == "win32" and shutil.which("pwsh"), "PowerShell required")
    def test_actual_power_shell_live_gate_ignores_args_and_configuration(self):
        from test_vance_notion_setup_launcher import _OS_ENV

        launcher = Path(__file__).resolve().parents[2] / "ops" / "vance-gitlab-setup.ps1"
        result = subprocess.run(
            [
                "pwsh",
                "-NoProfile",
                "-NonInteractive",
                "-File",
                str(launcher),
                "--live",
                "--password",
                "synthetic-must-not-echo",
            ],
            env={key: os.environ[key] for key in _OS_ENV if key in os.environ},
            cwd=self.root,
            capture_output=True,
            text=True,
            timeout=15,
        )
        self.assertEqual(result.returncode, 1)
        self.assertIn("exact redirect", result.stderr)
        self.assertNotIn("synthetic-must-not-echo", result.stdout + result.stderr)
        self.assertEqual(result.stdout, "")
