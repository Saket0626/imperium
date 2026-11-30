"""Actual disposable loopback OAuth callback, token, identity and exact private project proof."""

from contextlib import contextmanager
from base64 import b64encode
from hashlib import sha256
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import os
import socket
import threading
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlencode, urlsplit

import requests
from cryptography.fernet import Fernet

from imperium.pilot import calendly_provider as p, calendly_setup as setup
from imperium.pilot.calendly_connection import CalendlyConnectionStore
from imperium.pilot.contracts import ProviderError
from imperium.pilot.store import Store
from test_pilot_calendly_workflow import SUBJECT, ORG, CLIENT, SECRET, EVENT, TOKEN, IDENTITY_PATH as INTROSPECT_PATH, USER_PATH as IDENTITY_PATH, EVENT_PATH, PRIVATE, NOTE, LOCATION, PROFILE_NAME, identity as introspection, user, metadata
from test_pilot_google_workspace_provider import ACCOUNT, NOW

CODE = "synthetic-authorization-code"
REFRESH = "synthetic-discarded-refresh-never-retained"
TARGETS = [EVENT]
TOKEN_PATH = "/oauth/token"
KEY_REF = "VANCE_CALENDLY_FIXTURE_ENCRYPTION_KEY"
SECRET_REF = "VANCE_CALENDLY_FIXTURE_CLIENT_SECRET"


def free_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def token_response(**changes):
    return {"access_token": TOKEN, "refresh_token": REFRESH, "token_type": "Bearer",
            "scope": setup.SCOPE, "expires_in": 1800, "created_at": int(NOW),
            "owner": p.API+"/users/"+SUBJECT, "organization": p.API+"/organizations/"+ORG} | changes


def inspect(**changes):
    return introspection(NOW, **changes)[:2]


def identity(**changes):
    return user(**changes)[:2]


def event(**changes):
    return metadata(**changes)[:2]


def start_proof():
    return [inspect(), identity()]


