"""Actual disposable OAuth callback/token + Dropbox metadata HTTP, no live access."""

from contextlib import contextmanager
from dataclasses import asdict, replace
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import socket
from tempfile import TemporaryDirectory
import threading
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlencode, urlsplit

import requests
from cryptography.fernet import Fernet

from imperium.pilot import dropbox_provider as p, dropbox_setup as setup, microsoft_todo_provider as todo
from imperium.pilot.contracts import ProviderError
from imperium.pilot.dropbox_connection import DropboxConnectionStore
from imperium.pilot.microsoft_todo_connection import MicrosoftTodoConnectionStore
from imperium.pilot.store import Store
from test_pilot_dropbox_provider import (
    ACCOUNT,
    SUBJECT,
    WRONG_SUBJECT,
    PERSONAL,
    TEAM_USER,
    TEAM_SPACE,
    FOLDER,
    FILE,
    OTHER,
    TOKEN,
    NOW,
    ACCOUNT_PATH,
    META_PATH,
    LIST_PATH,
    PRIVATE_CURSOR,
    FixtureServer,
    response,
    identity,
    folder,
    file,
    account_response,
    metadata_response,
)
from test_pilot_microsoft_todo_provider import SUBJECT as TODO_SUBJECT, TENANT as TODO_TENANT

CLIENT_ID = "syntheticDropboxAppKey"
CODE = "synthetic-authorization-code"
KEY_REF = "VANCE_DROPBOX_SETUP_FIXTURE_ENCRYPTION_KEY"
TOKEN_PATH = "/oauth2/token"


def free_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def root_folder(**changes):
    return folder(path_lower="/notices", path_display="/Notices") | changes


def root_file(index):
    name = f"Assignment {index}.pdf"
    return file(
        id=f"id:RootFileFixture_{index:03d}",
        name=name,
        path_lower="/" + name.lower(),
        path_display="/" + name,
    )


def root_page(rows, root=PERSONAL, *, more=False, hook=None):
    return response(
        LIST_PATH,
        {"entries": rows, "cursor": PRIVATE_CURSOR, "has_more": more},
        root=root.root_namespace_id,
        body={
            "path": "",
            "recursive": False,
            "include_media_info": False,
            "include_deleted": False,
            "include_has_explicit_shared_members": False,
            "include_mounted_folders": False,
            "include_non_downloadable_files": True,
            "include_restorable_info": False,
            "limit": setup.PICKER_LIMIT,
        },
        hook=hook,
    )


class OAuthFixture:
    def __init__(
        self,
        case,
        *,
        role="personal",
        mode="ok",
        token_change=None,
        token_status=200,
        token_headers=None,
        callback_hook=None,
    ):
        self.case = case
        self.client = setup.PublicClient(CLIENT_ID, free_port(), role)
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
                    assert self.headers.get("Dropbox-API-Path-Root") is None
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
                        "expires_in": 14400,
                        "token_type": "bearer",
                        "scope": setup.SCOPE_TEXT,
                        "account_id": SUBJECT,
                        "uid": "12345",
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
                    or parsed.netloc != "api.dropboxapi.com"
                    or parsed.path not in {TOKEN_PATH, ACCOUNT_PATH, META_PATH, LIST_PATH}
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
            "token_access_type",
            "state",
            "code_challenge",
            "code_challenge_method",
            "require_role",
            "force_reapprove",
        }
        assert self.auth["client_id"] == [CLIENT_ID] and self.auth["redirect_uri"] == [
            self.client.redirect_uri
        ]
        assert self.auth["response_type"] == ["code"] and self.auth["scope"] == [setup.SCOPE_TEXT]
        assert self.auth["token_access_type"] == ["online"] and self.auth["code_challenge_method"] == ["S256"]
        assert self.auth["require_role"] == [self.client.account_role] and self.auth["force_reapprove"] == [
            "true"
        ]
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


