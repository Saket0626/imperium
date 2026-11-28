"""Disposable actual loopback Slides consent and metadata-only local protected setup."""

from base64 import urlsafe_b64encode
from contextlib import contextmanager
from hashlib import sha256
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
from imperium.pilot import (
    google_slides_provider as p,
    google_slides_setup as setup,
    google_sheets_oauth as oauth,
    google_sheets_provider as sheets,
    google_contacts_provider as contacts,
    google_tasks_provider as tasks,
)
from imperium.pilot.google_slides_connection import GoogleSlidesConnectionStore
from imperium.pilot.google_tasks_connection import GoogleTasksConnectionStore
from imperium.pilot.contracts import ProviderError
from imperium.pilot.store import Store
from imperium.pilot.supervision import RuntimeLock
from test_pilot_google_slides_provider import (
    ACCOUNT,
    SUBJECT,
    TOKEN,
    PRESENTATION,
    PAGE,
    SECOND,
    NOW,
    META_PATH,
    IDENTITY_PATH,
    PRIVATE_TITLE,
    identity,
    slide,
    metadata,
    metadata_response,
    metadata_reads,
    FixtureServer,
    LocalSession,
)

EMAIL = "private-email@example.test"
CLIENT = oauth.OAuthClient("fixture-id.apps.googleusercontent.com", "synthetic-client-secret")
CODE = "synthetic-auth-code"
CALLBACK = "/slides/oauth/callback"
COMPLETE = "/slides/oauth/complete"
TOKEN_REPLY = {
    "token_type": "Bearer",
    "access_token": TOKEN,
    "scope": " ".join(sorted(p.SCOPES)),
    "expires_in": 3600,
}


def proof(profile="slides"):
    consent = oauth.ConsentSession(CLIENT, 43210, EMAIL, profile=profile)
    query = parse_qs(urlsplit(consent.url).query)
    path = urlsplit(consent.redirect_uri).path
    assert consent.accept(path + "?" + urlencode({"state": query["state"][0], "code": CODE}), consent.host)
    return consent.take()


