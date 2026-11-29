"""Disposable Google Tasks create OAuth callback/metadata/CAS fixtures only."""

from base64 import urlsafe_b64encode
from contextlib import closing, contextmanager, redirect_stderr, redirect_stdout
from dataclasses import replace
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import StringIO
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from threading import Thread
import time
import unittest
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlencode, urlsplit

import requests
from cryptography.fernet import Fernet

from imperium.pilot import (
    google_tasks_create_setup as setup,
    google_sheets_oauth as oauth,
    google_tasks_create_provider as write,
    google_tasks_provider as read,
)
from imperium.pilot.google_tasks_create_connection import GoogleTasksCreateConnectionStore
from imperium.pilot.google_tasks_connection import GoogleTasksConnectionStore
from imperium.pilot.contracts import ProviderError
from imperium.pilot.supervision import RuntimeLock
from test_pilot_google_tasks_setup import CLIENT, CODE, EMAIL, identity, reads, LocalSession
from test_pilot_google_tasks_provider import (
    ACCOUNT,
    SUBJECT,
    TOKEN,
    LIST,
    NOW,
    META_PATH,
    IDENTITY_PATH,
    PRIVATE_TITLE,
    FixtureServer,
)

CALLBACK = "/tasks-create/oauth/callback"
COMPLETE = "/tasks-create/oauth/complete"
TOKEN_REPLY = {
    "token_type": "Bearer",
    "access_token": TOKEN,
    "scope": " ".join(sorted(write.SCOPES)),
    "expires_in": 3600,
}


def proof(profile="tasks-create"):
    consent = oauth.ConsentSession(CLIENT, 43210, EMAIL, profile=profile)
    q = parse_qs(urlsplit(consent.url).query)
    assert consent.accept(
        urlsplit(consent.redirect_uri).path + "?" + urlencode({"state": q["state"][0], "code": CODE}),
        consent.host,
    )
    return consent.take()


def actual_callback(client=CLIENT, expected_email=EMAIL, **kwargs):
    observed = {}
    threads = []

    def opener(url):
        parsed = urlsplit(url)
        q = parse_qs(parsed.query)
        observed["query"] = q
        observed["endpoint"] = f"{parsed.scheme}://{parsed.netloc}{parsed.path}"

        def simulate():
            with requests.Session() as http:
                http.trust_env = False
                callback = q["redirect_uri"][0]
                args = {"state": q["state"][0], "code": CODE}
                observed["readonly_status"] = http.get(
                    callback.replace(CALLBACK, "/tasks/oauth/callback"), params=args, timeout=3
                ).status_code
                observed["wrong_state"] = http.get(
                    callback, params=args | {"state": "wrong"}, timeout=3
                ).status_code
                result = http.get(callback, params=args | {"scope": "not-authority"}, timeout=3)
                observed.update(
                    status=result.status_code,
                    clean=result.url,
                    body=result.text,
                    cache=result.headers["Cache-Control"],
                )

        thread = Thread(target=simulate, daemon=True)
        threads.append(thread)
        thread.start()
        return True

    result = oauth.await_consent(
        client, expected_email, profile=kwargs.get("profile", "tasks-create"), opener=opener, seconds=5
    )
    for thread in threads:
        thread.join(5)
        assert not thread.is_alive()
    return result, observed


@contextmanager
def token_server(payload):
    calls = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            calls.append(
                (
                    self.path,
                    parse_qs(self.rfile.read(int(self.headers["Content-Length"])).decode()),
                    self.headers.get("Cookie"),
                )
            )
            data = json.dumps(payload).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    thread = Thread(target=lambda: server.serve_forever(poll_interval=0.01), daemon=True)
    thread.start()
    try:
        with patch.object(oauth, "TOKEN_URL", f"http://127.0.0.1:{server.server_port}/token"):
            yield calls
    finally:
        server.shutdown()
        server.server_close()
        thread.join(2)
        assert not thread.is_alive()


