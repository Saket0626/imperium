"""Slack HTTPS host OAuth code/admission fixtures; no browser/provider access."""

import base64
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import unittest
from urllib.parse import parse_qs, urlencode, urlsplit

import requests
from cryptography.fernet import Fernet

from imperium.pilot import slack_oauth as oauth, slack_setup as setup, slack_provider as s
from imperium.pilot.slack_connection import SlackConnectionStore
from imperium.pilot.contracts import ProviderError
import test_pilot_slack_provider as f


CLIENT_ID = "123456789.987654321"
APP_ID = "A123ABC456"
SECRET = "synthetic-confidential-client-never-authenticates"
CODE = "synthetic-slack-code.123"
REFRESH = "xoxe-synthetic-refresh-not-retained"
REDIRECT = "https://trusted-callback.example.test" + oauth.CALLBACK_PATH
EXCHANGE = "/api/oauth.v2.access"


def client():
    return oauth.SlackOAuthClient(CLIENT_ID, APP_ID, f.TEAM, s.SCOPES, REDIRECT, SECRET)


def token(**changes):
    return {
        "ok": True,
        "token_type": "bot",
        "access_token": f.TOKEN,
        "scope": f.SCOPES_HEADER,
        "app_id": APP_ID,
        "bot_user_id": f.SUBJECT,
        "team": {"id": f.TEAM, "name": "PRIVATE TEAM"},
        "enterprise": None,
        "is_enterprise_install": False,
        "authed_user": {"id": "U999XYZ999"},
        **changes,
    }


def exchange_response(**changes):
    return f.response("POST", EXCHANGE, token(**changes))


class LocalOAuthSession(requests.Session):
    def __init__(self, fixture):
        super().__init__()
        self.fixture = fixture

    def request(self, method, url, **kwargs):
        parsed = urlsplit(url)
        if (
            parsed.scheme != "https"
            or parsed.netloc != "slack.com"
            or parsed.query
            or parsed.fragment
            or (method, parsed.path)
            not in {("POST", EXCHANGE), ("POST", f.AUTH), ("GET", "/api/conversations.info")}
            or kwargs.get("allow_redirects") is not False
            or kwargs.get("stream") is not True
            or any(key in kwargs for key in ("files", "json"))
            or parsed.path != EXCHANGE
            and kwargs.get("data") is not None
        ):
            self.fixture.unexpected = True
            raise AssertionError("unexpected Slack effect")
        return super().request(
            method, f"http://127.0.0.1:{self.fixture.server.server_port}{parsed.path}", **kwargs
        )


@contextmanager
def server(test, responses):
    fixture = f.FixtureServer(responses)
    session = LocalOAuthSession(fixture)
    try:
        yield fixture, session
    finally:
        session.close()
        fixture.close()
        test.assertFalse(fixture.unexpected)
        test.assertEqual(fixture.responses, [])


def callback(transaction, **changes):
    query = parse_qs(urlsplit(transaction.url).query)
    return REDIRECT + "?" + urlencode({"state": query["state"][0], "code": CODE, **changes})


