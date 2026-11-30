"""Actual disposable loopback OAuth callback, token, identity and exact private project proof."""

from contextlib import contextmanager
from hashlib import sha256
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import socket
import threading
import unittest
from urllib.parse import parse_qs, urlencode, urlsplit

import requests
from cryptography.fernet import Fernet

from imperium.pilot import todoist_provider as p, todoist_setup as setup
from imperium.pilot.todoist_connection import TodoistConnectionStore
from imperium.pilot.contracts import ProviderError
from imperium.pilot.store import Store
from test_pilot_todoist_workflow import SUBJECT, PROJECT, TOKEN, IDENTITY_PATH, PROJECT_PATH, TASKS_PATH, PRIVATE, PROJECT_NAME, task
from test_pilot_google_workspace_provider import ACCOUNT, NOW



CLIENT = "tdd_syntheticTodoistPublicClient"
CODE = "synthetic-authorization-code"
REFRESH = "synthetic-discarded-refresh-never-retained"
TARGETS = [PROJECT]
TOKEN_PATH = "/oauth/access_token"
KEY_REF = "VANCE_TODOIST_FIXTURE_ENCRYPTION_KEY"


def free_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def token_response(**changes):
    return {
        "access_token": TOKEN,
        "refresh_token": REFRESH,
        "token_type": "Bearer",
        "scope": setup.SCOPE,
        "expires_in": 3600,
    } | changes


def identity(**changes):
    return IDENTITY_PATH, {"id": SUBJECT} | changes


def project(**changes):
    return PROJECT_PATH, {"id": PROJECT, "creator_uid": SUBJECT, "role": "admin",
        "is_archived": False, "is_deleted": False, "is_frozen": False, "is_shared": False,
        "access": None, "parent_id": None, "name": PROJECT_NAME} | changes


def tasks(**changes):
    return TASKS_PATH, {"results": [task(**changes)], "next_cursor": None}


def proof(*, after=None):
    return [identity(), project(), tasks(), project(), identity() if after is None else after]



class AdmissionFixture:
    """Actual account Store and independently protected grant CAS."""
    def __init__(self, case):
        tmp = TemporaryDirectory()
        case.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)
        self.now = NOW
        self.store = Store(self.path / "pilot.sqlite3", clock=lambda: self.now)
        self.store.register(ACCOUNT, "+13125550101", "+13125550102", "123456", "America/Chicago", sms_provider="bandwidth")
        self.store.set_provisioned(ACCOUNT, verified=True)
        with self.store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id=?", (ACCOUNT,))
        self.manager = TodoistConnectionStore(
            self.path / "todoist", Fernet.generate_key(),
            current_epoch=lambda owner: self.store.read_admission_epoch(p.NAMESPACE, owner),
            on_change=self.store.apply_external_read_connection_change,
            clock=lambda: self.now,
        )

    def revoke(self):
        return self.manager.revoke(ACCOUNT, expected_revision=self.manager.revision(ACCOUNT),
            expected_epoch=self.store.read_admission_epoch(p.NAMESPACE, ACCOUNT))

    def change_owner(self):
        with self.store.db() as db:
            db.execute("UPDATE accounts SET epoch=epoch+1 WHERE id=?", (ACCOUNT,))


