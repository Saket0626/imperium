"""Disposable Tasks consent, exact metadata picker, review and protected CAS."""

from base64 import urlsafe_b64encode
from contextlib import closing, contextmanager, redirect_stdout
from dataclasses import replace
from hashlib import sha256
from io import StringIO
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import threading
import unittest
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlencode, urlsplit

import requests
from cryptography.fernet import Fernet

from imperium.pilot import (
    google_tasks_provider as p,
    google_tasks_setup as setup,
    google_sheets_oauth as oauth,
    google_sheets_provider as sheets,
    google_contacts_provider as contacts,
)
from imperium.pilot.google_tasks_connection import GoogleTasksConnectionStore
from imperium.pilot.contracts import ProviderError
from imperium.pilot.supervision import RuntimeLock
from test_pilot_google_tasks_provider import (
    ACCOUNT,
    SUBJECT,
    TOKEN,
    LIST,
    OTHER,
    NOW,
    META_PATH,
    IDENTITY_PATH,
    PRIVATE_TITLE,
    CONTINUATION,
    verified,
    metadata,
    provider,
    FixtureServer,
)


EMAIL = "owner@example.test"
CLIENT = oauth.OAuthClient("fixture-id.apps.googleusercontent.com", "synthetic-client-secret")
CODE = "synthetic-auth-code"
CALLBACK = "/tasks/oauth/callback"
COMPLETE = "/tasks/oauth/complete"
CATALOG_PATH = "/tasks/v1/users/@me/lists"
OTHER_TITLE = "Private other list"
TOKEN_REPLY = {
    "token_type": "Bearer",
    "access_token": TOKEN,
    "scope": " ".join(sorted(p.SCOPES)),
    "expires_in": 3600,
}


def identity(**changes):
    return verified(**({"email": EMAIL} | changes))


def catalogue(*rows, **changes):
    return {"kind": "tasks#taskLists", "etag": "catalog-etag", "items": list(rows)} | changes


def reads(**changes):
    return [identity(), provider(META_PATH, metadata(**changes)), identity()]


def pick_reads(value):
    return [identity(), identity(), provider(CATALOG_PATH, value), identity()]


def proof(profile="tasks"):
    consent = oauth.ConsentSession(CLIENT, 43210, EMAIL, profile=profile)
    query = parse_qs(urlsplit(consent.url).query)
    path = urlsplit(consent.redirect_uri).path
    assert consent.accept(path + "?" + urlencode({"state": query["state"][0], "code": CODE}), consent.host)
    return consent.take()


