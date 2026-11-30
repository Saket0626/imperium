"""Exact Microsoft Lists metadata and one Title field via actual disposable HTTP."""

from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit
import json
import unittest
import requests
from cryptography.fernet import Fernet
from imperium.pilot import microsoft_lists_provider as p
from imperium.pilot.microsoft_lists_connection import MicrosoftListsConnectionStore
from imperium.pilot.microsoft_lists_plan import exact_arguments
from test_pilot_google_workspace_provider import FixtureServer, provider

ACCOUNT = "fixture-owner"
SUBJECT = "11111111-1111-1111-1111-111111111111"
TENANT = "22222222-2222-2222-2222-222222222222"
COLLECTION = "33333333-3333-3333-3333-333333333333"
WEB = "44444444-4444-4444-4444-444444444444"
LIST = "55555555-5555-5555-5555-555555555555"
CLIENT = "66666666-6666-6666-6666-666666666666"
UNIQUE = "77777777-7777-7777-7777-777777777777"
APP = "88888888-8888-8888-8888-888888888888"
ITEM = "123"
HOST = "fixture.sharepoint.com"
SITE = HOST + "," + COLLECTION + "," + WEB
TOKEN = "synthetic-lists-oauth-example"
PRIVATE = "Private list <img src=x onerror=forbidden()>"
ITEM_TITLE = "Private item & launch planning"
SITE_URL = "https://" + HOST + "/sites/private"
CREATED = "2026-11-12T18:36:49.240798Z"
MODIFIED = "2026-11-12T19:40:12Z"
NOW = 1795899600.0
ARGS = {"list_id": LIST}
ITEM_ARGS = ARGS | {"item_id": ITEM}
EXACT = f'Read Microsoft Lists metadata for list ID "{LIST}"'
ITEM_EXACT = f'Read Microsoft Lists item title for list ID "{LIST}" item ID "{ITEM}"'
ME = "/v1.0/me"
ORG = "/v1.0/organization"
LIST_PATH = "/v1.0/sites/" + SITE + "/lists/" + LIST
ITEM_PATH = LIST_PATH + "/items/" + ITEM
LIST_PARAMS = {"$select": [p.LIST_FIELDS]}
ITEM_PARAMS = {"$select": [p.ITEM_FIELDS], "$expand": [p.ITEM_EXPAND]}


def identity(**changes):
    return provider(
        ME,
        {"id": SUBJECT, "@odata.context": "https://graph.microsoft.com/v1.0/$metadata#users/$entity"}
        | changes,
    )


def organization(**changes):
    return provider(
        ORG,
        {
            "value": [{"id": TENANT}],
            "@odata.context": "https://graph.microsoft.com/v1.0/$metadata#organization",
        }
        | changes,
    )


def common_ids():
    return {"listId": LIST, "siteId": COLLECTION, "webId": WEB, "tenantId": TENANT, "siteUrl": SITE_URL}


def metadata(**changes):
    return provider(
        LIST_PATH,
        {
            "id": LIST,
            "displayName": PRIVATE,
            "createdBy": {"application": {"id": APP}, "user": {"id": SUBJECT}},
            "createdDateTime": CREATED,
            "lastModifiedDateTime": MODIFIED,
            "list": {"template": "genericList", "hidden": False, "contentTypesEnabled": False},
            "sharepointIds": common_ids(),
            "@odata.etag": "list-etag",
        }
        | changes,
    )


def item(**changes):
    return provider(
        ITEM_PATH,
        {
            "id": ITEM,
            "createdBy": {"user": {"id": SUBJECT}},
            "createdDateTime": CREATED,
            "lastModifiedDateTime": MODIFIED,
            "sharepointIds": common_ids() | {"listItemId": ITEM, "listItemUniqueId": UNIQUE},
            "fields": {"Title": ITEM_TITLE, "@odata.etag": "item-fields-etag"},
            "@odata.etag": "item-etag",
        }
        | changes,
    )


def sequence(with_item=False):
    return (
        [identity(), organization(), metadata()]
        + ([item(), item()] if with_item else [])
        + [metadata(), identity(), organization()]
    )