def proof(*, after=None):
    return [inspect(), identity(), event(), inspect(), identity() if after is None else after]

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
        self.manager = CalendlyConnectionStore(
            self.path / "calendly", Fernet.generate_key(),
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
        self.client = setup.SandboxClient(CLIENT, free_port())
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
                    assert self.headers.get("Cookie") is None
                    assert self.headers.get("Content-Type") == "application/x-www-form-urlencoded"
                    if self.path == TOKEN_PATH:
                        assert self.headers.get("Authorization") == "Basic " + b64encode((CLIENT+":"+SECRET).encode()).decode()
                        assert set(args) == {"grant_type", "code", "code_verifier", "client_id", "redirect_uri"}
                        assert args["grant_type"] == ["authorization_code"] and args["code"] == [CODE]
                        assert args["client_id"] == [CLIENT] and args["redirect_uri"] == [peer.client.redirect_uri]
                        assert setup._b64(sha256(args["code_verifier"][0].encode()).digest()) == peer.auth["code_challenge"][0]
                        self._send(peer.token)
                    else:
                        assert self.path == INTROSPECT_PATH and self.headers.get("Authorization") is None
                        assert args == {"client_id":[CLIENT], "client_secret":[SECRET], "token":[TOKEN]}
                        expected, value = peer.responses.pop(0)
                        assert expected == INTROSPECT_PATH
                        self._send(value)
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
                                "<h1>Synthetic Calendly read-only consent</h1><p>No real account or provider.</p>"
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
                    assert query == {}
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
            (parsed.scheme, parsed.netloc, parsed.path), ("https", "auth.calendly.com", "/oauth/authorize")
        )
        self.case.assertEqual(
            set(self.auth),
            {
                "client_id",
                "redirect_uri",
                "response_type",
                "scope",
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
                    ("POST", "https", "auth.calendly.com", TOKEN_PATH),
                    ("POST", "https", "auth.calendly.com", INTROSPECT_PATH),
                    ("GET", "https", "api.calendly.com", IDENTITY_PATH),
                    ("GET", "https", "api.calendly.com", EVENT_PATH),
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


class CalendlySetupTests(unittest.TestCase):
    def setUp(self):
        self.f = AdmissionFixture(self)

    @contextmanager
    def pending(self, responses, *, token=None, mode="ok", expected=SUBJECT, replace_existing=False):
        peer = OAuthPeer(self, responses, token=token, mode=mode)
        with (
            peer.session() as session,
            setup.CalendlySetup(
                self.f.store,
                self.f.manager,
                ACCOUNT,
                peer.client,
                launch_browser=peer.launch,
                client_secret=SECRET,
                expected_subject=expected,
                expected_organization_id=ORG,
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
        with self.pending([*start_proof(), *proof()], expected=SUBJECT) as (pending, peer):
            with self.assertRaisesRegex(ProviderError, "explicit-consent-required"):
                pending.start(owner_authorized=False)
            self.assertEqual(peer.calls, [])
            self.account(pending)
            self.assertEqual(peer.calls, [("POST", TOKEN_PATH), ("POST", INTROSPECT_PATH), ("GET", IDENTITY_PATH)])
            review = pending.prepare(TARGETS)
            self.assertEqual(review["targets"], TARGETS)
            self.assertEqual(review["proof_gets_per_event_type"], 1)
            self.assertNotIn(PRIVATE, json.dumps(review))
            self.assertIsNone(self.f.manager.load(ACCOUNT))
            self.assertEqual(peer.calls, [("POST", TOKEN_PATH), ("POST", INTROSPECT_PATH), ("GET", IDENTITY_PATH)])
            result = pending.confirm(review["digest"])
            self.assertEqual(
                result,
                {"connected": True, "revision": 1, "admitted_targets": 1, "proof_event_metadata_retained": False},
            )
            self.assertEqual(
                peer.calls,
                [("POST", TOKEN_PATH), ("POST", INTROSPECT_PATH), ("GET", IDENTITY_PATH),
                 ("POST", INTROSPECT_PATH), ("GET", IDENTITY_PATH), ("GET", EVENT_PATH),
                 ("POST", INTROSPECT_PATH), ("GET", IDENTITY_PATH)
                ],
            )
            self.assertEqual(peer.callback_codes, [400, 400, 400, 400, 400, 400, 200])
            grant = self.f.manager.load(ACCOUNT)
            self.assertEqual(grant.subject, SUBJECT)
            self.assertEqual(grant.access_token, TOKEN)
            self.assertEqual(grant.expires_at, NOW + 1800)
            for literal in (TOKEN, REFRESH, PRIVATE, SUBJECT, EVENT, NOTE, LOCATION, PROFILE_NAME, SECRET, ORG):
                self.assertNotIn(literal.encode(), self.f.manager.path.read_bytes())
            self.assertIsNone(pending._candidate)
            with self.assertRaises(ProviderError):
                pending.confirm(review["digest"])
            self.f.revoke()
            self.assertIsNone(self.f.manager.load(ACCOUNT))
            self.assertEqual(self.f.manager._row(ACCOUNT)[2:], ("revoked", None))

    def test_wrong_review_and_changed_owner_no_page(self):
        with self.pending(start_proof()) as (pending, peer):
            self.account(pending)
            review = pending.prepare(TARGETS)
            with self.assertRaisesRegex(ProviderError, "review-changed-or-expired"):
                pending.confirm("f" * 64)
            self.assertEqual(len(peer.calls), 3)
            self.assertIsNone(self.f.manager.load(ACCOUNT))
            with self.assertRaises(ProviderError):
                pending.confirm(review["digest"])
        with self.pending(start_proof()) as (pending, peer):
            self.account(pending)
            review = pending.prepare(TARGETS)
            self.f.change_owner()
            with self.assertRaisesRegex(ProviderError, "owner-or-grant-changed"):
                pending.confirm(review["digest"])
            self.assertEqual(len(peer.calls), 3)
            self.assertIsNone(self.f.manager.load(ACCOUNT))

    def test_revoke_during_review_fences_unpublished_candidate(self):
        with self.pending(start_proof()) as (pending, peer):
            self.account(pending)
            review = pending.prepare(TARGETS)
            self.f.revoke()
            with self.assertRaisesRegex(ProviderError, "owner-or-grant-changed"):
                pending.confirm(review["digest"])
            self.assertEqual(len(peer.calls), 3)
            self.assertIsNone(self.f.manager.load(ACCOUNT))
            self.assertIsNone(pending._candidate)

    def test_only_exact_finite_confidential_token_response_accepted(self):
        for raw in (token_response(expires_in=315360000), token_response(scope="default"),
                    token_response(scope=setup.SCOPE+" availability:read"), token_response(expires_in=True),
                    token_response(token_type="Basic"), token_response(owner="wrong"),
                    token_response(organization="wrong"), token_response(created_at=int(NOW)-100),
                    {k:v for k,v in token_response().items() if k != "refresh_token"}):
            with self.assertRaisesRegex(ProviderError, "token-invalid"):
                setup._parse_token(raw, NOW, NOW, SUBJECT, ORG)
        with self.assertRaisesRegex(ProviderError, "token-expired"):
            setup._parse_token(token_response(expires_in=2), NOW, NOW + 2, SUBJECT, ORG)

    def test_wrong_token_scope_identity_or_denied_callback_fail_closed(self):
        with self.pending([], token=token_response(scope="default")) as (pending, peer):
            with self.assertRaisesRegex(ProviderError, "token-invalid"):
                pending.start(owner_authorized=True)
            self.assertEqual(len(peer.calls), 1)
        with self.pending([inspect(scope="default")]) as (pending, peer):
            with self.assertRaisesRegex(ProviderError, "identity-scope-or-expiry-mismatch"):
                pending.start(owner_authorized=True)
            self.assertEqual(len(peer.calls), 2)
        with self.pending([inspect(), identity(uri="wrong")]) as (pending, peer):
            with self.assertRaisesRegex(ProviderError, "identity-mismatch"):
                pending.start(owner_authorized=True)
            self.assertEqual(len(peer.calls), 3)
        with self.pending([], mode="deny") as (pending, peer):
            with self.assertRaisesRegex(ProviderError, "sign-in-denied"):
                pending.start(owner_authorized=True)
            self.assertEqual(peer.calls, [])
        self.assertIsNone(self.f.manager.load(ACCOUNT))

    def test_wrong_event_and_late_wrong_identity_no_grant(self):
        with self.pending([*start_proof(), inspect(), identity(), event(kind="group")]) as (pending, peer):
            self.account(pending)
            review = pending.prepare(TARGETS)
            with self.assertRaisesRegex(ProviderError, "event-type-or-owner-mismatch"):
                pending.confirm(review["digest"])
            self.assertEqual(len(peer.calls), 6)
        with self.pending([*start_proof(), *proof(after=identity(uri="wrong"))]) as (pending, peer):
            self.account(pending)
            review = pending.prepare(TARGETS)
            with self.assertRaisesRegex(ProviderError, "identity-mismatch"):
                pending.confirm(review["digest"])
            self.assertEqual(len(peer.calls), 8)
        self.assertIsNone(self.f.manager.load(ACCOUNT))

    def test_private_cli_cancel_has_no_browser_and_does_not_forward_protected_environment(self):
        client = setup.SandboxClient(CLIENT, 8797)
        path = self.f.path / "owner.json"
        profile = {"enabled": True, "operations": [p.EVENT_TYPE_GET], "metadata_retention": p.RETENTION,
                   "oauth_local_test": True, "oauth_environment": "sandbox", "account_context": "scoped-oauth",
                   "client_id": CLIENT, "callback_port": 8797, "registered_redirect_uri": client.redirect_uri,
                   "expected_subject": SUBJECT, "expected_organization_id": ORG,
                   "encryption_key_env": KEY_REF, "oauth_client_secret_env": SECRET_REF}
        path.write_text(json.dumps({"version": 1, "state_directory": str(self.f.path), "calendly": profile}),
                        encoding="utf-8")
        def cancel(_):
            self.assertNotIn(KEY_REF, os.environ)
            self.assertNotIn(SECRET_REF, os.environ)
            return ""
        with patch.dict(os.environ, {KEY_REF: Fernet.generate_key().decode(), SECRET_REF: SECRET}):
            with patch("requests.Session.send", side_effect=AssertionError("unexpected network")) as outbound:
                result = setup.interactive_setup(path, ACCOUNT, client, replace_existing=False, read=cancel,
                    write=lambda _: None, tty=True, launch_browser=lambda _: self.fail("unexpected browser"))
                self.assertEqual(result, {"connected": False, "cancelled": True})
                outbound.assert_not_called()

    def test_closed_config_key_client_peers_and_code_one_use(self):
        client = setup.SandboxClient(CLIENT, 8797)
        profile = {
            "enabled": True,
            "operations": [p.EVENT_TYPE_GET],
            "metadata_retention": p.RETENTION,
            "oauth_local_test": True,
            "client_id": CLIENT,
            "callback_port": 8797,
            "expected_subject": SUBJECT,
            "expected_organization_id": ORG,
            "account_context": "scoped-oauth",
            "oauth_environment": "sandbox",
            "registered_redirect_uri": client.redirect_uri,
            "oauth_client_secret_env": SECRET_REF,
            "encryption_key_env": KEY_REF,
        }
        self.assertEqual(
            setup.validate_runtime_profile({"calendly": profile}, client),
            {"key_ref": KEY_REF, "secret_ref": SECRET_REF, "expected_subject": SUBJECT, "expected_organization_id": ORG},
        )
        for config in (
            {"calendly": profile | {"client_secret": "not-allowed"}},
            {"calendly": profile | {"operations": ["write"]}},
            {"calendly": profile | {"metadata_retention": "durable"}},
            {"calendly": profile | {"oauth_local_test": False}},
            {"calendly": profile | {"oauth_environment": "production"}},
            {"calendly": profile | {"registered_redirect_uri": "https://evil.invalid"}},
            {"calendly": profile, "peer": {"secret_env": SECRET_REF}},
            {"calendly": profile, "peer": {"client_id": CLIENT}},
            {"calendly": profile, "peer": {"key_env": KEY_REF}},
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
