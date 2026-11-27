"""Synthetic owner setup, actual loopback callback and protected CAS, no external I/O."""

from base64 import urlsafe_b64encode
from contextlib import contextmanager, closing
from dataclasses import replace
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import threading
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlencode, urlsplit

from cryptography.fernet import Fernet
import requests

from imperium.pilot import (
    google_sheets_oauth as oauth,
    google_sheets_setup as setup,
    google_sheets_provider as api,
)
from imperium.pilot.google_sheets_connection import SheetsConnectionStore
from imperium.pilot.google_workspace_connection import WorkspaceConnectionStore
from imperium.pilot.google_workspace_provider import (
    NAMESPACE as WORKSPACE_NAMESPACE,
    SCOPES as WORKSPACE_SCOPES,
)
from imperium.pilot.contracts import ProviderError
from imperium.pilot.supervision import RuntimeLock
from test_pilot_google_sheets_provider import (
    ACCOUNT,
    SUBJECT,
    TOKEN,
    NOW,
    FILE,
    PATH,
    FixtureServer,
    LocalSheetsSession,
    provider,
    identity,
    meta,
)


EMAIL = "owner@example.test"
CLIENT = oauth.OAuthClient("fixture-id.apps.googleusercontent.com", "fixture-secret-only")
CODE = "synthetic-auth-code"
TOKEN_REPLY = {
    "token_type": "Bearer",
    "access_token": TOKEN,
    "scope": " ".join(sorted(api.SCOPES)),
    "expires_in": 3600,
}


