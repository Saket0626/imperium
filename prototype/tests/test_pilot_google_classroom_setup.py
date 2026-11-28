"""Disposable Classroom OAuth and exact student metadata admission fixtures."""

from base64 import urlsafe_b64encode
from contextlib import contextmanager, redirect_stderr
from dataclasses import replace
from hashlib import sha256
from io import StringIO
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import unittest
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlencode, urlsplit

import requests
from cryptography.fernet import Fernet

from imperium.pilot import google_classroom_provider as p, google_classroom_setup as setup
from imperium.pilot import (
    google_sheets_oauth as oauth,
    google_sheets_provider as sheets,
    google_contacts_provider as contacts,
)
from imperium.pilot.contracts import ProviderError
from imperium.pilot.google_classroom_connection import GoogleClassroomConnectionStore
from test_pilot_google_classroom_provider import (
    ACCOUNT,
    SUBJECT,
    TOKEN,
    COURSE,
    OTHER,
    NOW,
    IDENTITY_PATH,
    MEMBERSHIP_PATH,
    COURSE_PATH,
    PRIVATE_COURSE,
    PRIVATE_DOMAIN,
    FixtureServer,
    course,
    memberships,
    metadata,
    LocalSession,
)
from test_pilot_google_workspace_provider import identity as base_identity
from test_pilot_google_tasks_setup import Journal as TasksJournal

EMAIL = "owner@example.test"
CLIENT = oauth.OAuthClient("fixture-id.apps.googleusercontent.com", "synthetic-client-secret")
CODE = "synthetic-auth-code"
CALLBACK = "/classroom/oauth/callback"
COMPLETE = "/classroom/oauth/complete"
TOKEN_REPLY = {
    "token_type": "Bearer",
    "access_token": TOKEN,
    "scope": " ".join(sorted(p.SCOPES)),
    "expires_in": 3600,
}


def proof(profile="classroom"):
    consent = oauth.ConsentSession(CLIENT, 43210, EMAIL, profile=profile)
    q = parse_qs(urlsplit(consent.url).query)
    assert consent.accept(
        urlsplit(consent.redirect_uri).path + "?" + urlencode({"state": q["state"][0], "code": CODE}),
        consent.host,
    )
    return consent.take()


def identity(**changes):
    return base_identity(**({"email": EMAIL, "email_verified": True} | changes))


def reads(value=None):
    return [
        identity(),
        memberships(OTHER, COURSE, continuation="synthetic-unrelated-continuation"),
        metadata(value),
        memberships(COURSE, OTHER),
        identity(),
    ]


class Journal(TasksJournal):
    def read_admission_epoch(self, namespace, owner):
        return self.admission if namespace == p.NAMESPACE and owner == ACCOUNT and self.eligible else None


