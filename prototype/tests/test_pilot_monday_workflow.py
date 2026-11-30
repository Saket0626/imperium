"""Monday metadata-only provider contract through a reviewed owner Studio action."""
from contextlib import contextmanager
from dataclasses import replace
import json
import unittest
from unittest.mock import patch

from cryptography.fernet import Fernet

from imperium.pilot import monday_provider as p, local_review, transient_read, studio_read_targets
from imperium.pilot.monday_connection import MondayConnectionStore
from imperium.pilot.read_providers import MONDAY
from imperium.pilot.config import configured_read_capabilities
from imperium.pilot.monday_plan import exact_arguments
from imperium.pilot.local_voice import LocalVoiceSession
from test_pilot_exact_owner_reads import NoReadyModel
import test_pilot_google_tasks_workflow as peers

from test_pilot_monday_provider import (SUBJECT, TENANT, BOARD, TOKEN, PRIVATE, STAMP, EXACT, ARGS,
    identity, board, alter, FixtureServer, LocalSession, check_calls, credentials)

class MondayWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.peer = peers.TasksWorkflowTests()
        self.peer.setUp()
        self.addCleanup(self.peer.doCleanups)
        self.f = self.peer.f
        self.store, self.account = self.f.store, self.f.account
        self.manager = MondayConnectionStore(
            self.f.path / "monday", Fernet.generate_key(),
            current_epoch=lambda owner: self.store.read_admission_epoch(p.NAMESPACE, owner),
            on_change=self.store.apply_external_read_connection_change, clock=lambda: self.f.now,
        )
        self.manager.publish(self.account, expected_revision=0, expected_epoch=self.epoch(), credentials=self.credentials())
        self.http_session = None
        self.f.pilot.monday_manager = self.manager
        self.f.pilot.monday_connector = self.connector
        self.f.pilot.monday_capabilities = dict(p.CAPABILITIES)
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
            raise AssertionError("unexpected Monday HTTP")
        return p.MondayConnector(account, grant.subject, grant.monday_account_id, grant.revision, grant.account_epoch,
                                 self.manager.load, transient_output=True, session=self.http_session,
                                 clock=lambda: self.f.now)

    @contextmanager
    def server(self, responses):
        server = FixtureServer(responses)
        self.http_session = LocalSession(server)
        try:
            yield server
            self.assertIsNone(server.error)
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
        self.assertEqual(response["timing"]["planning_path"], "monday-exact-owner-read-review", response)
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
        for value in (PRIVATE, SUBJECT, TENANT, TOKEN, '"identity_before"', '"board_response"'):
            self.assertNotIn(value, dump)
        history = json.dumps(self.store.history(self.account, for_reasoning=True))
        for value in (BOARD, PRIVATE, SUBJECT, TENANT, TOKEN):
            self.assertNotIn(value, history)
        self.assertEqual(self.f.pilot.reasoner.calls, 0)

    def test_read_review_transient_receipt_and_revoke(self):
        session = self.session()
        other_grant = self.peer.manager.load(self.account)
        chooser = studio_read_targets.project(session, p.NAMESPACE, session.context_generation(), session.generation)
        self.assertEqual(chooser["targets"][0]["commands"], [{"label": "Prepare board metadata", "text": EXACT}])
        with self.server([identity(), board(), identity()]) as http:
            action, slot = self.approve(session)
            self.assertFalse(http.calls)
            self.assertFalse(local_review.run_approved(self.f.pilot, self.account, action))
            self.assertFalse(http.calls)
            self.assertTrue(local_review.run_approved(self.f.pilot, self.account, action, transient=slot))
            record = self.store.task(action)
            self.assertEqual(record["state"], "verified", record)
            self.assertEqual(record["result"], {"provider": p.PROVIDER, "operation": p.BOARD_GET,
                "verified": True, "retrieved_at": p._utc(self.f.now), "provider_metadata_persisted": False})
            check_calls(http.calls)
            with session.lock:
                frame = slot.consume()
                self.assertTrue(slot.presentation_current())
            projection = frame["projection"]
            self.assertEqual(projection, {"metadata_retention": "transient-only",
                "board": {"name": PRIVATE, "updated_at": STAMP, "board_kind": "private", "state": "active"},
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

    def test_late_identity_and_partial_graphql_are_not_verified(self):
        for responses in ([identity(), board(), identity(account_id="999")],
                          [identity(), alter(board(), errors=[{"message":"private error"}])]):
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
                   {"monday_account_id": 222}, {"targets": [BOARD, BOARD]}, {"access_token": TOKEN+"\n"},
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
        for malformed in (EXACT + " render it", EXACT.replace(BOARD, "../board"), "Read monday.com metadata for board ID https://invalid.example"):
            self.assertIsNone(exact_arguments(malformed, p.BOARD_GET))
        profile = {"enabled": True, "expected_subject": SUBJECT, "expected_monday_account_id": TENANT, "account_context": "oauth-2.1", "metadata_retention": "transient-only",
                   "encryption_key_env": "VANCE_MONDAY_ENCRYPTION_KEY", "operations": [p.BOARD_GET]}
        self.assertEqual(configured_read_capabilities({"monday": profile}, MONDAY), p.CAPABILITIES)
        for changes in ({"metadata_retention": "durable"}, {"expected_subject": 123},
                        {"access_token": TOKEN}, {"expected_monday_account_id": None}, {"account_context": "non-expiring"}, {"encryption_key_env": "VANCE_GOOGLE_KEY"}):
            with self.assertRaises(ValueError):
                configured_read_capabilities({"monday": profile | changes}, MONDAY)
        with self.assertRaises(ValueError):
            configured_read_capabilities({"monday": profile, "google": {"encryption_key_env": "vance_monday_encryption_key"}}, MONDAY)
        grant = self.manager.load(self.account)
        with patch("requests.Session.send", side_effect=AssertionError("unexpected HTTP")) as outbound:
            for candidate, args, error in (
                (grant, {"board_id": "999"}, "monday-target-not-admitted"),
                (replace(grant, scopes=grant.scopes | {"boards:write"}), ARGS, "monday-scope-missing-or-unapproved"),
                (replace(grant, scopes=grant.scopes - {"me:read"}), ARGS, "monday-scope-missing-or-unapproved"),
                (replace(grant, expires_at=self.f.now-1), ARGS, "monday-reconnect-required"),
                (replace(grant, grant_context="non-expiring"), ARGS, "monday-connection-changed"),
            ):
                connector = p.MondayConnector(self.account, grant.subject, grant.monday_account_id, grant.revision, grant.account_epoch,
                                             lambda _: candidate, transient_output=True, clock=lambda: self.f.now)
                self.addCleanup(connector.close)
                with self.assertRaisesRegex(p.ProviderError, error):
                    connector.execute(p.BOARD_GET, args, "fixture", lambda: True)
            outbound.assert_not_called()


if __name__ == "__main__":
    unittest.main()