class OAuthTasksTests(unittest.TestCase):
    def test_real_local_tasks_callback_exact_profile_scope_and_cleanup(self):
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

        result = oauth.await_consent(CLIENT, EMAIL, profile="tasks", opener=opener, seconds=5)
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
        self.assertIn("Google Tasks consent returned", observed["body"])
        self.assertNotIn(CODE, observed["body"])
        self.assertEqual(observed["cache"], "no-store")
        self.assertEqual(result.profile, "tasks")
        got, verifier = result.take()
        self.assertEqual(got, CODE)
        self.assertEqual(
            urlsafe_b64encode(sha256(verifier.encode()).digest()).decode().rstrip("="), q["code_challenge"][0]
        )
        with self.assertRaisesRegex(ProviderError, "session-expired"):
            result.take()

    def test_tasks_cross_profile_and_fixed_token_exchange(self):
        for origin, target in (
            ("tasks", "contacts"),
            ("tasks", "sheets"),
            ("contacts", "tasks"),
            ("sheets", "tasks"),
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
                TOKEN_REPLY | {"scope": TOKEN_REPLY["scope"] + " https://www.googleapis.com/auth/tasks"},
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
                        with self.assertRaisesRegex(ProviderError, "tasks-oauth-" + error):
                            oauth.exchange(CLIENT, original, session=http, clock=lambda: NOW, profile="tasks")
                    else:
                        result = oauth.exchange(
                            CLIENT, original, session=http, clock=lambda: NOW, profile="tasks"
                        )
                        self.assertEqual(result.scopes, p.SCOPES)
                        self.assertEqual(result.expires_at, NOW + 3600)
                        self.assertNotIn(TOKEN, repr(result))
                    with self.assertRaisesRegex(ProviderError, "session-expired"):
                        oauth.exchange(CLIENT, original, session=http, clock=lambda: NOW, profile="tasks")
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


class Journal:
    """Disposable mirror-contract journal until Tasks registration lands."""

    def __init__(self, root):
        self.path = root / "pilot.sqlite3"
        self.admission, self.owner, self.now, self.eligible = 4, 7, NOW, True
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

    def account(self, owner):
        if owner != ACCOUNT:
            raise ValueError()
        return {"enabled": self.eligible, "provisioned": True, "sms_provider": "fixture", "epoch": self.owner}

    def read_admission_epoch(self, namespace, owner):
        return self.admission if namespace == p.NAMESPACE and owner == ACCOUNT and self.eligible else None

    def read_connection_current(self, namespace, owner, revision, epoch):
        with self.read_db() as db:
            return (
                self.read_admission_epoch(namespace, owner) == epoch
                and db.execute(
                    "SELECT 1 FROM external_read_connections WHERE namespace=? AND account_id=? AND revision=? AND epoch=? AND event='connected'",
                    (namespace, owner, revision, epoch),
                ).fetchone()
                is not None
            )

    def change(self, namespace, owner, prior, revision, event):
        if self.read_admission_epoch(namespace, owner) != prior:
            return None
        self.admission += 1
        self.owner += 1
        with self.read_db() as db:
            db.execute(
                "INSERT OR REPLACE INTO external_read_connections VALUES(?,?,?,?,?)",
                (namespace, owner, revision, self.admission, event),
            )
        return self.admission

    def clock(self):
        return self.now


class LocalSession(requests.Session):
    def __init__(self, fixture):
        super().__init__()
        self.fixture = fixture

    def request(self, method, url, **kwargs):
        parsed = urlsplit(url)
        if (
            method != "GET"
            or parsed.scheme != "https"
            or parsed.query
            or parsed.fragment
            or (parsed.netloc, parsed.path)
            not in {
                ("openidconnect.googleapis.com", IDENTITY_PATH),
                ("tasks.googleapis.com", META_PATH),
                ("tasks.googleapis.com", CATALOG_PATH),
            }
        ):
            self.fixture.unexpected = True
            raise AssertionError("unexpected setup destination or task content read")
        assert (
            kwargs["allow_redirects"] is False
            and kwargs["stream"] is True
            and "data" not in kwargs
            and "json" not in kwargs
        )
        return super().request(
            method, f"http://127.0.0.1:{self.fixture.server.server_port}{parsed.path}", **kwargs
        )


class TasksSetupTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.journal = Journal(self.root)
        self.manager = GoogleTasksConnectionStore(
            self.root / "google-tasks",
            Fernet.generate_key(),
            current_epoch=lambda owner: self.journal.read_admission_epoch(p.NAMESPACE, owner),
            on_change=self.journal.change,
            clock=self.journal.clock,
        )
        self.candidate = oauth.TokenCandidate(TOKEN, p.SCOPES, NOW + 300)
        self.elapsed = 0.0
        self.events = []
        self.selection = (2,)

    def confirm_initial(self, review):
        self.events.append(("initial", review))
        return True

    def acquire(self, review):
        self.events.append(("consent", review))
        return self.candidate

    def confirm_picker(self, review):
        self.events.append(("picker", review))
        return True

    def select(self, review):
        self.events.append(("select", review))
        return self.selection

    def confirm(self, review):
        self.events.append(("admission", review))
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
                self.assertEqual(call["authorization"], "Bearer " + TOKEN)
                self.assertEqual(call["method"], "GET")
                self.assertIsNone(call["cookie"])
                if call["path"] == META_PATH:
                    self.assertEqual(call["params"], {"fields": [p.METADATA_FIELDS]})
                elif call["path"] == CATALOG_PATH:
                    self.assertEqual(
                        call["params"],
                        {"fields": [setup.CATALOG_FIELDS], "maxResults": [str(setup.CATALOG_LIMIT)]},
                    )
        finally:
            server.close()

    def run_setup(self, session, *, picker=False, ids=None, **changes):
        ids = (() if picker else (LIST,)) if ids is None else ids
        kwargs = {
            "confirm_initial": self.confirm_initial,
            "acquire_candidate": self.acquire,
            "confirm_admission": self.confirm,
            "session": session,
            "monotonic": lambda: self.elapsed,
            "pick_lists": picker,
        }
        if picker:
            kwargs |= {"confirm_picker": self.confirm_picker, "select_lists": self.select}
        return setup.setup_owner_tasks(self.journal, self.manager, ACCOUNT, ids, EMAIL, **(kwargs | changes))

    def refused(self, responses, code, **changes):
        with self.fixture(responses) as (session, server):
            with self.assertRaisesRegex(ProviderError, "^" + code + "$"):
                self.run_setup(session, **changes)
            return server.calls

    def test_exact_ids_metadata_twice_then_encrypted_publish(self):
        with self.fixture(reads() * 2) as (session, server):
            result = self.run_setup(session)
            self.assertEqual(
                [row["path"] for row in server.calls], [IDENTITY_PATH, META_PATH, IDENTITY_PATH] * 2
            )
        self.assertEqual([kind for kind, _ in self.events], ["initial", "consent", "admission"])
        self.assertEqual(self.events[-1][1].tasklist_ids, (LIST,))
        self.assertEqual(self.events[-1][1].verified_subject, SUBJECT)
        self.assertEqual(self.events[-1][1].lists[0].title, PRIVATE_TITLE)
        self.assertEqual(self.manager.load(ACCOUNT).tasklist_ids, (LIST,))
        self.assertTrue(result["identity_and_list_metadata_verified"])
        self.assertFalse(result["provider_task_page_read_verified"] or result["setup_picker_used"])
        self.assertEqual(result["list_count"], 1)
        for private in (PRIVATE_TITLE, TOKEN, LIST):
            self.assertNotIn(private, repr(result))
            self.assertNotIn(private.encode(), self.manager.path.read_bytes())

    def test_picker_one_bounded_catalogue_then_exact_selected_metadata(self):
        value = catalogue(metadata(id=OTHER, title=OTHER_TITLE), metadata(), nextPageToken=CONTINUATION)
        with self.fixture(pick_reads(value) + reads() * 2) as (session, server):
            result = self.run_setup(session, picker=True)
            self.assertEqual(
                [row["path"] for row in server.calls],
                [IDENTITY_PATH, IDENTITY_PATH, CATALOG_PATH, IDENTITY_PATH]
                + [IDENTITY_PATH, META_PATH, IDENTITY_PATH] * 2,
            )
        self.assertEqual(
            [kind for kind, _ in self.events], ["initial", "consent", "picker", "select", "admission"]
        )
        review = self.events[-2][1]
        self.assertTrue(review.continuation_reported)
        self.assertFalse(review.exhaustive)
        self.assertEqual([row.tasklist_id for row in review.candidates], [OTHER, LIST])
        self.assertNotIn(PRIVATE_TITLE, repr(review))
        self.assertNotIn(CONTINUATION, repr(review))
        self.assertEqual(self.manager.load(ACCOUNT).tasklist_ids, (LIST,))
        self.assertTrue(result["setup_picker_used"])
        for private in (PRIVATE_TITLE, OTHER_TITLE, OTHER, CONTINUATION, TOKEN):
            self.assertNotIn(private, repr(result))
            self.assertNotIn(private.encode(), self.manager.path.read_bytes())
            self.assertNotIn(private.encode(), self.journal.path.read_bytes())

    def test_cancel_ineligible_scope_and_mode_before_any_provider_call(self):
        self.refused([], "tasks-admission-invalid", ids=("@default",))
        self.refused([], "tasks-setup-arguments-invalid", picker=True, ids=(LIST,))
        self.refused([], "tasks-setup-cancelled", confirm_initial=lambda _: False)
        lock = RuntimeLock(self.root / "runtime/worker.lock")
        self.assertTrue(lock.claim())
        try:
            self.refused([], "tasks-setup-owner-worker-active")
        finally:
            lock.close()
        self.candidate = replace(self.candidate, scopes=p.SCOPES | {"https://www.googleapis.com/auth/tasks"})
        self.refused([], "tasks-setup-token-unavailable")
        self.assertEqual(self.manager.revision(ACCOUNT), 0)

    def test_picker_decline_empty_invalid_selection_and_catalogue_failure(self):
        self.refused(
            [identity()], "tasks-setup-picker-cancelled", picker=True, confirm_picker=lambda _: False
        )
        self.selection = ()
        self.refused(pick_reads(catalogue()), "tasks-setup-no-selection", picker=True)
        for choice in ((True,), (2,), (1, 1), [1]):
            self.selection = choice
            self.refused(pick_reads(catalogue(metadata())), "tasks-setup-selection-invalid", picker=True)
        for value, code in (
            (catalogue(metadata(), metadata()), "tasks-admission-invalid"),
            (catalogue(metadata(id="@default")), "tasks-response-invalid"),
            (catalogue(*(metadata(id=f"List-{i}") for i in range(21))), "tasks-setup-catalog-limit"),
            (catalogue(metadata(notes="unexpected task content")), "tasks-list-mismatch"),
        ):
            self.refused([identity(), identity(), provider(CATALOG_PATH, value)], code, picker=True)
        self.assertEqual(self.manager.revision(ACCOUNT), 0)

    def test_metadata_changes_and_late_context_never_publish(self):
        self.refused(reads() + reads(title="Changed name"), "tasks-setup-list-changed")
        self.selection = (1,)
        self.refused(
            pick_reads(catalogue(metadata())) + reads(title="Changed after picker"),
            "tasks-setup-list-changed",
            picker=True,
        )

        def revoke(_):
            self.journal.owner += 1
            return (1,)

        self.refused(
            pick_reads(catalogue(metadata())),
            "tasks-setup-connection-changed",
            picker=True,
            select_lists=revoke,
        )

        def late(_):
            self.elapsed += setup.REVIEW_SECONDS + 1
            return True

        self.refused(reads(), "tasks-setup-deadline", confirm_admission=late)
        self.assertEqual(self.manager.revision(ACCOUNT), 0)

    def test_connected_replacement_subject_pin_and_expiry(self):
        self.manager.publish(
            ACCOUNT,
            expected_revision=0,
            expected_epoch=self.journal.admission,
            credentials={
                "subject": "previous-subject",
                "scopes": sorted(p.SCOPES),
                "tasklist_ids": [LIST],
                "access_token": TOKEN,
                "expires_at": NOW + 300,
            },
        )
        prior = self.manager.load(ACCOUNT)
        self.refused([], "tasks-setup-explicit-replacement-required")
        self.refused([identity()], "tasks-setup-identity-mismatch", picker=True, replace_existing=True)
        self.assertEqual(self.manager.load(ACCOUNT), prior)


class TasksCliTests(unittest.TestCase):
    def test_cli_uses_closed_profile_and_exact_or_picker_choice(self):
        from imperium.pilot import config

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "pilot.sqlite3").touch()
            client = root / "tasks-client.json"
            profile = {
                "enabled": True,
                "operations": [p.METADATA, p.TASKS_LIST],
                "encryption_key_env": "VANCE_GOOGLE_TASKS_FIXTURE_ENCRYPTION_KEY",
                "client_secrets_file": str(client),
            }
            configuration = {"google_tasks": profile, "state_directory": str(root)}
            store = Mock()
            store.clock = lambda: NOW
            manager = Mock()
            args = ["--config", str(root / "owner.json"), "--account", ACCOUNT, "--expected-email", EMAIL]
            with (
                patch.object(config, "read_config", return_value=configuration),
                patch.object(
                    config,
                    "build_tasks_services",
                    return_value=(manager, None, [p.METADATA, p.TASKS_LIST]),
                    create=True,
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

                def admission(store_arg, manager_arg, owner, ids, email, **kwargs):
                    self.assertIs(store_arg, store)
                    self.assertIs(manager_arg, manager)
                    self.assertEqual((owner, email), (ACCOUNT, EMAIL))
                    self.assertEqual(
                        kwargs["acquire_candidate"](
                            setup.InitialReview(
                                owner,
                                email,
                                ids,
                                tuple(sorted(p.SCOPES)),
                                tuple(sorted(setup.OPERATIONS)),
                                False,
                                kwargs.get("pick_lists", False),
                            )
                        ).scopes,
                        p.SCOPES,
                    )
                    return {"list_count": 1}

                with patch.object(setup, "setup_owner_tasks", side_effect=admission) as call:
                    self.assertEqual(setup.main(args + ["--tasklist-id", LIST]), 0)
                    self.assertEqual(call.call_args.args[3], (LIST,))
                    self.assertFalse(call.call_args.kwargs.get("pick_lists", False))
                    self.assertEqual(setup.main(args + ["--pick-task-lists"]), 0)
                    self.assertEqual(call.call_args.args[3], ())
                    self.assertTrue(call.call_args.kwargs["pick_lists"])
                self.assertEqual(load.call_count, 2)
                self.assertEqual(consent.call_count, 2)
                self.assertEqual(exchange.call_count, 2)
                for call in consent.call_args_list:
                    self.assertEqual(call.kwargs, {"profile": "tasks"})
                for peer in ("google", "google_workspace", "google_sheets", "google_contacts"):
                    configuration[peer] = {"client_secrets_file": str(client)}
                    with patch.object(setup, "setup_owner_tasks") as blocked:
                        self.assertEqual(setup.main(args + ["--tasklist-id", LIST]), 1)
                        blocked.assert_not_called()
                    del configuration[peer]
                self.assertEqual(consent.call_count, 2)
            with self.assertRaises(SystemExit):
                setup.main(args + ["--pick-task-lists", "--tasklist-id", LIST])

    def test_symmetric_sheets_contacts_client_path_refusal(self):
        from imperium.pilot import config, google_sheets_setup, google_contacts_setup

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            client = root / "shared-client.json"
            (root / "pilot.sqlite3").touch()
            base = ["--config", str(root / "owner.json"), "--account", ACCOUNT, "--expected-email", EMAIL]
            for module, key, operations, extra, env in (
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
            ):
                profile = {
                    "enabled": True,
                    "operations": operations,
                    "encryption_key_env": env,
                    "client_secrets_file": str(client),
                }
                configuration = {
                    key: profile,
                    "google_tasks": {"client_secrets_file": str(client)},
                    "state_directory": str(root),
                }
                with (
                    patch.object(config, "read_config", return_value=configuration),
                    patch.object(module.sys.stdin, "isatty", return_value=True),
                    patch.object(module.sys.stdout, "isatty", return_value=True),
                    patch.object(module, "await_consent") as blocked,
                ):
                    self.assertEqual(module.main(base + extra), 1)
                    blocked.assert_not_called()

    def test_literal_picker_display_and_no_automatic_selection(self):
        review = setup._catalog(catalogue(metadata(), nextPageToken=CONTINUATION))
        stream = StringIO()
        with redirect_stdout(stream), patch("builtins.input", return_value=""):
            self.assertEqual(setup._select_lists(review), ())
        self.assertIn(PRIVATE_TITLE, stream.getvalue())
        self.assertIn("partial", stream.getvalue())
        self.assertNotIn(CONTINUATION, stream.getvalue())
        with redirect_stdout(StringIO()), patch("builtins.input", return_value="1"):
            self.assertEqual(setup._select_lists(review), (1,))


if __name__ == "__main__":
    unittest.main()
