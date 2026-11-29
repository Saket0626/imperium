"""Disposable Chat OAuth and exact named-space metadata admission fixtures."""

from base64 import urlsafe_b64encode
from contextlib import contextmanager, redirect_stderr
from dataclasses import replace
from hashlib import sha256
from io import StringIO
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import unittest
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlencode, urlsplit

import requests
from cryptography.fernet import Fernet

from imperium.pilot import google_chat_provider as p, google_chat_setup as setup
from imperium.pilot import (
    google_sheets_oauth as oauth,
    google_sheets_provider as sheets,
    google_contacts_provider as contacts,
)
from imperium.pilot.contracts import ProviderError
from imperium.pilot.google_chat_connection import GoogleChatConnectionStore
from test_pilot_google_chat_provider import (
    ACCOUNT,
    SUBJECT,
    TOKEN,
    SPACE,
    OTHER,
    NOW,
    IDENTITY_PATH,
    SPACE_PATH,
    PRIVATE_TITLE,
    CREATED,
    PRIVATE_DOMAIN,
    FixtureServer,
    space,
    metadata,
    LocalSession,
)
from test_pilot_google_workspace_provider import identity as base_identity
from test_pilot_google_tasks_setup import Journal as TasksJournal

EMAIL = "owner@example.test"
CLIENT = oauth.OAuthClient(setup.FIXTURE_CLIENT_ID, setup.FIXTURE_SECRET)
CODE = "synthetic-auth-code"
CALLBACK = "/chat/oauth/callback"
COMPLETE = "/chat/oauth/complete"
TOKEN_REPLY = {
    "token_type": "Bearer",
    "access_token": TOKEN,
    "scope": " ".join(sorted(p.SCOPES)),
    "expires_in": 3600,
}


def proof(profile="chat"):
    consent = oauth.ConsentSession(CLIENT, 43210, EMAIL, profile=profile)
    q = parse_qs(urlsplit(consent.url).query)
    assert consent.accept(
        urlsplit(consent.redirect_uri).path + "?" + urlencode({"state": q["state"][0], "code": CODE}),
        consent.host,
    )
    return consent.take()


def identity(**changes):
    return base_identity(**({"email": EMAIL, "email_verified": True, "hd": PRIVATE_DOMAIN} | changes))


def reads(value=None):
    return [identity(), metadata(value), identity()]


class Journal(TasksJournal):
    def read_admission_epoch(self, namespace, owner):
        return self.admission if namespace == p.NAMESPACE and owner == ACCOUNT and self.eligible else None


