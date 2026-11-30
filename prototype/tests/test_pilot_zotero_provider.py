"""Exact selected Zotero metadata and own channel proof using actual disposable HTTP."""

from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit
import unittest
import requests
from cryptography.fernet import Fernet
from imperium.pilot import zotero_provider as p
from imperium.pilot.zotero_connection import ZoteroConnectionStore
from imperium.pilot.zotero_plan import exact_arguments
from test_pilot_google_workspace_provider import FixtureServer, provider

ACCOUNT = "fixture-owner"
SUBJECT = "987654321"
ITEM = "ABCD2345"
KIND = "book"
HOST = "api.zotero.org"
TOKEN = "SyntheticZoteroKey123456"
PRIVATE = "Private reference <img src=x onerror=forbidden()>"
USERNAME = "private-zotero-user"
ABSTRACT = "Private discarded abstract"
LINK = "https://example.invalid/private"
NOW = 1795899600.0
EXACT = f'Read Zotero bibliography item key "{ITEM}"'
ARGS = {"item_key": ITEM}
IDENTITY = "/keys/current"
ITEM_PATH = "/users/" + SUBJECT + "/items/" + ITEM
HEADERS = {"Zotero-API-Version": "3"}
META = {
    "title": PRIVATE,
    "item_type": KIND,
    "creator_summary": "Fixture author",
    "publication_date": "2020",
    "version": "14",
}


def identity(*, user=None, headers=None, **updates):
    access = {"user": {"library": True, "files": True} if user is None else user}
    return provider(
        IDENTITY,
        {
            "key": TOKEN,
            "userID": int(SUBJECT),
            "username": USERNAME,
            "displayName": "Private name",
            "access": access,
        }
        | updates,
        headers=HEADERS | (headers or {}),
    )


def item(*, data=None, headers=None, **updates):
    return provider(
        ITEM_PATH,
        {
            "key": ITEM,
            "version": 14,
            "library": {"type": "user", "id": int(SUBJECT), "name": USERNAME, "links": {}},
            "links": {"alternate": {"href": LINK}},
            "meta": {"creatorSummary": "Fixture author", "parsedDate": "2020-00-00", "numChildren": 4},
            "data": {
                "key": ITEM,
                "version": 14,
                "itemType": KIND,
                "title": PRIVATE,
                "date": "2020",
                "abstractNote": ABSTRACT,
                "url": LINK,
                "collections": ["XZCD2345"],
                "creators": [],
                "tags": [],
                "relations": {},
            }
            | (data or {}),
        }
        | updates,
        headers=HEADERS | {"Last-Modified-Version": "14"} | (headers or {}),
    )


def sequence():
    return [identity(), item(), item(), identity()]


