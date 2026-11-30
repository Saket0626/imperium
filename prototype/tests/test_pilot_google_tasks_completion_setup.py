"""Disposable Google Tasks completion OAuth callback/metadata/CAS fixtures only."""

from base64 import urlsafe_b64encode
from contextlib import closing, contextmanager
from dataclasses import replace
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlencode, urlsplit

import requests
from cryptography.fernet import Fernet

from imperium.pilot import (
    google_tasks_completion_setup as setup,
    google_sheets_oauth as oauth,
    google_tasks_completion_provider as write,
    google_tasks_provider as read,
)
from imperium.pilot.google_tasks_completion_connection import GoogleTasksCompletionConnectionStore
from imperium.pilot.google_tasks_connection import GoogleTasksConnectionStore
from imperium.pilot.google_tasks_create_connection import GoogleTasksCreateConnectionStore
from imperium.pilot.google_tasks_create_setup import CreateAdmissionFence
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

CALLBACK = "/tasks-completion/oauth/callback"
COMPLETE = "/tasks-completion/oauth/complete"
TOKEN_REPLY = {
    "token_type": "Bearer",
    "access_token": TOKEN,
    "scope": " ".join(sorted(write.SCOPES)),
    "expires_in": 3600,
}


def proof(profile="tasks-completion"):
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
        client, expected_email, profile=kwargs.get("profile", "tasks-completion"), opener=opener, seconds=5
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


