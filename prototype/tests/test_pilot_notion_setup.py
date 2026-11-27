"""Actual loopback OAuth callback and fixed synthetic Notion HTTP setup traffic."""

import base64
from contextlib import contextmanager
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import socket
import threading
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlencode, urlsplit

import requests
from cryptography.fernet import Fernet

from imperium.pilot import notion_oauth as oauth, notion_setup as setup, notion_provider as n
from imperium.pilot.config import build_notion_services
from imperium.pilot.contracts import ProviderError
from imperium.pilot.store import Store
from imperium.pilot.supervision import RuntimeLock
import test_pilot_notion_provider as f


CLIENT_ID = "12345678-abcd-4000-8000-000000000010"
OAUTH_OWNER = "12345678-abcd-4000-8000-000000000011"
SECRET = "synthetic-client-secret-not-live"
CODE = "synthetic-one-use-code"
REFRESH = "synthetic-refresh-not-saved"
KEY_ENV = "VANCE_NOTION_SETUP_ENCRYPTION_KEY"
ID_ENV = "VANCE_NOTION_SETUP_CLIENT_ID"
SECRET_ENV = "VANCE_NOTION_SETUP_CLIENT_SECRET"
TOKEN_PATH = "/v1/oauth/token"
OTHER_PATH = "/v1/pages/" + f.OTHER


def free_port():
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        return listener.getsockname()[1]


def client(port=None):
    return oauth.OAuthClient(CLIENT_ID, f"http://127.0.0.1:{port or free_port()}{oauth.CALLBACK}", SECRET)


def token(**changes):
    return {
        "token_type": "bearer",
        "access_token": f.TOKEN,
        "refresh_token": REFRESH,
        "bot_id": f.SUBJECT,
        "workspace_id": f.WORKSPACE,
        "duplicated_template_id": None,
        "owner": {"type": "user", "user": {"object": "user", "id": OAUTH_OWNER}},
        "workspace_name": "PRIVATE NAME",
        **changes,
    }


def identity(**changes):
    return {
        "object": "user",
        "id": f.SUBJECT,
        "type": "bot",
        "bot": {
            "workspace_id": f.WORKSPACE,
            "owner": {"type": "user", "user": {"object": "user", "id": OAUTH_OWNER}},
        },
        **changes,
    }


def page(identifier=f.PAGE, **changes):
    return {
        "object": "page",
        "id": identifier,
        "in_trash": False,
        "last_edited_time": f.EDITED,
        "properties": {"title": "PRIVATE BODY NEVER SAVED"},
        **changes,
    }


def response(method, path, body, *, status=200, headers=None, hook=None):
    return method, path, body, status, headers or {}, hook


def token_response(payload=None, **kwargs):
    return response("POST", TOKEN_PATH, token() if payload is None else payload, **kwargs)


def metadata(identifier=f.PAGE, **changes):
    return response("GET", "/v1/pages/" + identifier, page(identifier, **changes))


def identity_response(**changes):
    return response("GET", f.USER_PATH, identity(**changes))


class HTTPFixture:
    def __init__(self, responses):
        self.responses, self.calls, self.unexpected = list(responses), [], False
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def run(self):
                size = int(self.headers.get("Content-Length", 0))
                payload = self.rfile.read(size) if size else b""
                outer.calls.append(
                    {
                        "method": self.command,
                        "path": self.path,
                        "auth": self.headers.get("Authorization"),
                        "version": self.headers.get("Notion-Version"),
                        "body": json.loads(payload) if payload else None,
                        "cookie": self.headers.get("Cookie"),
                    }
                )
                if not outer.responses:
                    outer.unexpected = True
                    self.send_error(500)
                    return
                method, path, body, status, headers, hook = outer.responses.pop(0)
                if (method, path) != (self.command, self.path):
                    outer.unexpected = True
                    self.send_error(500)
                    return
                if hook:
                    hook()
                raw = body if isinstance(body, bytes) else json.dumps(body).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                for key, value in headers.items():
                    self.send_header(key, value)
                self.end_headers()
                try:
                    self.wfile.write(raw)
                except OSError:
                    pass

            do_GET = run
            do_POST = run

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(
            target=self.server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True
        )
        self.thread.start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(2)


