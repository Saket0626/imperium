"""Actual disposable loopback OAuth callback, token, identity and exact table proof."""

from contextlib import contextmanager
from hashlib import sha256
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

from imperium.pilot import airtable_provider as p, airtable_setup as setup
from imperium.pilot.airtable_connection import AirtableConnectionStore
from imperium.pilot.contracts import ProviderError
from imperium.pilot.store import Store
from test_pilot_airtable_provider import (
    ACCOUNT,
    SUBJECT,
    BASE,
    TABLE,
    FIELDS,
    TOKEN,
    NOW,
    PATH,
    IDENTITY_PATH,
    row,
    PRIVATE,
)


CLIENT = "syntheticAirtablePublicClient"
CODE = "synthetic-authorization-code"
REFRESH = "synthetic-discarded-refresh-never-retained"
TARGETS = [{"base_id": BASE, "table_id": TABLE, "field_ids": FIELDS}]
TOKEN_PATH = "/oauth2/v1/token"
KEY_REF = "VANCE_AIRTABLE_FIXTURE_ENCRYPTION_KEY"


def free_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def token_response(**changes):
    return {
        "access_token": TOKEN,
        "refresh_token": REFRESH,
        "token_type": "Bearer ",
        "scope": setup.SCOPE,
        "expires_in": 3600,
        "refresh_expires_in": 60 * 86400,
    } | changes


def identity(**changes):
    return IDENTITY_PATH, {"id": SUBJECT, "scopes": [setup.SCOPE]} | changes


def table(fields=None):
    return PATH, {"records": [row(fields)]}