class DropboxSetupTests(unittest.TestCase):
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
        self.manager = DropboxConnectionStore(
            self.root / "dropbox",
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
        return setup.DropboxSetup(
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

    def sign_in(self, fixture, pending, root=PERSONAL):
        fixture.provider.pending.append(account_response(root))
        result = pending.start()
        pending.confirm_account(result["digest"])
        return result

    def exact(self, fixture, root=PERSONAL, *, selected=FILE, row=None):
        fixture.provider.pending.extend(
            [account_response(root), metadata_response(selected, root, row), account_response(root)]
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

    def test_actual_callback_pkce_account_review_exact_item_and_peer(self):
        prior = self.peer_grant()
        with self.fixture(mode="bad-then-ok") as fixture, self.pending(fixture) as pending:
            fixture.provider.pending.append(account_response())
            account = pending.start()
            self.assertEqual(fixture.callback_status, [400, 400, 400, 400, 200])
            self.assertEqual(fixture.token_calls, [TOKEN_PATH])
            self.assertEqual(account["subject"], SUBJECT)
            self.assertEqual(account["root"], asdict(PERSONAL))
            self.assertEqual(account["account_hint"]["email"], "private-email@example.test")
            self.assertNotIn(TOKEN, json.dumps(account))
            with self.assertRaisesRegex(ProviderError, "review-unavailable"):
                pending.prepare([FILE])
            with self.assertRaisesRegex(ProviderError, "picker-unavailable"):
                pending.discover_root()
            self.assertEqual(len(fixture.provider.calls), 1)
            pending.confirm_account(account["digest"])
            with self.assertRaisesRegex(ProviderError, "account-review-unavailable"):
                pending.confirm_account(account["digest"])
            self.exact(fixture)
            review = pending.prepare([FILE])
            self.assertEqual(review["items"][0]["kind"], "file")
            self.assertNotIn("size_bytes", review["items"][0])
            self.assertNotIn(TOKEN, json.dumps(review))
            self.assertIsNone(self.manager.load(ACCOUNT))
            review["items"][0]["name"] = "caller copy tampered"
            # A changed file revision/size does not alter the stable reviewed item identity.
            self.exact(fixture, row=file(rev="abcupdated", size=777))
            receipt = pending.confirm(review["digest"])
            self.assertEqual(
                receipt,
                {
                    "connected": True,
                    "revision": 1,
                    "admitted_items": 1,
                    "provider_file_content_verified": False,
                },
            )
            current = self.manager.load(ACCOUNT)
            self.assertEqual(p.admitted_items(current.items), {FILE: "file"})
            self.assertEqual(current.subject, SUBJECT)
            self.assertEqual(current.expires_at, NOW + 14400)
            self.assertTrue(
                self.store.read_connection_current(
                    p.NAMESPACE, ACCOUNT, current.revision, current.account_epoch
                )
            )
            self.assertEqual(self.peer.load(ACCOUNT), prior)
            self.assertNotIn(b"private-email", self.manager.path.read_bytes())
            with self.assertRaises(ProviderError):
                pending.confirm(review["digest"])

    def test_team_root_picker_explicit_selection_approximate_limit_and_no_cursor(self):
        with self.fixture(role="work") as fixture, self.pending(fixture) as pending:
            account = self.sign_in(fixture, pending, TEAM_SPACE)
            self.assertEqual(account["root"], asdict(TEAM_SPACE))
            rows = [root_folder()] + [root_file(i) for i in range(21)]
            fixture.provider.pending.extend(
                [
                    account_response(TEAM_SPACE),
                    root_page(rows, TEAM_SPACE, more=True),
                    account_response(TEAM_SPACE),
                ]
            )
            found = pending.discover_root()
            self.assertTrue(found["root_only"])
            self.assertEqual(len(found["items"]), 20)
            self.assertEqual(found["coverage"]["local_omitted"], 2)
            self.assertTrue(found["coverage"]["provider_has_more"])
            self.assertNotIn(PRIVATE_CURSOR, json.dumps(found))
            self.assertNotIn("RootFileFixture_020", json.dumps(found))
            self.assertIsNone(self.manager.load(ACCOUNT))
            self.exact(fixture, TEAM_SPACE, selected=FOLDER, row=root_folder())
            review = pending.prepare([FOLDER])
            self.exact(fixture, TEAM_SPACE, selected=FOLDER, row=root_folder())
            pending.confirm(review["digest"])
            self.assertEqual(self.manager.load(ACCOUNT).root, TEAM_SPACE)
            self.assertEqual(p.admitted_items(self.manager.load(ACCOUNT).items), {FOLDER: "folder"})
            self.assertEqual(sum(call["path"] == LIST_PATH for call in fixture.provider.calls), 1)

    def test_scope_team_token_refresh_and_malformed_lifetime_refuse_before_identity(self):
        for change in (
            {"scope": "account_info.read files.metadata.read files.content.read"},
            {"scope": "account_info.read"},
            {"scope": "account_info.read\nfiles.metadata.read"},
            {"scope": "files.metadata.read account_info.read account_info.read"},
            {"refresh_token": "synthetic"},
            {"team_id": "dbtid:AnotherTeamFixture"},
            {"id_token": "synthetic"},
            {"expires_in": True},
            {"expires_in": 0},
            {"token_type": "basic"},
            {"account_id": "email@example.test"},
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

    def test_wrong_expected_subject_or_actual_role_or_token_identity_refuse(self):
        with (
            self.fixture(token_change={"account_id": WRONG_SUBJECT}) as fixture,
            self.pending(fixture, expected_account_id=SUBJECT) as pending,
        ):
            with self.assertRaisesRegex(ProviderError, "expected-account-mismatch"):
                pending.start()
            self.assertEqual(fixture.provider.calls, [])
        for role, value, code in (
            ("personal", identity(TEAM_USER), "account-role-mismatch"),
            ("work", identity(PERSONAL), "account-role-mismatch"),
            ("personal", identity(account_id=WRONG_SUBJECT), "account-identity"),
        ):
            with (
                self.subTest(role=role, code=code),
                self.fixture(role=role) as fixture,
                self.pending(fixture) as pending,
            ):
                fixture.provider.pending.append(account_response(value=value))
                with self.assertRaisesRegex(ProviderError, code):
                    pending.start()
                self.assertIsNone(self.manager.load(ACCOUNT))

    def test_denial_or_occupied_registered_port_no_exchange(self):
        with self.fixture(mode="denied") as fixture, self.pending(fixture) as pending:
            with self.assertRaisesRegex(ProviderError, "sign-in-denied"):
                pending.start()
            self.assertEqual(fixture.token_calls, [])
        with self.fixture() as fixture, socket.socket(socket.AF_INET, socket.SOCK_STREAM) as taken:
            taken.bind(("127.0.0.1", fixture.client.callback_port))
            taken.listen(1)
            with (
                self.pending(fixture) as pending,
                self.assertRaisesRegex(ProviderError, "registered-callback-unavailable"),
            ):
                pending.start()
            self.assertIsNone(fixture.auth)
            self.assertEqual(fixture.token_calls, [])

    def test_code_proof_binding_one_use_and_expiry(self):
        client = setup.PublicClient(CLIENT_ID, 8797, "personal")
        proof = setup._CodeProof(CODE, "synthetic-verifier", client, "a" * 64, 20.0)
        for other, binding, now in (
            (replace(client, callback_port=8798), "a" * 64, 10),
            (replace(client, account_role="work"), "a" * 64, 10),
            (client, "b" * 64, 10),
            (client, "a" * 64, 20),
        ):
            with self.assertRaises(ProviderError):
                proof.consume(other, binding, now)
        self.assertEqual(proof.consume(client, "a" * 64, 10), (CODE, "synthetic-verifier"))
        with self.assertRaises(ProviderError):
            proof.consume(client, "a" * 64, 10)

    def test_account_confirmation_wrong_digest_or_expiry_blocks_metadata(self):
        for expire in (False, True):
            with self.fixture() as fixture, self.pending(fixture) as pending:
                fixture.provider.pending.append(account_response())
                review = pending.start()
                if expire:
                    self.monotonic += setup.REVIEW_SECONDS
                with self.assertRaisesRegex(ProviderError, "account-review-changed-or-expired"):
                    pending.confirm_account(review["digest"] if expire else "a" * 64)
                self.assertEqual(len(fixture.provider.calls), 1)
                self.assertIsNone(self.manager.load(ACCOUNT))

    def test_picker_unknown_or_changed_item_refuses_without_admitting(self):
        for mode in ("unknown", "changed"):
            with self.fixture() as fixture, self.pending(fixture) as pending:
                self.sign_in(fixture, pending)
                fixture.provider.pending.extend(
                    [account_response(), root_page([root_folder()]), account_response()]
                )
                pending.discover_root()
                if mode == "unknown":
                    with self.assertRaisesRegex(ProviderError, "selection-invalid"):
                        pending.prepare([OTHER])
                else:
                    self.exact(
                        fixture,
                        selected=FOLDER,
                        row=root_folder(name="Moved", path_lower="/moved", path_display="/Moved"),
                    )
                    with self.assertRaisesRegex(ProviderError, "selected-item-changed"):
                        pending.prepare([FOLDER])
                self.assertIsNone(self.manager.load(ACCOUNT))

    def test_final_metadata_or_root_drift_and_revoke_fail_closed(self):
        for mode in ("rename", "root", "revoke"):
            with self.subTest(mode=mode), self.fixture() as fixture, self.pending(fixture) as pending:
                self.sign_in(fixture, pending)
                self.exact(fixture)
                review = pending.prepare([FILE])
                if mode == "rename":
                    self.exact(
                        fixture,
                        row=file(
                            name="renamed.pdf", path_lower="/work/notices/renamed.pdf", path_display=None
                        ),
                    )
                    code = "selected-item-changed"
                elif mode == "root":
                    fixture.provider.pending.append(account_response(value=identity(TEAM_USER)))
                    code = "root-or-team-changed"
                else:
                    self.manager.revoke(
                        ACCOUNT,
                        expected_revision=0,
                        expected_epoch=self.store.read_admission_epoch(p.NAMESPACE, ACCOUNT),
                    )
                    code = "owner-or-grant-changed"
                with self.assertRaisesRegex(ProviderError, code):
                    pending.confirm(review["digest"])
                self.assertIsNone(self.manager.load(ACCOUNT))

    def test_prior_identity_requires_explicit_replace_and_no_root_rebind(self):
        self.manager.publish(
            ACCOUNT,
            expected_revision=0,
            expected_epoch=self.store.read_admission_epoch(p.NAMESPACE, ACCOUNT),
            credentials={
                "subject": SUBJECT,
                "root": asdict(PERSONAL),
                "scopes": sorted(p.SCOPES),
                "items": [{"item_id": FILE, "kind": "file"}],
                "access_token": TOKEN,
                "expires_at": NOW + 600,
            },
        )
        with self.fixture() as fixture:
            with self.assertRaisesRegex(ProviderError, "explicit-replacement-required"):
                self.pending(fixture)
            self.assertEqual(fixture.token_calls, [])
        with self.fixture(role="work") as fixture, self.pending(fixture, replace_existing=True) as pending:
            fixture.provider.pending.append(account_response(TEAM_USER))
            with self.assertRaisesRegex(ProviderError, "prior-identity-mismatch"):
                pending.start()
            self.assertEqual(self.manager.load(ACCOUNT).root, PERSONAL)

    def config(self, client):
        profile = {
            "enabled": True,
            "client_id": client.client_id,
            "callback_port": client.callback_port,
            "account_role": client.account_role,
            "encryption_key_env": KEY_REF,
            "operations": [p.METADATA_GET, p.FOLDER_LIST],
        }
        path = self.root / "owner.json"
        path.write_text(
            json.dumps({"version": 1, "state_directory": str(self.root), "dropbox": profile}),
            encoding="utf-8",
        )
        return path, profile

    def test_private_terminal_explicit_account_picker_selection_and_cancel(self):
        with self.fixture() as fixture, self.pending(fixture) as pending:
            path, _ = self.config(fixture.client)
            fixture.provider.pending.extend(
                [account_response(), account_response(), root_page([root_folder()]), account_response()]
            )
            self.exact(fixture, selected=FOLDER, row=root_folder())
            visible = []

            def read(prompt):
                if prompt.startswith("Type USE ACCOUNT "):
                    return prompt.split(" to confirm")[0].removeprefix("Type ")
                if prompt.startswith("Type READ ONLY"):
                    return "READ ONLY"
                if prompt.startswith("Type LIST ROOT"):
                    return "LIST ROOT"
                if prompt.startswith("Choose exact item numbers"):
                    return "1"
                return ""  # Explicit cancellation at final digest.

            with (
                patch(
                    "imperium.pilot.config.build_dropbox_services",
                    return_value=(self.manager, None, p.CAPABILITIES),
                ),
                patch.object(setup, "DropboxSetup", return_value=pending),
            ):
                result = setup.interactive_setup(
                    path,
                    ACCOUNT,
                    fixture.client,
                    discover=True,
                    replace_existing=False,
                    tty=True,
                    read=read,
                    write=visible.append,
                )
            self.assertTrue(result["cancelled"])
            self.assertIsNone(self.manager.load(ACCOUNT))
            self.assertNotIn(TOKEN, " ".join(visible))
            self.assertNotIn(PRIVATE_CURSOR, " ".join(visible))
            self.assertIn("one filtered direct root page", " ".join(visible))

    def test_private_tty_client_config_and_confirm_before_browser(self):
        with self.fixture() as fixture, self.pending(fixture) as pending:
            path, profile = self.config(fixture.client)
            self.assertIsNone(setup._client_config({"dropbox": profile}, fixture.client))
            for bad in (
                profile | {"callback_port": 8798},
                profile | {"account_role": "work"},
                profile | {"client_secret": "synthetic"},
                profile | {"operations": ["dropbox.download"]},
            ):
                with self.assertRaises(ProviderError):
                    setup._client_config({"dropbox": bad}, fixture.client)
            with self.assertRaises(ProviderError):
                setup._client_config(
                    {"dropbox": profile, "slack": {"auth_token_env": KEY_REF}}, fixture.client
                )
            with self.assertRaises(ProviderError):
                setup._client_config(
                    {"dropbox": profile, "peer": {"client_id": fixture.client.client_id}}, fixture.client
                )
            with (
                patch(
                    "imperium.pilot.config.build_dropbox_services",
                    return_value=(self.manager, None, p.CAPABILITIES),
                ),
                patch.object(setup, "DropboxSetup", return_value=pending),
            ):
                with self.assertRaisesRegex(ProviderError, "private-terminal-required"):
                    setup.interactive_setup(
                        path,
                        ACCOUNT,
                        fixture.client,
                        discover=True,
                        replace_existing=False,
                        tty=False,
                        read=lambda _: "READ ONLY",
                        write=lambda _: None,
                    )
                result = setup.interactive_setup(
                    path,
                    ACCOUNT,
                    fixture.client,
                    discover=True,
                    replace_existing=False,
                    tty=True,
                    read=lambda _: "",
                    write=lambda _: None,
                )
            self.assertTrue(result["cancelled"])
            self.assertEqual(fixture.token_calls, [])
            self.assertIsNone(fixture.auth)

    def test_token_redirect_rate_limit_and_root_migration_never_retry(self):
        for status in (302, 429):
            with (
                self.fixture(
                    token_status=status,
                    token_headers={"Location": "https://example.invalid/no-fetch", "Retry-After": "60"},
                ) as fixture,
                self.pending(fixture) as pending,
            ):
                with self.assertRaises(ProviderError):
                    pending.start()
                self.assertEqual(fixture.token_calls, [TOKEN_PATH])
                self.assertEqual(fixture.provider.calls, [])
        with self.fixture() as fixture, self.pending(fixture) as pending:
            self.sign_in(fixture, pending)
            fixture.provider.pending.extend(
                [
                    account_response(),
                    metadata_response(
                        value={
                            "error": {
                                ".tag": "invalid_root",
                                "invalid_root": {".tag": "user", "root_namespace_id": "999999"},
                            }
                        },
                        status=422,
                    ),
                ]
            )
            with self.assertRaisesRegex(ProviderError, "root-changed"):
                pending.prepare([FILE])
            self.assertEqual(len(fixture.provider.calls), 3)
            self.assertIsNone(self.manager.load(ACCOUNT))

    def test_revoke_during_final_provider_response_never_publishes(self):
        with self.fixture() as fixture, self.pending(fixture) as pending:
            self.sign_in(fixture, pending)
            self.exact(fixture)
            review = pending.prepare([FILE])

            def revoke():
                self.manager.revoke(
                    ACCOUNT,
                    expected_revision=0,
                    expected_epoch=self.store.read_admission_epoch(p.NAMESPACE, ACCOUNT),
                )

            fixture.provider.pending.extend([account_response(), metadata_response(hook=revoke)])
            with self.assertRaisesRegex(ProviderError, "owner-or-grant-changed"):
                pending.confirm(review["digest"])
            self.assertIsNone(self.manager.load(ACCOUNT))
            self.assertEqual(self.manager.revision(ACCOUNT), 1)

    def test_existing_owner_lock_blocks_before_protected_manager_or_browser(self):
        from imperium.pilot.supervision import RuntimeLock

        client = setup.PublicClient(CLIENT_ID, 8797, "personal")
        path, _ = self.config(client)
        guard = RuntimeLock(self.root / "runtime/worker.lock")
        self.assertTrue(guard.claim())
        try:
            with patch("imperium.pilot.config.build_dropbox_services") as builder:
                with self.assertRaisesRegex(ProviderError, "owner-worker-active"):
                    setup.interactive_setup(
                        path,
                        ACCOUNT,
                        client,
                        discover=True,
                        replace_existing=False,
                        tty=True,
                        read=lambda _: "READ ONLY",
                        write=lambda _: None,
                    )
                builder.assert_not_called()
        finally:
            guard.close()
