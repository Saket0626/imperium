"""Exact selected Vimeo metadata and own channel proof using actual disposable HTTP."""

from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit
import unittest
import requests
from cryptography.fernet import Fernet
from imperium.pilot import vimeo_provider as p
from imperium.pilot.vimeo_connection import VimeoConnectionStore
from imperium.pilot.vimeo_plan import exact_arguments
from test_pilot_google_workspace_provider import FixtureServer, provider

ACCOUNT = "fixture-owner"
SUBJECT = "987654321"
APP = "987654322"
VIDEO = "987654323"
HOST = "api.vimeo.com"
TOKEN = "synthetic-vimeo-read-value"
PRIVATE = "Private video <img src=x onerror=forbidden()>"
LINK = "https://example.invalid/private"
NOW = 1795899600.0
EXACT = f'Read Vimeo video metadata ID "{VIDEO}"'
ARGS = {"video_id": VIDEO}
IDENTITY = "/oauth/verify"
VIDEO_PATH = "/videos/" + VIDEO
META = {
    "title": PRIVATE,
    "status": "available",
    "duration_seconds": "125.25",
    "modified_at": "2026-11-29T16:00:00Z",
}


def identity(*, headers=None, **changes):
    return provider(
        IDENTITY,
        {
            "app": {"uri": "/apps/" + APP},
            "user": {"uri": "/users/" + SUBJECT},
            "scope": "public private",
            "token_type": "bearer",
        }
        | changes,
        headers={"Content-Type": "application/vnd.vimeo.auth+json;version=3.4"} | (headers or {}),
    )


def video(*, headers=None, **changes):
    return provider(
        VIDEO_PATH,
        {
            "uri": "/videos/" + VIDEO,
            "user": {"uri": "/users/" + SUBJECT},
            "type": "video",
            "name": PRIVATE,
            "status": "available",
            "duration": 125.25,
            "modified_time": "2026-11-29T16:00:00+00:00",
        }
        | changes,
        headers={"Content-Type": "application/vnd.vimeo.video+json;version=3.4"} | (headers or {}),
    )


def sequence(*responses):
    return [identity(), *(responses or (video(), video())), identity()]


