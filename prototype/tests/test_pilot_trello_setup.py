"""Disposable Trello confidential PKCE, exact local selections and protected CAS."""

from contextlib import contextmanager, redirect_stderr
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import StringIO
import json
from pathlib import Path
import socket
from tempfile import TemporaryDirectory
import threading
import time
import unittest
from urllib.parse import parse_qs, urlencode, urlsplit

import requests
from cryptography.fernet import Fernet
from imperium.pilot import trello_provider as p, trello_setup as setup
from imperium.pilot.contracts import ProviderError
from imperium.pilot.trello_connection import TrelloConnectionStore
from imperium.pilot.supervision import RuntimeLock
from imperium.pilot.store import Store
from test_pilot_google_tasks_setup import Journal as BaseJournal
from test_pilot_trello_provider import (
    ACCOUNT,
    SUBJECT,
    WORKSPACE,
    BOARD,
    CARD,
    LIST,
    OTHER,
    SECOND_BOARD,
    PRIVATE_BOARD,
    PRIVATE_CARD,
    ME_PATH,
    BOARD_PATH,
    CARD_PATH,
    identity,
    board_response,
    card_response,
    board,
    card,
)

CLIENT = "synthetic-trello-client-fixture123"
SECRET = "synthetic-trello-secret-fixture123"
CODE = "synthetic-trello-code-fixture123"
TOKEN = "synthetic-trello-token-fixture123"
KEY_REF = "VANCE_TRELLO_FIXTURE_ENCRYPTION_KEY"
SECRET_REF = "VANCE_TRELLO_FIXTURE_CLIENT_SECRET"


class Journal(BaseJournal):
    def read_admission_epoch(self, namespace, owner):
        return self.admission if namespace == p.NAMESPACE and owner == ACCOUNT and self.eligible else None


class OAuthFixture:
    def __init__(self, *, token_change=None, mode="ok"):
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
        self.token_reply = {
            "access_token": TOKEN,
            "token_type": "Bearer",
            "scope": " ".join(sorted(p.SCOPES)),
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

            def do_POST(self):
                parsed = urlsplit(self.path)
                outer.calls.append(("POST", parsed.path))
                try:
                    assert (
                        parsed.path == setup.TOKEN_FIXTURE_PATH
                        and not parsed.query
                        and outer.auth is not None
                    )
                    assert self.headers.get("Authorization") is None
                    assert self.headers.get("Content-Type", "").startswith("application/json")
                    body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                    assert set(body) == {
                        "client_id",
                        "client_secret",
                        "grant_type",
                        "redirect_uri",
                        "code",
                        "code_verifier",
                    }
                    assert (
                        body["client_id"] == CLIENT
                        and body["client_secret"] == SECRET
                        and body["code"] == CODE
                    )
                    assert (
                        body["grant_type"] == "authorization_code"
                        and body["redirect_uri"] == outer.client.redirect_uri
                    )
                    assert (
                        setup._b64(sha256(body["code_verifier"].encode()).digest())
                        == outer.auth["code_challenge"][0]
                    )
                    self.send_json(outer.token_reply)
                except (AssertionError, KeyError, ValueError, TypeError):
                    outer.failed = True
                    self.send_json({}, 500)

            def do_GET(self):
                parsed = urlsplit(self.path)
                outer.calls.append(("GET", parsed.path))
                try:
                    assert self.headers.get("Authorization") == "Bearer " + TOKEN
                    assert (
                        self.headers.get("Cookie") is None
                        and self.headers.get("Accept-Encoding") == "identity"
                    )
                    assert parsed.path in (ME_PATH, BOARD_PATH, CARD_PATH) and outer.pending
                    path, value, params, status, headers, hook = outer.pending.pop(0)
                    assert parsed.path == path and parse_qs(parsed.query) == params
                    if hook:
                        hook()
                    self.send_json(value, status, headers)
                except (AssertionError, KeyError, ValueError):
                    outer.failed = True
                    self.send_json({}, 500)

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
            "prompt",
            "code_challenge",
            "code_challenge_method",
        }
        assert query["client_id"] == [CLIENT] and query["redirect_uri"] == [self.client.redirect_uri]
        assert (
            query["response_type"] == ["code"]
            and query["code_challenge_method"] == ["S256"]
            and query["prompt"] == ["consent"]
        )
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


class TrelloSetupTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory(prefix="vance-trello-setup-fixture-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.store = Journal(self.root)
        self.now = time.time()
        self.store.now = self.now
        self.monotonic_offset = 0
        self.host = True
        self.policy = True
        self.manager = TrelloConnectionStore(
            self.root / "trello",
            Fernet.generate_key(),
            current_epoch=lambda owner: self.store.read_admission_epoch(p.NAMESPACE, owner),
            on_change=self.store.change,
            clock=self.store.clock,
        )

    @contextmanager
    def fixture(self, **kwargs):
        fixture = OAuthFixture(**kwargs)
        try:
            yield fixture
            self.assertFalse(fixture.failed)
            self.assertEqual(fixture.pending, [])
            self.assertTrue(
                all(
                    path in {setup.TOKEN_FIXTURE_PATH, ME_PATH, BOARD_PATH, CARD_PATH}
                    for _, path in fixture.calls
                )
            )
        finally:
            fixture.close()

    def config(self, **changes):
        return {
            "trello": {
                "enabled": True,
                "client_kind": "non-power-up-confidential",
                "metadata_retention": "transient-only",
                "client_id": CLIENT,
                "expected_subject": SUBJECT,
                "workspace_id": WORKSPACE,
                "operations": list(p.CAPABILITIES),
                "encryption_key_env": KEY_REF,
                "client_secret_env": SECRET_REF,
            }
            | changes
        }

    def pending(self, fixture, **changes):
        kwargs = {
            "config": self.config(),
            "boards": (BOARD,),
            "cards": (p.CardBinding(BOARD, CARD, LIST),),
            "client_secret": SECRET,
            "fixture_port": fixture.server.server_port,
            "simulate_browser": fixture.launch,
            "fixture_only": True,
            "transient_host_ready": lambda: self.host,
            "policy_ready": lambda: self.policy,
            "clock": lambda: self.now,
            "monotonic": lambda: time.monotonic() + self.monotonic_offset,
        }
        return setup.TrelloFixtureSetup(
            self.store, self.manager, ACCOUNT, fixture.client, **(kwargs | changes)
        )

    def sign_in(self, fixture, pending):
        initial = pending.initial()
        self.assertTrue(initial["scope_can_read_content_and_member_data"])
        self.assertFalse(initial["setup_reads_content_or_member_data"])
        self.assertEqual(fixture.calls, [])
        self.assertNotIn(SECRET, repr(initial))
        fixture.pending.append(identity())
        account = pending.start(initial["digest"])
        self.assertEqual(account["subject"], SUBJECT)
        self.assertEqual([path for _, path in fixture.calls], [setup.TOKEN_FIXTURE_PATH, ME_PATH])
        fixture.pending.append(identity())
        self.assertTrue(pending.confirm_account(account["digest"])["account_confirmed"])

    def exact(self, fixture, nb=None, crd=None):
        fixture.pending.extend(
            [
                identity(),
                board_response(nb),
                card_response(crd),
                card_response(crd),
                board_response(nb),
                identity(),
            ]
        )

    def complete(self, fixture, pending):
        self.sign_in(fixture, pending)
        self.exact(fixture)
        review = pending.prepare()
        self.assertEqual(review["boards"][0]["name"]["text"], PRIVATE_BOARD)
        self.assertEqual(review["cards"][0]["name"]["text"], PRIVATE_CARD)
        self.assertFalse(review["content_retrieved"])
        self.exact(fixture)
        return pending.confirm(review["digest"])

    def test_actual_pkce_three_explicit_reviews_and_no_live_provider(self):
        with self.fixture(mode="bad-then-ok") as fixture:
            with self.pending(fixture) as pending:
                result = self.complete(fixture, pending)
                self.assertEqual(fixture.callback_status, [400, 400, 400, 400, 200])
                self.assertIsNone(pending._secret)
                self.assertIsNone(pending._candidate)
                self.assertIsNone(pending._review)
                with self.assertRaisesRegex(ProviderError, "closed"):
                    pending.confirm("replay")
        self.assertTrue(result["fixture_only"])
        self.assertFalse(result["live_provider_verified"])
        self.assertFalse(result["provider_metadata_persisted"])
        current = self.manager.load(ACCOUNT)
        self.assertEqual(
            (current.subject, current.workspace_id, current.boards, current.cards),
            (SUBJECT, WORKSPACE, (BOARD,), (p.CardBinding(BOARD, CARD, LIST),)),
        )
        self.assertEqual(current.scopes, p.SCOPES)
        for private in (PRIVATE_BOARD, PRIVATE_CARD, SECRET, TOKEN):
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
                ({"client_secret": "potential-real-secret"}, "fixture-client-invalid"),
                ({"config": self.config(client_kind="power-up")}, "fixture-profile-invalid"),
                ({"config": self.config(metadata_retention="durable")}, "fixture-profile-invalid"),
                ({"config": self.config(access_token="never-read")}, "fixture-profile-invalid"),
            ):
                with self.assertRaisesRegex(ProviderError, error):
                    self.pending(fixture, **changes)
            for peer in (
                {"client_id": CLIENT},
                {"encryption_key_env": KEY_REF.lower()},
                {"client_secret_env": SECRET_REF.lower()},
                {"encryption_key_env": SECRET_REF.lower()},
            ):
                with self.assertRaisesRegex(ProviderError, "fixture-profile-invalid"):
                    self.pending(fixture, config=self.config() | {"peer": peer})
            self.assertEqual(fixture.calls, [])
        with redirect_stderr(StringIO()) as output:
            self.assertEqual(setup.main(["--live", "--password", "not-a-real-secret"]), 1)
        self.assertIn("OAuth endpoint", output.getvalue())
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
            ({"scope": "read:member:trello read:board:trello write:board:trello"}, "scope-unverified"),
            ({"scope": "read:board:trello"}, "scope-unverified"),
            ({"scope": "read:member:trello read:board:trello read:board:trello"}, "scope-unverified"),
            ({"refresh_token": "unexpected"}, "token-invalid"),
            ({"access_token": "potential-real-token"}, "token-invalid"),
            ({"expires_in": 3601}, "token-expiry-invalid"),
        ):
            with self.fixture(token_change=changes) as fixture:
                with self.pending(fixture) as pending:
                    initial = pending.initial()
                    with self.assertRaisesRegex(ProviderError, code):
                        pending.start(initial["digest"])
                self.assertEqual([path for _, path in fixture.calls], [setup.TOKEN_FIXTURE_PATH])
        self.assertIsNone(self.manager.load(ACCOUNT))

    def test_subject_confirmation_and_exact_board_card_list_role(self):
        with self.fixture() as fixture:
            with self.pending(fixture) as pending:
                initial = pending.initial()
                fixture.pending.append(identity(id=OTHER))
                with self.assertRaisesRegex(ProviderError, "identity-mismatch"):
                    pending.start(initial["digest"])
        for response, error in (
            (board_response(board(idOrganization=OTHER)), "board-workspace-mismatch"),
            (board_response(board(enterpriseOwned=True)), "board-workspace-mismatch"),
        ):
            with self.fixture() as fixture:
                with self.pending(fixture) as pending:
                    self.sign_in(fixture, pending)
                    fixture.pending.extend([identity(), response])
                    with self.assertRaisesRegex(ProviderError, error):
                        pending.prepare()
        for response, error in (
            (card_response(card(idList=OTHER)), "card-membership-mismatch"),
            (card_response(card(cardRole="mirror")), "card-type-unapproved"),
            (card_response(card(desc="raw body rejected")), "response-invalid"),
        ):
            with self.fixture() as fixture:
                with self.pending(fixture) as pending:
                    self.sign_in(fixture, pending)
                    fixture.pending.extend([identity(), board_response(), response])
                    with self.assertRaisesRegex(ProviderError, error):
                        pending.prepare()
        self.assertIsNone(self.manager.load(ACCOUNT))

    def test_clipped_tail_changed_and_owner_policy_revoke_refuse(self):
        with self.fixture() as fixture:
            with self.pending(fixture) as pending:
                self.sign_in(fixture, pending)
                self.exact(fixture, crd=card(name="x" * 600 + "A"))
                review = pending.prepare()
                self.exact(fixture, crd=card(name="x" * 600 + "B"))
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
                self.pending(fixture, replace_existing=True, config=self.config(expected_subject=OTHER))
            with self.assertRaisesRegex(ProviderError, "admission-invalid"):
                self.pending(fixture, replace_existing=True, cards=(p.CardBinding(SECOND_BOARD, CARD, LIST),))
            self.assertEqual(fixture.calls, [])
        self.assertEqual(self.manager.load(ACCOUNT), prior)

    def test_fixture_temp_state_refuses_real_store_and_wrong_directory(self):
        with self.fixture() as fixture:
            original = self.store
            try:
                with TemporaryDirectory(prefix="vance-trello-setup-fixture-") as temp:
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
                fixture.pending.extend([identity(), board_response(), card_response(hook=revoke)])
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