class OAuthSlidesTests(unittest.TestCase):
    def test_real_local_slides_callback_exact_profile_scope_and_cleanup(self):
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
                    for name in ("sheets", "contacts", "tasks"):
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

        result = oauth.await_consent(CLIENT, EMAIL, profile="slides", opener=opener, seconds=5)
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
                observed["tasks"],
                observed["wrong_state"],
                observed["status"],
            ),
            (400, 400, 400, 400, 200),
        )
        self.assertTrue(observed["clean"].endswith(COMPLETE))
        self.assertIn("Google Slides consent returned", observed["body"])
        self.assertNotIn(CODE, observed["body"])
        self.assertEqual(observed["cache"], "no-store")
        self.assertEqual(result.profile, "slides")
        got, verifier = result.take()
        self.assertEqual(got, CODE)
        self.assertEqual(
            urlsafe_b64encode(sha256(verifier.encode()).digest()).decode().rstrip("="), q["code_challenge"][0]
        )
        with self.assertRaisesRegex(ProviderError, "session-expired"):
            result.take()

    def test_slides_cross_profile_and_fixed_token_exchange(self):
        for origin, target in (
            ("slides", "contacts"),
            ("slides", "tasks"),
            ("tasks", "slides"),
            ("slides", "sheets"),
            ("contacts", "slides"),
            ("sheets", "slides"),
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
            (TOKEN_REPLY | {"scope": " ".join(sorted(tasks.SCOPES))}, "scopes-unverified"),
            (TOKEN_REPLY | {"scope": " ".join(sorted(sheets.SCOPES))}, "scopes-unverified"),
            (
                TOKEN_REPLY
                | {"scope": TOKEN_REPLY["scope"] + " https://www.googleapis.com/auth/presentations"},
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
                        with self.assertRaisesRegex(ProviderError, "slides-oauth-" + error):
                            oauth.exchange(
                                CLIENT, original, session=http, clock=lambda: NOW, profile="slides"
                            )
                    else:
                        result = oauth.exchange(
                            CLIENT, original, session=http, clock=lambda: NOW, profile="slides"
                        )
                        self.assertEqual(result.scopes, p.SCOPES)
                        self.assertEqual(result.expires_at, NOW + 3600)
                        self.assertNotIn(TOKEN, repr(result))
                    with self.assertRaisesRegex(ProviderError, "session-expired"):
                        oauth.exchange(CLIENT, original, session=http, clock=lambda: NOW, profile="slides")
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


class SlidesSetupTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.now = NOW
        self.elapsed = 0.0
        self.store = Store(self.root / "pilot.sqlite3", clock=lambda: self.now)
        self.store.register(ACCOUNT, "+15555550101", "+15555550202", "AC" + "a" * 32, "UTC")
        self.store.set_provisioned(ACCOUNT, verified=True)
        with self.store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id=?", (ACCOUNT,))
        self.manager = GoogleSlidesConnectionStore(
            self.root / "google-slides",
            Fernet.generate_key(),
            current_epoch=lambda owner: self.store.read_admission_epoch(p.NAMESPACE, owner),
            on_change=self.store.apply_external_read_connection_change,
            clock=lambda: self.now,
        )
        self.peer = GoogleTasksConnectionStore(
            self.root / "google-tasks",
            Fernet.generate_key(),
            current_epoch=lambda owner: self.store.read_admission_epoch(tasks.NAMESPACE, owner),
            on_change=self.store.apply_external_read_connection_change,
            clock=lambda: self.now,
        )
        self.peer.publish(
            ACCOUNT,
            expected_revision=0,
            expected_epoch=self.store.read_admission_epoch(tasks.NAMESPACE, ACCOUNT),
            credentials={
                "subject": SUBJECT,
                "scopes": sorted(tasks.SCOPES),
                "tasklist_ids": ["FixtureTasks_42"],
                "access_token": "synthetic-peer-token",
                "expires_at": NOW + 500,
            },
        )
        self.peer_before = self.peer.load(ACCOUNT)
        self.candidate = oauth.TokenCandidate(TOKEN, p.SCOPES, NOW + 300)
        self.events = []
        self.selection = (2,)

    def initial(self, review):
        self.events.append(("initial", review))
        return True

    def acquire(self, review):
        self.events.append(("consent", review))
        return self.candidate

    def picker(self, review):
        self.events.append(("picker", review))
        return True

    def select(self, review):
        self.events.append(("select", review))
        return self.selection

    def admit(self, review):
        self.events.append(("admission", review))
        return True

    @contextmanager
    def fixture(self, responses):
        server = FixtureServer(responses)
        try:
            with LocalSession(server) as session:
                yield session, server
            self.assertFalse(server.unexpected)
            self.assertEqual(server.responses, [])
            self.assertTrue(
                all(
                    call["method"] == "GET"
                    and call["path"] in {IDENTITY_PATH, META_PATH}
                    and call["auth"] == "Bearer " + TOKEN
                    for call in server.calls
                )
            )
        finally:
            server.close()

    def run_setup(self, session, *, pick=False, metadata_only=False, ids=None, **changes):
        values = () if (pick or metadata_only) else (PAGE,)
        kwargs = {
            "confirm_initial": self.initial,
            "acquire_candidate": self.acquire,
            "confirm_admission": self.admit,
            "session": session,
            "monotonic": lambda: self.elapsed,
            "metadata_only": metadata_only,
            "pick_pages": pick,
        }
        if pick:
            kwargs |= {"confirm_picker": self.picker, "select_pages": self.select}
        return setup.setup_owner_slides(
            self.store,
            self.manager,
            ACCOUNT,
            PRESENTATION,
            values if ids is None else ids,
            EMAIL,
            **(kwargs | changes),
        )

    def refused(self, responses, reason, **changes):
        with self.fixture(responses) as (session, _):
            with self.assertRaisesRegex(ProviderError, reason):
                self.run_setup(session, **changes)
        self.assertEqual(self.peer.load(ACCOUNT), self.peer_before)

    def test_exact_and_metadata_only_replace_peer_preserved(self):
        values = metadata(slides=[slide(), slide(SECOND, skipped=True)], revision=None)
        with self.fixture(metadata_reads(values) * 2) as (session, server):
            result = self.run_setup(session, ids=(SECOND, PAGE))
            self.assertEqual(len(server.calls), 6)
        self.assertEqual(
            self.manager.load(ACCOUNT).presentations,
            (p.SlidesPresentationBinding(PRESENTATION, tuple(sorted((PAGE, SECOND)))),),
        )
        self.assertEqual(self.events[-1][1].presentation.pages[1], setup.PageMetadata(SECOND, 2, True))
        self.assertEqual(result["page_count"], 2)
        self.assertFalse(result["provider_page_read_verified"])
        self.assertEqual(self.peer.load(ACCOUNT), self.peer_before)
        for private in (PRIVATE_TITLE, TOKEN, PAGE):
            self.assertNotIn(private, repr(result))
            self.assertNotIn(private.encode(), self.manager.path.read_bytes())
        self.refused([], "explicit-replacement-required", metadata_only=True)
        with self.fixture(metadata_reads(values) * 2) as (session, _):
            result = self.run_setup(session, metadata_only=True, replace_existing=True)
        self.assertEqual(result["page_count"], 0)
        self.assertEqual(
            self.manager.load(ACCOUNT).presentations, (p.SlidesPresentationBinding(PRESENTATION, ()),)
        )
        self.assertEqual(self.peer.load(ACCOUNT), self.peer_before)

    def test_picker_review_bounded_exact_selected_membership(self):
        values = metadata(
            slides=[slide(), slide(SECOND, skipped=True)] + [slide("pageFixture" + str(i)) for i in range(58)]
        )
        with self.fixture([identity()] + metadata_reads(values) * 3) as (session, server):
            result = self.run_setup(session, pick=True)
            self.assertEqual(len(server.calls), 10)
        self.assertEqual(
            [name for name, _ in self.events], ["initial", "consent", "picker", "select", "admission"]
        )
        shown = self.events[-2][1]
        self.assertEqual((len(shown.pages), shown.slide_count, shown.exhaustive), (50, 60, False))
        self.assertEqual(self.manager.load(ACCOUNT).presentations[0].page_ids, (SECOND,))
        self.assertTrue(result["setup_picker_used"])
        self.assertEqual(self.peer.load(ACCOUNT), self.peer_before)

    def test_mode_scope_cancel_and_worker_exclusion_before_network(self):
        self.refused([], "arguments-invalid", ids=())
        self.refused([], "arguments-invalid", metadata_only=True, ids=(PAGE,))
        self.refused([], "arguments-invalid", pick=True, operations=(p.PRESENTATION_GET,))
        self.refused([], "cancelled", confirm_initial=lambda _: False)
        self.candidate = oauth.TokenCandidate(TOKEN, tasks.SCOPES, NOW + 300)
        self.refused([], "token-unavailable")
        lock = RuntimeLock(self.root / "runtime/worker.lock")
        self.assertTrue(lock.claim())
        try:
            self.refused([], "owner-worker-active")
        finally:
            lock.close()
        self.assertIsNone(self.manager.load(ACCOUNT))

    def test_picker_cancel_and_bounded_invalid_selection(self):
        self.refused([identity()], "picker-cancelled", pick=True, confirm_picker=lambda _: False)
        self.selection = (2,)
        self.refused([identity()] + metadata_reads(), "selection-invalid", pick=True)
        self.selection = None
        self.refused([identity()] + metadata_reads(), "no-selection", pick=True)
        self.assertIsNone(self.manager.load(ACCOUNT))

    def test_changed_page_id_wrong_principal_or_page_body_fails_closed(self):
        self.refused(metadata_reads(metadata(slides=[slide(SECOND)])), "page-not-member")
        self.refused([identity(sub="different-subject", email="wrong@example.test")], "identity-mismatch")
        self.refused(
            [identity(), metadata_response(metadata(slides=[slide() | {"pageElements": []}]))],
            "response-invalid",
        )
        self.refused(metadata_reads() + metadata_reads(metadata(title="changed")), "presentation-changed")
        self.refused(
            metadata_reads() + metadata_reads(metadata(slides=[slide(skipped=True)])), "presentation-changed"
        )
        self.assertIsNone(self.manager.load(ACCOUNT))

    def test_final_cancel_deadline_route_and_revoke_fence(self):
        self.refused(metadata_reads(), "cancelled-after-consent", confirm_admission=lambda _: False)

        def elapsed(_):
            self.elapsed += setup.REVIEW_SECONDS + 1
            return True

        self.refused(metadata_reads(), "deadline", confirm_admission=elapsed)
        self.elapsed = 0

        def revoke(_):
            self.manager.revoke(
                ACCOUNT,
                expected_revision=0,
                expected_epoch=self.store.read_admission_epoch(p.NAMESPACE, ACCOUNT),
            )
            return True

        # Explicit epoch/revision CAS rejects a competing local connection change.
        self.refused(metadata_reads(), "connection-changed", confirm_admission=revoke)
        self.assertIsNone(self.manager.load(ACCOUNT))

    def test_connected_previous_subject_and_picker_freshness(self):
        first = metadata(slides=[slide(), slide(SECOND)])
        moved = metadata(slides=[slide(SECOND), slide()])
        self.refused(
            [identity()] + metadata_reads(first) + metadata_reads(moved), "presentation-changed", pick=True
        )
        self.assertIsNone(self.manager.load(ACCOUNT))
        with self.fixture(metadata_reads(first) * 2) as (session, _):
            self.run_setup(session)
        previous = self.manager.load(ACCOUNT)
        self.refused([identity(sub="different-subject")], "identity-mismatch", replace_existing=True)
        self.assertEqual(self.manager.load(ACCOUNT), previous)


class SlidesCliTests(unittest.TestCase):
    def test_exact_profile_cli_picker_and_metadata_modes(self):
        from imperium.pilot import config

        with TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "pilot.sqlite3").touch()
            client = root / "slides-client.json"
            profile = {
                "enabled": True,
                "operations": [p.PRESENTATION_GET, p.PAGE_READ],
                "encryption_key_env": "VANCE_GOOGLE_SLIDES_FIXTURE_ENCRYPTION_KEY",
                "client_secrets_file": str(client),
            }
            configuration = {"google_slides": profile, "state_directory": str(root)}
            store = Mock()
            store.clock = lambda: NOW
            manager = Mock()
            base = [
                "--config",
                str(root / "owner.json"),
                "--account",
                ACCOUNT,
                "--expected-email",
                EMAIL,
                "--presentation-id",
                PRESENTATION,
            ]
            with (
                patch.object(config, "read_config", return_value=configuration),
                patch.object(
                    config, "build_slides_services", return_value=(manager, None, profile["operations"])
                ),
                patch.object(setup, "Store", return_value=store),
                patch.object(setup.sys.stdin, "isatty", return_value=True),
                patch.object(setup.sys.stdout, "isatty", return_value=True),
                patch.object(setup, "load_client", return_value=CLIENT) as load,
                patch.object(setup, "await_consent", return_value="fixture-proof") as consent,
                patch.object(
                    setup, "exchange", return_value=oauth.TokenCandidate(TOKEN, p.SCOPES, NOW + 300)
                ) as exchange,
            ):

                def admission(store_arg, manager_arg, owner, deck, pages, email, **kwargs):
                    self.assertIs(store_arg, store)
                    self.assertIs(manager_arg, manager)
                    self.assertEqual((owner, deck, email), (ACCOUNT, PRESENTATION, EMAIL))
                    review = setup.InitialReview(
                        owner,
                        email,
                        deck,
                        pages,
                        tuple(sorted(p.SCOPES)),
                        tuple(sorted(setup.OPERATIONS)),
                        False,
                        kwargs.get("pick_pages", False),
                        kwargs["metadata_only"],
                    )
                    self.assertEqual(kwargs["acquire_candidate"](review).scopes, p.SCOPES)
                    return {"page_count": len(pages)}

                with patch.object(setup, "setup_owner_slides", side_effect=admission) as call:
                    for flags, expected in (
                        (["--page-id", PAGE], (PAGE,)),
                        (["--pick-pages"], ()),
                        (["--metadata-only"], ()),
                    ):
                        self.assertEqual(setup.main(base + flags), 0)
                        self.assertEqual(call.call_args.args[4], expected)
                        self.assertEqual(
                            call.call_args.kwargs.get("pick_pages", False), "--pick-pages" in flags
                        )
                        self.assertEqual(call.call_args.kwargs["metadata_only"], "--metadata-only" in flags)
                self.assertEqual(load.call_count, 3)
                self.assertEqual(exchange.call_count, 3)
                for item in consent.call_args_list:
                    self.assertEqual(item.kwargs, {"profile": "slides"})
                for peer in (
                    "google",
                    "google_workspace",
                    "google_sheets",
                    "google_contacts",
                    "google_tasks",
                ):
                    configuration[peer] = {"client_secrets_file": str(client)}
                    with patch.object(setup, "setup_owner_slides") as blocked:
                        self.assertEqual(setup.main(base + ["--page-id", PAGE]), 1)
                        blocked.assert_not_called()
                    del configuration[peer]
                self.assertEqual(consent.call_count, 3)

    def test_existing_google_cli_refuses_slides_client_before_consent(self):
        from imperium.pilot import config, google_sheets_setup, google_contacts_setup, google_tasks_setup

        with TemporaryDirectory() as temp:
            root = Path(temp)
            client = root / "shared-client.json"
            (root / "pilot.sqlite3").touch()
            base = ["--config", str(root / "owner.json"), "--account", ACCOUNT, "--expected-email", EMAIL]
            for module, key, operations, mode, env in (
                (
                    google_sheets_setup,
                    "google_sheets",
                    [sheets.METADATA],
                    ["--spreadsheet-id", "FixtureSheet"],
                    "VANCE_GOOGLE_SHEETS_FIXTURE_ENCRYPTION_KEY",
                ),
                (
                    google_contacts_setup,
                    "google_contacts",
                    [contacts.CONTACT_GET],
                    ["--contact-binding", "people/cFixture=source-1"],
                    "VANCE_GOOGLE_CONTACTS_FIXTURE_ENCRYPTION_KEY",
                ),
                (
                    google_tasks_setup,
                    "google_tasks",
                    [tasks.METADATA],
                    ["--tasklist-id", "FixtureTaskList"],
                    "VANCE_GOOGLE_TASKS_FIXTURE_ENCRYPTION_KEY",
                ),
            ):
                configuration = {
                    key: {
                        "enabled": True,
                        "operations": operations,
                        "encryption_key_env": env,
                        "client_secrets_file": str(client),
                    },
                    "google_slides": {"client_secrets_file": str(client)},
                    "state_directory": str(root),
                }
                with (
                    patch.object(config, "read_config", return_value=configuration),
                    patch.object(module.sys.stdin, "isatty", return_value=True),
                    patch.object(module.sys.stdout, "isatty", return_value=True),
                    patch.object(module, "await_consent") as blocked,
                ):
                    self.assertEqual(module.main(base + mode), 1)
                    blocked.assert_not_called()


if __name__ == "__main__":
    unittest.main()