class OAuthCreateTests(unittest.TestCase):
    def test_exact_real_loopback_callback_distinct_scope_pkce_one_use(self):
        result, observed = actual_callback()
        self.assertEqual(observed["endpoint"], oauth.AUTHORIZE_URL)
        q = observed["query"]
        self.assertEqual(set(q["scope"][0].split()), write.SCOPES)
        self.assertNotIn(read.TASKS_READ_SCOPE, q["scope"][0])
        self.assertNotIn("include_granted_scopes", q)
        self.assertEqual(q["access_type"], ["online"])
        self.assertEqual(q["code_challenge_method"], ["S256"])
        self.assertEqual(
            (observed["readonly_status"], observed["wrong_state"], observed["status"]), (400, 400, 200)
        )
        self.assertTrue(observed["clean"].endswith(COMPLETE))
        self.assertIn("broader task access", observed["body"])
        self.assertNotIn(CODE, observed["body"])
        self.assertEqual(observed["cache"], "no-store")
        code, verifier = result.take()
        self.assertEqual(code, CODE)
        self.assertEqual(
            urlsafe_b64encode(sha256(verifier.encode()).digest()).decode().rstrip("="), q["code_challenge"][0]
        )
        with self.assertRaisesRegex(ProviderError, "session-expired"):
            result.take()

    def test_cross_profile_refusal_and_actual_token_exchange_exact_scopes(self):
        for peer in ("tasks", "sheets", "contacts", "slides", "classroom", "forms"):
            for origin, target in ((peer, "tasks-create"), ("tasks-create", peer)):
                fail = Mock()
                with self.assertRaisesRegex(ProviderError, "oauth-code-invalid"):
                    oauth.exchange(CLIENT, proof(origin), session=fail, profile=target)
                fail.request.assert_not_called()
        for value, error in (
            (TOKEN_REPLY, None),
            (TOKEN_REPLY | {"scope": " ".join(sorted(read.SCOPES))}, "scopes-unverified"),
            (
                TOKEN_REPLY | {"scope": TOKEN_REPLY["scope"] + " " + read.TASKS_READ_SCOPE},
                "scopes-unverified",
            ),
            (TOKEN_REPLY | {"refresh_token": "unexpected"}, "token-invalid"),
            (TOKEN_REPLY | {"expires_in": 0}, "expiry-invalid"),
        ):
            with token_server(value) as calls:
                item = proof()
                if error:
                    with self.assertRaisesRegex(ProviderError, error):
                        oauth.exchange(CLIENT, item, clock=lambda: NOW, profile="tasks-create")
                else:
                    candidate = oauth.exchange(CLIENT, item, clock=lambda: NOW, profile="tasks-create")
                    self.assertEqual(candidate.scopes, write.SCOPES)
                    self.assertEqual(candidate.expires_at, NOW + 3600)
                self.assertEqual(len(calls), 1)
                path, fields, cookie = calls[0]
                self.assertEqual(path, "/token")
                self.assertIsNone(cookie)
                self.assertEqual(
                    set(fields),
                    {"grant_type", "client_id", "client_secret", "redirect_uri", "code", "code_verifier"},
                )
                self.assertEqual(fields["grant_type"], ["authorization_code"])
                self.assertTrue(fields["redirect_uri"][0].endswith(CALLBACK))
                self.assertEqual(fields["code"], [CODE])
                with self.assertRaisesRegex(ProviderError, "session-expired"):
                    oauth.exchange(CLIENT, item, profile="tasks-create")


class FenceHost:
    """Disposable separate write mirror; production registry is not used."""

    def __init__(self, root):
        self.path = root / "pilot.sqlite3"
        self.now = NOW
        with self.db() as db:
            db.execute(
                "CREATE TABLE create_admission(account TEXT PRIMARY KEY, owner_epoch INTEGER, admission_epoch INTEGER, revision INTEGER, event TEXT, eligible INTEGER)"
            )
            db.execute("INSERT INTO create_admission VALUES(?,?,?,?,?,?)", (ACCOUNT, 7, 4, 0, None, 1))

    @contextmanager
    def db(self):
        with closing(sqlite3.connect(self.path)) as db:
            db.row_factory = sqlite3.Row
            with db:
                yield db

    def account(self, owner):
        with self.db() as db:
            row = db.execute("SELECT * FROM create_admission WHERE account=?", (owner,)).fetchone()
        return {
            "enabled": row["eligible"],
            "provisioned": True,
            "sms_provider": "fixture",
            "epoch": row["owner_epoch"],
        }

    def fence(self, owner):
        with self.db() as db:
            row = db.execute(
                "SELECT * FROM create_admission WHERE account=? AND eligible=1", (owner,)
            ).fetchone()
        return (
            setup.CreateAdmissionFence(
                row["owner_epoch"], row["admission_epoch"], row["revision"], row["event"]
            )
            if row
            else None
        )

    def epoch(self, owner):
        fence = self.fence(owner)
        return fence.admission_epoch if fence else None

    def clock(self):
        return self.now

    def change(self, namespace, owner, expected, revision, event):
        assert namespace == write.NAMESPACE
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT * FROM create_admission WHERE account=? AND eligible=1", (owner,)
            ).fetchone()
            if row is None or row["admission_epoch"] != expected or row["revision"] + 1 != revision:
                return None
            db.execute(
                "UPDATE create_admission SET owner_epoch=owner_epoch+1,admission_epoch=admission_epoch+1,revision=?,event=? WHERE account=?",
                (revision, event, owner),
            )
            return expected + 1

    def change_owner(self):
        with self.db() as db:
            db.execute(
                "UPDATE create_admission SET owner_epoch=owner_epoch+1,admission_epoch=admission_epoch+1"
            )


class SetupCreateTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.state = self.root / "state"
        self.state.mkdir()
        self.host = FenceHost(self.state)
        self.manager = GoogleTasksCreateConnectionStore(
            self.state / "google-tasks-create",
            Fernet.generate_key(),
            current_epoch=self.host.epoch,
            on_change=self.host.change,
            clock=self.host.clock,
        )
        self.candidate = oauth.TokenCandidate(TOKEN, write.SCOPES, NOW + 3600)
        self.ready = True
        self.events = []
        self.elapsed = 0.0
        self.client = self.root / "create-client.json"
        self.client.write_text(
            json.dumps(
                {
                    "installed": {
                        "client_id": CLIENT.client_id,
                        "client_secret": CLIENT.client_secret,
                        "auth_uri": oauth.AUTHORIZE_URL,
                        "token_uri": oauth.TOKEN_URL,
                    }
                }
            ),
            encoding="utf-8",
        )
        self.config = {
            "state_directory": "state",
            "google_tasks_create": {
                "enabled": True,
                "operations": [write.CREATE],
                "client_id": CLIENT.client_id,
                "client_secrets_file": str(self.client),
                "encryption_key_env": "VANCE_GOOGLE_TASKS_CREATE_ENCRYPTION_KEY",
            },
            "google_tasks": {
                "enabled": True,
                "operations": [read.METADATA],
                "client_id": "fixture-read.apps.googleusercontent.com",
                "client_secrets_file": str(self.root / "read-client.json"),
                "encryption_key_env": "VANCE_GOOGLE_TASKS_ENCRYPTION_KEY",
            },
        }

    def profile(self, config=None):
        return setup.validate_profile(
            self.config if config is None else config,
            self.root / "config.json",
            checkout_root=self.root / "repo",
        )

    def initial(self, review):
        self.events.append(("initial", review))
        return True

    def acquire(self, review):
        self.events.append(("consent", review))
        return self.candidate

    def final(self, review):
        self.events.append(("final", review))
        return True

    def args(self, session=None, **override):
        return (
            dict(
                store=self.host,
                manager=self.manager,
                account_id=ACCOUNT,
                tasklist_ids=(LIST,),
                expected_email=EMAIL,
                current_fence=self.host.fence,
                write_host_ready=lambda: self.ready,
                confirm_initial=self.initial,
                acquire_candidate=self.acquire,
                confirm_admission=self.final,
                session=session,
                monotonic=lambda: self.elapsed,
            )
            | override
        )

    def run_setup(self, session=None, **override):
        return setup.setup_owner_tasks_create(**self.args(session, **override))

    @contextmanager
    def fixture(self, responses):
        server = FixtureServer(responses)
        server.thread.start()
        try:
            with LocalSession(server) as session:
                yield session, server
            self.assertFalse(server.unexpected)
            self.assertEqual(server.responses, [])
            for call in server.calls:
                self.assertEqual(call["method"], "GET")
                self.assertIn(call["path"], {IDENTITY_PATH, META_PATH})
                self.assertEqual(call["authorization"], "Bearer " + TOKEN)
        finally:
            server.close()

    def test_exact_fixture_end_to_end_oauth_metadata_two_reviews_publish(self):
        captured = {}

        def acquire(review):
            self.events.append(("consent", review))

            def consent(client, email, **kwargs):
                self.assertEqual(client.client_id, CLIENT.client_id)
                proof_value, obs = actual_callback(client, email, **kwargs)
                captured.update(obs)
                return proof_value

            def exchange(client, proof_value, **kwargs):
                with token_server(TOKEN_REPLY) as calls:
                    result = oauth.exchange(client, proof_value, **kwargs)
                captured["token_calls"] = len(calls)
                return result

            return setup.acquire_desktop_candidate(
                self.profile(),
                review,
                write_host_ready=lambda: self.ready,
                consent=consent,
                token_exchange=exchange,
                clock=lambda: NOW,
            )

        with self.fixture(reads() + reads()) as (session, server):
            result = self.run_setup(session, acquire_candidate=acquire)
        self.assertEqual(
            [call["path"] for call in server.calls], [IDENTITY_PATH, META_PATH, IDENTITY_PATH] * 2
        )
        self.assertEqual(captured["token_calls"], 1)
        self.assertEqual([event[0] for event in self.events], ["initial", "consent", "final"])
        first, final = self.events[0][1], self.events[-1][1]
        self.assertEqual(first.scopes, tuple(sorted(write.SCOPES)))
        self.assertIn("delete all tasks", first.provider_scope_disclosure)
        self.assertFalse(first.setup_creates_any_task)
        self.assertEqual(final.verified_subject, SUBJECT)
        self.assertEqual(final.tasklist_ids, (LIST,))
        self.assertEqual(final.lists[0].title, PRIVATE_TITLE)
        self.assertTrue(result["saved_authorization"])
        self.assertFalse(result["create_action_verified"])
        self.assertEqual(self.manager.load(ACCOUNT).tasklist_ids, (LIST,))
        self.assertEqual(self.host.fence(ACCOUNT), setup.CreateAdmissionFence(8, 5, 1, "connected"))
        raw = self.manager.path.read_bytes()
        self.assertNotIn(TOKEN.encode(), raw)
        self.assertNotIn(PRIVATE_TITLE.encode(), raw)
        self.assertNotIn(SUBJECT.encode(), raw)

    def test_closed_profile_and_peer_config_refuse_aliases_before_open(self):
        self.assertEqual(self.profile().client_id, CLIENT.client_id)
        own = dict(self.config["google_tasks_create"])
        for changes in (
            {"operations": [read.METADATA]},
            {"client_id": self.config["google_tasks"]["client_id"]},
            {"client_secrets_file": self.config["google_tasks"]["client_secrets_file"]},
            {"encryption_key_env": "VANCE_GOOGLE_TASKS_ENCRYPTION_KEY"},
            {"client_secret": "not allowed"},
            {"client_secrets_file": str(self.state / "inside.json")},
        ):
            with self.assertRaisesRegex(ProviderError, "profile-unavailable"):
                self.profile(self.config | {"google_tasks_create": own | changes})
        refs = {
            own["encryption_key_env"]: "synthetic-key-same",
            self.config["google_tasks"]["encryption_key_env"]: "synthetic-key-same",
        }
        with patch.dict("os.environ", refs):
            with self.assertRaisesRegex(ProviderError, "profile-unavailable"):
                self.profile()
        with self.assertRaisesRegex(ProviderError, "peer-client-collision"):
            oauth.assert_classroom_peer_config(self.config, "google_tasks", own_client_id=CLIENT.client_id)

    def test_not_ready_or_initial_cancel_refuses_before_candidate_or_provider(self):
        fail = Mock(side_effect=AssertionError("must not acquire"))
        self.ready = False
        with self.assertRaisesRegex(ProviderError, "write-host-required"):
            self.run_setup(acquire_candidate=fail)
        review = setup.InitialReview(ACCOUNT, EMAIL, (LIST,), None, False)
        with patch.object(setup, "load_client", side_effect=AssertionError("must not open")):
            with self.assertRaisesRegex(ProviderError, "write-host-required"):
                setup.acquire_desktop_candidate(self.profile(), review, write_host_ready=lambda: False)
        self.ready = True
        with self.assertRaisesRegex(ProviderError, "cancelled"):
            self.run_setup(confirm_initial=lambda _: False, acquire_candidate=fail)
        fail.assert_not_called()
        self.assertIsNone(self.manager.load(ACCOUNT))

    def test_host_gate_lost_after_local_consent_never_exchanges(self):
        review = setup.InitialReview(ACCOUNT, EMAIL, (LIST,), None, False)
        fail = Mock(side_effect=AssertionError("must not exchange"))

        def consent(client, email, **kwargs):
            self.ready = False
            return proof()

        with self.assertRaisesRegex(ProviderError, "write-host-required"):
            setup.acquire_desktop_candidate(
                self.profile(),
                review,
                write_host_ready=lambda: self.ready,
                consent=consent,
                token_exchange=fail,
            )
        fail.assert_not_called()

    def test_readonly_wrong_expired_candidate_or_uninitialized_fence_no_http(self):
        for candidate in (
            replace(self.candidate, scopes=read.SCOPES),
            replace(self.candidate, expires_at=NOW),
            replace(self.candidate, scopes=write.SCOPES | {read.TASKS_READ_SCOPE}),
        ):
            with self.assertRaisesRegex(ProviderError, "token-unavailable"):
                self.run_setup(acquire_candidate=lambda _: candidate)
        fail = Mock(side_effect=AssertionError("must not acquire"))
        with self.assertRaisesRegex(ProviderError, "fence-unavailable"):
            self.run_setup(current_fence=lambda _: None, acquire_candidate=fail)
        fail.assert_not_called()
        self.assertIsNone(self.manager.load(ACCOUNT))

    def test_wrong_subject_or_email_refused_before_metadata(self):
        with self.fixture([identity(email="other@example.test")]) as (session, _):
            with self.assertRaisesRegex(ProviderError, "identity-mismatch"):
                self.run_setup(session)
        with self.fixture([identity(sub="different-subject")]) as (session, _):
            with self.assertRaisesRegex(ProviderError, "identity-mismatch"):
                self.run_setup(session, expected_subject=SUBJECT)
        self.assertIsNone(self.manager.load(ACCOUNT))

    def test_final_cancel_meta_change_or_owner_epoch_change_no_publish(self):
        with self.fixture(reads()) as (session, _):
            with self.assertRaisesRegex(ProviderError, "cancelled-after-consent"):
                self.run_setup(session, confirm_admission=lambda _: False)
        with self.fixture(reads() + reads(title="Changed label")) as (session, _):
            with self.assertRaisesRegex(ProviderError, "list-changed"):
                self.run_setup(session)

        def change(_):
            self.host.change_owner()
            return True

        with self.fixture(reads()) as (session, _):
            with self.assertRaisesRegex(ProviderError, "connection-changed"):
                self.run_setup(session, confirm_admission=change)
        self.assertIsNone(self.manager.load(ACCOUNT))

    def test_staged_publication_late_owner_fence_cas_never_admits_grant(self):
        original = self.manager._on_change

        def late(namespace, account, epoch, revision, event):
            # The protected grant is staged, not yet readable. An owner epoch
            # transition before central CAS must deny publication.
            self.assertIsNone(self.manager.load(ACCOUNT))
            self.host.change_owner()
            return original(namespace, account, epoch, revision, event)

        with (
            self.fixture(reads() + reads()) as (session, _),
            patch.object(self.manager, "_on_change", side_effect=late),
        ):
            with self.assertRaises(ProviderError):
                self.run_setup(session)
        self.assertIsNone(self.manager.load(ACCOUNT))
        self.assertEqual(self.host.fence(ACCOUNT).revision, 0)

    def test_independent_readonly_peer_and_explicit_replace_subject_pin(self):
        peer_epoch = [0]

        def peer_change(namespace, owner, prior, revision, event):
            self.assertEqual(namespace, read.NAMESPACE)
            peer_epoch[0] += 1
            return peer_epoch[0]

        peer = GoogleTasksConnectionStore(
            self.state / "google-tasks",
            Fernet.generate_key(),
            current_epoch=lambda _: peer_epoch[0],
            on_change=peer_change,
            clock=self.host.clock,
        )
        peer.publish(
            ACCOUNT,
            expected_revision=0,
            expected_epoch=0,
            credentials={
                "subject": SUBJECT,
                "scopes": sorted(read.SCOPES),
                "tasklist_ids": [LIST],
                "access_token": "fixture-read-token",
                "expires_at": NOW + 3600,
            },
        )
        with self.fixture(reads() + reads()) as (session, _):
            self.run_setup(session)
        with self.assertRaisesRegex(ProviderError, "explicit-replacement-required"):
            self.run_setup()
        with self.fixture([identity(sub="changed-subject")]) as (session, _):
            with self.assertRaisesRegex(ProviderError, "identity-mismatch"):
                self.run_setup(session, replace_existing=True)
        self.assertEqual(self.manager.load(ACCOUNT).revision, 1)
        self.assertEqual(peer.load(ACCOUNT).revision, 1)
        self.assertEqual(peer_epoch[0], 1)

    def test_expired_final_review_and_worker_lock(self):
        def expire(_):
            self.elapsed += setup.REVIEW_SECONDS + 1
            return True

        with self.fixture(reads()) as (session, _):
            with self.assertRaisesRegex(ProviderError, "deadline"):
                self.run_setup(session, confirm_admission=expire)
        lock = RuntimeLock(self.state / "runtime/worker.lock")
        self.assertTrue(lock.claim())
        try:
            with self.assertRaisesRegex(ProviderError, "owner-worker-active"):
                self.run_setup()
        finally:
            lock.close()
        self.assertIsNone(self.manager.load(ACCOUNT))

    def test_cli_noninteractive_refuses_before_configuration_or_credentials(self):
        stderr = StringIO()
        with (
            redirect_stderr(stderr),
            patch.object(setup, "load_client", side_effect=AssertionError("must not open")),
            patch("sys.stdin", StringIO()),
        ):
            self.assertEqual(
                setup.main(
                    [
                        "--config",
                        "absent.json",
                        "--account",
                        ACCOUNT,
                        "--tasklist-id",
                        LIST,
                        "--expected-email",
                        EMAIL,
                    ]
                ),
                1,
            )
        self.assertIn("private interactive", stderr.getvalue())