class LocalSession(requests.Session):
    def __init__(self, fixture):
        super().__init__()
        self.fixture = fixture

    def request(self, method, url, **kwargs):
        parsed = urlsplit(url)
        valid = {
            ("POST", TOKEN_PATH),
            ("GET", f.USER_PATH),
            ("GET", f.PAGE_PATH),
            ("GET", OTHER_PATH),
        }
        if (
            parsed.scheme != "https"
            or parsed.netloc != "api.notion.com"
            or parsed.query
            or parsed.fragment
            or (method, parsed.path) not in valid
            or kwargs.get("allow_redirects") is not False
            or kwargs.get("stream") is not True
        ):
            self.fixture.unexpected = True
            raise AssertionError("Unexpected destination")
        return super().request(
            method, f"http://127.0.0.1:{self.fixture.server.server_port}{parsed.path}", **kwargs
        )


@contextmanager
def http_fixture(test, responses):
    fixture = HTTPFixture(responses)
    session = LocalSession(fixture)
    try:
        yield fixture, session
    finally:
        session.close()
        fixture.close()
        test.assertFalse(fixture.unexpected)
        test.assertEqual(fixture.responses, [])


class OAuthTests(unittest.TestCase):
    def test_exact_state_redirect_expiry_and_one_use(self):
        c = client()
        now = [20.0]
        state = oauth.ConsentSession(c, monotonic=lambda: now[0], seconds=2)
        params = parse_qs(urlsplit(state.url).query)
        self.assertEqual(urlsplit(state.url)._replace(query="").geturl(), oauth.AUTHORIZE_URL)
        self.assertEqual(params["redirect_uri"], [c.redirect_uri])
        self.assertEqual(params["owner"], ["user"])
        self.assertNotIn(SECRET, repr(c))
        target = oauth.CALLBACK + "?" + urlencode({"code": CODE, "state": params["state"][0]})
        for bad, host in (
            (target, "localhost:1234"),
            (target.replace("callback", "other"), state.host),
            (target + "&state=wrong", state.host),
            (target + "&code=other", state.host),
            (target + "&error=access_denied", state.host),
            (target.replace(params["state"][0], "oops"), state.host),
        ):
            self.assertFalse(state.accept(bad, host))
        self.assertTrue(state.accept(target, state.host))
        self.assertFalse(state.accept(target, state.host))
        self.assertEqual(state.take_code(), CODE)
        with self.assertRaises(ProviderError):
            state.take_code()
        expired = oauth.ConsentSession(c, monotonic=lambda: now[0], seconds=2)
        target = (
            oauth.CALLBACK
            + "?"
            + urlencode({"state": parse_qs(urlsplit(expired.url).query)["state"][0], "code": CODE})
        )
        now[0] += 3
        self.assertFalse(expired.accept(target, expired.host))
        with self.assertRaisesRegex(ProviderError, "session-expired"):
            expired.take_code()

    def test_real_local_callback_and_sanitized_browser_response(self):
        c = client()
        captured, threads = [], []

        def opener(url):
            def browser():
                session = requests.Session()
                session.trust_env = False
                state = parse_qs(urlsplit(url).query)["state"][0]
                good = c.redirect_uri + "?" + urlencode({"state": state, "code": CODE})
                bad = c.redirect_uri + "?state=wrong&code=bad"
                captured.append(session.get(bad, timeout=3).status_code)
                captured.append(session.post(good, timeout=3).status_code)
                captured.append(session.get(good, headers={"Host": "example.test"}, timeout=3).status_code)
                final = session.get(good, timeout=3)
                captured.extend(
                    (final.status_code, final.url, final.text, final.headers.get("Cache-Control"))
                )
                session.close()

            thread = threading.Thread(target=browser)
            threads.append(thread)
            thread.start()
            return True

        self.assertEqual(oauth.await_consent(c, opener=opener, seconds=10), CODE)
        for thread in threads:
            thread.join(4)
        self.assertEqual(captured[:4], [400, 405, 400, 200])
        self.assertTrue(captured[4].endswith(oauth.COMPLETE))
        self.assertNotIn(CODE, captured[4] + captured[5])
        self.assertEqual(captured[6], "no-store")

    def test_denied_or_wrong_redirect_no_exchange(self):
        c = client()
        denied = oauth.ConsentSession(c)
        state = parse_qs(urlsplit(denied.url).query)["state"][0]
        target = (
            oauth.CALLBACK
            + "?"
            + urlencode({"state": state, "error": "access_denied", "error_description": SECRET})
        )
        self.assertTrue(denied.accept(target, denied.host))
        with self.assertRaisesRegex(ProviderError, "consent-denied"):
            denied.take_code()
        for redirect in (
            "https://example.test/callback",
            "http://localhost:1234/notion/oauth/callback",
            c.redirect_uri + "?x=1",
        ):
            with self.assertRaises(ProviderError):
                oauth.OAuthClient(CLIENT_ID, redirect, SECRET)
        with self.assertRaisesRegex(ProviderError, "browser-unavailable"):
            oauth.await_consent(c, opener=lambda _: False, seconds=1)

    def test_actual_token_exchange_exact_headers_and_secret_free_candidate(self):
        c = client()
        with http_fixture(self, [token_response()]) as (http, session):
            candidate = oauth.exchange(c, CODE, session=session, clock=lambda: f.NOW)
            self.assertEqual(candidate.bot_id, f.SUBJECT)
            self.assertEqual(candidate.workspace_id, f.WORKSPACE)
            self.assertEqual(candidate.oauth_owner_id, OAUTH_OWNER)
            self.assertNotIn(f.TOKEN, repr(candidate))
            self.assertNotIn(REFRESH, repr(candidate))
            self.assertEqual(
                http.calls,
                [
                    {
                        "method": "POST",
                        "path": TOKEN_PATH,
                        "auth": "Basic " + base64.b64encode((CLIENT_ID + ":" + SECRET).encode()).decode(),
                        "version": n.API_VERSION,
                        "body": {
                            "grant_type": "authorization_code",
                            "code": CODE,
                            "redirect_uri": c.redirect_uri,
                        },
                        "cookie": None,
                    }
                ],
            )

    def test_exchange_fail_closed_no_retry_or_template_grant(self):
        cases = [
            token_response(token(duplicated_template_id=f.OTHER)),
            token_response(token(bot_id="name")),
            token_response(token(owner={"type": "workspace", "workspace": True})),
            token_response(token(expires_in=True)),
            token_response(token(token_type="other")),
            token_response(b'{"token_type":"bearer","token_type":"duplicate"}'),
            token_response({"private": SECRET}, status=500),
            token_response({}, status=302, headers={"Location": "https://example.test/not-visited"}),
        ]
        for item in cases:
            with http_fixture(self, [item]) as (http, session):
                with self.assertRaises(ProviderError) as error:
                    oauth.exchange(client(), CODE, session=session, clock=lambda: f.NOW)
                self.assertNotIn(SECRET, str(error.exception))
                self.assertEqual(len(http.calls), 1)


class SetupTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.state = Path(temp.name)
        self.now = f.NOW
        self.store = Store(self.state / "pilot.sqlite3", clock=lambda: self.now)
        self.store.register("owner", "+15555550101", "+15555550202", "AC" + "a" * 32, "America/Chicago")
        self.store.set_provisioned("owner", verified=True)
        with self.store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
        self.client = client()
        self.key = Fernet.generate_key().decode()
        self.config = {
            "version": 1,
            "state_directory": str(self.state),
            "notion": {
                "enabled": True,
                "operations": [n.PAGE_READ],
                "encryption_key_env": KEY_ENV,
                "oauth_client_id_env": ID_ENV,
                "oauth_client_secret_env": SECRET_ENV,
                "oauth_redirect_uri": self.client.redirect_uri,
            },
        }
        self.env = patch.dict("os.environ", {KEY_ENV: self.key, ID_ENV: CLIENT_ID, SECRET_ENV: SECRET})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.manager, _, _ = build_notion_services(self.config, self.store)
        self.initial, self.admission, self.consent_calls = [], [], []

    def confirm_initial(self, review):
        self.initial.append(review)
        return True

    def confirm_admission(self, review):
        self.admission.append(review)
        return True

    def consent(self, c):
        self.consent_calls.append(c)
        return CODE

    def setup(self, session, **changes):
        kwargs = {
            "confirm_initial": self.confirm_initial,
            "confirm_admission": self.confirm_admission,
            "consent": self.consent,
            "session": session,
        } | changes
        return setup.setup_owner_notion(self.config, self.store, "owner", [f.PAGE, f.OTHER], **kwargs)

    def verify_responses(self):
        return [identity_response(), metadata(), metadata(f.OTHER), identity_response()]

    def test_full_exact_admission_reverify_post_review_and_protected_publish(self):
        with http_fixture(self, [token_response()] + self.verify_responses() * 2) as (http, session):
            result = self.setup(session)
            self.assertEqual(len(http.calls), 9)
            self.assertEqual([call["method"] for call in http.calls], ["POST"] + ["GET"] * 8)
            self.assertTrue(all(call["auth"] == "Bearer " + f.TOKEN for call in http.calls[1:]))
            self.assertTrue(result["connected"])
            self.assertFalse(result["remote_scope_proven"])
            self.assertFalse(result["provider_content_read_verified"])
        self.assertEqual(len(self.initial), 1)
        self.assertEqual(len(self.admission), 1)
        saved = self.manager.load("owner")
        self.assertEqual(saved.workspace_id, f.WORKSPACE)
        self.assertEqual(saved.subject, f.SUBJECT)
        self.assertEqual(saved.page_ids, (f.PAGE, f.OTHER))
        self.assertEqual(saved.expires_at, self.now + setup.DEFAULT_HOURS * 3600)
        self.assertTrue(
            self.store.read_connection_current(n.NAMESPACE, "owner", saved.revision, saved.account_epoch)
        )
        for value in (f.TOKEN, REFRESH, SECRET, CODE, "PRIVATE BODY NEVER SAVED", "PRIVATE NAME"):
            self.assertNotIn(value, repr(result) + repr(self.initial) + repr(self.admission))
            self.assertNotIn(value.encode(), self.manager.path.read_bytes())
        self.assertNotIn(REFRESH, repr(saved))

    def test_end_to_end_local_callback_and_token_exchange_preserve_peer(self):
        from imperium.pilot.config import build_github_services
        import test_pilot_github_provider as gh

        peer_key = "VANCE_GITHUB_SETUP_ENCRYPTION_KEY"
        config = self.config | {
            "github": {
                "enabled": True,
                "operations": [gh.gh.REPOSITORY_GET],
                "encryption_key_env": peer_key,
            }
        }
        with patch.dict("os.environ", {peer_key: Fernet.generate_key().decode()}):
            peer, _, _ = build_github_services(config, self.store)
            peer.publish(
                "owner",
                expected_revision=0,
                expected_epoch=self.store.read_admission_epoch(gh.gh.NAMESPACE, "owner"),
                credentials={
                    "subject": gh.SUBJECT,
                    "scopes": [gh.gh.METADATA_READ],
                    "repositories": [{"full_name": gh.REPO, "id": gh.REPO_ID}],
                    "access_token": gh.TOKEN,
                    "expires_at": self.now + 300,
                },
            )
            before = peer.load("owner")
            threads = []
            callback_status = []

            def consent(c):
                def open_fixture(url):
                    def browser():
                        local = requests.Session()
                        local.trust_env = False
                        query = parse_qs(urlsplit(url).query)
                        reply = local.get(
                            c.redirect_uri + "?" + urlencode({"state": query["state"][0], "code": CODE}),
                            timeout=3,
                        )
                        callback_status.append(reply.status_code)
                        local.close()

                    thread = threading.Thread(target=browser)
                    threads.append(thread)
                    thread.start()
                    return True

                return oauth.await_consent(c, opener=open_fixture, seconds=10)

            with http_fixture(
                self, [token_response(token(expires_in=3600))] + self.verify_responses() * 2
            ) as (http, session):
                result = self.setup(session, consent=consent)
                self.assertTrue(result["connected"])
                self.assertEqual(result["expires_at"], self.now + 3600)
                self.assertEqual(len(http.calls), 9)
            for thread in threads:
                thread.join(4)
                self.assertFalse(thread.is_alive())
            self.assertEqual(callback_status, [200])
            self.assertEqual(peer.load("owner"), before)
            self.assertEqual(self.store.read_admission_epoch(gh.gh.NAMESPACE, "owner"), before.account_epoch)

    def test_second_probe_mismatch_after_review_drops_candidate(self):
        changed = response("GET", f.PAGE_PATH, page(f.OTHER))
        with http_fixture(
            self, [token_response()] + self.verify_responses() + [identity_response(), changed]
        ) as (_, session):
            with self.assertRaisesRegex(ProviderError, "result-mismatch"):
                self.setup(session)
        self.assertEqual(len(self.admission), 1)
        self.assertIsNone(self.manager.load("owner"))
        self.assertEqual(self.manager.revision("owner"), 0)

    def test_cancel_before_or_after_consent_no_local_publication(self):
        with (
            http_fixture(self, []) as (http, session),
            self.assertRaisesRegex(ProviderError, "setup-cancelled"),
        ):
            self.setup(session, confirm_initial=lambda _: False)
        self.assertEqual(self.consent_calls, [])
        with (
            http_fixture(self, [token_response()] + self.verify_responses()) as (http, session),
            self.assertRaisesRegex(ProviderError, "cancelled-after-consent"),
        ):
            self.setup(session, confirm_admission=lambda _: False)
        self.assertIsNone(self.manager.load("owner"))
        self.assertEqual(self.manager.revision("owner"), 0)

    def test_wrong_identity_page_mismatch_and_provider_error_never_publish(self):
        for responses in (
            [token_response(), identity_response(id=f.OTHER)],
            [
                token_response(),
                identity_response(
                    bot={
                        "workspace_id": f.OTHER,
                        "owner": {"type": "user", "user": {"object": "user", "id": OAUTH_OWNER}},
                    }
                ),
            ],
            [
                token_response(),
                identity_response(
                    bot={
                        "workspace_id": f.WORKSPACE,
                        "owner": {"type": "user", "user": {"object": "user", "id": f.OTHER}},
                    }
                ),
            ],
            [token_response(), identity_response(), response("GET", f.PAGE_PATH, page(f.OTHER))],
            [token_response(), identity_response(), response("GET", f.PAGE_PATH, {}, status=404)],
        ):
            with http_fixture(self, responses) as (_, session), self.assertRaises(ProviderError):
                self.setup(session)
            self.assertIsNone(self.manager.load("owner"))
            self.assertEqual(self.manager.revision("owner"), 0)

    def test_review_race_revoke_or_expiry_blocks_before_publish(self):
        def change(_):
            with self.store.db() as db:
                db.execute("UPDATE accounts SET epoch=epoch+1 WHERE id='owner'")
            return True

        with (
            http_fixture(self, [token_response()] + self.verify_responses()) as (_, session),
            self.assertRaisesRegex(ProviderError, "connection-changed"),
        ):
            self.setup(session, confirm_admission=change)
        self.assertIsNone(self.manager.load("owner"))
        monotonic = [20.0]

        def expire(_):
            monotonic[0] += setup.REVIEW_SECONDS + 1
            return True

        with (
            http_fixture(self, [token_response()] + self.verify_responses()) as (_, session),
            self.assertRaisesRegex(ProviderError, "connection-changed"),
        ):
            self.setup(session, confirm_admission=expire, monotonic=lambda: monotonic[0])
        self.assertIsNone(self.manager.load("owner"))

    def test_worker_lock_and_existing_connection_require_explicit_review(self):
        lock = RuntimeLock(self.state / "runtime/worker.lock")
        self.assertTrue(lock.claim())
        try:
            with (
                http_fixture(self, []) as (_, session),
                self.assertRaisesRegex(ProviderError, "worker-active"),
            ):
                self.setup(session)
        finally:
            lock.close()
        self.manager.publish(
            "owner",
            expected_revision=0,
            expected_epoch=self.store.read_admission_epoch(n.NAMESPACE, "owner"),
            credentials={
                "subject": f.SUBJECT,
                "workspace_id": f.WORKSPACE,
                "scopes": sorted(n.SCOPES),
                "page_ids": [f.PAGE],
                "access_token": f.TOKEN,
                "expires_at": self.now + 300,
            },
        )
        original = self.manager.load("owner")
        with (
            http_fixture(self, []) as (_, session),
            self.assertRaisesRegex(ProviderError, "replacement-required"),
        ):
            self.setup(session)
        self.assertEqual(original, self.manager.load("owner"))
        with http_fixture(self, [token_response()] + self.verify_responses() * 2) as (_, session):
            result = self.setup(session, replace_existing=True)
        self.assertEqual(result["revision"], original.revision + 1)
        self.assertTrue(self.initial[-1].replaces_existing)
        self.assertTrue(self.admission[-1].replaces_existing)

    def test_bad_config_key_and_page_url_rejected_preconsent(self):
        self.config["notion"]["oauth_client_secret_env"] = "NOTION_SECRET"
        with (
            http_fixture(self, []) as (_, session),
            self.assertRaisesRegex(ProviderError, "secret-reference-invalid"),
        ):
            self.setup(session)
        self.config["notion"]["oauth_client_secret_env"] = SECRET_ENV
        with self.assertRaisesRegex(ProviderError, "pages-invalid"):
            setup.setup_owner_notion(
                self.config,
                self.store,
                "owner",
                ["https://example.test/" + f.PAGE],
                confirm_initial=lambda _: True,
                confirm_admission=lambda _: True,
                consent=self.consent,
            )
        self.assertEqual(self.consent_calls, [])