def credentials(now=NOW):
    return {
        "subject": SUBJECT,
        "item_key": ITEM,
        "item_type": KIND,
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
        paths = {IDENTITY: HOST, ITEM_PATH: HOST}
        if (
            method != "GET"
            or split.scheme != "https"
            or paths.get(split.path) != split.netloc
            or kwargs.get("headers", {}).get("Zotero-API-Version") != "3"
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
        assert c["params"] == ({"format": ["json"], "include": ["data"]} if c["path"] == ITEM_PATH else {})
        assert c["method"] == "GET" and c["authorization"] == "Bearer " + TOKEN and c["cookie"] is None


class ZoteroProviderTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.epoch = 0

        def change(*_):
            self.epoch += 1
            return self.epoch

        self.manager = ZoteroConnectionStore(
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
            connector = p.ZoteroConnector(
                ACCOUNT,
                SUBJECT,
                ITEM,
                KIND,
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

    def test_exact_read_and_local_revoke(self):
        self.assertEqual(exact_arguments(EXACT, p.ITEM_GET), ARGS)
        with self.fixture(sequence()) as (server, connector):
            e = connector.execute(p.ITEM_GET, ARGS, "fixture", lambda: True)
            check_calls(server.calls)
            self.assertEqual(
                p.transient_display(p.ITEM_GET, ARGS, e),
                {"metadata_retention": "transient-only", "item": META, "source_authenticity_verified": False},
            )
            audit = p.durable_audit_receipt(p.ITEM_GET, ARGS, e)
            for secret in (TOKEN, USERNAME, ABSTRACT, LINK):
                self.assertNotIn(secret, str(e))
                self.assertNotIn(secret, str(audit))
            self.assertNotIn(PRIVATE, str(audit))
        self.manager.revoke(ACCOUNT, expected_revision=self.grant.revision, expected_epoch=self.epoch)
        self.assertIsNone(self.manager.load(ACCOUNT))

    def test_local_key_expiry_cannot_be_admitted_beyond_one_day(self):
        for expiry in (NOW, NOW - 1, NOW + p.MAX_LEASE + 1):
            with self.assertRaises(p.ProviderError):
                self.manager.publish(
                    ACCOUNT,
                    expected_revision=self.grant.revision,
                    expected_epoch=self.epoch,
                    credentials=credentials() | {"expires_at": expiry},
                )
        self.assertEqual(self.manager.load(ACCOUNT), self.grant)

    def test_missing_literal_metadata_preserves_unknown(self):
        responses = [
            identity(),
            item(meta={}, data={"date": ""}),
            item(meta={}, data={"date": ""}),
            identity(),
        ]
        with self.fixture(responses) as (_, c):
            e = c.execute(p.ITEM_GET, ARGS, "fixture", lambda: True)
            self.assertEqual(e.data["item"], META | {"creator_summary": None, "publication_date": None})

    def test_wrong_scope_subject_key_type_lease(self):
        for changes in (
            {"scopes": frozenset({"personal-library-read", "write"})},
            {"subject": "123"},
            {"item_key": "BCDE2345"},
            {"item_type": "journalArticle"},
            {"expires_at": NOW - 1},
            {"expires_at": NOW + p.MAX_LEASE + 1},
        ):
            with self.fixture([], replace(self.grant, **changes)) as (server, c):
                with self.assertRaises(p.ProviderError):
                    c.execute(p.ITEM_GET, ARGS, "fixture", lambda: True)
                self.assertFalse(server.calls)

    def test_current_actual_key_and_read_grants_rejected_before_item(self):
        for response in (
            identity(key="X" * 24),
            identity(userID=123),
            identity(user={"library": True, "files": True, "write": True}),
            identity(user={"library": True, "files": True, "notes": True}),
            identity(user={"library": True}),
            identity(access={"user": {"library": True, "files": True}, "groups": {"all": {"library": True}}}),
            identity(headers={"Zotero-API-Version": "2"}),
            identity(headers={"Backoff": "15"}),
        ):
            with self.fixture([response]) as (_, c):
                with self.assertRaises(p.ProviderError):
                    c.execute(p.ITEM_GET, ARGS, "fixture", lambda: True)

    def test_exact_item_scope_type_version_and_late_drift(self):
        for response in (
            item(key="BCDE2345"),
            item(library={"type": "group", "id": int(SUBJECT)}),
            item(library={"type": "user", "id": 12}),
            item(data={"version": 15}),
            item(headers={"Last-Modified-Version": "15"}),
            item(data={"itemType": "note", "note": "Private note"}),
            item(data={"deleted": 1}),
            item(data={"parentItem": "BCDE2345"}),
            item(data={"title": ""}),
        ):
            with self.fixture([identity(), response]) as (_, c):
                with self.assertRaises(p.ProviderError):
                    c.execute(p.ITEM_GET, ARGS, "fixture", lambda: True)
        for responses in (
            [identity(), item(), item(data={"title": "changed"})],
            [identity(), item(), item(), identity(user={"library": True, "files": True, "write": True})],
        ):
            with self.fixture(responses) as (_, c):
                with self.assertRaises(p.ProviderError):
                    c.execute(p.ITEM_GET, ARGS, "fixture", lambda: True)