class TTY(StringIO):
    def isatty(self):
        return True


class RealCreateCliTests(unittest.TestCase):
    """Actual Store central admission and host builder; all HTTP disposable."""

    def setUp(self):
        from imperium.pilot.store import Store
        from imperium.pilot import tasks_create_admission as admission

        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.state = self.root / "state"
        self.state.mkdir()
        self.store = Store(self.state / "pilot.sqlite3")
        self.admission = admission
        self.store.register(ACCOUNT, "+12025550101", "+12025550102", "AC" + "a" * 32, "UTC")
        self.store.set_provisioned(ACCOUNT, verified=True)
        with self.store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id=?", (ACCOUNT,))
        self.key = Fernet.generate_key().decode()
        self.config_path = self.root / "config.json"
        self.client = self.root / "create-client.json"
        self.client.write_text(
            json.dumps(
                {
                    "installed": {
                        "client_id": CLIENT.client_id,
                        "client_secret": CLIENT.client_secret,
                        "auth_uri": oauth.AUTHORIZE_URL,
                        "token_uri": oauth.TOKEN_URL,
                    }
                }
            ),
            encoding="utf-8",
        )
        self.config = {
            "version": 1,
            "state_directory": str(self.state),
            "google_tasks_create": {
                "enabled": True,
                "operations": [write.CREATE],
                "client_id": CLIENT.client_id,
                "client_secrets_file": str(self.client),
                "encryption_key_env": "VANCE_GOOGLE_TASKS_CREATE_CLI_FIXTURE_ENCRYPTION_KEY",
            },
        }
        self.config_path.write_text(json.dumps(self.config), encoding="utf-8")
        self.env = patch.dict(
            "os.environ", {self.config["google_tasks_create"]["encryption_key_env"]: self.key}
        )
        self.env.start()
        self.addCleanup(self.env.stop)
        self.calls = []

    def manager(self, *, change=None):
        return GoogleTasksCreateConnectionStore(
            self.state / "google-tasks-create",
            self.key,
            current_epoch=lambda owner: self.admission.admission_epoch(self.store, owner),
            on_change=change or (lambda *values: self.admission.apply_change(self.store, *values)),
            clock=self.store.clock,
        )

    def command(self, *mode):
        return ["--config", str(self.config_path), "--account", ACCOUNT, *mode]

    def connect_args(self, *extra):
        return self.command("--tasklist-id", LIST, "--expected-email", EMAIL, *extra)

    def invoke(self, args, answers):
        out, err = TTY(), StringIO()
        with (
            patch("sys.stdin", TTY()),
            redirect_stdout(out),
            redirect_stderr(err),
            patch("builtins.input", side_effect=answers),
        ):
            result = setup.main(args)
        for secret in (TOKEN, self.key, CLIENT.client_secret, CODE):
            self.assertNotIn(secret, out.getvalue() + err.getvalue())
        return result, out.getvalue(), err.getvalue()

    @contextmanager
    def oauth_and_metadata(self, responses):
        from imperium.pilot import google_tasks_setup as metadata_transport

        server = FixtureServer(responses)
        server.thread.start()
        original = setup.acquire_desktop_candidate

        def acquire(profile, review, **kwargs):
            def consent(client, email, **nested):
                proof_value, observed = actual_callback(client, email, **nested)
                self.calls.append(observed["clean"])
                return proof_value

            def exchange(client, proof_value, **nested):
                with token_server(TOKEN_REPLY) as token_calls:
                    candidate = oauth.exchange(client, proof_value, **nested)
                self.assertEqual(len(token_calls), 1)
                return candidate

            return original(profile, review, consent=consent, token_exchange=exchange, **kwargs)

        try:
            base = f"http://127.0.0.1:{server.server.server_port}"
            with (
                patch.object(metadata_transport, "API", base + "/tasks/v1"),
                patch.object(metadata_transport, "USERINFO_URL", base + IDENTITY_PATH),
                patch.object(setup, "acquire_desktop_candidate", side_effect=acquire),
            ):
                yield server
            self.assertFalse(server.unexpected)
            self.assertEqual(server.responses, [])
        finally:
            server.close()

    def test_actual_cli_approved_setup_then_local_revoke_no_task_or_server_revoke(self):
        with self.oauth_and_metadata(reads() + reads()) as server:
            code, stdout, stderr = self.invoke(self.connect_args(), ["ALLOW TASK CREATE", "SAVE TASK CREATE"])
        self.assertEqual(code, 0, stderr)
        self.assertIn("delete all tasks", stdout)
        self.assertIn("Verified Google subject", stdout)
        self.assertIn("No task was created", stdout)
        self.assertEqual(len(server.calls), 6)
        self.assertEqual(self.manager().load(ACCOUNT).subject, SUBJECT)
        first = self.admission.current_fence(self.store, ACCOUNT)
        self.assertEqual(first.event, "connected")
        # A duplicate without explicit replacement is refused before consent.
        with patch.object(
            setup, "acquire_desktop_candidate", side_effect=AssertionError("duplicate consent")
        ):
            code, _, err = self.invoke(self.connect_args(), [])
        self.assertEqual(code, 1)
        self.assertIn("explicit-replacement", err)
        self.client.unlink()
        self.config["google_tasks_create"]["enabled"] = False
        self.config_path.write_text(json.dumps(self.config), encoding="utf8")
        with (
            patch.object(
                setup, "acquire_desktop_candidate", side_effect=AssertionError("no OAuth on revoke")
            ),
            patch.object(
                GoogleTasksCreateConnectionStore,
                "_decode",
                side_effect=AssertionError("no plaintext token for revoke"),
            ),
            patch("requests.Session.send", side_effect=AssertionError("no provider on revoke")),
        ):
            code, stdout, stderr = self.invoke(self.command("--revoke"), ["REMOVE LOCAL TASK CREATE"])
        self.assertEqual(code, 0, stderr)
        self.assertIn("not revoked at Google", stdout)
        self.assertIsNone(self.manager().load(ACCOUNT))
        latest = self.admission.current_fence(self.store, ACCOUNT)
        self.assertEqual((latest.event, latest.revision), ("revoked", first.revision + 1))
        with patch("requests.Session.send", side_effect=AssertionError("no network")):
            code, stdout, stderr = self.invoke(self.command("--revoke"), [])
        self.assertEqual(code, 0, stderr)
        self.assertIn("No saved local", stdout)
        self.assertEqual(self.admission.current_fence(self.store, ACCOUNT), latest)

    def test_actual_cli_init_cancel_and_failed_final_no_saved_grant(self):
        with patch.object(
            setup, "acquire_desktop_candidate", side_effect=AssertionError("consent not allowed")
        ):
            code, _, err = self.invoke(self.connect_args(), ["NO"])
        self.assertEqual(code, 1)
        self.assertIn("cancelled", err)
        self.assertIsNone(self.manager().load(ACCOUNT))
        with self.oauth_and_metadata(reads()) as server:
            code, _, err = self.invoke(self.connect_args(), ["ALLOW TASK CREATE", "NO"])
        self.assertEqual(code, 1)
        self.assertIn("cancelled-after-consent", err)
        self.assertEqual(len(server.calls), 3)
        self.assertIsNone(self.manager().load(ACCOUNT))

    def test_actual_cli_pending_stage_blocks_new_consent_but_explicit_local_remove(self):
        first = self.admission.current_fence(self.store, ACCOUNT)
        manager = self.manager(change=lambda *values: None)
        with self.assertRaises(ProviderError):
            manager.publish(
                ACCOUNT,
                expected_revision=first.revision,
                expected_epoch=first.admission_epoch,
                credentials={
                    "subject": SUBJECT,
                    "scopes": sorted(write.SCOPES),
                    "tasklist_ids": [LIST],
                    "access_token": TOKEN,
                    "expires_at": time.time() + 600,
                },
            )
        self.assertEqual(manager.status(ACCOUNT)["reason"], "pending-connect")
        self.assertEqual(self.admission.current_fence(self.store, ACCOUNT), first)
        with patch.object(
            setup,
            "acquire_desktop_candidate",
            side_effect=AssertionError("abandoned stage must not resume consent"),
        ):
            code, _, err = self.invoke(self.connect_args(), [])
        self.assertEqual(code, 1)
        self.assertIn("connection-unavailable", err)
        with (
            patch("requests.Session.send", side_effect=AssertionError("no external revoke")),
            patch.object(
                GoogleTasksCreateConnectionStore, "_decode", side_effect=AssertionError("no token decode")
            ),
        ):
            code, _, err = self.invoke(self.command("--revoke"), ["REMOVE LOCAL TASK CREATE"])
        self.assertEqual(code, 0, err)
        self.assertEqual(self.admission.current_fence(self.store, ACCOUNT).revision, 2)
        self.assertIsNone(self.manager().load(ACCOUNT))

    def test_actual_cli_fence_owner_epoch_changes_after_staging_no_admission(self):
        original = self.admission.apply_change

        def race(store, *values, **kwargs):
            with self.store.db() as db:
                db.execute("UPDATE accounts SET epoch=epoch+1 WHERE id=?", (ACCOUNT,))
            return original(store, *values, **kwargs)

        with (
            self.oauth_and_metadata(reads() + reads()),
            patch.object(self.admission, "apply_change", side_effect=race),
        ):
            code, _, err = self.invoke(self.connect_args(), ["ALLOW TASK CREATE", "SAVE TASK CREATE"])
        self.assertEqual(code, 1)
        self.assertIn("publication-pending", err)
        self.assertEqual(self.admission.current_fence(self.store, ACCOUNT).revision, 0)
        self.assertIsNone(self.manager().load(ACCOUNT))

    def test_actual_cli_rejects_active_worker_before_consent(self):
        lock = RuntimeLock(self.state / "runtime/worker.lock")
        self.assertTrue(lock.claim())
        try:
            with patch.object(
                setup, "acquire_desktop_candidate", side_effect=AssertionError("worker conflict")
            ):
                code, _, err = self.invoke(self.connect_args(), [])
            self.assertEqual(code, 1)
            self.assertIn("owner-worker-active", err)
        finally:
            lock.close()


