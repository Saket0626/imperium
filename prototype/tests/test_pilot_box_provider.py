"""Exact selected fields on Box own file metadata; actual disposable HTTP."""

from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from urllib.parse import urlsplit

from cryptography.fernet import Fernet
import requests

from imperium.pilot import box_provider as p
from imperium.pilot.box_connection import BoxConnectionStore
from imperium.pilot.box_plan import exact_arguments
from test_pilot_google_workspace_provider import FixtureServer, provider

ACCOUNT = "fixture-owner"
SUBJECT = "628419472"
ENTERPRISE = "318937528"
FILE = "8327691432"
TOKEN = "synthetic-box-oauth-example"
PRIVATE = "Confidential fixture <img src=x onerror=forbidden()>"
EMAIL = "private-user@example.invalid"
ORG_NAME = "private fixture enterprise"
HASH = "private synthetic file hash"
VERSION = "private synthetic version"
RAW_STAMP = "2026-11-28T06:30:00.123-0600"
STAMP = "2026-11-28T12:30:00.123000Z"
SIZE = 9007199254740999
NOW = 1795899600.0
IDENTITY_PATH = "/2.0/users/me"
FILE_PATH = "/2.0/files/" + FILE
EXACT = f'Read Box metadata for file ID "{FILE}"'
ARGS = {"file_id": FILE}
IDENTITY_PARAMS = {"fields": [p.IDENTITY_FIELDS]}
FILE_PARAMS = {"fields": [p.FILE_FIELDS]}


def identity(**changes):
    return provider(IDENTITY_PATH, {"id": SUBJECT, "type": "user", "status": "active",
        "is_platform_access_only": False, "enterprise": {"id": ENTERPRISE, "type": "enterprise", "name": ORG_NAME},
        "name": "private fixture user", "login": EMAIL} | changes)


def metadata(**changes):
    return provider(FILE_PATH, {"id": FILE, "type": "file", "name": PRIVATE, "size": SIZE,
        "modified_at": RAW_STAMP, "item_status": "active",
        "owned_by": {"id": SUBJECT, "type": "user", "name": "private fixture user", "login": EMAIL},
        "etag": "1", "sequence_id": "3", "sha1": HASH,
        "file_version": {"id": VERSION, "type": "file_version", "sha1": HASH}} | changes)


def credentials(now=NOW, enterprise=ENTERPRISE):
    return {"subject": SUBJECT, "enterprise_id": enterprise, "grant_context": "oauth-user",
            "scopes": sorted(p.SCOPES), "targets": [FILE], "access_token": TOKEN, "expires_at": now+1800}


class LocalSession(requests.Session):
    def __init__(self, fixture):
        super().__init__()
        self.fixture = fixture

    def request(self, method, url, **kwargs):
        parsed = urlsplit(url)
        if (method != "GET" or parsed.scheme != "https" or parsed.netloc != "api.box.com"
            or parsed.path not in {IDENTITY_PATH, FILE_PATH} or parsed.query or parsed.fragment
            or self.trust_env or not self.verify or kwargs.get("allow_redirects") is not False
            or kwargs.get("stream") is not True or any(k in kwargs for k in ("data", "json", "files"))):
            self.fixture.unexpected = True
            raise AssertionError("unexpected fixture request")
        return super().request(method, f"http://127.0.0.1:{self.fixture.server.server_port}" + parsed.path, **kwargs)


def check_calls(calls):
    assert [c["path"] for c in calls] == [IDENTITY_PATH, FILE_PATH, IDENTITY_PATH]
    for i,c in enumerate(calls):
        assert c["method"] == "GET" and c["cookie"] is None
        assert c["authorization"] == "Bearer "+TOKEN
        assert c["params"] == (FILE_PARAMS if i == 1 else IDENTITY_PARAMS)


