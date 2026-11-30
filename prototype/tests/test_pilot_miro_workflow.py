"""Miro metadata-only provider contract through a reviewed owner Studio action."""
from contextlib import contextmanager
from dataclasses import replace
import json
import unittest
from unittest.mock import patch
from urllib.parse import quote, urlsplit

from cryptography.fernet import Fernet
import requests

from imperium.pilot import miro_provider as p, local_review, transient_read, studio_read_targets
from imperium.pilot.miro_connection import MiroConnectionStore
from imperium.pilot.read_providers import MIRO
from imperium.pilot.config import configured_read_capabilities
from imperium.pilot.miro_plan import exact_arguments
from imperium.pilot.local_voice import LocalVoiceSession
from test_pilot_exact_owner_reads import NoReadyModel
from test_pilot_google_workspace_provider import FixtureServer, provider
import test_pilot_google_tasks_workflow as peers

SUBJECT = "12345678901234567891"
TEAM = "23845791827345678901"
BOARD = "FixtureMiroBoardID="
TOKEN = "synthetic-miro-oauth-example"
PRIVATE = "Confidential fixture <img src=x onerror=forbidden()>"
DESC = "private description fixture not shown"
EMAIL = "fixture-private-user@example.invalid"
URL = f"https://miro.com/app/board/{BOARD}"
THUMB = "https://images.invalid/untrusted-thumbnail"
LAST_MODIFIED = "2026-11-28T12:30:00Z"
CREATED = "2026-11-15T10:00:00Z"
BOARD_PATH = "/v2/boards/" + quote(BOARD, safe="")
IDENTITY_PATH = "/v1/oauth-token"
EXACT = f'Read Miro metadata for board ID "{BOARD}"'
ARGS = {"board_id": BOARD}

def identity(**changes):
    return provider(IDENTITY_PATH, {"type": "access-token", "scopes": ["boards:read"],
        "user": {"id": SUBJECT, "type": "user", "name": EMAIL},
        "createdBy": {"id": SUBJECT, "type": "user", "name": EMAIL},
        "organization": {"id":"99911111","type":"organization","name":"private fixture org"},
        "team": {"id": TEAM, "type": "team", "name": "private fixture team"},
    } | changes)

def metadata(**changes):
    return provider(BOARD_PATH, {"id": BOARD, "type": "board", "name": PRIVATE,
        "description": DESC, "createdAt": CREATED, "modifiedAt": LAST_MODIFIED,
        "owner": {"id": SUBJECT, "type": "user", "name": EMAIL},
        "team": {"id": TEAM, "name": "private fixture team", "type": "team"},
        "currentUserMembership": {"id": SUBJECT, "name": EMAIL, "type": "board_member", "role": "owner"},
        "viewLink": URL, "picture": {"imageURL": THUMB},
        "links": {"self": URL}, "modifiedBy": {"id": "387947233", "type": "user", "name": "private editor"},
        "lastOpenedAt": LAST_MODIFIED, "lastOpenedBy": {"id": "387947233", "name": "private editor"},
    } | changes)

class LocalSession(requests.Session):
    def __init__(self, fixture):
        super().__init__()
        self.fixture = fixture

    def request(self, method, url, **kwargs):
        parsed = urlsplit(url)
        if (method != "GET" or parsed.scheme != "https" or parsed.netloc != "api.miro.com"
            or parsed.path not in {IDENTITY_PATH, BOARD_PATH} or parsed.query or parsed.fragment
            or self.trust_env or not self.verify or kwargs.get("allow_redirects") is not False
            or kwargs.get("stream") is not True or any(k in kwargs for k in ("data", "json", "files"))):
            self.fixture.unexpected = True
            raise AssertionError("Unexpected fixture Miro request")
        return super().request(method, f"http://127.0.0.1:{self.fixture.server.server_port}" + parsed.path, **kwargs)


class MiroWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.peer = peers.TasksWorkflowTests()
        self.peer.setUp()
        self.addCleanup(self.peer.doCleanups)
        self.f = self.peer.f
        self.store, self.account = self.f.store, self.f.account
        self.manager = MiroConnectionStore(
            self.f.path / "miro", Fernet.generate_key(),
            current_epoch=lambda owner: self.store.read_admission_epoch(p.NAMESPACE, owner),
            on_change=self.store.apply_external_read_connection_change, clock=lambda: self.f.now,
        )
        self.manager.publish(self.account, expected_revision=0, expected_epoch=self.epoch(), credentials=self.credentials())
        self.http_session = None
        self.f.pilot.miro_manager = self.manager
        self.f.pilot.miro_connector = self.connector
        self.f.pilot.miro_capabilities = dict(p.CAPABILITIES)
        self.f.pilot.capabilities.update(p.CAPABILITIES)
        self.f.pilot.reasoner = NoReadyModel()
        self.f.pilot.daily_model_calls = 0

    def credentials(self):
        return {"subject": SUBJECT, "team_id": TEAM, "grant_context": "expiring-user-oauth", "scopes": sorted(p.SCOPES), "targets": [BOARD],
                "access_token": TOKEN, "expires_at": self.f.now + 1800}

    def epoch(self):
        return self.store.read_admission_epoch(p.NAMESPACE, self.account)

    def revoke(self):
        return self.manager.revoke(self.account, expected_revision=self.manager.revision(self.account),
                                   expected_epoch=self.epoch())

    def connector(self, account, grant):
        if self.http_session is None:
            raise AssertionError("unexpected Miro HTTP")
        return p.MiroConnector(account, grant.subject, grant.team_id, grant.revision, grant.account_epoch,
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
        self.assertEqual(response["timing"]["planning_path"], "miro-exact-owner-read-review", response)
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
        for value in (PRIVATE, DESC, EMAIL, SUBJECT, TOKEN, URL, THUMB, TEAM, "private editor", "private fixture team", "private fixture org", '"identity_before"'):
            self.assertNotIn(value, dump)
        history = json.dumps(self.store.history(self.account, for_reasoning=True))
        for value in (BOARD, PRIVATE, URL, THUMB, SUBJECT, EMAIL, DESC, TEAM):
            self.assertNotIn(value, history)
        self.assertEqual(self.f.pilot.reasoner.calls, 0)

    def test_read_review_transient_receipt_and_revoke(self):
        session = self.session()
        other_grant = self.peer.manager.load(self.account)
        chooser = studio_read_targets.project(session, p.NAMESPACE, session.context_generation(), session.generation)
        self.assertEqual(chooser["targets"][0]["commands"], [{"label": "Prepare board metadata", "text": EXACT}])
        with self.server([identity(), metadata(), identity()]) as http:
            action, slot = self.approve(session)
            self.assertFalse(http.calls)
            self.assertFalse(local_review.run_approved(self.f.pilot, self.account, action))
            self.assertFalse(http.calls)
            self.assertTrue(local_review.run_approved(self.f.pilot, self.account, action, transient=slot))
            record = self.store.task(action)
            self.assertEqual(record["state"], "verified", record)
            self.assertEqual(record["result"], {"provider": p.PROVIDER, "operation": p.BOARD_GET,
                "verified": True, "retrieved_at": p._utc(self.f.now), "provider_metadata_persisted": False})
            self.assertEqual([c["path"] for c in http.calls], [IDENTITY_PATH, BOARD_PATH, IDENTITY_PATH])
            self.assertTrue(all(c["params"] == {} and c["method"] == "GET" and c["authorization"] == "Bearer " + TOKEN
                                and c["cookie"] is None for c in http.calls))
            with session.lock:
                frame = slot.consume()
                self.assertTrue(slot.presentation_current())
            projection = frame["projection"]
            self.assertEqual(projection, {"metadata_retention": "transient-only",
                "board": {"name": PRIVATE, "created_at": CREATED, "modified_at": LAST_MODIFIED},
                "ownership_verified": False, "recipient_authorized": False, "auto_import": False})
            self.assertIsNone(slot.consume())
            self.no_private_persistence()
        self.assertEqual(self.revoke(), 2)
        self.assertIsNone(self.manager.load(self.account))
        self.assertEqual(self.manager._row(self.account)[2:], ("revoked", None))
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

    def test_wrong_identity_team_scope_or_content_rejected(self):
        for responses in (
            [identity(user={"id": "222"})], [identity(createdBy={"id": "222"})],
            [identity(team={"id": "333"})], [identity(scopes=[])],
            [identity(scopes=["boards:read", "boards:write"])], [identity(scopes=["boards:read", "boards:read"])],
            [identity(type=None)], [identity(), metadata(id="OtherFixtureBoard=")],
            [identity(), metadata(owner={"id": "222","type":"user"})],
            [identity(), metadata(team={"id":"333"})],
            [identity(), metadata(currentUserMembership={"id": SUBJECT,"role":"editor","type":"board_member"})],
            [identity(), metadata(currentUserMembership={"id": "222","role":"owner","type":"board_member"})],
            [identity(), metadata(items=[{"type":"sticky_note"}])],
            [identity(), metadata(modifiedAt="invalid")],
            [identity(), metadata(), identity(team={"id":"333"})],
        ):
            with self.subTest(count=len(responses)), self.server(responses):
                grant = self.manager.load(self.account)
                connector = self.connector(self.account, grant)
                with self.assertRaises(p.ProviderError):
                    connector.execute(p.BOARD_GET, ARGS, "fixture", lambda: True)
                connector.close()
        self.no_private_persistence()

    def test_grant_publication_forbids_unauthorized_context_and_scope_without_http(self):
        before = self.manager.load(self.account)
        changes = ({"grant_context": "non-expiring"}, {"scopes": ["boards:read", "boards:write"]},
                   {"team_id": 222}, {"targets": [BOARD, BOARD]}, {"access_token": TOKEN+"\n"},
                   {"expires_at": self.f.now-1}, {"refresh_token": "synthetic-unused"})
        with patch("requests.Session.send", side_effect=AssertionError("unexpected HTTP")) as outbound:
            for change in changes:
                with self.subTest(fields=list(change)), self.assertRaises(p.ProviderError):
                    self.manager.publish(self.account, expected_revision=self.manager.revision(self.account),
                                         expected_epoch=self.epoch(), credentials=self.credentials() | change)
                self.assertEqual(self.manager.load(self.account), before)
            outbound.assert_not_called()

    def test_closed_configuration_scope_and_unadmitted_board_no_http(self):
        self.assertEqual(exact_arguments(EXACT, p.BOARD_GET), ARGS)
        for malformed in (EXACT + " render it", EXACT.replace(BOARD, "../file"), "Read Miro metadata for board ID " + URL):
            self.assertIsNone(exact_arguments(malformed, p.BOARD_GET))
        profile = {"enabled": True, "expected_subject": SUBJECT, "expected_team_id": TEAM, "account_context": "expiring-user-oauth", "metadata_retention": "transient-only",
                   "encryption_key_env": "VANCE_MIRO_ENCRYPTION_KEY", "operations": [p.BOARD_GET]}
        self.assertEqual(configured_read_capabilities({"miro": profile}, MIRO), p.CAPABILITIES)
        for changes in ({"metadata_retention": "durable"}, {"expected_subject": 123},
                        {"access_token": TOKEN}, {"expected_team_id": None}, {"account_context": "non-expiring"}, {"encryption_key_env": "VANCE_GOOGLE_KEY"}):
            with self.assertRaises(ValueError):
                configured_read_capabilities({"miro": profile | changes}, MIRO)
        with self.assertRaises(ValueError):
            configured_read_capabilities({"miro": profile, "google": {"encryption_key_env": "vance_miro_encryption_key"}}, MIRO)
        grant = self.manager.load(self.account)
        with patch("requests.Session.send", side_effect=AssertionError("unexpected HTTP")) as outbound:
            for candidate, args, error in (
                (grant, {"board_id": "OtherFixtureBoard"}, "miro-target-not-admitted"),
                (replace(grant, scopes=grant.scopes | {"boards:write"}), ARGS, "miro-scope-missing-or-unapproved"),
                (replace(grant, scopes=grant.scopes - {"boards:read"}), ARGS, "miro-scope-missing-or-unapproved"),
                (replace(grant, expires_at=self.f.now-1), ARGS, "miro-reconnect-required"),
                (replace(grant, grant_context="non-expiring"), ARGS, "miro-connection-changed"),
            ):
                connector = p.MiroConnector(self.account, grant.subject, grant.team_id, grant.revision, grant.account_epoch,
                                             lambda _: candidate, transient_output=True, clock=lambda: self.f.now)
                self.addCleanup(connector.close)
                with self.assertRaisesRegex(p.ProviderError, error):
                    connector.execute(p.BOARD_GET, args, "fixture", lambda: True)
            outbound.assert_not_called()


if __name__ == "__main__":
    unittest.main()