class OAuthCompletionTests(unittest.TestCase):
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
        for peer in (
            "tasks-create",
            "tasks-reschedule",
            "tasks",
            "sheets",
            "contacts",
            "slides",
            "classroom",
            "forms",
            "chat",
        ):
            for origin, target in ((peer, "tasks-completion"), ("tasks-completion", peer)):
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
                        oauth.exchange(CLIENT, item, clock=lambda: NOW, profile="tasks-completion")
                else:
                    candidate = oauth.exchange(CLIENT, item, clock=lambda: NOW, profile="tasks-completion")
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
                    oauth.exchange(CLIENT, item, profile="tasks-completion")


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
            setup.CompletionAdmissionFence(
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


class SetupCompletionTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.state = self.root / "state"
        self.state.mkdir()
        self.host = FenceHost(self.state)
        self.manager = GoogleTasksCompletionConnectionStore(
            self.state / "google-tasks-completion",
            Fernet.generate_key(),
            current_epoch=self.host.epoch,
            on_change=self.host.change,
            clock=self.host.clock,
        )
        self.candidate = oauth.TokenCandidate(TOKEN, write.SCOPES, NOW + 3600)
        self.ready = True
        self.events = []
        self.elapsed = 0.0
        self.client = self.root / "completion-client.json"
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
            "google_tasks_create": {
                "enabled": True,
                "operations": ["tasks.task.create"],
                "client_id": "fixture-create.apps.googleusercontent.com",
                "client_secrets_file": str(self.root / "create-client.json"),
                "encryption_key_env": "VANCE_GOOGLE_TASKS_CREATE_ENCRYPTION_KEY",
            },
            "google_tasks_reschedule": {
                "enabled": True,
                "operations": ["tasks.task.reschedule"],
                "client_id": "fixture-reschedule.apps.googleusercontent.com",
                "client_secrets_file": str(self.root / "reschedule-client.json"),
                "encryption_key_env": "VANCE_GOOGLE_TASKS_RESCHEDULE_ENCRYPTION_KEY",
            },
            "state_directory": "state",
            "google_tasks_completion": {
                "enabled": True,
                "operations": [write.COMPLETE],
                "client_id": CLIENT.client_id,
                "client_secrets_file": str(self.client),
                "encryption_key_env": "VANCE_GOOGLE_TASKS_COMPLETION_ENCRYPTION_KEY",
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
                completion_host_ready=lambda: self.ready,
                confirm_initial=self.initial,
                acquire_candidate=self.acquire,
                confirm_admission=self.final,
                session=session
                if session is not None
                else Mock(request=Mock(side_effect=AssertionError("unexpected HTTP"))),
                monotonic=lambda: self.elapsed,
            )
            | override
        )

    def run_setup(self, session=None, **override):
        return setup.setup_owner_tasks_completion(**self.args(session, **override))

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
                completion_host_ready=lambda: self.ready,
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
        self.assertFalse(first.setup_changes_any_task)
        self.assertEqual(final.verified_subject, SUBJECT)
        self.assertEqual(final.tasklist_ids, (LIST,))
        self.assertEqual(final.lists[0].title, PRIVATE_TITLE)
        self.assertTrue(result["saved_authorization"])
        self.assertFalse(result["completion_action_verified"])
        self.assertEqual(self.manager.load(ACCOUNT).tasklist_ids, (LIST,))
        self.assertEqual(self.host.fence(ACCOUNT), setup.CompletionAdmissionFence(8, 5, 1, "connected"))
        raw = self.manager.path.read_bytes()
        self.assertNotIn(TOKEN.encode(), raw)
        self.assertNotIn(PRIVATE_TITLE.encode(), raw)
        self.assertNotIn(SUBJECT.encode(), raw)

    def test_closed_profile_and_peer_config_refuse_aliases_before_open(self):
        self.assertEqual(self.profile().client_id, CLIENT.client_id)
        own = dict(self.config["google_tasks_completion"])
        for changes in (
            {"operations": [read.METADATA]},
            {"operations": ["tasks.task.create"]},
            {"operations": ["tasks.task.reschedule"]},
            {"client_id": self.config["google_tasks_reschedule"]["client_id"]},
            {"client_secrets_file": self.config["google_tasks_reschedule"]["client_secrets_file"]},
            {"encryption_key_env": self.config["google_tasks_reschedule"]["encryption_key_env"]},
            {"client_id": self.config["google_tasks_create"]["client_id"]},
            {"client_secrets_file": self.config["google_tasks_create"]["client_secrets_file"]},
            {"encryption_key_env": self.config["google_tasks_create"]["encryption_key_env"]},
            {"client_id": self.config["google_tasks"]["client_id"]},
            {"client_secrets_file": self.config["google_tasks"]["client_secrets_file"]},
            {"encryption_key_env": "VANCE_GOOGLE_TASKS_ENCRYPTION_KEY"},
            {"client_secret": "not allowed"},
            {"client_secrets_file": str(self.state / "inside.json")},
        ):
            with self.assertRaisesRegex(ProviderError, "profile-unavailable"):
                self.profile(self.config | {"google_tasks_completion": own | changes})
        refs = {
            own["encryption_key_env"]: "synthetic-key-same",
            self.config["google_tasks"]["encryption_key_env"]: "synthetic-key-same",
        }
        with patch.dict("os.environ", refs):
            with self.assertRaisesRegex(ProviderError, "profile-unavailable"):
                self.profile()

    def test_not_ready_or_initial_cancel_refuses_before_candidate_or_provider(self):
        fail = Mock(side_effect=AssertionError("must not acquire"))
        self.ready = False
        with self.assertRaisesRegex(ProviderError, "write-host-required"):
            self.run_setup(acquire_candidate=fail)
        review = setup.InitialReview(ACCOUNT, EMAIL, (LIST,), None, False)
        with patch.object(setup, "load_client", side_effect=AssertionError("must not open")):
            with self.assertRaisesRegex(ProviderError, "write-host-required"):
                setup.acquire_desktop_candidate(
                    self.profile(),
                    review,
                    completion_host_ready=lambda: False,
                    consent=fail,
                    token_exchange=fail,
                )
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
                completion_host_ready=lambda: self.ready,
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

    def test_create_peer_grant_and_central_fence_never_reused(self):
        peer_epoch = [4]

        def change(namespace, owner, prior, revision, event):
            self.assertEqual(namespace, "google-tasks-create")
            peer_epoch[0] += 1
            return peer_epoch[0]

        # A protected peer with the SAME provider scope but another namespace.
        peer = GoogleTasksCreateConnectionStore(
            self.state / "google-tasks-create",
            Fernet.generate_key(),
            current_epoch=lambda _: peer_epoch[0],
            on_change=change,
            clock=self.host.clock,
        )
        peer.publish(
            ACCOUNT,
            expected_revision=0,
            expected_epoch=4,
            credentials={
                "subject": SUBJECT,
                "scopes": sorted(write.SCOPES),
                "tasklist_ids": [LIST],
                "access_token": "fixture-create-token",
                "expires_at": NOW + 3600,
            },
        )
        fail = Mock(side_effect=AssertionError("must not acquire"))
        with self.assertRaisesRegex(ProviderError, "arguments-invalid"):
            self.run_setup(manager=peer, acquire_candidate=fail)
        with self.assertRaisesRegex(ProviderError, "fence-unavailable"):
            self.run_setup(
                current_fence=lambda _: CreateAdmissionFence(7, 4, 0, None), acquire_candidate=fail
            )
        fail.assert_not_called()
        with self.fixture(reads() + reads()) as (session, _):
            self.run_setup(session)
        self.assertEqual(peer.load(ACCOUNT).revision, 1)
        self.assertEqual(peer.load(ACCOUNT).access_token, "fixture-create-token")
        self.assertEqual(self.manager.load(ACCOUNT).access_token, TOKEN)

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