class AdmissionFixture:
    """Genuine account SQLite, isolated central namespace seam until registry integration."""

    def __init__(self, case):
        self.case = case
        tmp = TemporaryDirectory()
        case.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)
        self.now = NOW
        self.store = Store(self.path / "pilot.sqlite3", clock=lambda: self.now)
        self.store.register(
            ACCOUNT, "+13125550101", "+13125550102", "123456", "America/Chicago", sms_provider="bandwidth"
        )
        self.store.set_provisioned(ACCOUNT, verified=True)
        with self.store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id=?", (ACCOUNT,))
        self.epoch = 0
        self.revision = 0
        self.manager = AirtableConnectionStore(
            self.path / "airtable",
            Fernet.generate_key(),
            current_epoch=lambda owner: self.epoch if owner == ACCOUNT else None,
            on_change=self.change,
            clock=lambda: self.now,
        )

    def account(self, owner):
        return self.store.account(owner)

    def read_admission_epoch(self, namespace, owner):
        return self.epoch if (namespace, owner) == (p.NAMESPACE, ACCOUNT) else None

    def read_connection_current(self, namespace, owner, revision, epoch):
        return (namespace, owner, revision, epoch) == (p.NAMESPACE, ACCOUNT, self.revision, self.epoch)

    def change(self, namespace, owner, prior, revision, event):
        if (namespace, owner, prior) != (p.NAMESPACE, ACCOUNT, self.epoch):
            return None
        self.epoch += 1
        self.revision = revision
        return self.epoch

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
                        if parsed.path == IDENTITY_PATH
                        else {"fields[]": FIELDS, "returnFieldsByFieldId": ["true"], "pageSize": ["1"]}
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

    def launch(self, url):
        parsed = urlsplit(url)
        self.auth = parse_qs(parsed.query)
        self.case.assertEqual(
            (parsed.scheme, parsed.netloc, parsed.path), ("https", "airtable.com", "/oauth2/v1/authorize")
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

        def browser():
            try:
                params = {
                    "state": self.auth["state"][0],
                    "code": CODE,
                    "code_challenge": self.auth["code_challenge"][0],
                    "code_challenge_method": "S256",
                }
                with requests.Session() as r:
                    r.trust_env = False
                    for wrong in (
                        {"state": "wrong"},
                        {"code_challenge": "wrong"},
                        {"code_challenge_method": "plain"},
                    ):
                        q = r.get(self.client.redirect_uri + "?" + urlencode(params | wrong), timeout=3)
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
                    ("POST", "https", "airtable.com", TOKEN_PATH),
                    ("GET", "https", "api.airtable.com", IDENTITY_PATH),
                    ("GET", "https", "api.airtable.com", PATH),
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


class AirtableSetupTests(unittest.TestCase):
    def setUp(self):
        self.f = AdmissionFixture(self)

    @contextmanager
    def pending(self, responses, *, token=None, mode="ok", expected=None, replace_existing=False):
        peer = OAuthPeer(self, responses, token=token, mode=mode)
        with (
            peer.session() as session,
            setup.AirtableSetup(
                self.f,
                self.f.manager,
                ACCOUNT,
                peer.client,
                launch_browser=peer.launch,
                expected_subject=expected,
                replace_existing=replace_existing,
                session=session,
                clock=lambda: self.f.now,
                rate_gate=p.AirtableRateGate(),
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

    def test_full_real_callback_exchange_exact_no_pre_review_page_and_protected_publish(self):
        with self.pending([identity(), identity(), table(), identity()], expected=SUBJECT) as (pending, peer):
            with self.assertRaisesRegex(ProviderError, "explicit-consent-required"):
                pending.start(owner_authorized=False)
            self.assertEqual(peer.calls, [])
            self.account(pending)
            self.assertEqual(peer.calls, [("POST", TOKEN_PATH), ("GET", IDENTITY_PATH)])
            review = pending.prepare(TARGETS)
            self.assertEqual(review["targets"], TARGETS)
            self.assertEqual(review["proof_rows_per_target"], 1)
            self.assertNotIn(PRIVATE, json.dumps(review))
            self.assertIsNone(self.f.manager.load(ACCOUNT))
            self.assertEqual(peer.calls, [("POST", TOKEN_PATH), ("GET", IDENTITY_PATH)])
            result = pending.confirm(review["digest"])
            self.assertEqual(
                result,
                {"connected": True, "revision": 1, "admitted_targets": 1, "proof_cells_retained": False},
            )
            self.assertEqual(
                peer.calls,
                [
                    ("POST", TOKEN_PATH),
                    ("GET", IDENTITY_PATH),
                    ("GET", IDENTITY_PATH),
                    ("GET", PATH),
                    ("GET", IDENTITY_PATH),
                ],
            )
            self.assertEqual(peer.callback_codes, [400, 400, 400, 200])
            grant = self.f.manager.load(ACCOUNT)
            self.assertEqual(grant.subject, SUBJECT)
            self.assertEqual(grant.access_token, TOKEN)
            self.assertEqual(grant.expires_at, NOW + 3600)
            for literal in (TOKEN, REFRESH, PRIVATE, SUBJECT, BASE, TABLE, *FIELDS):
                self.assertNotIn(literal.encode(), self.f.manager.path.read_bytes())
            self.assertIsNone(pending._candidate)
            with self.assertRaises(ProviderError):
                pending.confirm(review["digest"])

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

    def test_wrong_token_scope_identity_or_denied_callback_fail_closed(self):
        with self.pending([], token=token_response(scope="data.records:read data.records:write")) as (
            pending,
            peer,
        ):
            with self.assertRaisesRegex(ProviderError, "token-invalid"):
                pending.start(owner_authorized=True)
            self.assertEqual(len(peer.calls), 1)
        with self.pending([identity(id="usr" + "Z" * 14)], expected=SUBJECT) as (pending, peer):
            with self.assertRaisesRegex(ProviderError, "identity-mismatch"):
                pending.start(owner_authorized=True)
            self.assertEqual(len(peer.calls), 2)
        with self.pending([], mode="deny") as (pending, peer):
            with self.assertRaisesRegex(ProviderError, "sign-in-denied"):
                pending.start(owner_authorized=True)
            self.assertEqual(peer.calls, [])
        self.assertIsNone(self.f.manager.load(ACCOUNT))

    def test_nested_proof_or_late_wrong_identity_no_grant(self):
        with self.pending(
            [identity(), identity(), table({FIELDS[0]: [{"url": "https://ignored.invalid"}]})]
        ) as (pending, peer):
            self.account(pending)
            review = pending.prepare(TARGETS)
            with self.assertRaisesRegex(ProviderError, "nonscalar-cell-unapproved"):
                pending.confirm(review["digest"])
            self.assertEqual(len(peer.calls), 4)
        with self.pending([identity(), identity(), table(), identity(id="usr" + "Z" * 14)]) as (
            pending,
            peer,
        ):
            self.account(pending)
            review = pending.prepare(TARGETS)
            with self.assertRaisesRegex(ProviderError, "identity-mismatch"):
                pending.confirm(review["digest"])
            self.assertEqual(len(peer.calls), 5)
        self.assertIsNone(self.f.manager.load(ACCOUNT))

    def test_closed_config_key_client_peers_and_code_one_use(self):
        client = setup.PublicClient(CLIENT, 8795)
        profile = {
            "enabled": True,
            "operations": [p.RECORDS_LIST],
            "metadata_retention": p.RETENTION,
            "client_id": CLIENT,
            "callback_port": 8795,
            "expected_subject": SUBJECT,
            "encryption_key_env": KEY_REF,
        }
        self.assertEqual(
            setup.validate_runtime_profile({"airtable": profile}, client),
            {"key_ref": KEY_REF, "expected_subject": SUBJECT},
        )
        for config in (
            {"airtable": profile | {"client_secret": "not-allowed"}},
            {"airtable": profile | {"operations": ["write"]}},
            {"airtable": profile | {"metadata_retention": "durable"}},
            {"airtable": profile, "peer": {"client_id": CLIENT}},
            {"airtable": profile, "peer": {"key_env": KEY_REF}},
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