def credentials(now=NOW):
    return {
        "subject": SUBJECT,
        "tenant_id": TENANT,
        "site_id": SITE,
        "list_id": LIST,
        "client_id": CLIENT,
        "items": [{"item_id": ITEM, "unique_id": UNIQUE}],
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
        if (
            method != "GET"
            or split.scheme != "https"
            or split.netloc != "graph.microsoft.com"
            or split.path not in (ME, ORG, LIST_PATH, ITEM_PATH)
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


def check_calls(calls, with_item=False):
    assert [c["path"] for c in calls] == [x[0] for x in sequence(with_item)]
    for call in calls:
        assert (
            call["params"]
            == (
                {"$select": ["id"]}
                if call["path"] in (ME, ORG)
                else LIST_PARAMS
                if call["path"] == LIST_PATH
                else ITEM_PARAMS
            )
            and call["method"] == "GET"
            and call["authorization"] == "Bearer " + TOKEN
            and call["cookie"] is None
        )


class ListsProviderTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.epoch = 0

        def change(*_):
            self.epoch += 1
            return self.epoch

        self.manager = MicrosoftListsConnectionStore(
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
            connector = p.MicrosoftListsConnector(
                ACCOUNT,
                SUBJECT,
                TENANT,
                SITE,
                LIST,
                CLIENT,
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

    def test_exact_list_and_item(self):
        for op, args, exact in ((p.LIST_GET, ARGS, EXACT), (p.ITEM_GET, ITEM_ARGS, ITEM_EXACT)):
            self.assertEqual(exact_arguments(exact, op), args)
            with self.fixture(sequence(op == p.ITEM_GET)) as (server, connector):
                evidence = connector.execute(op, args, "fixture", lambda: True)
                check_calls(server.calls, op == p.ITEM_GET)
                display = p.transient_display(op, args, evidence)
                self.assertEqual(
                    display["list"], {"title": PRIVATE, "created_at": CREATED, "modified_at": MODIFIED}
                )
                self.assertEqual(
                    display["item"],
                    {"title": ITEM_TITLE, "created_at": CREATED, "modified_at": MODIFIED}
                    if op == p.ITEM_GET
                    else None,
                )
                for v in (
                    PRIVATE,
                    ITEM_TITLE,
                    SITE_URL,
                    SUBJECT,
                    TENANT,
                    COLLECTION,
                    WEB,
                    LIST,
                    CLIENT,
                    UNIQUE,
                ):
                    self.assertNotIn(v, json.dumps(p.durable_audit_receipt(op, args, evidence)))
        self.assertEqual(self.manager.revoke(ACCOUNT, expected_revision=1, expected_epoch=self.epoch), 2)
        self.assertIsNone(self.manager.load(ACCOUNT))
        self.assertEqual(self.manager._row(ACCOUNT)[2:], ("revoked", None))

    def test_wrong_user_tenant_site_list_and_creator(self):
        for responses in (
            [identity(id=TENANT)],
            [identity(), organization(value=[{"id": CLIENT}])],
            [identity(), organization(), metadata(id=UNIQUE)],
            [identity(), organization(), metadata(createdBy={"user": {"id": CLIENT}})],
            [identity(), organization(), metadata(sharepointIds=common_ids() | {"tenantId": CLIENT})],
            [identity(), organization(), metadata(sharepointIds=common_ids() | {"siteId": UNIQUE})],
            [identity(), organization(), metadata(sharepointIds=common_ids() | {"webId": UNIQUE})],
            [
                identity(),
                organization(),
                metadata(sharepointIds=common_ids() | {"siteUrl": "https://invalid.example/"}),
            ],
            [identity(), organization(), metadata(list={"template": "documentLibrary", "hidden": False})],
            [identity(), organization(), metadata(list={"template": "genericList", "hidden": True})],
            [identity(), organization(), metadata(system={})],
            [identity(), organization(), metadata(description="unexpected")],
            [identity(), organization(), metadata(), metadata(displayName="changed")],
            [identity(), organization(), metadata(), metadata(), identity(id=CLIENT)],
        ):
            with self.fixture(responses) as (_, connector), self.assertRaises(p.ProviderError):
                connector.execute(p.LIST_GET, ARGS, "fixture", lambda: True)

    def test_wrong_item_unique_scope_or_other_fields(self):
        it = item()[1]
        for change in (
            {"id": "999"},
            {"createdBy": {"user": {"id": CLIENT}}},
            {"sharepointIds": it["sharepointIds"] | {"listItemUniqueId": CLIENT}},
            {"sharepointIds": it["sharepointIds"] | {"listItemId": "999"}},
            {"sharepointIds": it["sharepointIds"] | {"tenantId": CLIENT}},
            {"fields": {"Title": ITEM_TITLE, "SensitiveField": "no"}},
            {"fields": {"Title": {"value": "not literal"}}},
            {"fields": {"Title": ITEM_TITLE, "id": "999"}},
            {"attachments": [{"name": "no"}]},
            {"lastModifiedDateTime": "2026-01-01T00:00:00Z"},
        ):
            with (
                self.fixture([identity(), organization(), metadata(), item(**change)]) as (_, connector),
                self.assertRaises(p.ProviderError),
            ):
                connector.execute(p.ITEM_GET, ITEM_ARGS, "fixture", lambda: True)
        with (
            self.fixture(
                [identity(), organization(), metadata(), item(), item(fields={"Title": "changed"})]
            ) as (_, connector),
            self.assertRaises(p.ProviderError),
        ):
            connector.execute(p.ITEM_GET, ITEM_ARGS, "fixture", lambda: True)

    def test_invalid_grants_exact_ids_no_http(self):
        for change in (
            {"subject": CLIENT},
            {"tenant_id": p.PERSONAL_TENANT},
            {"site_id": SITE.replace(HOST, "evil.sharepoint.com")},
            {"list_id": UNIQUE},
            {"client_id": UNIQUE},
            {"scopes": self.grant.scopes | {"Sites.ReadWrite.All"}},
            {"expires_at": NOW - 1},
            {"items": ()},
        ):
            with (
                self.fixture([], replace(self.grant, **change)) as (_, connector),
                self.assertRaises(p.ProviderError),
            ):
                connector.execute(p.ITEM_GET, ITEM_ARGS, "fixture", lambda: True)
        for target in ("https://invalid.example", "abc", "01", "2147483648"):
            self.assertIsNone(
                exact_arguments(ITEM_EXACT.replace('"' + ITEM + '"', '"' + target + '"'), p.ITEM_GET)
            )