class SlackOAuthTests(unittest.TestCase):
    def test_registered_https_state_one_use_and_scope_exact(self):
        mono = [10.0]
        transaction = oauth.SlackConsentSession(client(), monotonic=lambda: mono[0], seconds=2)
        parsed = urlsplit(transaction.url)
        query = parse_qs(parsed.query)
        self.assertEqual(parsed._replace(query="").geturl(), oauth.AUTHORIZE_URL)
        self.assertEqual(query["team"], [f.TEAM])
        self.assertEqual(set(query["scope"][0].split(",")), s.SCOPES)
        self.assertNotIn("user_scope", query)
        self.assertNotIn("code_challenge", query)
        self.assertNotIn(SECRET, repr(client()))
        good = callback(transaction)
        for target, method in (
            (good.replace("https://", "http://"), "GET"),
            (good.replace("trusted-callback", "wrong-host"), "GET"),
            (good.replace(oauth.CALLBACK_PATH, "/other"), "GET"),
            (good + "&state=duplicate", "GET"),
            (good + "&code=duplicate", "GET"),
            (callback(transaction, state="wrong"), "GET"),
            (good, "POST"),
        ):
            self.assertFalse(transaction.accept(target, method=method))
        results = []
        threads = [
            threading.Thread(target=lambda: results.append(transaction.accept(good))) for _ in range(2)
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(sorted(results), [False, True])
        self.assertEqual(transaction.take_code(), CODE)
        with self.assertRaises(ProviderError):
            transaction.take_code()
        expired = oauth.SlackConsentSession(client(), monotonic=lambda: mono[0], seconds=1)
        target = callback(expired)
        mono[0] += 2
        self.assertFalse(expired.accept(target))
        with self.assertRaisesRegex(ProviderError, "session-expired"):
            expired.take_code()

    def test_no_desktop_or_unregistered_callback_and_denial(self):
        for url in (
            "http://localhost:8765" + oauth.CALLBACK_PATH,
            "vance://slack",
            REDIRECT + "?wrong=1",
            REDIRECT.replace("/callback", "/other"),
        ):
            with self.assertRaises(ProviderError):
                replace(client(), redirect_uri=url)
        transaction = oauth.SlackConsentSession(client())
        state = parse_qs(urlsplit(transaction.url).query)["state"][0]
        self.assertTrue(
            transaction.accept(
                REDIRECT
                + "?"
                + urlencode({"state": state, "error": "access_denied", "error_description": SECRET})
            )
        )
        with self.assertRaisesRegex(ProviderError, "consent-denied"):
            transaction.take_code()

    def test_exact_basic_exchange_and_bot_identity(self):
        with server(self, [exchange_response(), f.identity()]) as (http, session):
            candidate = oauth.exchange(client(), CODE, session=session, clock=lambda: f.NOW)
            self.assertEqual(candidate.subject, f.SUBJECT)
            self.assertEqual(candidate.team_id, f.TEAM)
            self.assertEqual(oauth.verify_identity(candidate, session=session), f.BOT)
            first = http.calls[0]
            self.assertEqual(
                first["auth"], "Basic " + base64.b64encode((CLIENT_ID + ":" + SECRET).encode()).decode()
            )
            self.assertEqual(
                parse_qs(first["body"].decode()),
                {"grant_type": ["authorization_code"], "code": [CODE], "redirect_uri": [REDIRECT]},
            )
            self.assertNotIn(SECRET, first["body"].decode())
            self.assertEqual(http.calls[1]["auth"], "Bearer " + f.TOKEN)
            self.assertNotIn(f.TOKEN, repr(candidate))

    def test_invalid_scope_team_bot_user_tokens_or_expiry_refused(self):
        for changes in (
            {"scope": f.SCOPES_HEADER + ",chat:write"},
            {"scope": "channels:read"},
            {"team": {"id": f.OTHER_TEAM}},
            {"bot_user_id": "bad"},
            {"app_id": "A999XYZ999"},
            {"enterprise": {"id": "E1234567"}},
            {"is_enterprise_install": True},
            {"authed_user": {"id": "U999XYZ999", "access_token": "user-secret"}},
            {"token_type": "user"},
            {"access_token": "xoxp-user-token"},
            {"access_token": "xoxe.xoxb-1-synthetic-no-expiry"},
            {"expires_in": True},
            {"expires_in": 43201},
        ):
            with (
                server(self, [exchange_response(**changes)]) as (_, session),
                self.assertRaises(ProviderError),
            ):
                oauth.exchange(client(), CODE, session=session, clock=lambda: f.NOW)
        with server(
            self,
            [
                exchange_response(
                    access_token="xoxe.xoxb-1-synthetic-rotating", expires_in=3600, refresh_token=REFRESH
                )
            ],
        ) as (_, session):
            candidate = oauth.exchange(client(), CODE, session=session, clock=lambda: f.NOW)
            self.assertEqual(candidate.provider_expiry, f.NOW + 3600)
            self.assertNotIn(REFRESH, repr(candidate))

    def test_transport_failure_never_retries_exchange_or_exposes_body(self):
        for item in (
            f.response("POST", EXCHANGE, {"ok": False, "error": SECRET}),
            f.response("POST", EXCHANGE, {}, status=302, headers={"Location": "https://example.test/no"}),
            f.response("POST", EXCHANGE, b'{"ok":true,"ok":false}'),
            f.response("POST", EXCHANGE, {"error": SECRET}, status=429, headers={"Retry-After": "60"}),
        ):
            with server(self, [item]) as (http, session):
                with self.assertRaises(ProviderError) as failure:
                    oauth.exchange(client(), CODE, session=session, clock=lambda: f.NOW)
                self.assertNotIn(SECRET, str(failure.exception))
                self.assertEqual(len(http.calls), 1)
                self.assertFalse(failure.exception.retryable)


class SlackSetupTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.now = f.NOW
        self.epoch = 3
        self.owner_current = True
        self.mirror = None
        self.manager = SlackConnectionStore(
            Path(temp.name),
            Fernet.generate_key(),
            current_epoch=lambda owner: self.epoch if owner == f.ACCOUNT else None,
            on_change=self.change,
            clock=lambda: self.now,
        )
        self.initial = []
        self.admission = []
        self.callback_count = 0

    def change(self, namespace, account, expected_epoch, revision, event):
        self.assertEqual(namespace, s.NAMESPACE)
        self.assertEqual(account, f.ACCOUNT)
        self.assertEqual(expected_epoch, self.epoch)
        self.epoch += 1
        self.mirror = (revision, self.epoch, event)
        return self.epoch

    def verify_mirror(self, revision, epoch):
        return self.mirror == (revision, epoch, "connected")

    def confirm_initial(self, review):
        self.initial.append(review)
        return True

    def receive_callback(self, transaction):
        self.callback_count += 1
        self.assertTrue(transaction.accept(callback(transaction)))

    def confirm_admission(self, review):
        self.admission.append(review)
        return True

    def setup(self, session, **changes):
        options = {
            "current_owner": lambda: self.owner_current,
            "current_epoch": lambda: self.epoch,
            "confirm_initial": self.confirm_initial,
            "receive_callback": self.receive_callback,
            "confirm_admission": self.confirm_admission,
            "verify_mirror": self.verify_mirror,
            "session": session,
            "clock": lambda: self.now,
        } | changes
        return setup.setup_slack_grant(client(), self.manager, f.ACCOUNT, [f.CHANNEL], **options)

    def probes(self):
        return [f.identity(), f.info(), f.identity()]

    def test_full_review_then_reverification_exact_protected_grant(self):
        with server(self, [exchange_response()] + self.probes() * 2) as (http, session):
            result = self.setup(session)
            self.assertEqual(
                [(x["method"], x["path"]) for x in http.calls],
                [
                    ("POST", EXCHANGE),
                    ("POST", f.AUTH),
                    ("GET", f.INFO),
                    ("POST", f.AUTH),
                    ("POST", f.AUTH),
                    ("GET", f.INFO),
                    ("POST", f.AUTH),
                ],
            )
        self.assertTrue(result["connected"])
        self.assertTrue(result["provider_scope_exactly_verified"])
        self.assertFalse(result["history_read_verified"])
        saved = self.manager.load(f.ACCOUNT)
        self.assertEqual(saved.channel_ids, (f.CHANNEL,))
        self.assertEqual(saved.team_id, f.TEAM)
        self.assertEqual(saved.bot_id, f.BOT)
        self.assertTrue(self.verify_mirror(saved.revision, saved.account_epoch))
        self.assertEqual(len(self.initial), 1)
        self.assertEqual(len(self.admission), 1)
        for value in (f.TOKEN, SECRET, CODE, "PRIVATE TEAM", "PRIVATE TOPIC"):
            self.assertNotIn(value, repr(result) + repr(self.initial) + repr(self.admission))
            self.assertNotIn(value.encode(), self.manager.path.read_bytes())

    def test_cancel_pre_consent_and_after_metadata_no_publication(self):
        with server(self, []) as (_, session), self.assertRaisesRegex(ProviderError, "setup-cancelled"):
            self.setup(session, confirm_initial=lambda _: False)
        self.assertEqual(self.callback_count, 0)
        with (
            server(self, [exchange_response()] + self.probes()) as (_, session),
            self.assertRaisesRegex(ProviderError, "cancelled-after-consent"),
        ):
            self.setup(session, confirm_admission=lambda _: False)
        self.assertIsNone(self.manager.load(f.ACCOUNT))

    def test_missing_trusted_callback_and_owner_race_no_exchange(self):
        with server(self, []) as (_, session), self.assertRaises(ProviderError):
            self.setup(session, receive_callback=lambda _: None)

        def stale(transaction):
            self.receive_callback(transaction)
            self.owner_current = False

        with server(self, []) as (_, session), self.assertRaisesRegex(ProviderError, "connection-changed"):
            self.setup(session, receive_callback=stale)
        self.assertIsNone(self.manager.load(f.ACCOUNT))

    def test_wrong_membership_scope_or_final_identity_blocks_grant(self):
        for responses in (
            [exchange_response(), f.identity(), f.info(is_member=False)],
            [exchange_response(), f.identity(), f.info(is_private=True)],
            [exchange_response(), f.identity(), f.info(), f.identity(team_id=f.OTHER_TEAM)],
            [exchange_response()] + self.probes() + [f.identity(bot_id="B999XYZ999")],
            [exchange_response()] + self.probes() + [f.identity(), f.info(is_shared=True)],
        ):
            with server(self, responses) as (_, session), self.assertRaises(ProviderError):
                self.setup(session)
            self.assertIsNone(self.manager.load(f.ACCOUNT))

    def test_review_epoch_change_and_explicit_replacement(self):
        def stale(_):
            self.owner_current = False
            return True

        with (
            server(self, [exchange_response()] + self.probes()) as (_, session),
            self.assertRaisesRegex(ProviderError, "connection-changed"),
        ):
            self.setup(session, confirm_admission=stale)
        self.owner_current = True
        with server(self, [exchange_response()] + self.probes() * 2) as (_, session):
            self.setup(session)
        original = self.manager.load(f.ACCOUNT)
        with server(self, []) as (_, session), self.assertRaisesRegex(ProviderError, "replacement-required"):
            self.setup(session)
        self.assertEqual(self.manager.load(f.ACCOUNT), original)
        with server(self, [exchange_response()] + self.probes() * 2) as (_, session):
            result = self.setup(session, replace_existing=True)
        self.assertEqual(result["revision"], original.revision + 1)
        self.assertTrue(self.initial[-1].replaces_existing)
