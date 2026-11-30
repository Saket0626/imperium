"""Smartsheet metadata-only provider contract through a reviewed owner Studio action."""

from contextlib import contextmanager
import json
import unittest
from unittest.mock import patch

from cryptography.fernet import Fernet

from imperium.pilot import smartsheet_provider as p, local_review, transient_read, studio_read_targets
from imperium.pilot.smartsheet_connection import SmartsheetConnectionStore
from imperium.pilot.read_providers import SMARTSHEET
from imperium.pilot.config import configured_read_capabilities
from imperium.pilot.local_voice import LocalVoiceSession
from test_pilot_exact_owner_reads import NoReadyModel
import test_pilot_google_tasks_workflow as peers

from test_pilot_smartsheet_provider import (
    SUBJECT,
    SMART_ACCOUNT,
    CLIENT,
    HOST,
    META,
    ROW,
    COLUMN,
    LINK,
    SHEET,
    TOKEN,
    PRIVATE,
    EMAIL,
    EXACT,
    ARGS,
    sequence,
    FixtureServer,
    LocalSession,
    check_calls,
    credentials,
)


class SmartsheetWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.peer = peers.TasksWorkflowTests()
        self.peer.setUp()
        self.addCleanup(self.peer.doCleanups)
        self.f = self.peer.f
        self.store, self.account = self.f.store, self.f.account
        self.manager = SmartsheetConnectionStore(
            self.f.path / "smartsheet",
            Fernet.generate_key(),
            current_epoch=lambda owner: self.store.read_admission_epoch(p.NAMESPACE, owner),
            on_change=self.store.apply_external_read_connection_change,
            clock=lambda: self.f.now,
        )
        self.manager.publish(
            self.account, expected_revision=0, expected_epoch=self.epoch(), credentials=self.credentials()
        )
        self.http_session = None
        self.f.pilot.smartsheet_manager = self.manager
        self.f.pilot.smartsheet_connector = self.connector
        self.f.pilot.smartsheet_capabilities = dict(p.CAPABILITIES)
        self.f.pilot.capabilities.update(p.CAPABILITIES)
        self.f.pilot.reasoner = NoReadyModel()
        self.f.pilot.daily_model_calls = 0

    def credentials(self):
        return credentials(self.f.now)

    def epoch(self):
        return self.store.read_admission_epoch(p.NAMESPACE, self.account)

    def revoke(self):
        return self.manager.revoke(
            self.account, expected_revision=self.manager.revision(self.account), expected_epoch=self.epoch()
        )

    def connector(self, account, grant):
        if self.http_session is None:
            raise AssertionError("unexpected Smartsheet HTTP")
        return p.SmartsheetConnector(
            account,
            grant.subject,
            grant.smartsheet_account_id,
            grant.client_id,
            grant.api_host,
            grant.sheet_id,
            grant.row_id,
            grant.column_id,
            grant.revision,
            grant.account_epoch,
            self.manager.load,
            transient_output=True,
            session=self.http_session,
            clock=lambda: self.f.now,
        )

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

    def approve(self, session, exact=EXACT, args=ARGS):
        response = session.generate(exact, *session.begin(exact))
        self.assertEqual(response["timing"]["model_ms"], 0)
        self.assertEqual(response["timing"]["planning_path"], "smartsheet-exact-owner-read-review", response)
        action = response["action_id"]
        review = local_review.prepare(session, action)
        self.assertEqual(review["arguments"], args)
        self.assertEqual(local_review.approve(session, action, "f" * 64), "unavailable")
        self.assertEqual(local_review.approve(session, action, review["digest"]), "approved")
        slot = transient_read.capture(session, action, p.NAMESPACE, p.PROVIDER)
        self.assertIsNotNone(slot)
        self.addCleanup(slot.close)
        return action, slot

    def no_private_persistence(self):
        with self.store.read_db() as db:
            dump = "\n".join(db.iterdump())
        for value in (
            PRIVATE,
            SUBJECT,
            SMART_ACCOUNT,
            CLIENT,
            TOKEN,
            EMAIL,
            LINK,
            META["sheet_title"],
            META["column_title"],
            '"identity_before"',
            '"cell_before"',
        ):
            self.assertNotIn(value, dump)
        history = json.dumps(self.store.history(self.account, for_reasoning=True))
        for value in (SHEET, ROW, COLUMN, PRIVATE, SUBJECT, SMART_ACCOUNT, CLIENT, TOKEN, EMAIL, LINK):
            self.assertNotIn(value, history)
        self.assertEqual(self.f.pilot.reasoner.calls, 0)

    def test_review_and_transient_both_operations(self):
        session = self.session()
        peer = self.peer.manager.load(self.account)
        chooser = studio_read_targets.project(
            session, p.NAMESPACE, session.context_generation(), session.generation
        )
        self.assertEqual(
            chooser["targets"][0]["commands"], [{"label": "Prepare selected cell", "text": EXACT}]
        )
        with self.server(sequence()) as http:
            action, slot = self.approve(session, EXACT, ARGS)
            self.assertFalse(http.calls)
            self.assertFalse(local_review.run_approved(self.f.pilot, self.account, action))
            self.assertFalse(http.calls)
            self.assertTrue(local_review.run_approved(self.f.pilot, self.account, action, transient=slot))
            self.assertEqual(self.store.task(action)["state"], "verified", self.store.task(action))
            check_calls(http.calls)
            with session.lock:
                frame = slot.consume()
                self.assertTrue(slot.presentation_current())
            self.assertEqual(
                frame["projection"],
                {
                    "metadata_retention": "transient-only",
                    "cell": META,
                    "formula_evaluated": False,
                },
            )
            self.assertIsNone(slot.consume())
            self.no_private_persistence()
        self.assertEqual(self.revoke(), 2)
        self.assertIsNone(self.manager.load(self.account))
        self.assertEqual(self.manager._row(self.account)[2:], ("revoked", None))
        self.assertEqual(self.peer.manager.load(self.account), peer)
        self.assertIsNone(self.store.task(action)["result"])

    def test_revoke_before_dispatch(self):
        session = self.session()
        action, slot = self.approve(session, EXACT, ARGS)
        self.assertEqual(self.revoke(), 2)
        with patch("requests.Session.send", side_effect=AssertionError("unexpected HTTP")) as outbound:
            local_review.run_approved(self.f.pilot, self.account, action, transient=slot)
            outbound.assert_not_called()
        self.assertIsNone(slot.consume())
        self.assertNotEqual(self.store.task(action)["state"], "verified")
        self.no_private_persistence()

    def test_config_independent(self):
        profile = {
            "enabled": True,
            "expected_subject": SUBJECT,
            "expected_smartsheet_account_id": SMART_ACCOUNT,
            "client_id": CLIENT,
            "api_host": HOST,
            "expected_sheet_id": SHEET,
            "expected_row_id": ROW,
            "expected_column_id": COLUMN,
            "existing_business_enterprise_entitlement": True,
            "account_context": "expiring-owner-oauth",
            "metadata_retention": "transient-only",
            "encryption_key_env": "VANCE_SMARTSHEET_ENCRYPTION_KEY",
            "operations": list(p.CAPABILITIES),
        }
        self.assertEqual(configured_read_capabilities({"smartsheet": profile}, SMARTSHEET), p.CAPABILITIES)
        for changes in (
            {"metadata_retention": "durable"},
            {"expected_subject": 123},
            {"expected_column_id": "wrong"},
            {"access_token": TOKEN},
            {"account_context": "oauth"},
            {"existing_business_enterprise_entitlement": False},
            {"encryption_key_env": "VANCE_GOOGLE_KEY"},
        ):
            with self.assertRaises(ValueError):
                configured_read_capabilities({"smartsheet": profile | changes}, SMARTSHEET)
        with self.assertRaises(ValueError):
            configured_read_capabilities(
                {
                    "smartsheet": profile,
                    "google": {"encryption_key_env": "vance_smartsheet_encryption_key"},
                },
                SMARTSHEET,
            )