class OAuthChatTests(unittest.TestCase):
    def test_real_local_chat_callback_exact_profile_scope_and_cleanup(self):
        observed = {}
        threads = []

        def opener(url):
            parsed = urlsplit(url)
            query = parse_qs(parsed.query)
            observed["query"] = query
            observed["endpoint"] = f"{parsed.scheme}://{parsed.netloc}{parsed.path}"

            def simulate():
                with requests.Session() as http:
                    http.trust_env = False
                    callback = query["redirect_uri"][0]
                    args = {"state": query["state"][0], "code": CODE}
                    for name in ("sheets", "contacts", "classroom"):
                        observed[name] = http.get(
                            callback.replace(CALLBACK, f"/{name}/oauth/callback"), params=args, timeout=3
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

            thread = threading.Thread(target=simulate, daemon=True)
            threads.append(thread)
            thread.start()
            return True

        result = oauth.await_consent(CLIENT, EMAIL, profile="chat", opener=opener, seconds=5)
        for thread in threads:
            thread.join(5)
        self.assertEqual(observed["endpoint"], oauth.AUTHORIZE_URL)
        q = observed["query"]
        self.assertEqual(set(q["scope"][0].split()), p.SCOPES)
        self.assertNotIn("include_granted_scopes", q)
        self.assertEqual(q["access_type"], ["online"])
        self.assertEqual(q["code_challenge_method"], ["S256"])
        self.assertEqual(
            (
                observed["sheets"],
                observed["contacts"],
                observed["classroom"],
                observed["wrong_state"],
                observed["status"],
            ),
            (400, 400, 400, 400, 200),
        )
        self.assertTrue(observed["clean"].endswith(COMPLETE))
        self.assertIn("Google Chat consent returned", observed["body"])
        self.assertNotIn(CODE, observed["body"])
        self.assertEqual(observed["cache"], "no-store")
        self.assertEqual(result.profile, "chat")
        got, verifier = result.take()
        self.assertEqual(got, CODE)
        self.assertEqual(
            urlsafe_b64encode(sha256(verifier.encode()).digest()).decode().rstrip("="), q["code_challenge"][0]
        )
        with self.assertRaisesRegex(ProviderError, "session-expired"):
            result.take()

    def test_chat_cross_profile_and_fixed_token_exchange(self):
        for origin, target in (
            ("chat", "contacts"),
            ("chat", "sheets"),
            ("chat", "tasks"),
            ("chat", "slides"),
            ("chat", "classroom"),
            ("chat", "forms"),
            ("forms", "chat"),
            ("classroom", "chat"),
            ("contacts", "chat"),
            ("sheets", "chat"),
            ("tasks", "chat"),
            ("slides", "chat"),
        ):
            fail = Mock()
            with self.assertRaisesRegex(ProviderError, "oauth-code-invalid"):
                oauth.exchange(CLIENT, proof(origin), session=fail, profile=target)
            fail.request.assert_not_called()
        for invalid in ("calendar", "gmail", list(p.SCOPES)):
            opener = Mock()
            with self.assertRaisesRegex(ProviderError, "google-oauth-profile-invalid"):
                oauth.await_consent(CLIENT, EMAIL, profile=invalid, opener=opener)
            opener.assert_not_called()
        for value, error in (
            (TOKEN_REPLY, None),
            (TOKEN_REPLY | {"scope": "openid"}, "scopes-unverified"),
            (TOKEN_REPLY | {"scope": " ".join(sorted(contacts.SCOPES))}, "scopes-unverified"),
            (TOKEN_REPLY | {"scope": " ".join(sorted(sheets.SCOPES))}, "scopes-unverified"),
            (
                TOKEN_REPLY
                | {
                    "scope": TOKEN_REPLY["scope"] + " https://www.googleapis.com/auth/chat.responses.readonly"
                },
                "scopes-unverified",
            ),
            (TOKEN_REPLY | {"refresh_token": "unexpected"}, "token-invalid"),
        ):
            calls = []

            class Handler(BaseHTTPRequestHandler):
                def log_message(self, *_):
                    pass

                def do_POST(self):
                    calls.append(
                        (self.path, parse_qs(self.rfile.read(int(self.headers["Content-Length"])).decode()))
                    )
                    payload = json.dumps(value).encode()
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(payload)))
                    self.end_headers()
                    self.wfile.write(payload)

            server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
            thread = threading.Thread(
                target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True
            )
            thread.start()

            class Session(requests.Session):
                def request(self, method, url, **kwargs):
                    assert (
                        method == "POST"
                        and url == oauth.TOKEN_URL
                        and kwargs["allow_redirects"] is False
                        and kwargs["stream"] is True
                    )
                    return super().request(method, f"http://127.0.0.1:{server.server_port}/token", **kwargs)

            try:
                original = proof()
                with Session() as http:
                    if error:
                        with self.assertRaisesRegex(ProviderError, "chat-oauth-" + error):
                            oauth.exchange(CLIENT, original, session=http, clock=lambda: NOW, profile="chat")
                    else:
                        result = oauth.exchange(
                            CLIENT, original, session=http, clock=lambda: NOW, profile="chat"
                        )
                        self.assertEqual(result.scopes, p.SCOPES)
                        self.assertEqual(result.expires_at, NOW + 3600)
                        self.assertNotIn(TOKEN, repr(result))
                    with self.assertRaisesRegex(ProviderError, "session-expired"):
                        oauth.exchange(CLIENT, original, session=http, clock=lambda: NOW, profile="chat")
                self.assertEqual(len(calls), 1)
                path, body = calls[0]
                self.assertEqual(path, "/token")
                self.assertEqual(body["code"], [CODE])
                self.assertEqual(body["redirect_uri"], ["http://127.0.0.1:43210" + CALLBACK])
                self.assertEqual(len(body["code_verifier"][0]), 86)
            finally:
                server.shutdown()
                server.server_close()
                thread.join(2)


class SetupChatTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory(prefix="vance-google-chat-setup-fixture-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.journal = Journal(self.root)
        self.manager = GoogleChatConnectionStore(
            self.root / "google-chat",
            Fernet.generate_key(),
            current_epoch=lambda owner: self.journal.read_admission_epoch(p.NAMESPACE, owner),
            on_change=self.journal.change,
            clock=self.journal.clock,
        )
        self.events = []
        self.elapsed = 0.0
        self.ready = True
        self.candidate = oauth.TokenCandidate(TOKEN, p.SCOPES, NOW + 300)

    def review(self, label, value):
        self.events.append((label, value))
        return True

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
                self.assertEqual(call["authorization"], "Bearer " + TOKEN)
                self.assertIn(call["path"], (IDENTITY_PATH, SPACE_PATH))
                self.assertEqual(
                    call["params"], {} if call["path"] == IDENTITY_PATH else {"fields": [p.SPACE_FIELDS]}
                )
        finally:
            server.close()

    def run_setup(self, session, **changes):
        kwargs = {
            "account_context": "workspace-managed",
            "managed_access_ready": lambda: True,
            "fixture_only": True,
            "policy_ready": lambda: True,
            "transient_host_ready": lambda: self.ready,
            "confirm_initial": lambda v: self.review("initial", v),
            "acquire_candidate": lambda v: self.candidate if self.review("consent", v) else None,
            "confirm_account": lambda v: self.review("account", v),
            "confirm_admission": lambda v: self.review("admission", v),
            "session": session,
            "monotonic": lambda: self.elapsed,
        }
        return setup.setup_owner_chat(
            self.journal, self.manager, ACCOUNT, (SPACE,), EMAIL, **(kwargs | changes)
        )

    def refused(self, responses, code, **changes):
        with self.fixture(responses) as (session, _):
            with self.assertRaisesRegex(ProviderError, "^" + code + "$"):
                self.run_setup(session, **changes)
        self.assertIsNone(self.manager.load(ACCOUNT))

    def test_three_reviews_exact_gets_private_metadata_not_persisted(self):
        def account(v):
            self.assertEqual([c["path"] for c in server.calls], [IDENTITY_PATH])
            self.assertEqual(v.verified_subject, SUBJECT)
            return self.review("account", v)

        def admission(v):
            self.assertEqual(
                [c["path"] for c in server.calls],
                [IDENTITY_PATH, IDENTITY_PATH, SPACE_PATH, IDENTITY_PATH],
            )
            self.assertEqual(v.spaces[0].display_name, PRIVATE_TITLE)
            self.assertEqual(v.spaces[0].created_at, CREATED)
            self.assertEqual(v.spaces[0].space_type, "SPACE")
            self.assertEqual(v.space_ids, (SPACE,))
            self.assertNotIn(PRIVATE_TITLE, repr(v))
            return self.review("admission", v)

        with self.fixture([identity()] + reads() + reads()) as (session, server):
            receipt = self.run_setup(session, confirm_account=account, confirm_admission=admission)
            self.assertEqual(len(server.calls), 7)
        self.assertEqual([n for n, v in self.events], ["initial", "consent", "account", "admission"])
        self.assertTrue(self.events[0][1].broad_chat_space_scope_disclosed)
        self.assertEqual(self.manager.load(ACCOUNT).space_ids, (SPACE,))
        self.assertTrue(receipt["connected"])
        self.assertFalse(receipt["live_provider_verified"])
        self.assertTrue(receipt["fixture_only"])
        self.assertFalse(receipt["ownership_verified"])
        self.assertFalse(receipt["messages_retrieved"])
        self.assertFalse(receipt["setup_response_metadata_persisted"])
        for private in (PRIVATE_TITLE, CREATED, OTHER):
            self.assertNotIn(private, repr(receipt))
            for db in (self.manager.path, self.journal.path):
                self.assertNotIn(private.encode(), db.read_bytes())

    def test_host_managed_account_and_review_boundaries(self):
        self.ready = False
        self.refused([], "chat-setup-transient-host-required")
        self.ready = True
        self.refused([], "chat-setup-managed-access-unverified", account_context="personal")
        self.refused([], "chat-setup-managed-access-unverified", managed_access_ready=lambda: False)
        self.refused([base_identity(email=EMAIL, email_verified=True)], "chat-setup-account-context-mismatch")
        self.refused([identity()], "chat-setup-cancelled-after-consent", confirm_account=lambda _: False)
        self.refused([identity(email="other@example.test")], "chat-setup-identity-mismatch")
        self.refused([identity(), identity(), metadata(space(name="spaces/" + OTHER))], "chat-space-mismatch")
        self.refused(
            [identity(), identity(), metadata(space(spaceType="DIRECT_MESSAGE"))], "chat-space-mismatch"
        )

    def test_managed_domain_changes_before_exact_metadata_admission(self):
        self.refused([identity(), identity(hd="other-school.test")], "chat-setup-identity-mismatch")

    def test_scope_revocation_expiry_and_metadata_recheck(self):
        orig = self.candidate
        self.candidate = replace(orig, scopes=contacts.SCOPES)
        self.refused([], "chat-setup-token-unavailable")
        self.candidate = orig

        def revoke(_):
            self.ready = False
            return True

        self.refused([identity()] + reads(), "chat-setup-connection-changed", confirm_admission=revoke)
        self.ready = True

        def expire(_):
            self.elapsed = setup.REVIEW_SECONDS + 1
            return True

        self.refused([identity()] + reads(), "chat-setup-deadline", confirm_admission=expire)
        self.elapsed = 0
        self.refused(
            [identity()] + reads() + reads(space(displayName="changed private name")),
            "chat-setup-space-changed",
        )

    def test_explicit_replacement_no_subject_rebind(self):
        with self.fixture([identity()] + reads() + reads()) as (session, _):
            self.run_setup(session)
        prior = self.manager.load(ACCOUNT)
        with self.fixture([]) as (session, _):
            with self.assertRaisesRegex(ProviderError, "chat-setup-explicit-replacement-required"):
                self.run_setup(session)
        with self.fixture([identity(sub="wrong-subject")]) as (session, _):
            with self.assertRaisesRegex(ProviderError, "chat-setup-identity-mismatch"):
                self.run_setup(session, replace_existing=True)
        self.assertEqual(self.manager.load(ACCOUNT), prior)

    def test_profile_and_hard_gated_entry(self):
        profile = {
            "enabled": True,
            "metadata_retention": "transient-only",
            "operations": list(p.CAPABILITIES),
            "encryption_key_env": setup.FIXTURE_KEY_REF,
            "client_id": CLIENT.client_id,
            "client_secrets_file": str(self.root / "fixture-desktop.json"),
            "account_context": "workspace-managed",
        }
        config = {"state_directory": str(self.root / "state"), "google_chat": profile}
        params = {"checkout_root": self.root / "repo"}
        resolved = setup.validate_profile(config, self.root / "config.json", **params)
        self.assertEqual(resolved.client_id, CLIENT.client_id)
        for peer in (
            {"client_id": CLIENT.client_id},
            {"client_secrets_file": profile["client_secrets_file"]},
            {"encryption_key_env": profile["encryption_key_env"].lower()},
        ):
            with self.assertRaisesRegex(ProviderError, "profile-unavailable"):
                setup.validate_profile(config | {"google_sheets": peer}, self.root / "config.json", **params)
        with self.assertRaisesRegex(ProviderError, "profile-unavailable"):
            setup.validate_profile(
                config | {"google_chat": profile | {"metadata_retention": "durable"}},
                self.root / "config.json",
                **params,
            )
        initial = setup.InitialReview(
            ACCOUNT, EMAIL, (SPACE,), tuple(sorted(p.SCOPES)), resolved.operations, False, "workspace-managed"
        )
        with patch.object(setup, "load_client") as load:
            with self.assertRaisesRegex(ProviderError, "transient-host-required"):
                setup.acquire_desktop_candidate(resolved, initial, transient_host_ready=lambda: False)
            load.assert_not_called()
            with redirect_stderr(StringIO()) as output:
                self.assertEqual(setup.main(["--bad-fixture"]), 1)
            self.assertIn("verified transient host", output.getvalue())
            load.assert_not_called()
        for peer in ("google_sheets", "google_contacts", "google_tasks", "google_slides"):
            with self.assertRaisesRegex(ProviderError, "peer-client-collision"):
                oauth.assert_classroom_peer_config(config | {peer: {"client_id": CLIENT.client_id}}, peer)

    def test_closed_candidate_uses_only_exact_private_desktop_file_and_profile(self):
        file = self.root / "fixture-desktop.json"
        file.write_text(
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
        profile = setup.SetupProfile(
            file,
            CLIENT.client_id,
            setup.FIXTURE_KEY_REF,
            tuple(sorted(p.CAPABILITIES)),
            "workspace-managed",
        )
        review = setup.InitialReview(
            ACCOUNT, EMAIL, (SPACE,), tuple(sorted(p.SCOPES)), profile.operations, False, "workspace-managed"
        )

        def consent(desktop, email, *, profile, monotonic):
            self.assertEqual((desktop, email, profile), (CLIENT, EMAIL, "chat"))
            return proof(profile)

        def exchange(desktop, pending, *, session, clock, monotonic, profile):
            self.assertEqual((desktop, pending.profile, profile), (CLIENT, "chat", "chat"))
            self.assertEqual(pending.take()[0], CODE)
            return self.candidate

        self.assertEqual(
            setup.acquire_desktop_candidate(
                profile,
                review,
                transient_host_ready=lambda: True,
                fixture_only=True,
                policy_ready=lambda: True,
                managed_access_ready=lambda: True,
                consent=consent,
                token_exchange=exchange,
                session=object(),
                clock=lambda: NOW,
            ),
            self.candidate,
        )
        with self.assertRaisesRegex(ProviderError, "transient-host-required"):
            setup.acquire_desktop_candidate(
                replace(profile, client_id="other.apps.googleusercontent.com"),
                review,
                transient_host_ready=lambda: True,
                consent=Mock(side_effect=AssertionError),
                token_exchange=exchange,
                session=object(),
                fixture_only=True,
                policy_ready=lambda: True,
                managed_access_ready=lambda: True,
            )
        with patch.object(setup, "load_client") as load:
            with self.assertRaisesRegex(ProviderError, "transient-host-required"):
                setup.acquire_desktop_candidate(
                    replace(profile, account_context="workspace-managed"),
                    replace(review, account_context="workspace-managed"),
                    transient_host_ready=lambda: True,
                )
            load.assert_not_called()

    def test_owner_change_and_managed_gate_loss_prevent_publication(self):
        def owner_changed(_):
            self.journal.owner += 1
            return True

        self.refused([identity()] + reads(), "chat-setup-connection-changed", confirm_admission=owner_changed)
        managed = identity(hd=PRIVATE_DOMAIN)
        ready = True

        def managed_revoked(_):
            nonlocal ready
            ready = False
            return True

        managed_reads = [managed, metadata(), managed]
        self.refused(
            [managed] + managed_reads,
            "chat-setup-connection-changed",
            account_context="workspace-managed",
            managed_access_ready=lambda: ready,
            confirm_admission=managed_revoked,
        )

    def test_fixture_policy_real_store_and_nonfixture_token_gate(self):
        self.refused([], "chat-setup-transient-host-required", fixture_only=False)
        self.refused([], "chat-setup-transient-host-required", policy_ready=lambda: False)
        original = self.candidate
        self.candidate = replace(original, access_token="not-a-synthetic-chat-token")
        self.refused([], "chat-setup-token-unavailable")
        self.candidate = original
        from imperium.pilot.store import Store

        with self.fixture([]) as (session, _):
            journal = self.journal
            try:
                with TemporaryDirectory(prefix="vance-google-chat-setup-fixture-") as other:
                    self.journal = Store(Path(other) / "pilot.sqlite3")
                    with self.assertRaisesRegex(ProviderError, "fixture-store-required"):
                        self.run_setup(session)
            finally:
                self.journal = journal

    @unittest.skipUnless(sys.platform == "win32" and shutil.which("pwsh"), "PowerShell required")
    def test_windows_live_hard_gate_no_configuration_or_secret(self):
        from test_vance_notion_setup_launcher import _OS_ENV

        launcher = Path(__file__).resolve().parents[2] / "ops" / "vance-google-chat-setup.ps1"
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
            text=True,
            capture_output=True,
            timeout=15,
        )
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, "")
        self.assertIn("separate desktop registration", result.stderr)
        self.assertNotIn("synthetic-must-not-echo", result.stderr)