class OAuthClassroomTests(unittest.TestCase):
    def test_real_local_classroom_callback_exact_profile_scope_and_cleanup(self):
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
                    for name in ("sheets", "contacts"):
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

        result = oauth.await_consent(CLIENT, EMAIL, profile="classroom", opener=opener, seconds=5)
        for thread in threads:
            thread.join(5)
        self.assertEqual(observed["endpoint"], oauth.AUTHORIZE_URL)
        q = observed["query"]
        self.assertEqual(set(q["scope"][0].split()), p.SCOPES)
        self.assertNotIn("include_granted_scopes", q)
        self.assertEqual(q["access_type"], ["online"])
        self.assertEqual(q["code_challenge_method"], ["S256"])
        self.assertEqual(
            (observed["sheets"], observed["contacts"], observed["wrong_state"], observed["status"]),
            (400, 400, 400, 200),
        )
        self.assertTrue(observed["clean"].endswith(COMPLETE))
        self.assertIn("Google Classroom consent returned", observed["body"])
        self.assertNotIn(CODE, observed["body"])
        self.assertEqual(observed["cache"], "no-store")
        self.assertEqual(result.profile, "classroom")
        got, verifier = result.take()
        self.assertEqual(got, CODE)
        self.assertEqual(
            urlsafe_b64encode(sha256(verifier.encode()).digest()).decode().rstrip("="), q["code_challenge"][0]
        )
        with self.assertRaisesRegex(ProviderError, "session-expired"):
            result.take()

    def test_classroom_cross_profile_and_fixed_token_exchange(self):
        for origin, target in (
            ("classroom", "contacts"),
            ("classroom", "sheets"),
            ("classroom", "tasks"),
            ("classroom", "slides"),
            ("contacts", "classroom"),
            ("sheets", "classroom"),
            ("tasks", "classroom"),
            ("slides", "classroom"),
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
                | {"scope": TOKEN_REPLY["scope"] + " https://www.googleapis.com/auth/classroom.courses"},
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
                        with self.assertRaisesRegex(ProviderError, "classroom-oauth-" + error):
                            oauth.exchange(
                                CLIENT, original, session=http, clock=lambda: NOW, profile="classroom"
                            )
                    else:
                        result = oauth.exchange(
                            CLIENT, original, session=http, clock=lambda: NOW, profile="classroom"
                        )
                        self.assertEqual(result.scopes, p.SCOPES)
                        self.assertEqual(result.expires_at, NOW + 3600)
                        self.assertNotIn(TOKEN, repr(result))
                    with self.assertRaisesRegex(ProviderError, "session-expired"):
                        oauth.exchange(CLIENT, original, session=http, clock=lambda: NOW, profile="classroom")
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


class SetupClassroomTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.journal = Journal(self.root)
        self.manager = GoogleClassroomConnectionStore(
            self.root / "google-classroom",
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
                self.assertIn(call["path"], (IDENTITY_PATH, MEMBERSHIP_PATH, COURSE_PATH))
                if call["path"] == MEMBERSHIP_PATH:
                    self.assertEqual(
                        call["params"],
                        {
                            "studentId": ["me"],
                            "courseStates": ["ACTIVE"],
                            "pageSize": [str(p.MEMBERSHIP_LIMIT)],
                            "fields": [p.MEMBERSHIP_FIELDS],
                        },
                    )
                elif call["path"] == COURSE_PATH:
                    self.assertEqual(call["params"], {"fields": [p.COURSE_FIELDS]})
                else:
                    self.assertEqual(call["params"], {})
        finally:
            server.close()

    def run_setup(self, session, **changes):
        kwargs = {
            "account_context": "personal",
            "transient_host_ready": lambda: self.ready,
            "confirm_initial": lambda v: self.review("initial", v),
            "acquire_candidate": lambda v: self.candidate if self.review("consent", v) else None,
            "confirm_account": lambda v: self.review("account", v),
            "confirm_admission": lambda v: self.review("admission", v),
            "session": session,
            "monotonic": lambda: self.elapsed,
        }
        return setup.setup_owner_classroom(
            self.journal, self.manager, ACCOUNT, (COURSE,), EMAIL, **(kwargs | changes)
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
                [IDENTITY_PATH, IDENTITY_PATH, MEMBERSHIP_PATH, COURSE_PATH, MEMBERSHIP_PATH, IDENTITY_PATH],
            )
            self.assertEqual(v.courses[0].name, PRIVATE_COURSE)
            self.assertEqual(v.course_ids, (COURSE,))
            self.assertNotIn(PRIVATE_COURSE, repr(v))
            return self.review("admission", v)

        with self.fixture([identity()] + reads() + reads()) as (session, server):
            receipt = self.run_setup(session, confirm_account=account, confirm_admission=admission)
            self.assertEqual(len(server.calls), 11)
        self.assertEqual([n for n, v in self.events], ["initial", "consent", "account", "admission"])
        self.assertTrue(self.events[0][1].own_grade_scope_disclosed)
        self.assertEqual(self.manager.load(ACCOUNT).course_ids, (COURSE,))
        self.assertTrue(receipt["connected"])
        self.assertFalse(receipt["provider_coursework_read_verified"])
        self.assertFalse(receipt["setup_response_metadata_persisted"])
        for private in (PRIVATE_COURSE, OTHER, "synthetic-unrelated-continuation"):
            self.assertNotIn(private, repr(receipt))
            for db in (self.manager.path, self.journal.path):
                self.assertNotIn(private.encode(), db.read_bytes())

    def test_host_school_account_and_review_boundaries(self):
        self.ready = False
        self.refused([], "classroom-setup-transient-host-required")
        self.ready = True
        self.refused([], "classroom-setup-school-access-unverified", account_context="school-managed")
        self.refused([identity(hd=PRIVATE_DOMAIN)], "classroom-setup-account-context-mismatch")
        self.refused(
            [identity()],
            "classroom-setup-account-context-mismatch",
            account_context="school-managed",
            school_access_ready=lambda: True,
        )
        self.refused([identity()], "classroom-setup-cancelled-after-consent", confirm_account=lambda _: False)
        self.refused([identity(email="other@example.test")], "classroom-setup-identity-mismatch")
        self.refused([identity(), identity(), memberships(OTHER)], "classroom-student-membership-unverified")

    def test_scope_revocation_expiry_and_metadata_recheck(self):
        orig = self.candidate
        self.candidate = replace(orig, scopes=contacts.SCOPES)
        self.refused([], "classroom-setup-token-unavailable")
        self.candidate = orig

        def revoke(_):
            self.ready = False
            return True

        self.refused([identity()] + reads(), "classroom-setup-connection-changed", confirm_admission=revoke)
        self.ready = True

        def expire(_):
            self.elapsed = setup.REVIEW_SECONDS + 1
            return True

        self.refused([identity()] + reads(), "classroom-setup-deadline", confirm_admission=expire)
        self.elapsed = 0
        self.refused(
            [identity()] + reads() + reads(course(name="changed private name")),
            "classroom-setup-course-changed",
        )

    def test_explicit_replacement_no_subject_rebind(self):
        with self.fixture([identity()] + reads() + reads()) as (session, _):
            self.run_setup(session)
        prior = self.manager.load(ACCOUNT)
        with self.fixture([]) as (session, _):
            with self.assertRaisesRegex(ProviderError, "classroom-setup-explicit-replacement-required"):
                self.run_setup(session)
        with self.fixture([identity(sub="wrong-subject")]) as (session, _):
            with self.assertRaisesRegex(ProviderError, "classroom-setup-identity-mismatch"):
                self.run_setup(session, replace_existing=True)
        self.assertEqual(self.manager.load(ACCOUNT), prior)

    def test_profile_and_hard_gated_entry(self):
        profile = {
            "enabled": True,
            "metadata_retention": "transient-only",
            "operations": list(p.CAPABILITIES),
            "encryption_key_env": "VANCE_GOOGLE_CLASSROOM_ENCRYPTION_KEY",
            "client_id": CLIENT.client_id,
            "client_secrets_file": str(self.root / "private" / "desktop.json"),
            "account_context": "personal",
        }
        config = {"state_directory": str(self.root / "state"), "google_classroom": profile}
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
                config | {"google_classroom": profile | {"metadata_retention": "durable"}},
                self.root / "config.json",
                **params,
            )
        initial = setup.InitialReview(
            ACCOUNT, EMAIL, (COURSE,), tuple(sorted(p.SCOPES)), resolved.operations, False, "personal"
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
        file = self.root / "private.json"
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
            "VANCE_GOOGLE_CLASSROOM_ENCRYPTION_KEY",
            tuple(sorted(p.CAPABILITIES)),
            "personal",
        )
        review = setup.InitialReview(
            ACCOUNT, EMAIL, (COURSE,), tuple(sorted(p.SCOPES)), profile.operations, False, "personal"
        )

        def consent(desktop, email, *, profile, monotonic):
            self.assertEqual((desktop, email, profile), (CLIENT, EMAIL, "classroom"))
            return proof(profile)

        def exchange(desktop, pending, *, session, clock, monotonic, profile):
            self.assertEqual((desktop, pending.profile, profile), (CLIENT, "classroom", "classroom"))
            self.assertEqual(pending.take()[0], CODE)
            return self.candidate

        self.assertEqual(
            setup.acquire_desktop_candidate(
                profile, review, transient_host_ready=lambda: True, consent=consent, token_exchange=exchange
            ),
            self.candidate,
        )
        with self.assertRaisesRegex(ProviderError, "client-identity-mismatch"):
            setup.acquire_desktop_candidate(
                replace(profile, client_id="other.apps.googleusercontent.com"),
                review,
                transient_host_ready=lambda: True,
                consent=Mock(side_effect=AssertionError),
            )
        with patch.object(setup, "load_client") as load:
            with self.assertRaisesRegex(ProviderError, "transient-host-required"):
                setup.acquire_desktop_candidate(
                    replace(profile, account_context="school-managed"),
                    replace(review, account_context="school-managed"),
                    transient_host_ready=lambda: True,
                )
            load.assert_not_called()

    def test_owner_change_and_school_gate_loss_prevent_publication(self):
        def owner_changed(_):
            self.journal.owner += 1
            return True

        self.refused(
            [identity()] + reads(), "classroom-setup-connection-changed", confirm_admission=owner_changed
        )
        managed = identity(hd=PRIVATE_DOMAIN)
        ready = True

        def school_revoked(_):
            nonlocal ready
            ready = False
            return True

        school_reads = [managed, memberships(COURSE), metadata(), memberships(COURSE), managed]
        self.refused(
            [managed] + school_reads,
            "classroom-setup-connection-changed",
            account_context="school-managed",
            school_access_ready=lambda: ready,
            confirm_admission=school_revoked,
        )
