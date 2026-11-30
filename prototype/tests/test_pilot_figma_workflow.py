"""Figma metadata-only provider contract through a reviewed owner Studio action."""
from contextlib import contextmanager
from dataclasses import replace
import json
import unittest
from unittest.mock import patch
from urllib.parse import urlsplit

from cryptography.fernet import Fernet
import requests

from imperium.pilot import figma_provider as p, local_review, transient_read, studio_read_targets
from imperium.pilot.figma_connection import FigmaConnectionStore
from imperium.pilot.read_providers import FIGMA
from imperium.pilot.config import configured_read_capabilities
from imperium.pilot.figma_plan import exact_arguments
from imperium.pilot.local_voice import LocalVoiceSession
from test_pilot_exact_owner_reads import NoReadyModel
from test_pilot_google_workspace_provider import FixtureServer, provider
import test_pilot_google_tasks_workflow as peers

SUBJECT = "12345678901234567891"
FILE = "SyntheticFixtureFileKey22"
TOKEN = "synthetic-figma-oauth-example"
PRIVATE = "Confidential fixture <img src=x onerror=forbidden()>"
FOLDER = "private folder metadata not selected"
EMAIL = "fixture-private-user@example.invalid"
URL = f"https://www.figma.com/design/{FILE}/fixture-name"
THUMB = "https://images.invalid/untrusted-thumbnail"
LAST_MODIFIED = "2026-11-28T12:30:00Z"
FILE_PATH = "/v1/files/" + FILE + "/meta"
IDENTITY_PATH = "/v1/me"
EXACT = f'Read Figma metadata for file key "{FILE}"'
ARGS = {"file_key": FILE}


def identity(**changes):
    return provider(IDENTITY_PATH, {"id": SUBJECT, "email": EMAIL, "handle": "Private fixture account"} | changes)


def metadata(**changes):
    return provider(FILE_PATH, {"file": {
        "name": PRIVATE, "folder_name": FOLDER, "last_touched_at": LAST_MODIFIED,
        "creator": {"id": "9876543210", "email": EMAIL, "handle": "private author"},
        "last_touched_by": {"id": "123456789", "email": EMAIL},
        "thumbnail_url": THUMB, "editorType": "figma", "version": "9382182",
        "role": "editor", "link_access": "inherit", "url": URL,
    } | changes})


class LocalSession(requests.Session):
    def __init__(self, fixture):
        super().__init__()
        self.fixture = fixture

    def request(self, method, url, **kwargs):
        parsed = urlsplit(url)
        if (method != "GET" or parsed.scheme != "https" or parsed.netloc != "api.figma.com"
            or parsed.path not in {IDENTITY_PATH, FILE_PATH} or parsed.query or parsed.fragment
            or self.trust_env or not self.verify or kwargs.get("allow_redirects") is not False
            or kwargs.get("stream") is not True or any(k in kwargs for k in ("data", "json", "files"))):
            self.fixture.unexpected = True
            raise AssertionError("Unexpected fixture Figma request")
        return super().request(method, f"http://127.0.0.1:{self.fixture.server.server_port}" + parsed.path, **kwargs)


class FigmaWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.peer = peers.TasksWorkflowTests()
        self.peer.setUp()
        self.addCleanup(self.peer.doCleanups)
        self.f = self.peer.f
        self.store, self.account = self.f.store, self.f.account
        self.manager = FigmaConnectionStore(
            self.f.path / "figma", Fernet.generate_key(),
            current_epoch=lambda owner: self.store.read_admission_epoch(p.NAMESPACE, owner),
            on_change=self.store.apply_external_read_connection_change, clock=lambda: self.f.now,
        )
        self.manager.publish(self.account, expected_revision=0, expected_epoch=self.epoch(), credentials=self.credentials())
        self.http_session = None
        self.f.pilot.figma_manager = self.manager
        self.f.pilot.figma_connector = self.connector
        self.f.pilot.figma_capabilities = dict(p.CAPABILITIES)
        self.f.pilot.capabilities.update(p.CAPABILITIES)
        self.f.pilot.reasoner = NoReadyModel()
        self.f.pilot.daily_model_calls = 0

    def credentials(self):
        return {"subject": SUBJECT, "scopes": sorted(p.SCOPES), "targets": [FILE],
                "access_token": TOKEN, "expires_at": self.f.now + 1800}

    def epoch(self):
        return self.store.read_admission_epoch(p.NAMESPACE, self.account)

    def revoke(self):
        return self.manager.revoke(self.account, expected_revision=self.manager.revision(self.account),
                                   expected_epoch=self.epoch())

    def connector(self, account, grant):
        if self.http_session is None:
            raise AssertionError("unexpected Figma HTTP")
        return p.FigmaConnector(account, grant.subject, grant.revision, grant.account_epoch,
                                 self.manager.load, transient_output=True, session=self.http_session,
                                 clock=lambda: self.f.now)

    @contextmanager
    def server(self, responses):
        server = FixtureServer(responses)
        server.thread.start()
        self.http_session = LocalSession(server)
        try:
            yield server
            self.assertFalse(server.unexpected)
            self.assertEqual(server.responses, [])
        finally:
            self.http_session.close()
            self.http_session = None
            server.close()

    def session(self):
        self.f.pilot.sms_adapter = None
        session = LocalVoiceSession(self.f.pilot, self.account)
        self.addCleanup(session.close)
        session.local_review_enabled = True
        return session

    def approve(self, session):
        response = session.generate(EXACT, *session.begin(EXACT))
        self.assertEqual(response["timing"]["model_ms"], 0)
        self.assertEqual(response["timing"]["planning_path"], "figma-exact-owner-read-review", response)
        action = response["action_id"]
        review = local_review.prepare(session, action)
        self.assertEqual(review["arguments"], ARGS)
        self.assertEqual(local_review.approve(session, action, "f"*64), "unavailable")
        self.assertEqual(local_review.approve(session, action, review["digest"]), "approved")
        slot = transient_read.capture(session, action, p.NAMESPACE, p.PROVIDER)
        self.assertIsNotNone(slot)
        self.addCleanup(slot.close)
        return action, slot

    def no_private_persistence(self):
        with self.store.read_db() as db:
            dump = "\n".join(db.iterdump())
        for value in (PRIVATE, FOLDER, EMAIL, SUBJECT, TOKEN, URL, THUMB, "private author", '"identity_before"'):
            self.assertNotIn(value, dump)
        history = json.dumps(self.store.history(self.account, for_reasoning=True))
        for value in (FILE, PRIVATE, URL, THUMB, SUBJECT, EMAIL, FOLDER):
            self.assertNotIn(value, history)
        self.assertEqual(self.f.pilot.reasoner.calls, 0)

    def test_read_review_transient_receipt_and_revoke(self):
        session = self.session()
        other_grant = self.peer.manager.load(self.account)
        chooser = studio_read_targets.project(session, p.NAMESPACE, session.context_generation(), session.generation)
        self.assertEqual(chooser["targets"][0]["commands"], [{"label": "Prepare file metadata", "text": EXACT}])
        with self.server([identity(), metadata(), identity()]) as http:
            action, slot = self.approve(session)
            self.assertFalse(http.calls)
            self.assertFalse(local_review.run_approved(self.f.pilot, self.account, action))
            self.assertFalse(http.calls)
            self.assertTrue(local_review.run_approved(self.f.pilot, self.account, action, transient=slot))
            record = self.store.task(action)
            self.assertEqual(record["state"], "verified", record)
            self.assertEqual(record["result"], {"provider": p.PROVIDER, "operation": p.FILE_GET,
                "verified": True, "retrieved_at": p._utc(self.f.now), "provider_metadata_persisted": False})
            self.assertEqual([c["path"] for c in http.calls], [IDENTITY_PATH, FILE_PATH, IDENTITY_PATH])
            self.assertTrue(all(c["params"] == {} and c["method"] == "GET" and c["authorization"] == "Bearer " + TOKEN
                                and c["cookie"] is None for c in http.calls))
            with session.lock:
                frame = slot.consume()
                self.assertTrue(slot.presentation_current())
            projection = frame["projection"]
            self.assertEqual(projection, {"metadata_retention": "transient-only",
                "file": {"name": PRIVATE, "last_modified_at": LAST_MODIFIED, "editor_type": "figma", "role": "editor"},
                "ownership_verified": False, "recipient_authorized": False, "auto_import": False})
            self.assertIsNone(slot.consume())
            self.no_private_persistence()
        self.assertEqual(self.revoke(), 2)
        self.assertIsNone(self.manager.load(self.account))
        self.assertEqual(self.peer.manager.load(self.account), other_grant)
        self.assertIsNone(self.store.task(action)["result"])

    def test_revoke_before_dispatch(self):
        session = self.session()
        action, slot = self.approve(session)
        self.assertEqual(self.revoke(), 2)
        with patch("requests.Session.send", side_effect=AssertionError("unexpected HTTP")) as outbound:
            local_review.run_approved(self.f.pilot, self.account, action, transient=slot)
            outbound.assert_not_called()
        self.assertIsNone(slot.consume())
        self.assertNotEqual(self.store.task(action)["state"], "verified")
        self.no_private_persistence()

    def test_wrong_identity_url_scope_or_content_rejected(self):
        for responses in (
            [identity(id="222")],
            [identity(), metadata(url=URL.replace(FILE, "OtherFixtureKey"))],
            [identity(), metadata(url="https://www.figma.com.evil.invalid/design/" + FILE)],
            [identity(), metadata(url=URL + "?node-id=1:2")],
            [identity(), metadata(url=None)],
            [identity(), metadata(editorType="figjam")],
            [identity(), metadata(role="arbitrary-owner-claim")],
            [identity(), metadata(document={"nodes": []})],
            [identity(), metadata(last_touched_at="2026-11-28T12:30:00-06:00")],
            [identity(), metadata(), identity(id="222")],
        ):
            with self.subTest(responses=responses), self.server(responses):
                grant = self.manager.load(self.account)
                connector = self.connector(self.account, grant)
                with self.assertRaises(p.ProviderError):
                    connector.execute(p.FILE_GET, ARGS, "fixture", lambda: True)
                connector.close()
        self.no_private_persistence()

    def test_closed_configuration_scope_and_unadmitted_file_no_http(self):
        self.assertEqual(exact_arguments(EXACT, p.FILE_GET), ARGS)
        for malformed in (EXACT + " render it", EXACT.replace(FILE, "../file"), "Read Figma metadata for file key " + URL):
            self.assertIsNone(exact_arguments(malformed, p.FILE_GET))
        profile = {"enabled": True, "expected_subject": SUBJECT, "metadata_retention": "transient-only",
                   "encryption_key_env": "VANCE_FIGMA_ENCRYPTION_KEY", "operations": [p.FILE_GET]}
        self.assertEqual(configured_read_capabilities({"figma": profile}, FIGMA), p.CAPABILITIES)
        for changes in ({"metadata_retention": "durable"}, {"expected_subject": 123},
                        {"access_token": TOKEN}, {"encryption_key_env": "VANCE_GOOGLE_KEY"}):
            with self.assertRaises(ValueError):
                configured_read_capabilities({"figma": profile | changes}, FIGMA)
        with self.assertRaises(ValueError):
            configured_read_capabilities({"figma": profile, "google": {"encryption_key_env": "vance_figma_encryption_key"}}, FIGMA)
        grant = self.manager.load(self.account)
        with patch("requests.Session.send", side_effect=AssertionError("unexpected HTTP")) as outbound:
            for candidate, args, error in (
                (grant, {"file_key": "OtherFixtureKey"}, "figma-target-not-admitted"),
                (replace(grant, scopes=grant.scopes | {"file_content:read"}), ARGS, "figma-scope-missing-or-unapproved"),
                (replace(grant, scopes=grant.scopes - {"current_user:read"}), ARGS, "figma-scope-missing-or-unapproved"),
            ):
                connector = p.FigmaConnector(self.account, grant.subject, grant.revision, grant.account_epoch,
                                             lambda _: candidate, transient_output=True, clock=lambda: self.f.now)
                self.addCleanup(connector.close)
                with self.assertRaisesRegex(p.ProviderError, error):
                    connector.execute(p.FILE_GET, args, "fixture", lambda: True)
            outbound.assert_not_called()


if __name__ == "__main__":
    unittest.main()
