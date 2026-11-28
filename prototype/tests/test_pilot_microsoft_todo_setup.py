"""Actual loopback PKCE callback, synthetic issuer signature and real provider HTTP."""

from contextlib import contextmanager
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import threading
import time
import unittest
from urllib.parse import parse_qs, urlencode, urlsplit

import jwt
import requests
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives.asymmetric import rsa

from imperium.pilot import microsoft_todo_provider as todo
from imperium.pilot import microsoft_todo_setup as setup
from imperium.pilot.contracts import ProviderError
from imperium.pilot.microsoft_todo_connection import MicrosoftTodoConnectionStore
from imperium.pilot.store import Store
import test_pilot_microsoft_todo_provider as graph

CLIENT = "aeaeaeae-1234-9876-1234-abcdefabcdef"
CODE = "synthetic-authorization-code"
KID = "fixture-rs256-key"
ACCOUNT = "synthetic-owner"
KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
OTHER_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)


def key_document(client, *, key=KEY, **changes):
    row = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key()))
    return {"keys": [row | {"kid": KID, "use": "sig", "alg": "RS256", "issuer": client.issuer} | changes]}


class OAuthFixture:
    """Fake browser only navigates back to the real ephemeral local listener.

    All provider token/JWKS and Graph reads go to disposable HTTP paths,
    never to Microsoft. The request mapper rejects any unexpected origin.
    """

    def __init__(
        self,
        case,
        *,
        tenant=graph.TENANT,
        mode="ok",
        token_change=None,
        claims_change=None,
        signing_key=KEY,
        key_change=None,
        client=None,
        access_token=graph.TOKEN,
    ):
        self.case = case
        self.client = client or setup.PublicClient(CLIENT, tenant)
        self.access_token = access_token
        self.mode = mode
        self.token_change = token_change or {}
        self.claims_change = claims_change or {}
        self.signing_key = signing_key
        self.key_change = key_change or {}
        self.auth = None
        self.callback_status = []
        self.calls = []
        self.pending = []
        self.callback_thread = None
        self.failed = False
        outer = self

        class Peer(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def send_json(self, value, status=200):
                raw = json.dumps(value).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def do_POST(self):
                args = parse_qs(
                    self.rfile.read(int(self.headers.get("Content-Length", 0))).decode(),
                    keep_blank_values=True,
                )
                path = urlsplit(self.path).path
                outer.calls.append(("POST", path))
                expected = urlsplit(outer.client.authority + "/oauth2/v2.0/token").path
                try:
                    assert path == expected and outer.auth is not None
                    assert self.headers.get("Authorization") is None
                    assert set(args) == {
                        "client_id",
                        "grant_type",
                        "redirect_uri",
                        "code_verifier",
                        "scope",
                        "code",
                    }
                    assert all(len(items) == 1 for items in args.values())
                    assert args["client_id"] == [outer.client.client_id] and args["grant_type"] == [
                        "authorization_code"
                    ]
                    assert args["redirect_uri"] == outer.auth["redirect_uri"] and args["code"] == [CODE]
                    assert args["scope"] == [outer.client.scope_text]
                    assert (
                        setup._b64(sha256(args["code_verifier"][0].encode()).digest())
                        == outer.auth["code_challenge"][0]
                    )
                    now = int(outer.case.now)
                    claims = {
                        "aud": outer.client.client_id,
                        "iss": outer.client.issuer,
                        "tid": outer.client.tenant_id,
                        "oid": graph.SUBJECT,
                        "sub": "app-pairwise-subject",
                        "nonce": outer.auth["nonce"][0],
                        "ver": "2.0",
                        "iat": now - 5,
                        "nbf": now - 5,
                        "exp": now + 3600,
                        "at_hash": setup._b64(sha256(outer.access_token.encode()).digest()[:16]),
                    } | outer.claims_change
                    signed = jwt.encode(claims, outer.signing_key, algorithm="RS256", headers={"kid": KID})
                    payload = {
                        "token_type": "Bearer",
                        "scope": " ".join((*outer.client.read_scopes, "openid", "profile")),
                        "expires_in": 3600,
                        "access_token": outer.access_token,
                        "id_token": signed,
                    } | outer.token_change
                    self.send_json(payload)
                except (AssertionError, KeyError, ValueError):
                    outer.failed = True
                    self.send_json({}, 500)

            def do_GET(self):
                path = urlsplit(self.path).path
                args = parse_qs(urlsplit(self.path).query, keep_blank_values=True)
                outer.calls.append(("GET", path))
                try:
                    if path == urlsplit(setup.JWKS).path:
                        assert self.headers.get("Authorization") is None and not args
                        self.send_json(key_document(outer.client, **outer.key_change))
                        return
                    assert self.headers.get("Authorization") == "Bearer " + outer.access_token
                    assert outer.pending
                    want_path, value, params, status, headers, hook = outer.pending.pop(0)
                    assert path == want_path and (params is None or args == params)
                    if hook:
                        hook()
                    self.send_json(value, status)
                except (AssertionError, KeyError, ValueError):
                    outer.failed = True
                    self.send_json({}, 500)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Peer)
        self.thread = threading.Thread(
            target=self.server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True
        )
        self.thread.start()

        class LocalSession(requests.Session):
            def request(self, method, url, **kwargs):
                parsed = urlsplit(url)
                origin = parsed.scheme + "://" + parsed.netloc
                assert origin in (setup.LOGIN, "https://graph.microsoft.com"), origin
                assert kwargs.get("allow_redirects") is False and kwargs.get("stream") is True
                assert self.trust_env is False and self.verify is True
                mapped = f"http://127.0.0.1:{outer.server.server_port}" + parsed.path
                if parsed.query:
                    mapped += "?" + parsed.query
                return super().request(method, mapped, **kwargs)

        self.session = LocalSession()

    def launch(self, url):
        parsed = urlsplit(url)
        assert (
            parsed.scheme + "://" + parsed.netloc + parsed.path
            == self.client.authority + "/oauth2/v2.0/authorize"
        )
        self.auth = parse_qs(parsed.query)
        assert self.auth["scope"] == [self.client.scope_text]
        assert self.auth["code_challenge_method"] == ["S256"] and self.auth["response_type"] == ["code"]
        assert self.auth["response_mode"] == ["query"] and "offline_access" not in self.auth["scope"][0]
        assert "client_secret" not in self.auth
        assert len({self.auth[key][0] for key in ("nonce", "state", "code_challenge")}) == 3
        redirect = urlsplit(self.auth["redirect_uri"][0])
        assert (
            redirect.scheme == "http"
            and redirect.hostname == "localhost"
            and redirect.path == self.client.callback_path
        )

        def callback():
            try:
                # Route the simulated browser callback to the actual bound
                # IPv4 address, retaining the exact registered Host value.
                url = f"http://127.0.0.1:{redirect.port}" + redirect.path
                actual_state = self.auth["state"][0]
                with requests.Session() as session:
                    session.trust_env = False

                    def hit(params, host=redirect.netloc):
                        response = session.get(
                            url + "?" + urlencode(params), headers={"Host": host}, timeout=3
                        )
                        self.callback_status.append(response.status_code)
                        assert CODE not in response.text and actual_state not in response.text
                        assert response.headers["Cache-Control"] == "no-store"

                    if self.mode == "bad-then-ok":
                        hit({"state": "wrong", "code": CODE})
                        hit([("state", actual_state), ("state", actual_state), ("code", CODE)])
                        hit({"state": actual_state, "code": CODE}, "example.test")
                    if self.mode == "denied":
                        hit(
                            {
                                "state": actual_state,
                                "error": "access_denied",
                                "error_description": "SECRET ERROR FIXTURE",
                            }
                        )
                    else:
                        hit({"state": actual_state, "code": CODE})
            except Exception:
                self.failed = True

        self.callback_thread = threading.Thread(target=callback, daemon=True)
        self.callback_thread.start()
        return True

    def close(self):
        if self.callback_thread:
            self.callback_thread.join(4)
        self.session.close()
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(2)

    def sign_in(self, **kwargs):
        return setup.MicrosoftTodoSetup(
            self.case.store,
            self.case.manager,
            ACCOUNT,
            self.client,
            session=self.session,
            clock=lambda: self.case.now,
            monotonic=lambda: time.monotonic() + self.case.monotonic_offset,
            launch_browser=self.launch,
            **kwargs,
        )

    def identity(self, **kwargs):
        return graph.identity(tenant=self.client.tenant_id, **kwargs)

    def metadata(self, row=None, **kwargs):
        return [*self.identity(), graph.list_row(row, **kwargs), *self.identity()]


class MicrosoftTodoSetupTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)
        self.now = float(int(time.time()))
        self.monotonic_offset = 0.0
        self.store = Store(self.directory / "pilot.sqlite3", clock=lambda: self.now)
        self.store.register(ACCOUNT, "+15555550101", "+15555550202", "AC" + "a" * 32, "America/Chicago")
        self.store.set_provisioned(ACCOUNT, verified=True)
        with self.store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id=?", (ACCOUNT,))
        self.manager = MicrosoftTodoConnectionStore(
            self.directory / "microsoft-todo",
            Fernet.generate_key(),
            current_epoch=lambda account: self.store.read_admission_epoch(todo.NAMESPACE, account),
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
            self.assertEqual(fixture.pending, [])

    def test_real_pkce_callback_signature_and_exact_cas_no_replay(self):
        with self.fixture(mode="bad-then-ok") as f, f.sign_in() as pending:
            f.pending.extend(f.identity())
            identity = pending.start()
            self.assertEqual(f.callback_status, [400, 400, 400, 200])
            self.assertEqual(
                identity,
                {"tenant_id": graph.TENANT, "subject": graph.SUBJECT, "scopes": list(setup.READ_SCOPES)},
            )
            self.assertIsNone(self.manager.load(ACCOUNT))
            f.pending.extend(f.metadata())
            review = pending.prepare([graph.LIST_A])
            self.assertEqual(review["lists"][0]["list_id"], graph.LIST_A)
            self.assertEqual(review["lists"][0]["display_name"], "Work")
            self.assertEqual(review["replaces_revision"], 0)
            self.assertNotIn(graph.TOKEN, json.dumps(review))
            self.assertIsNone(self.manager.load(ACCOUNT))
            # Mutating the caller's returned review object is not a grant change.
            review["lists"][0]["display_name"] = "Fake"
            f.pending.extend(f.metadata())
            receipt = pending.confirm(review["digest"])
            self.assertEqual(
                receipt,
                {"connected": True, "revision": 1, "admitted_lists": 1, "provider_task_read_verified": False},
            )
            grant = self.manager.load(ACCOUNT)
            self.assertEqual(
                (grant.subject, grant.tenant_id, grant.scopes), (graph.SUBJECT, graph.TENANT, todo.SCOPES)
            )
            self.assertEqual(grant.lists, (todo.TodoListBinding(graph.LIST_A, "Work"),))
            self.assertEqual(grant.access_token, graph.TOKEN)
            self.assertEqual(grant.expires_at, self.now + 3600)
            count = len(f.calls)
            with self.assertRaises(ProviderError):
                pending.confirm(review["digest"])
            self.assertEqual(len(f.calls), count)
            self.assertEqual(f.calls[0][0], "POST")
            self.assertEqual(f.calls[1], ("GET", urlsplit(setup.JWKS).path))
            self.assertTrue(all(method == "GET" for method, _ in f.calls[1:]))
            self.assertNotIn("/v1.0/me/todo/lists", [path for _, path in f.calls])
            self.assertEqual(count, 14)
        with self.store.read_db() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM tasks").fetchone()[0], 0)
        self.assertNotIn(graph.TOKEN, json.dumps(self.manager.status(ACCOUNT)))
        self.assertFalse(
            any(
                graph.TOKEN.encode() in path.read_bytes()
                for path in (self.directory / "microsoft-todo").glob("*.sqlite*")
            )
        )

    def test_discovery_owned_only_consumer_and_untrusted_paging_never_follow(self):
        with self.fixture(tenant=todo.PERSONAL_TENANT) as f, f.sign_in() as pending:
            f.pending.extend(f.identity())
            pending.start()
            f.pending.extend(
                [
                    *f.identity(),
                    graph.response(
                        "/v1.0/me/todo/lists",
                        {
                            "value": [
                                graph.metadata(),
                                graph.metadata(graph.LIST_B, "Other person's tasks", isOwner=False),
                            ],
                            "@odata.nextLink": "https://example.test/should-not-follow",
                        },
                        params={"$select": [graph.SELECT_LIST], "$top": [str(setup.DISCOVERY_LIMIT)]},
                    ),
                    *f.identity(),
                ]
            )
            discovery = pending.discover_owned_lists()
            self.assertFalse(discovery["complete"])
            self.assertEqual([row["list_id"] for row in discovery["lists"]], [graph.LIST_A])
            self.assertNotIn("Other person", json.dumps(discovery))
            f.pending.extend(f.metadata())
            review = pending.prepare([graph.LIST_A])
            f.pending.extend(f.metadata())
            self.assertTrue(pending.confirm(review["digest"])["connected"])
            self.assertEqual(self.manager.load(ACCOUNT).tenant_id, todo.PERSONAL_TENANT)
            self.assertNotIn(graph.ORG_PATH, [path for _, path in f.calls])
            self.assertEqual(len(f.calls), 12)

    def test_forged_claims_wrong_signature_key_issuer_aud_nonce_and_lifetime(self):
        for kwargs in (
            {"signing_key": OTHER_KEY},
            {"key_change": {"issuer": setup.LOGIN + "/" + graph.WRONG + "/v2.0"}},
            {"claims_change": {"iss": setup.LOGIN + "/" + graph.WRONG + "/v2.0"}},
            {"claims_change": {"aud": graph.WRONG}},
            {"claims_change": {"nonce": "wrong"}},
            {"claims_change": {"tid": graph.WRONG}},
            {"claims_change": {"oid": "not-a-guid"}},
            {"claims_change": {"exp": int(self.now) - 1}},
            {"claims_change": {"iat": int(self.now) - 600}},
            {"claims_change": {"nbf": int(self.now) + 600}},
            {"claims_change": {"at_hash": "wrong"}},
        ):
            with self.subTest(kwargs=list(kwargs)), self.fixture(**kwargs) as f, f.sign_in() as pending:
                with self.assertRaisesRegex(ProviderError, "identity-token-invalid"):
                    pending.start()
                self.assertEqual(len(f.calls), 2)
                self.assertIsNone(self.manager.load(ACCOUNT))
                self.assertNotIn(graph.TOKEN, repr(pending))

    def test_denied_callback_and_invalid_token_response_no_graph_or_grant(self):
        with self.fixture(mode="denied") as f, f.sign_in() as pending:
            with self.assertRaisesRegex(ProviderError, "sign-in-denied") as fault:
                pending.start()
            self.assertNotIn("SECRET ERROR", str(fault.exception))
            self.assertEqual(f.calls, [])
        for change in (
            {"scope": "Tasks.ReadWrite User.Read"},
            {"scope": "Tasks.Read"},
            {"scope": "Tasks.Read User.Read Directory.Read.All"},
            {"refresh_token": "not-allowed"},
            {"expires_in": -1},
            {"token_type": "PoP"},
        ):
            with (
                self.subTest(change=list(change)),
                self.fixture(token_change=change) as f,
                f.sign_in() as pending,
            ):
                with self.assertRaisesRegex(ProviderError, "token-response-invalid"):
                    pending.start()
                self.assertEqual(len(f.calls), 2)
                self.assertIsNone(self.manager.load(ACCOUNT))

    def test_principal_or_tenant_graph_mismatch_blocks_before_review(self):
        for responses in (
            [graph.response(graph.ME_PATH, {"id": graph.WRONG}, params={"$select": ["id"]})],
            [
                graph.identity()[0],
                graph.response(graph.ORG_PATH, {"value": [{"id": graph.WRONG}]}, params={"$select": ["id"]}),
            ],
        ):
            with self.fixture() as f, f.sign_in() as pending:
                f.pending.extend(responses)
                with self.assertRaisesRegex(ProviderError, "mismatch"):
                    pending.start()
                self.assertIsNone(self.manager.load(ACCOUNT))

    def test_wrong_exact_owned_list_and_changed_metadata_block_publication(self):
        with self.fixture() as f, f.sign_in() as pending:
            f.pending.extend(f.identity())
            pending.start()
            f.pending.extend(f.metadata(graph.metadata(isOwner=False)))
            with self.assertRaises(ProviderError):
                pending.prepare([graph.LIST_A])
            self.assertIsNone(self.manager.load(ACCOUNT))
        with self.fixture() as f, f.sign_in() as pending:
            f.pending.extend(f.identity())
            pending.start()
            f.pending.extend(f.metadata())
            review = pending.prepare([graph.LIST_A])
            f.pending.extend(f.metadata(graph.metadata(name="Changed after review")))
            with self.assertRaisesRegex(ProviderError, "selected-list-changed"):
                pending.confirm(review["digest"])
            self.assertIsNone(self.manager.load(ACCOUNT))

    def test_wrong_digest_expiry_and_cancel_consume_review_no_provider_call(self):
        for mode in ("wrong", "expired", "cancel"):
            with self.subTest(mode=mode), self.fixture() as f, f.sign_in() as pending:
                f.pending.extend(f.identity())
                pending.start()
                f.pending.extend(f.metadata())
                review = pending.prepare([graph.LIST_A])
                count = len(f.calls)
                if mode == "expired":
                    self.monotonic_offset += setup.MAX_REVIEW_SECONDS + 1
                elif mode == "cancel":
                    pending.close()
                with self.assertRaises(ProviderError):
                    pending.confirm("wrong" if mode == "wrong" else review["digest"])
                with self.assertRaises(ProviderError):
                    pending.confirm(review["digest"])
                self.assertEqual(len(f.calls), count)
                self.assertIsNone(self.manager.load(ACCOUNT))
                self.monotonic_offset = 0

    def test_stale_protected_grant_cas_and_owner_epoch_no_setup_replay(self):
        with self.fixture() as f, f.sign_in() as pending:
            f.pending.extend(f.identity())
            pending.start()
            f.pending.extend(f.metadata())
            review = pending.prepare([graph.LIST_A])
            self.manager.revoke(
                ACCOUNT,
                expected_revision=0,
                expected_epoch=self.store.read_admission_epoch(todo.NAMESPACE, ACCOUNT),
            )
            count = len(f.calls)
            with self.assertRaisesRegex(ProviderError, "owner-or-grant-changed"):
                pending.confirm(review["digest"])
            self.assertEqual(len(f.calls), count)
            self.assertIsNone(self.manager.load(ACCOUNT))
            self.assertEqual(self.manager.revision(ACCOUNT), 1)
        with self.fixture() as f, f.sign_in() as pending:
            f.pending.extend(f.identity())
            pending.start()
            f.pending.extend(f.metadata())
            review = pending.prepare([graph.LIST_A])
            with self.store.db() as db:
                db.execute("UPDATE accounts SET epoch=epoch+1 WHERE id=?", (ACCOUNT,))
            count = len(f.calls)
            with self.assertRaisesRegex(ProviderError, "owner-or-grant-changed"):
                pending.confirm(review["digest"])
            self.assertEqual(len(f.calls), count)
            self.assertIsNone(self.manager.load(ACCOUNT))

    def test_header_alg_none_unknown_key_duplicate_key_and_untrusted_key_url_refused(self):
        client = setup.PublicClient(CLIENT, graph.TENANT)
        code = setup._Code(CODE, "unused-verifier", "nonce-fixture", setup.REDIRECT_REGISTRATION, self.now)
        claims = {
            "aud": CLIENT,
            "iss": client.issuer,
            "tid": client.tenant_id,
            "oid": graph.SUBJECT,
            "sub": "app-pairwise-subject",
            "nonce": code.nonce,
            "ver": "2.0",
            "iat": int(self.now),
            "nbf": int(self.now),
            "exp": int(self.now) + 3600,
        }
        signed = jwt.encode(claims, KEY, algorithm="RS256", headers={"kid": KID})
        keys = key_document(client)
        accepted = setup._verified_identity(signed, keys, client, code, graph.TOKEN, self.now)
        self.assertEqual(accepted, (graph.SUBJECT, self.now + 3600))
        for malformed, documents in (
            (jwt.encode(claims, key=None, algorithm="none", headers={"kid": KID}), keys),
            (jwt.encode(claims, KEY, algorithm="RS256", headers={"kid": "not-known"}), keys),
            (
                jwt.encode(
                    claims,
                    KEY,
                    algorithm="RS256",
                    headers={"kid": KID, "jku": "https://example.test/no-fetch"},
                ),
                keys,
            ),
            (signed, {"keys": [keys["keys"][0], keys["keys"][0]]}),
            (signed, key_document(client, use="enc")),
            (signed, key_document(client, alg="HS256")),
        ):
            with self.assertRaisesRegex(ProviderError, "identity-token-invalid"):
                setup._verified_identity(malformed, documents, client, code, graph.TOKEN, self.now)

    def test_duplicate_concurrent_confirmation_dispatches_only_once(self):
        with self.fixture() as f, f.sign_in() as pending:
            f.pending.extend(f.identity())
            pending.start()
            f.pending.extend(f.metadata())
            review = pending.prepare([graph.LIST_A])
            f.pending.extend(f.metadata())
            outcomes = []
            barrier = threading.Barrier(2)

            def attempt():
                barrier.wait(2)
                try:
                    outcomes.append(pending.confirm(review["digest"])["connected"])
                except ProviderError:
                    outcomes.append(False)

            threads = [threading.Thread(target=attempt) for _ in range(2)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join(5)
                self.assertFalse(thread.is_alive())
            self.assertCountEqual(outcomes, [True, False])
            self.assertEqual(self.manager.revision(ACCOUNT), 1)
            self.assertEqual(len(f.calls), 14)

    def test_interactive_terminal_requires_existing_owner_config_key_worker_and_exact_consent(self):
        from imperium.pilot.supervision import RuntimeLock

        config = self.directory / "config.json"
        config.write_text(
            json.dumps(
                {
                    "version": 1,
                    "state_directory": str(self.directory),
                    "microsoft_todo": {
                        "enabled": True,
                        "operations": [todo.LISTS_LIST, todo.TASKS_LIST],
                        "encryption_key_env": "VANCE_TODO_SETUP_FIXTURE_KEY",
                    },
                }
            ),
            encoding="utf-8",
        )
        key = Fernet.generate_key().decode()
        client = setup.PublicClient(CLIENT, graph.TENANT)

        def no_launch(*args, **kwargs):
            self.fail("Unexpected sign-in")

        output = []
        options = {
            "discover": False,
            "read": lambda _: "",
            "write": output.append,
            "tty": True,
            "setup_factory": no_launch,
        }
        with patch.dict("os.environ", {"VANCE_TODO_SETUP_FIXTURE_KEY": key}):
            with self.assertRaisesRegex(ProviderError, "private-terminal-required"):
                setup.interactive_setup(config, ACCOUNT, client, **(options | {"tty": False}))
            with self.assertRaisesRegex(ProviderError, "owner-unavailable"):
                setup.interactive_setup(config, "different-owner", client, **options)
            lock = RuntimeLock(self.directory / "runtime/worker.lock")
            self.assertTrue(lock.acquire())
            try:
                with self.assertRaisesRegex(ProviderError, "owner-worker-active"):
                    setup.interactive_setup(config, ACCOUNT, client, **options)
            finally:
                lock.close()
            result = setup.interactive_setup(config, ACCOUNT, client, **options)
            self.assertEqual(result, {"connected": False, "cancelled": True})
        self.assertEqual(self.manager.revision(ACCOUNT), 0)
        # A separate configured state with the proper key and actual fixture
        # manager verifies the local CLI path, including exact printed review.
        with patch.dict("os.environ", {"VANCE_TODO_SETUP_FIXTURE_KEY": key}), self.fixture() as f:
            f.pending.extend(f.identity() + f.metadata() + f.metadata())

            def factory(store, manager, account, client):
                self.assertEqual(account, ACCOUNT)
                self.assertEqual(client, f.client)
                return setup.MicrosoftTodoSetup(
                    store,
                    manager,
                    account,
                    client,
                    session=f.session,
                    clock=lambda: self.now,
                    launch_browser=f.launch,
                )

            def read(prompt):
                if "exact owned list IDs" in prompt:
                    return graph.LIST_A
                self.assertIn("ADMIT", prompt)
                review = json.loads(output[-1])
                self.assertEqual(review["tenant_id"], graph.TENANT)
                self.assertEqual(review["subject"], graph.SUBJECT)
                self.assertEqual(review["lists"][0]["list_id"], graph.LIST_A)
                self.assertNotIn(graph.TOKEN, output[-1])
                return "ADMIT " + review["digest"][:12]

            result = setup.interactive_setup(
                config,
                ACCOUNT,
                client,
                discover=False,
                read=read,
                write=output.append,
                tty=True,
                setup_factory=factory,
            )
            self.assertTrue(result["connected"])
            self.assertEqual(len(f.calls), 14)
            self.assertNotIn(graph.TOKEN, json.dumps(output))
            connected = MicrosoftTodoConnectionStore(
                self.directory / "microsoft-todo",
                key,
                current_epoch=lambda account: self.store.read_admission_epoch(todo.NAMESPACE, account),
                on_change=self.store.apply_external_read_connection_change,
                clock=lambda: self.now,
            ).load(ACCOUNT)
            self.assertEqual(connected.lists, (todo.TodoListBinding(graph.LIST_A, "Work"),))


if __name__ == "__main__":
    unittest.main()