@unittest.skipUnless(sys.platform == "win32" and shutil.which("pwsh"), "Windows PowerShell 7 DPAPI fixture")
class CreateSetupLauncherFixture(unittest.TestCase):
    def test_copied_launcher_key_isolation_connect_and_local_revoke(self):
        source = Path(__file__).resolve().parents[2]
        with TemporaryDirectory(prefix="vance-tasks-create-wrapper-fixture-") as folder:
            base = Path(folder).resolve()
            repo = base / "copied-repo"
            state = repo / "state"
            ops = repo / "ops"
            secrets = base / "private-fixture"
            state.mkdir(parents=True)
            ops.mkdir()
            secrets.mkdir()
            wrapper = ops / "vance-google-tasks-create-setup.ps1"
            shutil.copyfile(source / "ops" / wrapper.name, wrapper)
            shutil.copyfile(
                source / "ops/vance-provider-secret-reader.ps1", ops / "vance-provider-secret-reader.ps1"
            )
            (state / "pilot.sqlite3").write_bytes(b"fixture-only-stub")
            client = base / "desktop-fixture.json"
            client.write_text("{}", encoding="utf8")
            ref = "VANCE_GOOGLE_TASKS_CREATE_WRAPPER_FIXTURE_ENCRYPTION_KEY"
            key = Fernet.generate_key().decode()
            other_ref = "VANCE_GOOGLE_TASKS_WRAPPER_FIXTURE_ENCRYPTION_KEY"
            config = {
                "version": 1,
                "state_directory": "state",
                "google_tasks_create": {
                    "enabled": True,
                    "operations": [write.CREATE],
                    "client_id": CLIENT.client_id,
                    "client_secrets_file": str(client),
                    "encryption_key_env": ref,
                },
                "google_tasks": {
                    "enabled": True,
                    "encryption_key_env": other_ref,
                    "client_id": "readonly-fixture.apps.googleusercontent.com",
                    "client_secrets_file": str(base / "readonly-client.json"),
                },
            }
            config_path = repo / "owner.json"
            config_path.write_text(json.dumps(config), encoding="utf8")
            fixture_python = repo / ".vance/activity-env/Scripts/python.exe"
            fixture_python.parent.mkdir(parents=True)
            interpreter = Path(sys.executable)
            cfg = interpreter.parent.parent / "pyvenv.cfg"
            if not cfg.is_file():
                self.skipTest("Requires existing VANCE project venv")
            shutil.copyfile(interpreter, fixture_python)
            shutil.copyfile(cfg, fixture_python.parent.parent / "pyvenv.cfg")
            module = repo / "prototype/imperium/pilot"
            module.mkdir(parents=True)
            (module.parent / "__init__.py").write_text("")
            (module / "__init__.py").write_text("")
            (module / "google_tasks_create_setup.py").write_text(
                "import os, sys\n"
                + f"assert {{name:value for name,value in os.environ.items() if name.startswith('VANCE_')}} == {{{ref!r}: {key!r}}}\n"
                + "assert 'HTTPS_PROXY' not in os.environ and os.environ['PYTHONNOUSERSITE']=='1'\nassert sys.argv[1]=='--config' and sys.argv[3:5]==['--account','owner']\nif '--revoke' in sys.argv:\n    assert sys.argv[5:]==['--revoke']\n    print('FIXTURE_LOCAL_REVOKE_OK')\nelse:\n    assert sys.argv[5:]==['--expected-email','owner@example.test','--expected-subject','fixture-subject','--tasklist-id','FixtureList','--replace-existing']\n    print('FIXTURE_CONNECT_OK')\n",
                encoding="utf8",
            )
            os_names = (
                "SystemRoot",
                "WINDIR",
                "SYSTEMDRIVE",
                "PATH",
                "TEMP",
                "TMP",
                "LOCALAPPDATA",
                "APPDATA",
                "USERPROFILE",
                "HOMEDRIVE",
                "HOMEPATH",
                "PROGRAMFILES",
                "PROGRAMFILES(X86)",
                "PROGRAMDATA",
                "COMSPEC",
                "PATHEXT",
            )
            environ = {name: os.environ[name] for name in os_names if name in os.environ}
            protect = r"""$v=$env:VANCE_FIXTURE_KEY;$b=[Text.Encoding]::UTF8.GetBytes($v);try{$cipher=[Security.Cryptography.ProtectedData]::Protect($b,[Text.Encoding]::UTF8.GetBytes('VANCE provider secret v1'),[Security.Cryptography.DataProtectionScope]::CurrentUser);[IO.File]::WriteAllBytes($env:VANCE_FIXTURE_FILE,$cipher)}finally{[Array]::Clear($b,0,$b.Length)}"""
            key_file = secrets / (ref.lower() + ".dpapi")
            protected = subprocess.run(
                ["pwsh", "-NoProfile", "-NonInteractive", "-Command", protect],
                env=environ | {"VANCE_FIXTURE_KEY": key, "VANCE_FIXTURE_FILE": str(key_file)},
                capture_output=True,
                text=True,
                timeout=15,
            )
            self.assertEqual(protected.returncode, 0, protected.stderr)
            self.assertNotIn(key.encode(), key_file.read_bytes())

            def launch(*mode, extra_env=None):
                result = subprocess.run(
                    [
                        "pwsh",
                        "-NoProfile",
                        "-NonInteractive",
                        "-File",
                        str(wrapper),
                        "-Config",
                        str(config_path),
                        "-Account",
                        "owner",
                        "-ProviderSecretDirectory",
                        str(secrets),
                        *mode,
                    ],
                    env=environ
                    | {
                        "VANCE_GOOGLE_TASKS_CREATE_ACCESS_TOKEN": "synthetic-unrelated-access-token",
                        "VANCE_GOOGLE_TASKS_CREATE_CLIENT_SECRET": "synthetic-unrelated-secret",
                        "HTTPS_PROXY": "http://example.test:1",
                    }
                    | (extra_env or {}),
                    capture_output=True,
                    text=True,
                    timeout=20,
                )
                self.assertNotIn(key, result.stdout + result.stderr)
                return result

            connect = (
                "-TaskListId",
                "FixtureList",
                "-ExpectedEmail",
                EMAIL,
                "-ExpectedSubject",
                "fixture-subject",
                "-ReplaceExisting",
            )
            result = launch(*connect)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("FIXTURE_CONNECT_OK", result.stdout)
            result = launch(*connect, extra_env={other_ref: key})
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("tasks-create-key-not-independent", result.stderr)
            client.unlink()
            config["google_tasks_create"]["enabled"] = False
            config_path.write_text(json.dumps(config), encoding="utf8")
            result = launch("-Revoke")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("FIXTURE_LOCAL_REVOKE_OK", result.stdout)


if __name__ == "__main__":
    unittest.main()