class OAuthTests(unittest.TestCase):
    def test_real_local_browser_callback_pkce_binding_and_replay(self):
        observations = {}
        threads = []

        def opener(url):
            parsed = urlsplit(url)
            q = parse_qs(parsed.query)
            observations.update(query=q, endpoint=f"{parsed.scheme}://{parsed.netloc}{parsed.path}")

            def simulate():
                callback = q["redirect_uri"][0]
                with requests.Session() as http:
                    http.trust_env = False
                    observations["wrong"] = http.get(
                        callback, params={"state": "wrong", "code": CODE}, timeout=3
                    ).status_code
                    observations["duplicate"] = http.get(
                        callback
                        + "?"
                        + urlencode([("state", q["state"][0]), ("state", q["state"][0]), ("code", CODE)]),
                        timeout=3,
                    ).status_code
                    answer = http.get(
                        callback,
                        params={
                            "state": q["state"][0],
                            "code": CODE,
                            "scope": "not-authority",
                            "authuser": "0",
                            "prompt": "consent",
                        },
                        timeout=3,
                    )
                    observations.update(
                        status=answer.status_code,
                        clean=answer.url,
                        body=answer.text,
                        headers=dict(answer.headers),
                    )

            thread = threading.Thread(target=simulate, daemon=True)
            threads.append(thread)
            thread.start()
            return True

        proof = oauth.await_consent(CLIENT, EMAIL, opener=opener, seconds=5)
        for thread in threads:
            thread.join(5)
        self.assertEqual(observations["endpoint"], oauth.AUTHORIZE_URL)
        q = observations["query"]
        self.assertEqual(set(q["scope"][0].split()), api.SCOPES)
        self.assertEqual(q["access_type"], ["online"])
        self.assertEqual(q["code_challenge_method"], ["S256"])
        self.assertNotIn("include_granted_scopes", q)
        self.assertEqual(observations["wrong"], 400)
        self.assertEqual(observations["duplicate"], 400)
        self.assertEqual(observations["status"], 200)
        self.assertTrue(observations["clean"].endswith(oauth.COMPLETE))
        self.assertNotIn(CODE, observations["body"])
        self.assertEqual(observations["headers"]["Cache-Control"], "no-store")
        code, verifier = proof.take()
        self.assertEqual(code, CODE)
        self.assertEqual(
            urlsafe_b64encode(sha256(verifier.encode()).digest()).decode().rstrip("="), q["code_challenge"][0]
        )
        self.assertNotIn(code, repr(proof))
        self.assertNotIn(verifier, repr(proof))
        with self.assertRaisesRegex(ProviderError, "session-expired"):
            proof.take()

    def test_denied_expired_and_wrong_issuer(self):
        now = [0.0]
        session = oauth.ConsentSession(CLIENT, 43210, EMAIL, monotonic=lambda: now[0], seconds=5)
        q = parse_qs(urlsplit(session.url).query)
        state = q["state"][0]
        self.assertFalse(
            session.accept(
                oauth.CALLBACK
                + "?"
                + urlencode({"state": state, "code": CODE, "iss": "https://wrong.invalid"}),
                session.host,
            )
        )
        self.assertTrue(
            session.accept(
                oauth.CALLBACK + "?" + urlencode({"state": state, "error": "access_denied"}), session.host
            )
        )
        self.assertFalse(
            session.accept(oauth.CALLBACK + "?" + urlencode({"state": state, "code": CODE}), session.host)
        )
        with self.assertRaisesRegex(ProviderError, "consent-denied"):
            session.take()
        session = oauth.ConsentSession(CLIENT, 43210, EMAIL, monotonic=lambda: now[0], seconds=5)
        state = parse_qs(urlsplit(session.url).query)["state"][0]
        now[0] = 6
        self.assertFalse(
            session.accept(oauth.CALLBACK + "?" + urlencode({"state": state, "code": CODE}), session.host)
        )

    def test_fixed_real_loopback_token_post_expiry_and_scope_errors(self):
        for reply, status, code in (
            (TOKEN_REPLY, 200, None),
            (TOKEN_REPLY | {"scope": "openid"}, 200, "scopes-unverified"),
            (
                TOKEN_REPLY
                | {"scope": TOKEN_REPLY["scope"] + " https://www.googleapis.com/auth/spreadsheets"},
                200,
                "scopes-unverified",
            ),
            (TOKEN_REPLY | {"refresh_token": "unexpected"}, 200, "token-invalid"),
            (TOKEN_REPLY | {"expires_in": 0}, 200, "expiry-invalid"),
            (TOKEN_REPLY, 302, "exchange-failed"),
        ):
            calls = []

            class Handler(BaseHTTPRequestHandler):
                def log_message(self, *_):
                    pass

                def do_POST(self):
                    calls.append(
                        (self.path, parse_qs(self.rfile.read(int(self.headers["Content-Length"])).decode()))
                    )
                    body = json.dumps(reply).encode()
                    self.send_response(status)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    self.send_header("Location", "https://example.invalid")
                    self.end_headers()
                    self.wfile.write(body)

            with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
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
                        return super().request(
                            method, f"http://127.0.0.1:{server.server_port}/token", **kwargs
                        )

                try:
                    consent = oauth.ConsentSession(CLIENT, 43210, EMAIL)
                    state = parse_qs(urlsplit(consent.url).query)["state"][0]
                    consent.accept(
                        oauth.CALLBACK + "?" + urlencode({"state": state, "code": CODE}), consent.host
                    )
                    proof = consent.take()
                    with Session() as http:
                        if code:
                            with self.assertRaisesRegex(ProviderError, code):
                                oauth.exchange(CLIENT, proof, session=http, clock=lambda: NOW)
                        else:
                            candidate = oauth.exchange(CLIENT, proof, session=http, clock=lambda: NOW)
                            self.assertEqual(candidate.scopes, api.SCOPES)
                            self.assertEqual(candidate.expires_at, NOW + 3600)
                            self.assertNotIn(TOKEN, repr(candidate))
                        with self.assertRaisesRegex(ProviderError, "session-expired"):
                            oauth.exchange(CLIENT, proof, session=http, clock=lambda: NOW)
                    self.assertEqual(len(calls), 1)
                    path, body = calls[0]
                    self.assertEqual(path, "/token")
                    self.assertEqual(body["code"], [CODE])
                    self.assertEqual(body["grant_type"], ["authorization_code"])
                    self.assertEqual(body["redirect_uri"], [consent.redirect_uri])
                    self.assertEqual(len(body["code_verifier"][0]), 86)
                finally:
                    server.shutdown()
                    thread.join(2)


