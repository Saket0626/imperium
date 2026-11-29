"""Exact owner Airtable read through one-use transient Studio transport."""

from contextlib import contextmanager
import json
import unittest
from unittest.mock import patch
from cryptography.fernet import Fernet
from imperium.pilot import (
    airtable_provider as p,
    local_review,
    studio_activity,
    studio_read_targets,
    transient_read,
)
from imperium.pilot.airtable_connection import AirtableConnectionStore
from imperium.pilot.local_voice import LocalVoiceSession
from test_pilot_exact_owner_reads import NoReadyModel
import test_pilot_airtable_provider as fixture
import test_pilot_google_tasks_workflow as peers

EXACT = f'Read Airtable records for base ID "{fixture.BASE}" table ID "{fixture.TABLE}" field IDs "{",".join(fixture.FIELDS)}" limit 5'
ARGS = fixture.ARGS | {"max_results": 5}


class AirtableWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.peer = peers.TasksWorkflowTests()
        self.peer.setUp()
        self.addCleanup(self.peer.doCleanups)
        self.f = self.peer.f
        self.store, self.account = self.f.store, self.f.account
        self.manager = AirtableConnectionStore(
            self.f.path / "airtable",
            Fernet.generate_key(),
            current_epoch=lambda owner: self.store.read_admission_epoch(p.NAMESPACE, owner),
            on_change=self.store.apply_external_read_connection_change,
            clock=lambda: self.f.now,
        )
        self.manager.publish(
            self.account, expected_revision=0, expected_epoch=self.epoch(), credentials=self.credentials()
        )
        self.http_session = None
        self.f.pilot.airtable_manager = self.manager
        self.f.pilot.airtable_connector = self.connector
        self.f.pilot.airtable_capabilities = dict(p.CAPABILITIES)
        self.f.pilot.capabilities.update(p.CAPABILITIES)
        self.f.pilot.reasoner = NoReadyModel()
        self.f.pilot.daily_model_calls = 0

    def epoch(self):
        return self.store.read_admission_epoch(p.NAMESPACE, self.account)

    def credentials(self):
        return {
            "subject": fixture.SUBJECT,
            "scopes": sorted(p.SCOPES),
            "targets": [{"base_id": fixture.BASE, "table_id": fixture.TABLE, "field_ids": fixture.FIELDS}],
            "access_token": fixture.TOKEN,
            "expires_at": self.f.now + 1800,
        }

    def revoke(self):
        return self.manager.revoke(
            self.account, expected_revision=self.manager.revision(self.account), expected_epoch=self.epoch()
        )

    def connector(self, account, grant):
        if self.http_session is None:
            raise AssertionError("unexpected Airtable HTTP")
        return p.AirtableConnector(
            account,
            grant.subject,
            grant.revision,
            grant.account_epoch,
            self.manager.load,
            transient_output=True,
            session=self.http_session,
            clock=lambda: self.f.now,
            rate_gate=p.AirtableRateGate(),
        )

    @contextmanager
    def server(self, responses=None):
        server = fixture.FixtureServer(responses if responses is not None else fixture.reads())
        server.thread.start()
        self.http_session = fixture.LocalSession(server)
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

    @staticmethod
    def turn(session, text):
        return session.generate(text, *session.begin(text))

    def approve(self, session, text=EXACT):
        reply = self.turn(session, text)
        self.assertEqual(reply["timing"]["model_ms"], 0)
        self.assertEqual(reply["timing"]["planning_path"], "airtable-exact-owner-read-review", reply)
        action = reply["action_id"]
        self.assertIsNotNone(action, reply)
        review = local_review.prepare(session, action)
        self.assertEqual(review["arguments"], ARGS)
        self.assertEqual(local_review.approve(session, action, "f" * 64), "unavailable")
        self.assertEqual(local_review.approve(session, action, review["digest"]), "approved")
        slot = transient_read.capture(session, action, p.NAMESPACE, p.PROVIDER)
        self.assertIsNotNone(slot)
        self.addCleanup(slot.close)
        return action, slot

    def assert_no_source_persistence(self):
        with self.store.read_db() as db:
            dump = "\n".join(db.iterdump())
        # The user-entered ID stays as owner-authored command/action pin, not
        # in provider output. Provider literal metadata/evidence never persists.
        for value in (
            fixture.PRIVATE, fixture.TOKEN, fixture.CURSOR, fixture.SUBJECT, fixture.REC,
            '"identity_before"', '"page_response"',
        ):
            self.assertNotIn(value, dump)
        history = json.dumps(self.store.history(self.account, for_reasoning=True), ensure_ascii=False)
        for value in (fixture.PRIVATE, fixture.TOKEN, fixture.CURSOR, fixture.SUBJECT, fixture.REC,
                      fixture.BASE, fixture.TABLE, *fixture.FIELDS):
            self.assertNotIn(value, history)
        self.assertEqual(self.f.pilot.reasoner.calls, 0)


    def test_owner_review_exact_transient_audit_and_peer(self):
        session = self.session()
        peer = self.peer.manager.load(self.account)
        chooser = studio_read_targets.project(session, p.NAMESPACE, session.context_generation(), session.generation)
        self.assertEqual(chooser["targets"][0]["commands"], [{"label": "Prepare 5-record page", "text": EXACT}])
        with self.server(fixture.reads(fixture.page(offset=fixture.CURSOR))) as http:
            action, slot = self.approve(session)
            self.assertFalse(http.calls)
            self.assertFalse(local_review.run_approved(self.f.pilot, self.account, action))
            self.assertFalse(http.calls)
            self.assertTrue(local_review.run_approved(self.f.pilot, self.account, action, transient=slot))
            task = self.store.task(action)
            self.assertEqual(task["state"], "verified", task)
            self.assertEqual(task["result"], {"provider": p.PROVIDER, "operation": p.RECORDS_LIST,
                "verified": True, "retrieved_at": p._utc(self.f.now), "provider_metadata_persisted": False})
            self.assertEqual([x["path"] for x in http.calls], [fixture.IDENTITY_PATH, fixture.PATH, fixture.IDENTITY_PATH])
            self.assertEqual(http.calls[1]["params"], {"fields[]":fixture.FIELDS,"returnFieldsByFieldId":["true"],"pageSize":["5"]})
            with session.lock:
                frame = slot.consume()
                self.assertTrue(slot.presentation_current())
            projection = frame["projection"]
            self.assertEqual(projection["column_count"], 4)
            cells = projection["page"]["rows"][0]
            self.assertEqual([cell["kind"] for cell in cells], ["text", "number", "not-returned", "boolean"])
            self.assertEqual([cell["value"] for cell in cells], [fixture.PRIVATE, "9007199254740999", None, False])
            self.assertTrue(projection["page"]["more_available"])
            self.assertIsNone(slot.consume())
            self.assertIsNone(local_review.status(session, action)["receipt"])
            self.assertEqual(studio_activity.detail(session, action, session.context_generation())["result"], task["result"])
            self.assert_no_source_persistence()
        self.assertEqual(self.revoke(), 2)
        self.assertIsNone(self.manager.load(self.account))
        self.assertEqual(self.peer.manager.load(self.account), peer)
        self.assertIsNone(self.store.task(action)["result"])

    def test_revoke_before_dispatch_no_http(self):
        session = self.session()
        action, slot = self.approve(session)
        self.assertEqual(self.revoke(), 2)
        with patch("requests.Session.send", side_effect=AssertionError("unexpected HTTP")) as outbound:
            local_review.run_approved(self.f.pilot,self.account,action,transient=slot)
            outbound.assert_not_called()
        self.assertIsNone(slot.consume())
        self.assertNotEqual(self.store.task(action)["state"], "verified")
        self.assert_no_source_persistence()

    def test_wrong_literal_sms_and_company_never_read(self):
        self.assertEqual(self.f.ingest(EXACT), "accepted")
        self.f.drain()
        self.assertTrue(any("local VANCE Studio" in row["body"] for row in self.f.sent))
        session = self.session()
        with patch("requests.Session.send", side_effect=AssertionError("unexpected HTTP")) as outbound:
            reply = self.turn(session, EXACT.replace(fixture.FIELDS[0], fixture.OTHER))
            self.assertIsNone(reply.get("action_id"), reply)
            self.turn(session, "Company on habitat")
            reply = self.turn(session, EXACT)
            self.assertIsNone(reply.get("action_id"), reply)
            outbound.assert_not_called()
        self.assert_no_source_persistence()
