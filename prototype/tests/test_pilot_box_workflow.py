"""Box metadata-only provider contract through a reviewed owner Studio action."""
from contextlib import contextmanager
from dataclasses import replace
import json
import unittest
from unittest.mock import patch

from cryptography.fernet import Fernet

from imperium.pilot import box_provider as p, local_review, transient_read, studio_read_targets
from imperium.pilot.box_connection import BoxConnectionStore
from imperium.pilot.read_providers import BOX
from imperium.pilot.config import configured_read_capabilities
from imperium.pilot.box_plan import exact_arguments
from imperium.pilot.local_voice import LocalVoiceSession
from test_pilot_exact_owner_reads import NoReadyModel
import test_pilot_google_tasks_workflow as peers

from test_pilot_box_provider import (SUBJECT, ENTERPRISE, FILE, TOKEN, PRIVATE, EMAIL, ORG_NAME, STAMP, SIZE, HASH, VERSION, EXACT, ARGS,
    identity, metadata, FixtureServer, LocalSession, check_calls, credentials)

class BoxWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.peer = peers.TasksWorkflowTests()
        self.peer.setUp()
        self.addCleanup(self.peer.doCleanups)
        self.f = self.peer.f
        self.store, self.account = self.f.store, self.f.account
        self.manager = BoxConnectionStore(
            self.f.path / "box", Fernet.generate_key(),
            current_epoch=lambda owner: self.store.read_admission_epoch(p.NAMESPACE, owner),
            on_change=self.store.apply_external_read_connection_change, clock=lambda: self.f.now,
        )
        self.manager.publish(self.account, expected_revision=0, expected_epoch=self.epoch(), credentials=self.credentials())
        self.http_session = None
        self.f.pilot.box_manager = self.manager
        self.f.pilot.box_connector = self.connector
        self.f.pilot.box_capabilities = dict(p.CAPABILITIES)
        self.f.pilot.capabilities.update(p.CAPABILITIES)
        self.f.pilot.reasoner = NoReadyModel()
        self.f.pilot.daily_model_calls = 0

    def credentials(self):
        return credentials(self.f.now)

    def epoch(self):
        return self.store.read_admission_epoch(p.NAMESPACE, self.account)

    def revoke(self):
        return self.manager.revoke(self.account, expected_revision=self.manager.revision(self.account),
                                   expected_epoch=self.epoch())

    def connector(self, account, grant):
        if self.http_session is None:
            raise AssertionError("unexpected Box HTTP")
        return p.BoxConnector(account, grant.subject, grant.enterprise_id, grant.revision, grant.account_epoch,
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
        self.assertEqual(response["timing"]["planning_path"], "box-exact-owner-read-review", response)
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
        for value in (PRIVATE, SUBJECT, ENTERPRISE, TOKEN, EMAIL, ORG_NAME, HASH, VERSION, '"identity_before"', '"file_response"'):
            self.assertNotIn(value, dump)
        history = json.dumps(self.store.history(self.account, for_reasoning=True))
        for value in (FILE, PRIVATE, SUBJECT, ENTERPRISE, TOKEN, EMAIL, ORG_NAME, HASH, VERSION):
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
            check_calls(http.calls)
            with session.lock:
                frame = slot.consume()
                self.assertTrue(slot.presentation_current())
            projection = frame["projection"]
            self.assertEqual(projection, {"metadata_retention": "transient-only",
                "file": {"name": PRIVATE, "size_bytes": str(SIZE), "modified_at": STAMP},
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

    def test_late_identity_and_unselected_fields_are_not_verified(self):
        for responses in ([identity(), metadata(), identity(enterprise=None)],
                          [identity(), metadata(shared_link={"url":"secret fixture"})],
                          [identity(), metadata(owned_by={"type":"user","id":"999"})]):
            with self.subTest(count=len(responses)), self.server(responses):
                grant = self.manager.load(self.account)
                connector = self.connector(self.account, grant)
                with self.assertRaises(p.ProviderError):
                    connector.execute(p.FILE_GET, ARGS, "fixture", lambda: True)
                connector.close()
        self.no_private_persistence()

    def test_grant_publication_forbids_unauthorized_context_and_scope_without_http(self):
        before = self.manager.load(self.account)
        changes = ({"grant_context": "jwt"}, {"scopes": ["root_readonly", "root_readwrite"]},
                   {"enterprise_id": 222}, {"targets": [FILE, FILE]}, {"access_token": TOKEN+"\n"},
                   {"expires_at": self.f.now-1}, {"refresh_token": "synthetic-unused"})
        with patch("requests.Session.send", side_effect=AssertionError("unexpected HTTP")) as outbound:
            for change in changes:
                with self.subTest(fields=list(change)), self.assertRaises(p.ProviderError):
                    self.manager.publish(self.account, expected_revision=self.manager.revision(self.account),
                                         expected_epoch=self.epoch(), credentials=self.credentials() | change)
                self.assertEqual(self.manager.load(self.account), before)
            outbound.assert_not_called()

    def test_closed_configuration_scope_and_unadmitted_file_no_http(self):
        self.assertEqual(exact_arguments(EXACT, p.FILE_GET), ARGS)
        for malformed in (EXACT + " render it", EXACT.replace(FILE, "../file"), "Read Box metadata for file ID https://invalid.example"):
            self.assertIsNone(exact_arguments(malformed, p.FILE_GET))
        profile = {"enabled": True, "expected_subject": SUBJECT, "expected_enterprise_id": ENTERPRISE, "account_context": "oauth-user", "metadata_retention": "transient-only",
                   "encryption_key_env": "VANCE_BOX_ENCRYPTION_KEY", "operations": [p.FILE_GET]}
        self.assertEqual(configured_read_capabilities({"box": profile}, BOX), p.CAPABILITIES)
        for changes in ({"metadata_retention": "durable"}, {"expected_subject": 123},
                        {"access_token": TOKEN}, {"expected_enterprise_id": 42}, {"account_context": "jwt"}, {"encryption_key_env": "VANCE_GOOGLE_KEY"}):
            with self.assertRaises(ValueError):
                configured_read_capabilities({"box": profile | changes}, BOX)
        with self.assertRaises(ValueError):
            configured_read_capabilities({"box": profile, "google": {"encryption_key_env": "vance_box_encryption_key"}}, BOX)
        grant = self.manager.load(self.account)
        with patch("requests.Session.send", side_effect=AssertionError("unexpected HTTP")) as outbound:
            for candidate, args, error in (
                (grant, {"file_id": "999"}, "box-target-not-admitted"),
                (replace(grant, scopes=grant.scopes | {"root_readwrite"}), ARGS, "box-scope-missing-or-unapproved"),
                (replace(grant, scopes=grant.scopes - {"root_readonly"}), ARGS, "box-scope-missing-or-unapproved"),
                (replace(grant, expires_at=self.f.now-1), ARGS, "box-reconnect-required"),
                (replace(grant, grant_context="jwt"), ARGS, "box-connection-changed"),
            ):
                connector = p.BoxConnector(self.account, grant.subject, grant.enterprise_id, grant.revision, grant.account_epoch,
                                             lambda _: candidate, transient_output=True, clock=lambda: self.f.now)
                self.addCleanup(connector.close)
                with self.assertRaisesRegex(p.ProviderError, error):
                    connector.execute(p.FILE_GET, args, "fixture", lambda: True)
            outbound.assert_not_called()


if __name__ == "__main__":
    unittest.main()