@unittest.skipUnless(os.name == "nt", "Windows fixture")
class LauncherPlanTests(unittest.TestCase):
    def test_copy_plan_only_ignores_protected_input_and_live_gate_precedes_config(self):
        root = Path(__file__).resolve().parents[2]
        with TemporaryDirectory() as folder:
            base = Path(folder)
            repo, secrets = base / "repo", base / "private"
            ops = repo / "ops"
            ops.mkdir(parents=True)
            secrets.mkdir()
            wrapper = ops / "vance-google-tasks-completion-setup.ps1"
            shutil.copyfile(root / "ops" / wrapper.name, wrapper)
            helper = ops / "vance-provider-secret-reader.ps1"
            shutil.copyfile(root / "ops" / helper.name, helper)
            with helper.open("a", encoding="utf8") as stream:
                stream.write("\nfunction Get-VanceProviderSecret { throw 'MUST NOT READ KEY' }\n")
            ref = "VANCE_GOOGLE_TASKS_COMPLETION_FIXTURE_ENCRYPTION_KEY"
            # An invalid DPAPI blob proves PlanOnly does not decrypt or validate
            # any protected input. Actual key access is intentionally forbidden.
            (secrets / (ref.lower() + ".dpapi")).write_bytes(b"fixture-invalid-dpapi")
            client = base / "private-client.json"
            client.write_bytes(b"fixture-invalid-client")
            config = {
                "version": 1,
                "state_directory": "state",
                "google_tasks_completion": {
                    "enabled": True,
                    "operations": [write.COMPLETE],
                    "client_id": CLIENT.client_id,
                    "client_secrets_file": str(client),
                    "encryption_key_env": ref,
                },
            }
            path = repo / "owner.json"
            path.write_text(json.dumps(config), encoding="utf8")
            env = {name: value for name, value in os.environ.items() if not name.startswith("VANCE_")}

            def run(path, *extra):
                return subprocess.run(
                    [
                        "pwsh",
                        "-NoProfile",
                        "-NonInteractive",
                        "-File",
                        str(wrapper),
                        "-Config",
                        str(path),
                        "-Account",
                        ACCOUNT,
                        "-ExpectedEmail",
                        EMAIL,
                        "-TaskListId",
                        LIST,
                        "-ProviderSecretDirectory",
                        str(secrets),
                        *extra,
                    ],
                    capture_output=True,
                    text=True,
                    timeout=15,
                    env=env | {ref: "unread-protected-fixture"},
                )

            planned = run(path, "-PlanOnly")
            self.assertEqual(planned.returncode, 0, planned.stderr)
            result = json.loads(planned.stdout)
            self.assertEqual(result["status"], "fixture-only-live-setup-gated")
            self.assertFalse(result["credential_accessed"])
            self.assertFalse(result["consent_started"])
            self.assertFalse(result["task_changed"])
            self.assertEqual(result["exact_list_count"], 1)
            self.assertNotIn(LIST, planned.stdout)
            self.assertNotIn(EMAIL, planned.stdout)
            self.assertNotIn("unread-protected-fixture", planned.stdout + planned.stderr)
            gated = run(base / "absent-config.json")
            self.assertNotEqual(gated.returncode, 0)
            self.assertIn("tasks-completion-live-setup-gated", gated.stderr)
            path.write_text(json.dumps(config | {"google_tasks_create": {"client_id": CLIENT.client_id}}))
            bad = run(path, "-PlanOnly")
            self.assertNotEqual(bad.returncode, 0)
            self.assertIn("invalid-tasks-completion-setup-plan", bad.stderr)
            # Python entry also rejects before parsing or loading configuration.
            direct = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "imperium.pilot.google_tasks_completion_setup",
                    "--config",
                    str(base / "absent"),
                ],
                capture_output=True,
                text=True,
                timeout=15,
                env=env | {"PYTHONPATH": str(root / "prototype")},
            )
            self.assertNotEqual(direct.returncode, 0)
            self.assertIn("tasks-completion-live-setup-gated", direct.stderr)


if __name__ == "__main__":
    unittest.main()
