"""Exact selected fields on Confluence own file metadata; actual disposable HTTP."""

from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from urllib.parse import urlsplit

from cryptography.fernet import Fernet
import requests

from imperium.pilot import confluence_provider as p
from imperium.pilot.confluence_connection import ConfluenceConnectionStore
from imperium.pilot.confluence_plan import exact_arguments
from test_pilot_google_workspace_provider import FixtureServer, provider

ACCOUNT = "fixture-owner"
SUBJECT = "712020:fixture-account-id"
CLOUD = "11111111-1111-1111-1111-111111111111"
SITE = "https://synthetic-wiki.atlassian.net"
PAGE = "8327691432"
TOKEN = "synthetic-confluence-oauth-example"
PRIVATE = "Confidential fixture <img src=x onerror=forbidden()>"
EMAIL = "private-user@example.invalid"
MESSAGE = "private edit message"
PRIVATE_LINK = SITE + "/wiki/spaces/fixture/pages/" + PAGE
CREATED = "2026-11-15T10:00:00Z"
STAMP = "2026-11-28T12:30:00.123000Z"
NOW = 1795899600.0
ROOT = "/ex/confluence/" + CLOUD + "/wiki"
IDENTITY_PATH = ROOT + "/rest/api/user/current"
PAGE_PATH = ROOT + "/api/v2/pages/" + PAGE
RESOURCE_PATH = "/oauth/token/accessible-resources"
EXACT = f'Read Confluence metadata for page ID "{PAGE}"'
ARGS = {"page_id": PAGE}
PAGE_PARAMS = {k:[v] for k,v in p.PAGE_PARAMS.items()}

def resource(**changes):
    return provider(RESOURCE_PATH, [{"id":CLOUD,"url":SITE,"scopes":sorted(p.SCOPES),
                                    "name":"private wiki site","avatarUrl":"https://avatar.invalid"} | changes])

def identity(**changes):
    return provider(IDENTITY_PATH, {"type":"known","accountId":SUBJECT,"accountType":"atlassian",
        "email":EMAIL,"displayName":"private fixture user","isGuest":False,
        "profilePicture":{"path":"https://avatar.invalid"},"_expandable":{"details":""}} | changes)

def metadata(**changes):
    return provider(PAGE_PATH, {"id":PAGE,"status":"current","title":PRIVATE,"spaceId":"999112",
        "ownerId":SUBJECT,"authorId":"different-author","lastOwnerId":"prior-owner",
        "createdAt":CREATED,"version":{"number":7,"createdAt":"2026-11-28T12:30:00.123Z",
            "message":MESSAGE,"minorEdit":False,"authorId":"different-editor"},
        "body":{"storage":{},"atlas_doc_format":{},"view":{}},
        "_links":{"base":SITE+"/wiki","webui":PRIVATE_LINK}} | changes)

def credentials(now=NOW):
    return {"subject":SUBJECT,"cloud_id":CLOUD,"site_url":SITE,"grant_context":"site-restricted",
            "scopes":sorted(p.SCOPES),"targets":[PAGE],"access_token":TOKEN,"expires_at":now+1800}


class LocalSession(requests.Session):
    def __init__(self, fixture):
        super().__init__()
        self.fixture = fixture

    def request(self, method, url, **kwargs):
        parsed = urlsplit(url)
        if (method != "GET" or parsed.scheme != "https" or parsed.netloc != "api.atlassian.com"
            or parsed.path not in {RESOURCE_PATH, IDENTITY_PATH, PAGE_PATH} or parsed.query or parsed.fragment
            or self.trust_env or not self.verify or kwargs.get("allow_redirects") is not False
            or kwargs.get("stream") is not True or any(k in kwargs for k in ("data", "json", "files"))):
            self.fixture.unexpected = True
            raise AssertionError("unexpected fixture request")
        return super().request(method, f"http://127.0.0.1:{self.fixture.server.server_port}" + parsed.path, **kwargs)


def check_calls(calls):
    assert [c["path"] for c in calls]==[RESOURCE_PATH,IDENTITY_PATH,PAGE_PATH,IDENTITY_PATH,RESOURCE_PATH]
    for i,c in enumerate(calls):
        assert c["method"]=="GET" and c["cookie"] is None and c["authorization"]=="Bearer "+TOKEN
        assert c["params"]==(PAGE_PARAMS if i==2 else {})


class ConfluenceProviderTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name)
        self.epoch = 0
        def changed(namespace, account, epoch, revision, event):
            self.assertEqual(namespace, p.NAMESPACE)
            self.assertEqual(account, ACCOUNT)
            self.assertEqual(epoch, self.epoch)
            self.epoch += 1
            return self.epoch
        self.manager = ConfluenceConnectionStore(self.path, Fernet.generate_key(),
            current_epoch=lambda _: self.epoch, on_change=changed, clock=lambda: NOW)
        self.manager.publish(ACCOUNT, expected_revision=0, expected_epoch=0, credentials=credentials())
        self.grant = self.manager.load(ACCOUNT)

    @contextmanager
    def fixture(self, responses, candidate=None):
        server = FixtureServer(responses)
        server.thread.start()
        grant = self.grant if candidate is None else candidate
        with LocalSession(server) as session:
            connector = p.ConfluenceConnector(ACCOUNT, self.grant.subject, self.grant.cloud_id, self.grant.site_url,
                self.grant.revision, self.grant.account_epoch, lambda _: grant,
                transient_output=True, session=session, clock=lambda: NOW)
            try:
                yield server, connector
            finally:
                connector.close()
                server.close()
                self.assertFalse(server.unexpected)
                self.assertEqual(server.responses, [])

    def test_exact_owned_page_metadata_and_revoke(self):
        self.assertEqual(exact_arguments(EXACT, p.PAGE_GET), ARGS)
        with self.fixture([resource(), identity(), metadata(), identity(), resource()]) as (server, connector):
            evidence = connector.execute(p.PAGE_GET, ARGS, "fixture", lambda: True)
            check_calls(server.calls)
            expected={"title":PRIVATE,"created_at":CREATED,"updated_at":STAMP,"version":7}
            self.assertEqual(p.transient_display(p.PAGE_GET, ARGS, evidence)["page"],expected)
            result=p.durable_audit_receipt(p.PAGE_GET, ARGS, evidence)
            self.assertEqual(set(result), {"provider","operation","verified","retrieved_at","provider_metadata_persisted"})
        self.assertEqual(self.manager.revoke(ACCOUNT, expected_revision=1, expected_epoch=self.epoch), 2)
        self.assertIsNone(self.manager.load(ACCOUNT))
        self.assertEqual(self.manager._row(ACCOUNT)[2:], ("revoked",None))

    def test_wrong_identity_scope_resource_body_or_page_denied(self):
        for responses in (
            [resource(id="wrong")], [resource(url="https://wrong.atlassian.net")],
            [resource(scopes=["read:page:confluence"])], [resource(scopes=sorted(p.SCOPES|{"write:page:confluence"}))],
            [provider(RESOURCE_PATH,[])], [provider(RESOURCE_PATH,[resource()[1][0],resource()[1][0]])],
            [resource(),identity(accountId="wrong")], [resource(),identity(type="anonymous")],
            [resource(),identity(accountType="app")],[resource(),identity(isGuest=True)],
            [resource(),identity(personalSpace={"homepage":{"body":"private"}})],
            [resource(),identity(),metadata(id="999")],[resource(),identity(),metadata(status="draft")],
            [resource(),identity(),metadata(ownerId="wrong")],[resource(),identity(),metadata(ownerId=None)],
            [resource(),identity(),metadata(body={"storage":{"value":"private body"}})],
            [resource(),identity(),metadata(labels={"results":[{"name":"private label"}]})],
            [resource(),identity(),metadata(collaborators={"results":[{"id":"private"}]})],
            [resource(),identity(),metadata(version={"number":False,"createdAt":STAMP})],
            [resource(),identity(),metadata(version={"number":7,"createdAt":"invalid"})],
            [resource(),identity(),metadata(),identity(accountId="wrong")],
            [resource(),identity(),metadata(),identity(),resource(scopes=["read:page:confluence"])],
        ):
            with self.subTest(count=len(responses)), self.fixture(responses) as (_,connector):
                with self.assertRaises(p.ProviderError):
                    connector.execute(p.PAGE_GET,ARGS,"fixture",lambda:True)
        for grant,args in (
            (replace(self.grant,scopes=frozenset({"read:page:confluence"})),ARGS),
            (replace(self.grant,scopes=self.grant.scopes|{"write:page:confluence"}),ARGS),
            (replace(self.grant,grant_context="account-level"),ARGS),
            (replace(self.grant,expires_at=NOW-1),ARGS),
            (self.grant,{"page_id":"999"}),
        ):
            with self.fixture([],grant) as (_,connector), self.assertRaises(p.ProviderError):
                connector.execute(p.PAGE_GET,args,"fixture",lambda:True)

    def test_invalid_grant_publication_retains_existing_exact_grant(self):
        for changes in ({"grant_context":"account-level"}, {"scopes":["write:page:confluence"]},
                        {"scopes":sorted(p.SCOPES|{"write:page:confluence"})}, {"cloud_id":"wrong"},
                        {"refresh_token":"unused"}, {"targets":[PAGE,PAGE]}, {"expires_at":NOW-1}):
            with self.assertRaises(p.ProviderError):
                self.manager.publish(ACCOUNT,expected_revision=1,expected_epoch=self.epoch,credentials=credentials()|changes)
            self.assertEqual(self.manager.load(ACCOUNT),self.grant)


if __name__ == "__main__":
    unittest.main()