def credentials(now=NOW):
    return {
        "subject": SUBJECT,
        "video_id": VIDEO,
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
        paths = {IDENTITY: HOST, VIDEO_PATH: HOST}
        if (
            method != "GET"
            or split.scheme != "https"
            or paths.get(split.path) != split.netloc
            or kwargs.get("headers", {}).get("Accept") != "application/vnd.vimeo.*+json;version=3.4"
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
        assert c["params"] == (
            {"fields": [p.VIDEO_FIELDS]} if c["path"] == VIDEO_PATH else {"fields": [p.VERIFY_FIELDS]}
        )
        assert c["method"] == "GET" and c["authorization"] == "Bearer " + TOKEN and c["cookie"] is None
        assert c["accept"] == "application/vnd.vimeo.*+json;version=3.4"


class VimeoProviderTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.epoch = 0

        def change(*_):
            self.epoch += 1
            return self.epoch

        self.manager = VimeoConnectionStore(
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
            connector = p.VimeoConnector(
                ACCOUNT,
                SUBJECT,
                VIDEO,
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

    def test_exact_owner_standard_video_and_revoke(self):
        self.assertEqual(exact_arguments(EXACT, p.VIDEO_GET), ARGS)
        with self.fixture(sequence()) as (server, c):
            e = c.execute(p.VIDEO_GET, ARGS, "fixture", lambda: True)
            check_calls(server.calls)
            self.assertEqual(
                p.transient_display(p.VIDEO_GET, ARGS, e),
                {"metadata_retention": "transient-only", "video": META, "playback_verified": False},
            )
            for secret in (TOKEN, LINK):
                self.assertNotIn(secret, str(e))
            self.assertNotIn(PRIVATE, str(p.durable_audit_receipt(p.VIDEO_GET, ARGS, e)))
        self.manager.revoke(ACCOUNT, expected_revision=self.grant.revision, expected_epoch=self.epoch)
        self.assertIsNone(self.manager.load(ACCOUNT))

    def test_unknown_duration_and_reported_processing_status(self):
        with self.fixture(
            sequence(video(duration=0, status="processing"), video(duration=0, status="processing"))
        ) as (_, c):
            e = c.execute(p.VIDEO_GET, ARGS, "fixture", lambda: True)
            self.assertEqual(e.data["video"], META | {"duration_seconds": None, "status": "processing"})
            self.assertFalse(e.data["playback_verified"])

    def test_wrong_scope_subject_app_video_and_local_expiry(self):
        for changes in (
            {"scopes": frozenset({"public", "private", "edit"})},
            {"subject": "123"},
            {"video_id": "123"},
            {"app_id": "123"},
            {"expires_at": NOW - 1},
            {"expires_at": NOW + p.MAX_LEASE + 1},
        ):
            with self.fixture([], replace(self.grant, **changes)) as (server, c):
                with self.assertRaises(p.ProviderError):
                    c.execute(p.VIDEO_GET, ARGS, "fixture", lambda: True)
                self.assertFalse(server.calls)

    def test_current_actual_grant_or_unfiltered_credential_denied(self):
        for response in (
            identity(user=None),
            identity(user={"uri": "/users/123"}),
            identity(app={"uri": "/apps/123"}),
            identity(scope="public"),
            identity(scope="private public edit"),
            identity(scope="public public private"),
            identity(token_type="other"),
            identity(expires_on=str(int(NOW) - 1)),
            identity(expires_on=str(int(NOW) + 60)),
            identity(access_token=TOKEN),
            identity(refresh_token="raw-fixture-secret"),
            identity(headers={"Retry-After": "10"}),
        ):
            with self.fixture([response]) as (_, c):
                with self.assertRaises(p.ProviderError):
                    c.execute(p.VIDEO_GET, ARGS, "fixture", lambda: True)

    def test_wrong_owner_type_extra_fields_duration_and_late_drift(self):
        for response in (
            video(uri="/videos/123"),
            video(user={"uri": "/users/123"}),
            video(type="live"),
            video(type="stock"),
            video(link=LINK),
            video(files=[]),
            video(download=[]),
            video(status="unknown"),
            video(duration=True),
            video(duration=-1),
            video(duration=999999),
            video(modified_time="unknown"),
            video(name=""),
        ):
            with self.fixture([identity(), response]) as (_, c):
                with self.assertRaises(p.ProviderError):
                    c.execute(p.VIDEO_GET, ARGS, "fixture", lambda: True)
        for responses in (
            [identity(), video(), video(name="changed")],
            [identity(), video(), video(), identity(scope="public private edit")],
        ):
            with self.fixture(responses) as (_, c):
                with self.assertRaises(p.ProviderError):
                    c.execute(p.VIDEO_GET, ARGS, "fixture", lambda: True)

    def test_expired_saved_token_erased_on_next_local_status(self):
        self.manager._clock = lambda: NOW + 1801
        status = self.manager.status(ACCOUNT)
        self.assertFalse(status["connected"])
        self.assertEqual(status["reason"], "revoked")
        self.assertEqual(self.manager._row(ACCOUNT)[2:], ("revoked", None))
        self.assertIsNone(self.manager.load(ACCOUNT))

    def test_local_admission_expiry_and_exact_id_bounds(self):
        for expiry in (NOW - 1, NOW + p.MAX_LEASE + 1):
            with self.assertRaises(p.ProviderError):
                self.manager.publish(
                    ACCOUNT,
                    expected_revision=self.grant.revision,
                    expected_epoch=self.epoch,
                    credentials=credentials() | {"expires_at": expiry},
                )
        self.assertIsNone(exact_arguments(EXACT.replace(VIDEO, "9223372036854775808"), p.VIDEO_GET))
        self.assertIsNone(exact_arguments(EXACT + " send", p.VIDEO_GET))
        self.assertEqual(self.manager.load(ACCOUNT), self.grant)
