"""MicrosoftLists metadata-only provider contract through a reviewed owner Studio action."""

from contextlib import contextmanager
import json
import unittest
from unittest.mock import patch

from cryptography.fernet import Fernet

from imperium.pilot import microsoft_lists_provider as p, local_review, transient_read, studio_read_targets
from imperium.pilot.microsoft_lists_connection import MicrosoftListsConnectionStore
from imperium.pilot.read_providers import LISTS
from imperium.pilot.config import configured_read_capabilities
from imperium.pilot.local_voice import LocalVoiceSession
from test_pilot_exact_owner_reads import NoReadyModel
import test_pilot_google_tasks_workflow as peers

from test_pilot_microsoft_lists_provider import (
    SUBJECT,
    TENANT,
    COLLECTION,
    WEB,
    SITE,
    LIST,
    UNIQUE,
    ITEM,
    ITEM_TITLE,
    CREATED,
    MODIFIED,
    CLIENT,
    APP,
    TOKEN,
    PRIVATE,
    SITE_URL,
    EXACT,
    ITEM_EXACT,
    ITEM_ARGS,
    ARGS,
    sequence,
    FixtureServer,
    LocalSession,
    check_calls,
    credentials,
)


class MicrosoftListsWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.peer = peers.TasksWorkflowTests()
        self.peer.setUp()
        self.addCleanup(self.peer.doCleanups)
        self.f = self.peer.f
        self.store, self.account = self.f.store, self.f.account
        self.manager = MicrosoftListsConnectionStore(
            self.f.path / "microsoft_lists",
            Fernet.generate_key(),
            current_epoch=lambda owner: self.store.read_admission_epoch(p.NAMESPACE, owner),
            on_change=self.store.apply_external_read_connection_change,
            clock=lambda: self.f.now,
        )
        self.manager.publish(
            self.account, expected_revision=0, expected_epoch=self.epoch(), credentials=self.credentials()
        )
        self.http_session = None
        self.f.pilot.microsoft_lists_manager = self.manager
        self.f.pilot.microsoft_lists_connector = self.connector
        self.f.pilot.microsoft_lists_capabilities = dict(p.CAPABILITIES)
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
            raise AssertionError("unexpected Analytics HTTP")
        return p.MicrosoftListsConnector(
            account,
            grant.subject,
            grant.tenant_id,
            grant.site_id,
            grant.list_id,
            grant.client_id,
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
        self.assertEqual(
            response["timing"]["planning_path"], "microsoft-lists-exact-owner-read-review", response
        )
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
            TENANT,
            COLLECTION,
            WEB,
            SITE,
            UNIQUE,
            ITEM_TITLE,
            CREATED,
            MODIFIED,
            CLIENT,
            APP,
            TOKEN,
            SITE_URL,
            '"identity_before"',
            '"list_before"',
        ):
            self.assertNotIn(value, dump)
        history = json.dumps(self.store.history(self.account, for_reasoning=True))
        for value in (LIST, ITEM_TITLE, PRIVATE, SUBJECT, TENANT, SITE, UNIQUE, CLIENT, APP, TOKEN, SITE_URL):
            self.assertNotIn(value, history)
        self.assertNotIn(f'item ID "{ITEM}"', history)
        self.assertEqual(self.f.pilot.reasoner.calls, 0)

    def test_both_exact_reviewed_operations_and_peer_revoke(self):
        session = self.session()
        peer = self.peer.manager.load(self.account)
        chooser = studio_read_targets.project(
            session, p.NAMESPACE, session.context_generation(), session.generation
        )
        self.assertEqual(
            chooser["targets"][0]["commands"],
            [
                {"label": "Prepare list metadata", "text": EXACT},
                {"label": "Prepare saved item 1 title", "text": ITEM_EXACT},
            ],
        )
        for op, args, exact in ((p.LIST_GET, ARGS, EXACT), (p.ITEM_GET, ITEM_ARGS, ITEM_EXACT)):
            with self.server(sequence(op == p.ITEM_GET)) as http:
                action, slot = self.approve(session, exact, args)
                self.assertFalse(http.calls)
                self.assertFalse(local_review.run_approved(self.f.pilot, self.account, action))
                self.assertFalse(http.calls)
                self.assertTrue(local_review.run_approved(self.f.pilot, self.account, action, transient=slot))
                self.assertEqual(self.store.task(action)["state"], "verified")
                check_calls(http.calls, op == p.ITEM_GET)
                with session.lock:
                    frame = slot.consume()
                    self.assertTrue(slot.presentation_current())
                self.assertEqual(
                    frame["projection"],
                    {
                        "metadata_retention": "transient-only",
                        "list": {"title": PRIVATE, "created_at": CREATED, "modified_at": MODIFIED},
                        "item": {"title": ITEM_TITLE, "created_at": CREATED, "modified_at": MODIFIED}
                        if op == p.ITEM_GET
                        else None,
                        "ownership_verified": False,
                        "group_membership_verified": False,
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
        action, slot = self.approve(session, ITEM_EXACT, ITEM_ARGS)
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
            "tenant_id": TENANT,
            "expected_site_id": SITE,
            "expected_list_id": LIST,
            "client_id": CLIENT,
            "account_context": "work-school-delegated",
            "metadata_retention": "transient-only",
            "encryption_key_env": "VANCE_MICROSOFT_LISTS_ENCRYPTION_KEY",
            "operations": list(p.CAPABILITIES),
        }
        self.assertEqual(configured_read_capabilities({"microsoft_lists": profile}, LISTS), p.CAPABILITIES)
        for changes in (
            {"metadata_retention": "durable"},
            {"expected_subject": 123},
            {"expected_site_id": "wrong"},
            {"expected_list_id": "wrong"},
            {"access_token": TOKEN},
            {"account_context": "oauth"},
            {"encryption_key_env": "VANCE_GOOGLE_KEY"},
        ):
            with self.assertRaises(ValueError):
                configured_read_capabilities({"microsoft_lists": profile | changes}, LISTS)
        for peer in (
            {"encryption_key_env": "vance_microsoft_lists_encryption_key"},
            {"client_id": CLIENT.upper()},
        ):
            with self.assertRaises(ValueError):
                configured_read_capabilities({"microsoft_lists": profile, "microsoft_planner": peer}, LISTS)
