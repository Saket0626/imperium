"""Exact selected YouTube metadata and own channel proof using actual disposable HTTP."""

from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit
import json
import unittest
import requests
from cryptography.fernet import Fernet
from imperium.pilot import youtube_provider as p
from imperium.pilot.youtube_connection import YouTubeConnectionStore
from imperium.pilot.youtube_plan import exact_arguments
from test_pilot_google_workspace_provider import FixtureServer, provider

ACCOUNT = "fixture-owner"
SUBJECT = "fixture-google-youtube-subject"
CHANNEL = "UC" + "a" * 22
VIDEO = "abcDEF123_-"
TOKEN = "synthetic-youtube-oauth-example"
PRIVATE = "Private fixture video & notes"
EMAIL = "private-owner@example.invalid"
NOW = 1795899600.0
EXACT = f'Read YouTube metadata for video ID "{VIDEO}"'
ARGS = {"video_id": VIDEO}
IDENTITY = "/v1/userinfo"
CHANNEL_PATH = "/youtube/v3/channels"
VIDEO_PATH = "/youtube/v3/videos"
CHANNEL_PARAMS = {"part": ["id"], "mine": ["true"], "maxResults": ["1"], "fields": [p.CHANNEL_FIELDS]}
VIDEO_PARAMS = {"part": ["snippet,status"], "id": [VIDEO], "fields": [p.VIDEO_FIELDS]}


def identity(**changes):
    return provider(IDENTITY, {"sub": SUBJECT, "email": EMAIL, "email_verified": True} | changes)


def channel(**changes):
    return provider(
        CHANNEL_PATH,
        {
            "kind": "youtube#channelListResponse",
            "pageInfo": {"totalResults": 1, "resultsPerPage": 1},
            "items": [{"id": CHANNEL}],
        }
        | changes,
    )


def video(**changes):
    return provider(
        VIDEO_PATH,
        {
            "kind": "youtube#videoListResponse",
            "pageInfo": {"totalResults": 1, "resultsPerPage": 1},
            "items": [
                {
                    "id": VIDEO,
                    "snippet": {"channelId": CHANNEL, "title": PRIVATE},
                    "status": {"uploadStatus": "processed", "privacyStatus": "private"},
                }
            ],
        }
        | changes,
    )


def sequence():
    return [identity(), channel(), video(), video(), channel(), identity()]


def credentials(now=NOW):
    return {
        "subject": SUBJECT,
        "channel_id": CHANNEL,
        "video_ids": [VIDEO],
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
        paths = {
            IDENTITY: "openidconnect.googleapis.com",
            CHANNEL_PATH: "www.googleapis.com",
            VIDEO_PATH: "www.googleapis.com",
        }
        if (
            method != "GET"
            or split.scheme != "https"
            or paths.get(split.path) != split.netloc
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
    for call in calls:
        assert (
            call["params"]
            == (
                CHANNEL_PARAMS
                if call["path"] == CHANNEL_PATH
                else VIDEO_PARAMS
                if call["path"] == VIDEO_PATH
                else {}
            )
            and call["method"] == "GET"
            and call["authorization"] == "Bearer " + TOKEN
            and call["cookie"] is None
        )


class YouTubeProviderTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.epoch = 0

        def change(*_):
            self.epoch += 1
            return self.epoch

        self.manager = YouTubeConnectionStore(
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
            connector = p.YouTubeConnector(
                ACCOUNT,
                SUBJECT,
                CHANNEL,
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

    def test_exact_own_video_and_independent_revoke(self):
        self.assertEqual(exact_arguments(EXACT, p.VIDEO_GET), ARGS)
        with self.fixture(sequence()) as (server, connector):
            evidence = connector.execute(p.VIDEO_GET, ARGS, "fixture", lambda: True)
            check_calls(server.calls)
            self.assertEqual(
                p.transient_display(p.VIDEO_GET, ARGS, evidence),
                {
                    "metadata_retention": "transient-only",
                    "video": {"title": PRIVATE, "upload_status": "processed", "visibility": "private"},
                    "ownership_verified": False,
                },
            )
            audit = p.durable_audit_receipt(p.VIDEO_GET, ARGS, evidence)
            self.assertNotIn(PRIVATE, json.dumps(audit))
            self.assertNotIn(CHANNEL, json.dumps(audit))
            self.assertNotIn(VIDEO, json.dumps(audit))
        self.assertEqual(self.manager.revoke(ACCOUNT, expected_revision=1, expected_epoch=self.epoch), 2)
        self.assertIsNone(self.manager.load(ACCOUNT))
        self.assertEqual(self.manager._row(ACCOUNT)[2:], ("revoked", None))

    def test_wrong_identity_channel_or_video(self):
        for responses in (
            [identity(sub="wrong")],
            [identity(email_verified=False)],
            [identity(), channel(items=[{"id": "UC" + "b" * 22}])],
            [identity(), channel(nextPageToken="other-page")],
            [identity(), channel(pageInfo={"totalResults": 2, "resultsPerPage": 1})],
            [identity(), channel(items=[])],
            [identity(), channel(), video(items=[video()[1]["items"][0] | {"id": "wrong"}])],
            [
                identity(),
                channel(),
                video(
                    items=[
                        video()[1]["items"][0] | {"snippet": {"channelId": "UC" + "b" * 22, "title": PRIVATE}}
                    ]
                ),
            ],
            [
                identity(),
                channel(),
                video(),
                video(
                    items=[
                        video()[1]["items"][0]
                        | {"status": {"uploadStatus": "processed", "privacyStatus": "unlisted"}}
                    ]
                ),
            ],
            [identity(), channel(), video(), video(), channel(items=[{"id": "UC" + "b" * 22}])],
            [identity(), channel(), video(), video(), channel(), identity(sub="wrong")],
        ):
            with self.fixture(responses) as (_, connector), self.assertRaises(p.ProviderError):
                connector.execute(p.VIDEO_GET, ARGS, "fixture", lambda: True)

    def test_privacy_and_response_shape_denials(self):
        row = video()[1]["items"][0]
        for changes in (
            {"snippet": row["snippet"] | {"description": "private"}},
            {"snippet": row["snippet"] | {"title": "<img src=invalid>"}},
            {"snippet": row["snippet"] | {"thumbnails": {"default": {"url": "https://invalid.example"}}}},
            {"status": {"uploadStatus": "deleted", "privacyStatus": "private"}},
            {"status": {"uploadStatus": "processed", "privacyStatus": "unknown"}},
            {"statistics": {"viewCount": "12"}},
        ):
            with (
                self.fixture([identity(), channel(), video(items=[row | changes])]) as (_, connector),
                self.assertRaises(p.ProviderError),
            ):
                connector.execute(p.VIDEO_GET, ARGS, "fixture", lambda: True)

    def test_invalid_grant_or_target_no_http(self):
        for change in (
            {"subject": "wrong"},
            {"channel_id": "UC" + "b" * 22},
            {"scopes": self.grant.scopes | {"https://www.googleapis.com/auth/youtube.force-ssl"}},
            {"expires_at": NOW - 1},
            {"video_ids": ("unadmitted1",)},
        ):
            with (
                self.fixture([], replace(self.grant, **change)) as (_, connector),
                self.assertRaises(p.ProviderError),
            ):
                connector.execute(p.VIDEO_GET, ARGS, "fixture", lambda: True)
        for target in ("https://youtube.com/watch?v=" + VIDEO, "../" + VIDEO, "@channel", "a,b", "a" * 12):
            self.assertIsNone(exact_arguments(f'Read YouTube metadata for video ID "{target}"', p.VIDEO_GET))