class OAuthPeer:
    def __init__(self, case, responses, *, token=None, mode="ok"):
        self.case = case
        self.client = setup.PublicClient(CLIENT, free_port())
        self.responses = list(responses)
        self.token = token_response() if token is None else token
        self.mode = mode
        self.calls = []
        self.callback_codes = []
        self.auth = None
        self.error = None
        self.browser = None
        self.fixture_browser = False
        peer = self

        class Server(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def _send(self, value):
                body = json.dumps(value, ensure_ascii=False).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_POST(self):
                try:
                    args = parse_qs(
                        self.rfile.read(int(self.headers["Content-Length"])).decode(), keep_blank_values=True
                    )
                    peer.calls.append(("POST", self.path))
                    assert (
                        self.path == TOKEN_PATH
                        and self.headers.get("Authorization") is None
                        and self.headers.get("Cookie") is None
                    )
                    assert self.headers.get("Content-Type") == "application/x-www-form-urlencoded"
                    assert set(args) == {
                        "grant_type",
                        "code",
                        "code_verifier",
                        "client_id",
                        "redirect_uri",
                    } and all(len(v) == 1 for v in args.values())
                    assert (
                        args["grant_type"] == ["authorization_code"]
                        and args["code"] == [CODE]
                        and args["client_id"] == [CLIENT]
                        and args["redirect_uri"] == [peer.client.redirect_uri]
                    )
                    assert (
                        setup._b64(sha256(args["code_verifier"][0].encode()).digest())
                        == peer.auth["code_challenge"][0]
                    )
                    self._send(peer.token)
                except BaseException as error:
                    peer.error = error
                    self.send_error(500)

            def do_GET(self):
                try:
                    parsed = urlsplit(self.path)
                    query = parse_qs(parsed.query)
                    if peer.fixture_browser and parsed.path == "/favicon.ico":
                        self.send_response(204)
                        self.end_headers()
                        return
                    if peer.fixture_browser and parsed.path == "/fixture-consent" and not query and peer.auth:
                        href = peer.client.redirect_uri + "?" + urlencode({"code": CODE, "state": peer.auth["state"][0]})
                        body = ("<!doctype html><html lang='en'><title>Disposable test consent</title>"
                                "<h1>Synthetic Todoist read-only consent</h1><p>No real account or provider.</p>"
                                f"<a id='fixture-approve' href='{escape(href, quote=True)}'>Authorize fixture</a></html>").encode()
                        self.send_response(200)
                        self.send_header("Content-Type", "text/html; charset=utf-8")
                        self.send_header("Content-Length", str(len(body)))
                        self.send_header("Cache-Control", "no-store")
                        self.send_header("Referrer-Policy", "no-referrer")
                        self.end_headers()
                        self.wfile.write(body)
                        return
                    peer.calls.append(("GET", parsed.path))
                    assert (
                        self.headers.get("Authorization") == "Bearer " + TOKEN
                        and self.headers.get("Cookie") is None
                        and self.headers.get("Accept-Encoding") == "identity"
                    )
                    expected, value = peer.responses.pop(0)
                    assert parsed.path == expected
                    assert query == (
                        {}
                        if parsed.path != TASKS_PATH
                        else {"project_id": [PROJECT], "limit": ["1"]}
                    )
                    self._send(value)
                except BaseException as error:
                    peer.error = error
                    self.send_error(500)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Server)
        self.server.daemon_threads = True
        self.thread = threading.Thread(
            target=lambda: self.server.serve_forever(poll_interval=0.01), daemon=True
        )
        self.thread.start()

    def validate_authorization(self, url):
        parsed = urlsplit(url)
        self.auth = parse_qs(parsed.query)
        self.case.assertEqual(
            (parsed.scheme, parsed.netloc, parsed.path), ("https", "app.todoist.com", "/oauth/authorize")
        )
        self.case.assertEqual(
            set(self.auth),
            {
                "client_id",
                "redirect_uri",
                "response_type",
                "scope",
                "access_level",
                "state",
                "code_challenge",
                "code_challenge_method",
            },
        )
        for k, v in {
            "client_id": CLIENT,
            "redirect_uri": self.client.redirect_uri,
            "response_type": "code",
            "scope": setup.SCOPE,
            "access_level": "read_only",
            "code_challenge_method": "S256",
        }.items():
            self.case.assertEqual(self.auth[k], [v])

    def launch(self, url):
        self.validate_authorization(url)

        def browser():
            try:
                params = {
                    "state": self.auth["state"][0],
                    "code": CODE,
                }
                with requests.Session() as r:
                    r.trust_env = False
                    for wrong in ({"state": "wrong"}, {"code_challenge": "unexpected"}, {"code": ""}):
                        q = r.get(self.client.redirect_uri + "?" + urlencode(params | wrong), timeout=3)
                        self.callback_codes.append(q.status_code)
                    q = r.get(self.client.redirect_uri.replace(setup.CALLBACK_PATH, "/wrong-path") + "?" + urlencode(params), timeout=3)
                    self.callback_codes.append(q.status_code)
                    q = r.get(self.client.redirect_uri + "?" + urlencode(params), headers={"Host": "wrong-host.invalid"}, timeout=3)
                    self.callback_codes.append(q.status_code)
                    q = r.get(self.client.redirect_uri + "?" + urlencode(params) + "&state=duplicate", timeout=3)
                    self.callback_codes.append(q.status_code)
                    if self.mode == "deny":
                        params = {
                            "state": params["state"],
                            "error": "access_denied",
                            "error_description": "synthetic detail",
                        }
                    q = r.get(self.client.redirect_uri + "?" + urlencode(params), timeout=3)
                    self.callback_codes.append(q.status_code)
                    self.case.assertNotIn(CODE, q.text)
                    self.case.assertNotIn(REFRESH, q.text)
                    self.case.assertEqual(q.headers.get("Cache-Control"), "no-store")
            except BaseException as error:
                self.error = error

        self.browser = threading.Thread(target=browser, daemon=True)
        self.browser.start()
        return True

    @contextmanager
    def session(self):
        peer = self

        class Local(requests.Session):
            def request(self, method, url, **kwargs):
                parsed = urlsplit(url)
                assert (method, parsed.scheme, parsed.netloc, parsed.path) in {
                    ("POST", "https", "api.todoist.com", TOKEN_PATH),
                    ("GET", "https", "api.todoist.com", IDENTITY_PATH),
                    ("GET", "https", "api.todoist.com", PROJECT_PATH),
                    ("GET", "https", "api.todoist.com", TASKS_PATH),
                }
                assert (
                    not parsed.query
                    and not parsed.fragment
                    and not self.trust_env
                    and self.verify
                    and kwargs["allow_redirects"] is False
                    and kwargs["stream"] is True
                )
                return super().request(
                    method, f"http://127.0.0.1:{peer.server.server_port}" + parsed.path, **kwargs
                )

        try:
            with Local() as session:
                yield session
        finally:
            self.server.shutdown()
            self.server.server_close()
            self.thread.join(2)
            if self.browser:
                self.browser.join(3)
                self.case.assertFalse(self.browser.is_alive())
            self.case.assertFalse(self.thread.is_alive())
            self.case.assertIsNone(self.error)
            self.case.assertEqual(self.responses, [])