class Journal:
    """Exact fixture contract only; production registry not yet enabled."""

    def __init__(self, directory):
        self.path = directory / "pilot.sqlite3"
        self.epoch = 4
        self.owner_epoch = 7
        self.now = NOW
        self.eligible = True
        self.fault = False
        with self.read_db() as db:
            db.execute(
                "CREATE TABLE external_read_connections(namespace,account_id,revision,epoch,event,PRIMARY KEY(namespace,account_id))"
            )

    @contextmanager
    def read_db(self):
        with closing(sqlite3.connect(self.path)) as db:
            db.row_factory = sqlite3.Row
            with db:
                yield db

    def account(self, account):
        if account != ACCOUNT:
            raise ValueError()
        return {
            "enabled": self.eligible,
            "provisioned": True,
            "sms_provider": "fixture",
            "epoch": self.owner_epoch,
        }

    def read_admission_epoch(self, namespace, account):
        return self.epoch if namespace == api.NAMESPACE and account == ACCOUNT and self.eligible else None

    def clock(self):
        return self.now

    def read_connection_current(self, namespace, account, revision, epoch):
        with self.read_db() as db:
            return (
                db.execute(
                    "SELECT 1 FROM external_read_connections WHERE namespace=? AND account_id=? AND revision=? AND epoch=? AND event='connected'",
                    (namespace, account, revision, epoch),
                ).fetchone()
                is not None
                and self.read_admission_epoch(namespace, account) == epoch
            )

    def change(self, namespace, account, epoch, revision, event):
        assert namespace == api.NAMESPACE and account == ACCOUNT
        if self.fault:
            raise RuntimeError("fixture interrupt")
        with self.read_db() as db:
            previous = db.execute(
                "SELECT revision,epoch,event FROM external_read_connections WHERE namespace=? AND account_id=?",
                (namespace, account),
            ).fetchone()
            if previous and (previous["revision"], previous["epoch"], previous["event"]) == (
                revision,
                self.epoch,
                event,
            ):
                return self.epoch
            if epoch != self.epoch:
                raise RuntimeError("epoch mismatch")
            self.epoch += 1
            db.execute(
                "INSERT OR REPLACE INTO external_read_connections VALUES(?,?,?,?,?)",
                (namespace, account, revision, self.epoch, event),
            )
        return self.epoch


class SheetsSetupTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)
        self.journal = Journal(self.directory)
        self.key = Fernet.generate_key()
        self.manager = self.new_manager()
        self.client_file = self.directory / "sheets-client.json"
        self.client_file.write_text(
            json.dumps(
                {
                    "installed": {
                        "client_id": CLIENT.client_id,
                        "client_secret": CLIENT.client_secret,
                        "auth_uri": oauth.AUTHORIZE_URL,
                        "token_uri": oauth.TOKEN_URL,
                    }
                }
            )
        )
        self.credentials = {
            "subject": SUBJECT,
            "scopes": sorted(api.SCOPES),
            "spreadsheet_ids": [FILE],
            "access_token": TOKEN,
            "expires_at": NOW + 300,
        }
        self.consents = []
        self.reviews = []

    def new_manager(self):
        return SheetsConnectionStore(
            self.directory / "google-sheets",
            self.key,
            current_epoch=lambda account: self.journal.read_admission_epoch(api.NAMESPACE, account),
            on_change=self.journal.change,
            clock=self.journal.clock,
        )

    def publish(self, changes=None):
        return self.manager.publish(
            ACCOUNT,
            expected_revision=0,
            expected_epoch=self.journal.epoch,
            credentials=self.credentials | (changes or {}),
        )

    def test_protected_cas_revoke_expiry_independent_workspace(self):
        peer_epochs = [9]
        peer = WorkspaceConnectionStore(
            self.directory / "workspace",
            Fernet.generate_key(),
            current_epoch=lambda _: peer_epochs[0],
            on_change=lambda *args: peer_epochs.__setitem__(0, peer_epochs[0] + 1) or peer_epochs[0],
            clock=self.journal.clock,
        )
        peer.publish(
            ACCOUNT,
            expected_revision=0,
            expected_epoch=9,
            credentials={
                "subject": SUBJECT,
                "scopes": sorted(WORKSPACE_SCOPES),
                "access_token": "synthetic-peer-token",
                "expires_at": NOW + 300,
            },
        )
        self.assertEqual(self.publish({"spreadsheet_ids": ["another", FILE]}), 1)
        grant = self.manager.load(ACCOUNT)
        self.assertEqual(grant.spreadsheet_ids, ("another", FILE))
        self.assertEqual(self.new_manager().load(ACCOUNT), grant)
        for value in (TOKEN, SUBJECT, FILE, "another"):
            self.assertNotIn(value, repr(self.manager.status(ACCOUNT)))
            self.assertNotIn(value.encode(), self.manager.path.read_bytes())
        self.assertNotIn(TOKEN, repr(grant))
        self.assertEqual(peer.load(ACCOUNT).namespace, WORKSPACE_NAMESPACE)
        self.journal.now = NOW + 301
        self.assertIsNone(self.manager.load(ACCOUNT))
        self.assertEqual(self.manager.status(ACCOUNT)["reason"], "expired")
        self.journal.now = NOW
        self.manager.revoke(ACCOUNT, expected_revision=grant.revision, expected_epoch=grant.account_epoch)
        self.assertIsNone(self.new_manager().load(ACCOUNT))
        self.assertEqual(peer.load(ACCOUNT).revision, 1)
        with self.assertRaises(ProviderError):
            self.manager.publish(
                ACCOUNT,
                expected_revision=grant.revision,
                expected_epoch=grant.account_epoch,
                credentials=self.credentials,
            )

    def test_invalid_scope_allowlist_credential_and_pending_recovery(self):
        for changes in (
            {"scopes": ["openid"]},
            {"scopes": sorted(api.SCOPES) + ["https://www.googleapis.com/auth/spreadsheets"]},
            {"scopes": sorted(api.SCOPES) + ["openid"]},
            {"spreadsheet_ids": []},
            {"spreadsheet_ids": [FILE, FILE]},
            {"spreadsheet_ids": ["https://docs.google.com/sheets"]},
            {"spreadsheet_ids": [str(i) for i in range(21)]},
            {"subject": "invalid subject"},
            {"access_token": "not a token"},
            {"expires_at": False},
            {"refresh_token": "never accepted"},
        ):
            with self.subTest(changes=changes), self.assertRaises(ProviderError):
                self.publish(changes)
        self.assertEqual(self.manager.revision(ACCOUNT), 0)
        self.journal.fault = True
        with self.assertRaisesRegex(ProviderError, "publication-pending"):
            self.publish()
        self.assertIsNone(self.manager.load(ACCOUNT))
        self.assertEqual(self.manager.status(ACCOUNT)["reason"], "pending-connect")
        self.journal.fault = False
        self.manager.recover(ACCOUNT)
        self.assertEqual(self.manager.load(ACCOUNT).revision, 1)

    @contextmanager
    def fixture(self, responses):
        http = FixtureServer(responses)
        http.thread.start()
        session = LocalSheetsSession(http)
        try:
            yield session, http
        finally:
            session.close()
            http.close()
            self.assertFalse(http.unexpected)
            self.assertEqual(http.responses, [])

    def consent(self, client, email):
        self.assertEqual(client, CLIENT)
        self.assertEqual(email, EMAIL)
        self.consents.append(1)
        return object()

    def exchange(self, *_, **__):
        return oauth.TokenCandidate(TOKEN, api.SCOPES, NOW + 3600)

    def admission(self, review):
        self.reviews.append(review)
        return True

    def run_setup(self, session=None, **kwargs):
        options = {
            "confirm_initial": lambda _: True,
            "confirm_admission": self.admission,
            "consent": self.consent,
            "token_exchange": self.exchange,
            "session": session,
        } | kwargs
        return setup.setup_owner_sheets(
            self.journal, self.manager, ACCOUNT, self.client_file, [FILE], EMAIL, **options
        )

    def verified(self, subject=SUBJECT, email=EMAIL):
        return identity(subject, email=email, email_verified=True)

    def test_exact_metadata_verified_twice_final_cas(self):
        expected = [self.verified(), provider(PATH, meta()), self.verified()] * 2
        with self.fixture(expected) as (session, http):
            result = self.run_setup(session)
            self.assertEqual(result["revision"], 1)
            self.assertTrue(result["identity_and_file_metadata_verified"])
            self.assertFalse(result["provider_cell_read_verified"])
            self.assertNotIn(TOKEN, repr(result))
            self.assertEqual(self.reviews[0].verified_subject, SUBJECT)
            for i in (1, 4):
                self.assertEqual(
                    http.calls[i]["params"], {"fields": [api.METADATA_FIELDS], "includeGridData": ["false"]}
                )
        grant = self.manager.load(ACCOUNT)
        self.assertEqual(grant.spreadsheet_ids, (FILE,))
        self.assertEqual(grant.subject, SUBJECT)
        self.assertTrue(
            self.journal.read_connection_current(api.NAMESPACE, ACCOUNT, grant.revision, grant.account_epoch)
        )
        with self.assertRaisesRegex(ProviderError, "explicit-replacement-required"):
            self.run_setup()

    def test_setup_cancel_wrong_identity_and_file_never_published(self):
        with self.assertRaisesRegex(ProviderError, "cancelled"):
            self.run_setup(confirm_initial=lambda _: False)
        self.assertFalse(self.consents)
        for responses, code in (
            ([identity(email=EMAIL, email_verified=False)], "identity-mismatch"),
            ([self.verified(email="other@example.test")], "identity-mismatch"),
            ([self.verified(), provider(PATH, meta() | {"spreadsheetId": "wrong"})], "result-mismatch"),
            ([self.verified(), provider(PATH, meta()), self.verified("other")], "identity-mismatch"),
        ):
            with self.fixture(responses) as (session, _), self.assertRaisesRegex(ProviderError, code):
                self.run_setup(session)
        with (
            self.fixture([self.verified(), provider(PATH, meta()), self.verified()]) as (session, _),
            self.assertRaisesRegex(ProviderError, "cancelled-after-consent"),
        ):
            self.run_setup(session, confirm_admission=lambda _: False)
        self.assertEqual(self.manager.revision(ACCOUNT), 0)

    def test_epoch_change_before_final_verification_and_during_read(self):
        def change(_):
            self.journal.owner_epoch += 1
            return True

        with (
            self.fixture([self.verified(), provider(PATH, meta()), self.verified()]) as (session, _),
            self.assertRaisesRegex(ProviderError, "connection-changed"),
        ):
            self.run_setup(session, confirm_admission=change)
        with (
            self.fixture(
                [
                    self.verified(),
                    provider(PATH, meta()),
                    self.verified(),
                    self.verified(),
                    provider(
                        PATH, meta(), hook=lambda: setattr(self.journal, "epoch", self.journal.epoch + 1)
                    ),
                ]
            ) as (session, _),
            self.assertRaisesRegex(ProviderError, "permission-revoked"),
        ):
            self.run_setup(session)
        self.assertEqual(self.manager.revision(ACCOUNT), 0)

    def test_busy_unregistered_or_scope_change_prevents_consent_or_reads(self):
        lock = RuntimeLock(self.directory / "runtime/worker.lock")
        self.assertTrue(lock.claim())
        try:
            with self.assertRaisesRegex(ProviderError, "owner-worker-active"):
                self.run_setup()
        finally:
            lock.close()
        self.assertFalse(self.consents)
        with patch.object(self.journal, "read_admission_epoch", return_value=None):
            with self.assertRaisesRegex(ProviderError, "connection-unavailable"):
                self.run_setup()
        self.assertFalse(self.consents)
        with self.assertRaisesRegex(ProviderError, "token-unavailable"):
            self.run_setup(
                token_exchange=lambda *_, **__: replace(self.exchange(), scopes=frozenset({"openid"}))
            )
        self.journal.eligible = False
        with self.assertRaisesRegex(ProviderError, "owner-unavailable"):
            self.run_setup()

    def test_final_publish_cas_fences_last_instant_epoch_change(self):
        real_publish = self.manager.publish

        def race(*args, **kwargs):
            self.journal.epoch += 1
            return real_publish(*args, **kwargs)

        with (
            self.fixture([self.verified(), provider(PATH, meta()), self.verified()] * 2) as (session, _),
            patch.object(self.manager, "publish", side_effect=race),
            self.assertRaisesRegex(ProviderError, "owner-epoch-changed"),
        ):
            self.run_setup(session)
        self.assertEqual(self.manager.revision(ACCOUNT), 0)
        self.assertIsNone(self.manager.load(ACCOUNT))

    def test_client_endpoint_or_web_client_substitution_never_opens_browser(self):
        for config in (
            {"web": {"client_id": CLIENT.client_id}},
            {
                "installed": {
                    "client_id": CLIENT.client_id,
                    "client_secret": CLIENT.client_secret,
                    "auth_uri": "https://example.invalid/auth",
                    "token_uri": oauth.TOKEN_URL,
                }
            },
            {
                "installed": {
                    "client_id": CLIENT.client_id,
                    "client_secret": CLIENT.client_secret,
                    "auth_uri": oauth.AUTHORIZE_URL,
                    "token_uri": "https://example.invalid/token",
                }
            },
        ):
            self.client_file.write_text(json.dumps(config))
            with self.assertRaisesRegex(ProviderError, "client-invalid"):
                self.run_setup()
            self.assertFalse(self.consents)
        self.assertEqual(self.manager.revision(ACCOUNT), 0)


if __name__ == "__main__":
    unittest.main()