class BoxProviderTests(unittest.TestCase):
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
        self.manager = BoxConnectionStore(self.path, Fernet.generate_key(),
            current_epoch=lambda _: self.epoch, on_change=changed, clock=lambda: NOW)
        self.manager.publish(ACCOUNT, expected_revision=0, expected_epoch=0, credentials=credentials())
        self.grant = self.manager.load(ACCOUNT)

    @contextmanager
    def fixture(self, responses, candidate=None):
        server = FixtureServer(responses)
        server.thread.start()
        grant = self.grant if candidate is None else candidate
        with LocalSession(server) as session:
            connector = p.BoxConnector(ACCOUNT, self.grant.subject, self.grant.enterprise_id,
                self.grant.revision, self.grant.account_epoch, lambda _: grant,
                transient_output=True, session=session, clock=lambda: NOW)
            try:
                yield server, connector
            finally:
                connector.close()
                server.close()
                self.assertFalse(server.unexpected)
                self.assertEqual(server.responses, [])

    def test_exact_selected_fields_no_large_size_rounding_and_revoke(self):
        self.assertEqual(exact_arguments(EXACT, p.FILE_GET), ARGS)
        with self.fixture([identity(), metadata(), identity()]) as (server, connector):
            evidence = connector.execute(p.FILE_GET, ARGS, "fixture", lambda: True)
            check_calls(server.calls)
            expected={"name":PRIVATE,"size_bytes":str(SIZE),"modified_at":STAMP}
            self.assertEqual(p.transient_display(p.FILE_GET, ARGS, evidence)["file"],expected)
            result=p.durable_audit_receipt(p.FILE_GET, ARGS, evidence)
            self.assertEqual(set(result), {"provider","operation","verified","retrieved_at","provider_metadata_persisted"})
        self.assertEqual(self.manager.revoke(ACCOUNT, expected_revision=1, expected_epoch=self.epoch), 2)
        self.assertIsNone(self.manager.load(ACCOUNT))
        self.assertEqual(self.manager._row(ACCOUNT)[2:], ("revoked",None))

    def test_wrong_identity_owner_scope_or_unselected_fields_denied(self):
        for responses in (
            [identity(id="999")], [identity(status="inactive")], [identity(type="service_account")],
            [identity(is_platform_access_only=True)], [identity(enterprise=None)],
            [identity(enterprise={"type":"enterprise","id":"999"})],
            [identity(), metadata(id="999")], [identity(), metadata(type="folder")],
            [identity(), metadata(item_status="trashed")], [identity(), metadata(owned_by={"id":"999","type":"user"})],
            [identity(), metadata(owned_by={"id":SUBJECT,"type":"group"})],
            [identity(), metadata(size=True)], [identity(), metadata(size=2**63)], [identity(), metadata(size=-1)],
            [identity(), metadata(modified_at="invalid")], [identity(), metadata(shared_link={"url":"private"})],
            [identity(), metadata(description="unselected")], [identity(), metadata(metadata={"private":"unselected"})],
            [identity(), metadata(), identity(enterprise=None)],
        ):
            with self.subTest(count=len(responses)), self.fixture(responses) as (_, connector):
                with self.assertRaises(p.ProviderError):
                    connector.execute(p.FILE_GET, ARGS, "fixture", lambda: True)
        for grant,args in (
            (replace(self.grant, scopes=frozenset()),ARGS),
            (replace(self.grant, scopes=self.grant.scopes|{"root_readwrite"}),ARGS),
            (replace(self.grant, grant_context="app-token"),ARGS),
            (replace(self.grant, expires_at=NOW-1),ARGS),
            (self.grant,{"file_id":"999"}),
        ):
            with self.fixture([], grant) as (_, connector), self.assertRaises(p.ProviderError):
                connector.execute(p.FILE_GET,args,"fixture",lambda:True)

    def test_exact_no_reported_enterprise_context(self):
        self.manager.publish(ACCOUNT, expected_revision=1, expected_epoch=self.epoch, credentials=credentials(enterprise=None))
        self.grant = self.manager.load(ACCOUNT)
        without = identity(enterprise=None)
        omitted = provider(IDENTITY_PATH, {k:v for k,v in without[1].items() if k!="enterprise"})
        with self.fixture([without,metadata(),omitted]) as (server,connector):
            connector.execute(p.FILE_GET,ARGS,"fixture",lambda:True)
            check_calls(server.calls)
        with self.fixture([identity()]) as (_,connector), self.assertRaises(p.ProviderError):
            connector.execute(p.FILE_GET,ARGS,"fixture",lambda:True)

    def test_invalid_grant_publication_retains_existing_exact_grant(self):
        for changes in ({"grant_context":"jwt"}, {"scopes":["root_readwrite"]},
                        {"scopes":["root_readonly","root_readwrite"]}, {"enterprise_id":42},
                        {"refresh_token":"unused"}, {"targets":[FILE,FILE]}, {"expires_at":NOW-1}):
            with self.assertRaises(p.ProviderError):
                self.manager.publish(ACCOUNT,expected_revision=1,expected_epoch=self.epoch,credentials=credentials()|changes)
            self.assertEqual(self.manager.load(ACCOUNT),self.grant)


if __name__ == "__main__":
    unittest.main()