class TodoistSetupTests(unittest.TestCase):
    def setUp(self):
        self.f = AdmissionFixture(self)

    @contextmanager
    def pending(self, responses, *, token=None, mode="ok", expected=SUBJECT, replace_existing=False):
        peer = OAuthPeer(self, responses, token=token, mode=mode)
        with (
            peer.session() as session,
            setup.TodoistSetup(
                self.f.store,
                self.f.manager,
                ACCOUNT,
                peer.client,
                launch_browser=peer.launch,
                expected_subject=expected,
                replace_existing=replace_existing,
                session=session,
                clock=lambda: self.f.now,
            ) as pending,
        ):
            yield pending, peer

    def account(self, pending):
        review = pending.start(owner_authorized=True)
        self.assertEqual(review["subject"], SUBJECT)
        self.assertNotIn(TOKEN, json.dumps(review))
        self.assertNotIn(REFRESH, json.dumps(review))
        pending.confirm_account(review["digest"])
        return review

    def test_full_real_callback_exchange_exact_no_pre_review_tasks_and_protected_publish(self):
        with self.pending([identity(), *proof()], expected=SUBJECT) as (pending, peer):
            with self.assertRaisesRegex(ProviderError, "explicit-consent-required"):
                pending.start(owner_authorized=False)
            self.assertEqual(peer.calls, [])
            self.account(pending)
            self.assertEqual(peer.calls, [("POST", TOKEN_PATH), ("GET", IDENTITY_PATH)])
            review = pending.prepare(TARGETS)
            self.assertEqual(review["targets"], TARGETS)
            self.assertEqual(review["proof_tasks_per_project"], 1)
            self.assertNotIn(PRIVATE, json.dumps(review))
            self.assertIsNone(self.f.manager.load(ACCOUNT))
            self.assertEqual(peer.calls, [("POST", TOKEN_PATH), ("GET", IDENTITY_PATH)])
            result = pending.confirm(review["digest"])
            self.assertEqual(
                result,
                {"connected": True, "revision": 1, "admitted_targets": 1, "proof_task_metadata_retained": False},
            )
            self.assertEqual(
                peer.calls,
                [
                    ("POST", TOKEN_PATH),
                    ("GET", IDENTITY_PATH),
                    ("GET", IDENTITY_PATH),
                    ("GET", PROJECT_PATH),
                    ("GET", TASKS_PATH),
                    ("GET", PROJECT_PATH),
                    ("GET", IDENTITY_PATH),
                ],
            )
            self.assertEqual(peer.callback_codes, [400, 400, 400, 400, 400, 400, 200])
            grant = self.f.manager.load(ACCOUNT)
            self.assertEqual(grant.subject, SUBJECT)
            self.assertEqual(grant.access_token, TOKEN)
            self.assertEqual(grant.expires_at, NOW + 3600)
            for literal in (TOKEN, REFRESH, PRIVATE, SUBJECT, PROJECT, PROJECT_NAME):
                self.assertNotIn(literal.encode(), self.f.manager.path.read_bytes())
            self.assertIsNone(pending._candidate)
            with self.assertRaises(ProviderError):
                pending.confirm(review["digest"])
            self.f.revoke()
            self.assertIsNone(self.f.manager.load(ACCOUNT))

    def test_wrong_review_and_changed_owner_no_page(self):
        with self.pending([identity()]) as (pending, peer):
            self.account(pending)
            review = pending.prepare(TARGETS)
            with self.assertRaisesRegex(ProviderError, "review-changed-or-expired"):
                pending.confirm("f" * 64)
            self.assertEqual(len(peer.calls), 2)
            self.assertIsNone(self.f.manager.load(ACCOUNT))
            with self.assertRaises(ProviderError):
                pending.confirm(review["digest"])
        with self.pending([identity()]) as (pending, peer):
            self.account(pending)
            review = pending.prepare(TARGETS)
            self.f.change_owner()
            with self.assertRaisesRegex(ProviderError, "owner-or-grant-changed"):
                pending.confirm(review["digest"])
            self.assertEqual(len(peer.calls), 2)
            self.assertIsNone(self.f.manager.load(ACCOUNT))

    def test_revoke_during_review_fences_unpublished_candidate(self):
        with self.pending([identity()]) as (pending, peer):
            self.account(pending)
            review = pending.prepare(TARGETS)
            self.f.revoke()
            with self.assertRaisesRegex(ProviderError, "owner-or-grant-changed"):
                pending.confirm(review["digest"])
            self.assertEqual(len(peer.calls), 2)
            self.assertIsNone(self.f.manager.load(ACCOUNT))
            self.assertIsNone(pending._candidate)

    def test_only_exact_finite_public_token_response_accepted(self):
        for raw in (token_response(expires_in=315360000), token_response(scope="data:read user:read"),
                    token_response(expires_in=True), token_response(token_type="Basic"),
                    {k:v for k,v in token_response().items() if k != "refresh_token"}):
            with self.assertRaisesRegex(ProviderError, "token-invalid"):
                setup._parse_token(raw, NOW, NOW)
        with self.assertRaisesRegex(ProviderError, "token-expired"):
            setup._parse_token(token_response(expires_in=2), NOW, NOW + 2)

    def test_wrong_token_scope_identity_or_denied_callback_fail_closed(self):
        with self.pending([], token=token_response(scope="data:read data:read_write")) as (
            pending,
            peer,
        ):
            with self.assertRaisesRegex(ProviderError, "token-invalid"):
                pending.start(owner_authorized=True)
            self.assertEqual(len(peer.calls), 1)
        with self.pending([identity(id="WrongSubject")], expected=SUBJECT) as (pending, peer):
            with self.assertRaisesRegex(ProviderError, "identity-mismatch"):
                pending.start(owner_authorized=True)
            self.assertEqual(len(peer.calls), 2)
        with self.pending([], mode="deny") as (pending, peer):
            with self.assertRaisesRegex(ProviderError, "sign-in-denied"):
                pending.start(owner_authorized=True)
            self.assertEqual(peer.calls, [])
        self.assertIsNone(self.f.manager.load(ACCOUNT))

    def test_wrong_project_and_late_wrong_identity_no_grant(self):
        with self.pending([identity(), identity(), project(is_shared=True)]) as (pending, peer):
            self.account(pending)
            review = pending.prepare(TARGETS)
            with self.assertRaisesRegex(ProviderError, "todoist-project-not-private"):
                pending.confirm(review["digest"])
            self.assertEqual(len(peer.calls), 4)
        with self.pending([identity(), *proof(after=identity(id="WrongSubject"))]) as (pending, peer):
            self.account(pending)
            review = pending.prepare(TARGETS)
            with self.assertRaisesRegex(ProviderError, "identity-mismatch"):
                pending.confirm(review["digest"])
            self.assertEqual(len(peer.calls), 7)
        self.assertIsNone(self.f.manager.load(ACCOUNT))

    def test_closed_config_key_client_peers_and_code_one_use(self):
        client = setup.PublicClient(CLIENT, 8796)
        profile = {
            "enabled": True,
            "operations": [p.TASKS_LIST],
            "metadata_retention": p.RETENTION,
            "oauth_local_test": True,
            "client_id": CLIENT,
            "callback_port": 8796,
            "expected_subject": SUBJECT,
            "encryption_key_env": KEY_REF,
        }
        self.assertEqual(
            setup.validate_runtime_profile({"todoist": profile}, client),
            {"key_ref": KEY_REF, "expected_subject": SUBJECT},
        )
        for config in (
            {"todoist": profile | {"client_secret": "not-allowed"}},
            {"todoist": profile | {"operations": ["write"]}},
            {"todoist": profile | {"metadata_retention": "durable"}},
            {"todoist": profile | {"oauth_local_test": False}},
            {"todoist": profile, "peer": {"client_id": CLIENT}},
            {"todoist": profile, "peer": {"key_env": KEY_REF}},
        ):
            with self.assertRaises(ProviderError):
                setup.validate_runtime_profile(config, client)
        proof = setup._CodeProof(CODE, "verifier", client, "a" * 64, 200)
        with self.assertRaises(ProviderError):
            proof.consume(client, "b" * 64, lambda: 100)
        self.assertEqual(proof.consume(client, "a" * 64, lambda: 100), (CODE, "verifier"))
        with self.assertRaises(ProviderError):
            proof.consume(client, "a" * 64, lambda: 100)


if __name__ == "__main__":
    unittest.main()
