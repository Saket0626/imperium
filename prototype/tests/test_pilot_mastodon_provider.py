"""Exact selected Mastodon metadata and own channel proof using actual disposable HTTP."""

from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit
import unittest
import requests
from cryptography.fernet import Fernet
from imperium.pilot import mastodon_provider as p
from imperium.pilot.mastodon_connection import MastodonConnectionStore
from imperium.pilot.mastodon_plan import exact_arguments
from test_pilot_google_workspace_provider import FixtureServer, provider

ACCOUNT = "fixture-owner"
SUBJECT = "https://mastodon.social/users/FixtureOwner"
APP = "987654322"
LIST = "987654323"
HOST = "mastodon.social"
TOKEN = "synthetic-mastodon-oauth-value"
PRIVATE = "Private list <img src=x onerror=forbidden()>"
LINK = "https://example.invalid/private"
NOW = 1795899600.0
EXACT = f'Read Mastodon list metadata ID "{LIST}"'
ARGS = {"list_id": LIST}
IDENTITY = "/oauth/userinfo"
APP_PATH = "/api/v1/apps/verify_credentials"
LIST_PATH = "/api/v1/lists/" + LIST
META = {"title": PRIVATE, "replies_policy": "list", "exclusive": True}


def identity(*, headers=None, **changes):
    return provider(
        IDENTITY,
        {
            "iss": "https://mastodon.social/",
            "sub": SUBJECT,
            "preferred_username": "FixtureOwner",
            "name": "Private name",
            "profile": LINK,
            "picture": LINK,
        }
        | changes,
        headers=headers,
    )


def app(*, headers=None, **changes):
    return provider(
        APP_PATH,
        {
            "id": APP,
            "name": "Private application",
            "website": LINK,
            "scopes": ["profile", "read:lists"],
            "redirect_uris": [LINK],
            "redirect_uri": LINK,
        }
        | changes,
        headers=headers,
    )


def listing(*, headers=None, **changes):
    return provider(
        LIST_PATH,
        {"id": LIST, "title": PRIVATE, "replies_policy": "list", "exclusive": True} | changes,
        headers=headers,
    )


def sequence(*responses):
    return [identity(), app(), *(responses or (listing(), listing())), app(), identity()]


def credentials(now=NOW):
    return {
        "subject": SUBJECT,
        "list_id": LIST,
        "app_id": APP,
        "scopes": sorted(p.SCOPES),
        "access_token": TOKEN,
        "expires_at": now + 1800,
    }


class LocalSession(requests.Session):
    def __init__(self, fixture):
        super().__init__()
        self.fixture = fixture

    def request(self, method, url, **kwargs):
        split = urlsplit(url)
        paths = {IDENTITY: HOST, APP_PATH: HOST, LIST_PATH: HOST}
        if (
            method != "GET"
            or split.scheme != "https"
            or paths.get(split.path) != split.netloc
            or kwargs.get("headers", {}).get("Accept") != "application/json"
            or split.query
            or split.fragment
            or self.trust_env
            or self.verify is not True
            or kwargs.get("allow_redirects") is not False
            or kwargs.get("stream") is not True
            or any(k in kwargs for k in ("json", "data", "files"))
        ):
            self.fixture.unexpected = True
            raise AssertionError("unexpected fixture request")
        return super().request(
            method, f"http://127.0.0.1:{self.fixture.server.server_port}" + split.path, **kwargs
        )


def check_calls(calls):
    assert [c["path"] for c in calls] == [x[0] for x in sequence()]
    for c in calls:
        assert c["params"] == {}
        assert (
            c["method"] == "GET"
            and c["authorization"] == "Bearer " + TOKEN
            and c["cookie"] is None
            and c["accept"] == "application/json"
        )


class MastodonProviderTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.epoch = 0

        def change(*_):
            self.epoch += 1
            return self.epoch

        self.manager = MastodonConnectionStore(
            Path(tmp.name),
            Fernet.generate_key(),
            current_epoch=lambda _: self.epoch,
            on_change=change,
            clock=lambda: NOW,
        )
        self.manager.publish(ACCOUNT, expected_revision=0, expected_epoch=0, credentials=credentials())
        self.grant = self.manager.load(ACCOUNT)

    @contextmanager
    def fixture(self, responses, grant=None):
        server = FixtureServer(responses)
        server.thread.start()
        with LocalSession(server) as session:
            connector = p.MastodonConnector(
                ACCOUNT,
                SUBJECT,
                LIST,
                APP,
                self.grant.revision,
                self.grant.account_epoch,
                lambda _: self.grant if grant is None else grant,
                transient_output=True,
                session=session,
                clock=lambda: NOW,
            )
            try:
                yield server, connector
            finally:
                connector.close()
                server.close()
                self.assertFalse(server.unexpected)
                self.assertFalse(server.responses)

    def test_exact_owned_list_settings_only_and_revoke(self):
        self.assertEqual(exact_arguments(EXACT, p.LIST_GET), ARGS)
        with self.fixture(sequence()) as (server, c):
            e = c.execute(p.LIST_GET, ARGS, "fixture", lambda: True)
            check_calls(server.calls)
            self.assertEqual(
                p.transient_display(p.LIST_GET, ARGS, e),
                {"metadata_retention": "transient-only", "list": META, "member_or_timeline_retrieved": False},
            )
            for secret in (TOKEN, LINK, "Private name", "Private application"):
                self.assertNotIn(secret, str(e))
            self.assertNotIn(PRIVATE, str(p.durable_audit_receipt(p.LIST_GET, ARGS, e)))
        self.manager.revoke(ACCOUNT, expected_revision=self.grant.revision, expected_epoch=self.epoch)
        self.assertIsNone(self.manager.load(ACCOUNT))

    def test_wrong_scope_subject_app_list_and_local_expiry(self):
        for changes in (
            {"scopes": frozenset({"profile", "read:lists", "write:lists"})},
            {"subject": "https://mastodon.social/users/Other"},
            {"list_id": "123"},
            {"app_id": "123"},
            {"expires_at": NOW - 1},
            {"expires_at": NOW + p.MAX_LEASE + 1},
        ):
            with self.fixture([], replace(self.grant, **changes)) as (server, c):
                with self.assertRaises(p.ProviderError):
                    c.execute(p.LIST_GET, ARGS, "fixture", lambda: True)
                self.assertFalse(server.calls)

    def test_current_issuer_or_actor_rejected_before_app_or_list(self):
        for response in (
            identity(iss="https://elsewhere.invalid/"),
            identity(sub="https://mastodon.social/users/Other"),
            identity(preferred_username="Other"),
            identity(user_id="123"),
            identity(headers={"Retry-After": "1"}),
        ):
            with self.fixture([response]) as (_, c):
                with self.assertRaises(p.ProviderError):
                    c.execute(p.LIST_GET, ARGS, "fixture", lambda: True)

    def test_current_registered_scope_and_app_rejected_before_list(self):
        for response in (
            app(id="123"),
            app(scopes=["read"]),
            app(scopes=["profile"]),
            app(scopes=["profile", "read:lists", "write:lists"]),
            app(scopes=["profile", "profile", "read:lists"]),
            app(client_secret="synthetic-secret"),
            app(access_token=TOKEN),
        ):
            with self.fixture([identity(), response]) as (_, c):
                with self.assertRaises(p.ProviderError):
                    c.execute(p.LIST_GET, ARGS, "fixture", lambda: True)

    def test_exact_list_ownership_not_found_type_extra_fields_and_late_drift(self):
        for response in (
            provider(LIST_PATH, {"error": "Record not found"}, status=404),
            listing(id="123"),
            listing(replies_policy="unknown"),
            listing(exclusive=1),
            listing(title=""),
            listing(members=[]),
            listing(timeline=[]),
            listing(link=LINK),
        ):
            with self.fixture([identity(), app(), response]) as (_, c):
                with self.assertRaises(p.ProviderError):
                    c.execute(p.LIST_GET, ARGS, "fixture", lambda: True)
        for responses in (
            [identity(), app(), listing(), listing(title="changed")],
            [identity(), app(), listing(), listing(), app(scopes=["profile", "read:lists", "write:lists"])],
            [identity(), app(), listing(), listing(), app(), identity(iss="https://elsewhere.invalid/")],
        ):
            with self.fixture(responses) as (_, c):
                with self.assertRaises(p.ProviderError):
                    c.execute(p.LIST_GET, ARGS, "fixture", lambda: True)

    def test_local_expiry_erases_on_next_status_and_id_bound(self):
        self.assertIsNone(exact_arguments(EXACT.replace(LIST, "9223372036854775808"), p.LIST_GET))
        self.assertIsNone(exact_arguments(EXACT + " send", p.LIST_GET))
        with self.assertRaises(p.ProviderError):
            self.manager.publish(
                ACCOUNT,
                expected_revision=self.grant.revision,
                expected_epoch=self.epoch,
                credentials=credentials() | {"subject": "https://other.example/users/FixtureOwner"},
            )
        with self.assertRaises(p.ProviderError):
            self.manager.publish(
                ACCOUNT,
                expected_revision=self.grant.revision,
                expected_epoch=self.epoch,
                credentials=credentials() | {"expires_at": NOW + p.MAX_LEASE + 1},
            )
        self.manager._clock = lambda: NOW + 1801
        self.assertEqual(self.manager.status(ACCOUNT)["reason"], "revoked")
        self.assertEqual(self.manager._row(ACCOUNT)[2:], ("revoked", None))
        self.assertIsNone(self.manager.load(ACCOUNT))
