"""Disposable normal owner lead-inspection contract, never provider execution."""

from pathlib import Path
from tempfile import TemporaryDirectory
import json
import threading
import time
import unittest
from unittest.mock import patch

from imperium.pilot import studio_lead_queue as queue
from imperium.pilot.contracts import Evidence
from imperium.pilot.engine import Pilot
from imperium.pilot.leads import LeadWorkflow
from imperium.pilot.local_voice import BrowserVoiceLab, LocalVoiceSession
from imperium.pilot.studio_owner import build_owner_pilot
from websockets.sync.server import serve
from websockets.sync.client import connect
from imperium.pilot.store import Store, encode, utc
import test_pilot_leads as fixture


class StudioLeadQueueTests(unittest.TestCase):
    def setUp(self):
        f = fixture.LeadWorkflowTests()
        f.setUp()
        self.addCleanup(f.doCleanups)
        self.f = f
        self.store = f.store
        self.pilot = Pilot(self.store, reasoner=None, sms_adapter=None)
        self.addCleanup(self.pilot.close)
        self.session = LocalVoiceSession(self.pilot, "owner")
        self.addCleanup(self.session.close)

    def snapshot(self):
        return queue.project(self.session, self.session.context_generation(), self.session.generation)

    def test_owner_only_fields_latest_action_and_config_revision_read_only(self):
        lead = self.f.intake(
            fields={
                "name": "PRIVATE NAME",
                "email": "test-contact@example.test",
                "company": "PRIVATE COMPANY",
                "need": "PRIVATE NEED",
                "service": "design",
                "estimated_value": "1500",
                "currency": "USD",
            }
        )
        action = self.f.followup(lead)
        self.store.grant("owner", "gmail.read", {"message_id": "PRIVATE-GMAIL-ID"}, self.f.now + 600)
        self.f.workflow.intake(
            "gmail",
            "PRIVATE-GMAIL-ID",
            {"email": "private-gmail@example.test", "need": "PRIVATE IMPORT"},
            Evidence("google", "gmail.read", "PRIVATE-GMAIL-ID", utc(self.f.now), {"coverage": "complete"}),
        )
        before = self.store.task(action["id"])
        with (
            patch.object(LeadWorkflow, "sync", side_effect=AssertionError("must not reconcile")),
            patch.object(LeadWorkflow, "_connector", side_effect=AssertionError("must not access provider")),
        ):
            page = self.snapshot()
        self.assertEqual(page["version"], queue.VERSION)
        self.assertEqual(
            page["workflows"],
            [{"workflow_id": "test-leads", "revision": 1, "state": "enabled", "owner_intake_enabled": True}],
        )
        self.assertEqual(len(page["leads"]), 1)
        row = page["leads"][0]
        self.assertEqual(row["lead_label"], "…" + lead["id"][-6:])
        self.assertEqual(row["saved_qualification"], "qualified")
        self.assertEqual(row["saved_stage"], "followup_proposed")
        self.assertEqual(
            row["linked_action"],
            {
                "kind": "followup",
                "task_label": "…" + action["id"][-6:],
                "state": "proposed",
                "phase": "ready",
                "original_due_at": utc(self.f.now),
                "current_workflow_revision": True,
            },
        )
        encoded = json.dumps(page)
        for forbidden in (
            "PRIVATE NAME",
            "PRIVATE COMPANY",
            "PRIVATE NEED",
            "private-gmail@example.test",
            "test-contact@example.test",
            "PRIVATE IMPORT",
            "PRIVATE-GMAIL-ID",
            "1500",
            "Approved test body",
            "Test follow-up",
            lead["id"],
            action["id"],
        ):
            self.assertNotIn(forbidden, encoded)
        self.assertEqual(self.store.task(action["id"]), before)
        self.assertFalse(self.f.connector.calls)
        # Disabling a configuration changes authority, but its old owner
        # records stay inspectable and saved qualification/stage stay labelled.
        LeadWorkflow(self.store, "owner", {**self.f.config, "enabled": False}, None)
        changed = self.snapshot()
        self.assertEqual(changed["workflows"][0]["state"], "disabled")
        self.assertFalse(changed["workflows"][0]["owner_intake_enabled"])
        self.assertFalse(changed["leads"][0]["linked_action"]["current_workflow_revision"])
        self.assertEqual(self.store.task(action["id"]), before)

    def test_bounded_coverage_corrupt_record_action_and_empty_snapshot(self):
        self.assertEqual(self.snapshot()["leads"], [])
        for index in range(queue.MAX_LEADS + 2):
            self.f.intake(event=f"local-{index:02}")
        for index in range(queue.MAX_WORKFLOWS + 2):
            LeadWorkflow(
                self.store,
                "owner",
                {"workflow_id": f"z-workflow-{index:02}", "allowed_sources": ["owner"]},
                None,
            )
        page = self.snapshot()
        self.assertEqual(len(page["workflows"]), queue.MAX_WORKFLOWS)
        self.assertEqual(len(page["leads"]), queue.MAX_LEADS)
        self.assertTrue(page["coverage"]["more_workflows"])
        self.assertTrue(page["coverage"]["more_leads"])
        with self.store.db() as db:
            row = db.execute(
                "SELECT id FROM lead_records WHERE source='owner' ORDER BY updated DESC,id DESC LIMIT 1"
            ).fetchone()
            db.execute("UPDATE lead_records SET stage='invented' WHERE id=?", (row[0],))
        page = self.snapshot()
        self.assertEqual(page["coverage"]["omitted_leads"], 1)
        self.assertEqual(len(page["leads"]), queue.MAX_LEADS - 1)
        lead = self.f.intake(event="latest")
        self.f.now += 1
        action = self.f.followup(lead, request="malformed-action")
        with self.store.db() as db:
            db.execute(
                "UPDATE lead_actions SET action=? WHERE task_id=?",
                (encode({"name": "gmail.send", "arguments": {"to": "wrong@example.test"}}), action["id"]),
            )
        row = next(item for item in self.snapshot()["leads"] if item["lead_label"] == "…" + lead["id"][-6:])
        self.assertEqual(row["linked_action"], {"state": "unavailable"})

    def test_stale_busy_private_mute_offline_carrier_and_account_fences(self):
        self.f.intake()
        current = self.snapshot()
        self.assertTrue(current["leads"])
        self.assertIsNone(queue.project(self.session, 99, self.session.generation))
        self.assertIsNone(queue.project(self.session, self.session.context_generation(), 99))
        self.session.busy = True
        self.assertIsNone(self.snapshot())
        self.session.busy = False
        self.session.listening_context = 0
        self.assertIsNone(self.snapshot())
        self.session.listening_context = None
        self.session.owner_offline = True
        try:
            self.assertIsNone(self.snapshot())
        finally:
            self.session.owner_offline = False
        self.session._carrier_live = lambda: True
        try:
            self.assertIsNone(self.snapshot())
        finally:
            self.session._carrier_live = None
        text = "Company on habitat"
        answer = self.session.generate(text, *self.session.begin(text))
        self.assertTrue(self.session.acknowledge(answer["generation"], len(answer["text"]), complete=True))
        self.assertIsNone(self.snapshot())
        text = "Company off"
        answer = self.session.generate(text, *self.session.begin(text))
        self.assertTrue(self.session.acknowledge(answer["generation"], len(answer["text"]), complete=True))
        self.assertTrue(self.snapshot()["leads"])
        self.session.close()
        self.assertIsNone(self.snapshot())

    def test_actual_peer_tombstones_and_final_epoch_recheck(self):
        lead = self.f.intake(event="owner-exact")
        action = self.f.followup(lead)
        self.store.register("peer", "+13125550104", "+13125550105", "AC" + "c" * 32, "America/Chicago")
        self.store.set_provisioned("peer", verified=True)
        self.store.receive("peer", "link", self.store.begin_link("peer"))
        peer = LeadWorkflow(self.store, "peer", {"workflow_id": "PEER-WORKFLOW"}, None)
        peer.intake(
            "owner",
            "peer-event",
            {"name": "PEER-SECRET"},
            Evidence("owner", "lead.intake", "peer-event", utc(self.f.now), {}),
        )
        self.assertNotIn("PEER", json.dumps(self.snapshot()))
        with self.store.db() as db:
            db.execute(
                "INSERT INTO privacy_jobs VALUES(?,?,?,?,?,?)",
                ("fixture-job", "owner", "fixture-scope", "complete", self.f.now, "{}"),
            )
            db.execute(
                "INSERT INTO privacy_items VALUES(?,?,?,?)", ("fixture-job", "owner", action["id"], "action")
            )
        self.assertIsNone(self.snapshot()["leads"][0]["linked_action"])
        with self.store.db() as db:
            db.execute(
                "INSERT INTO privacy_items VALUES(?,?,?,?)", ("fixture-job", "owner", "owner-exact", "source")
            )
        retired = self.snapshot()
        self.assertEqual(retired["leads"], [])
        self.assertEqual(retired["coverage"]["lead_candidates"], 0)
        self.assertEqual(retired["coverage"]["omitted_leads"], 0)
        live = self.f.intake(event="owner-race")
        self.assertTrue(live)
        original = queue._lead

        def change_epoch(db, session, row, workflows, now, actions_available):
            value = original(db, session, row, workflows, now, actions_available)
            with self.store.db() as writer:
                writer.execute("UPDATE accounts SET epoch=epoch+1 WHERE id='owner'")
            return value

        with patch.object(queue, "_lead", side_effect=change_epoch):
            self.assertIsNone(self.snapshot())

    def test_authenticated_websocket_exact_scope_generation_and_no_work(self):
        store = Store(self.f.path.with_suffix(".sqlite3"), clock=lambda: self.f.now)
        store.register("owner", "+13125550101", "+13125550102", "AC" + "a" * 32, "America/Chicago")
        store.set_provisioned("owner", verified=True)
        store.receive("owner", "link", store.begin_link("owner"))
        workflow = LeadWorkflow(store, "owner", self.f.config, None)
        lead = workflow.intake(
            "owner",
            "wire-owner",
            {"email": "test-contact@example.test", "need": "Fixture", "service": "design"},
            Evidence("owner", "lead.intake", "wire-owner", utc(self.f.now), {}),
        )
        action = workflow.propose_followup(
            lead["id"], "Fixture", "Fixture body", "wire-followup", reply=False
        )
        initial = store.task(action["id"])
        pilot = build_owner_pilot(
            {"state_directory": str(self.f.path.parent)},
            store,
            None,
            "owner",
            daily_model_calls=20,
            allow_local_only=True,
        )
        lab = BrowserVoiceLab(pilot, "owner", port=0, local_reviews=True)
        try:
            with serve(lab.handle, "127.0.0.1", 0, process_request=lab.request, close_timeout=0.2) as server:
                lab.port = server.socket.getsockname()[1]
                lab.origin = f"http://127.0.0.1:{lab.port}"
                thread = threading.Thread(target=server.serve_forever, daemon=True)
                thread.start()
                try:
                    with connect(f"ws://127.0.0.1:{lab.port}/session", origin=lab.origin, proxy=None) as wire:

                        def send(**value):
                            wire.send(json.dumps(value))

                        def get(kind):
                            deadline = time.monotonic() + 8
                            while time.monotonic() < deadline:
                                frame = json.loads(wire.recv(timeout=3))
                                if frame["type"] == kind:
                                    return frame
                            self.fail(f"missing {kind}")

                        send(token=lab.token, studio_protocol="vance-studio-v1")
                        ready = get("ready")
                        self.assertTrue(ready["studio"]["lead_queue_available"])
                        scope = ready["studio"]["scope"]
                        send(
                            type="studio-lead-queue",
                            request="1" * 24,
                            scope=scope,
                            generation=0,
                            unexpected=True,
                        )
                        send(type="studio-lead-queue", request="2" * 24, scope=scope, generation=0)
                        frame = get("studio-lead-queue")
                        self.assertEqual(frame["request"], "2" * 24)
                        self.assertEqual(frame["page"]["leads"][0]["lead_label"], "…" + lead["id"][-6:])
                        self.assertNotIn(lead["id"], json.dumps(frame))
                        send(type="studio-lead-queue", request="3" * 24, scope=scope, generation=1)
                        self.assertIsNone(get("studio-lead-queue")["page"])
                        send(type="studio-lead-queue", request="4" * 24, scope=scope + 1, generation=0)
                        self.assertIsNone(get("studio-lead-queue")["page"])
                        send(type="text", text="Company on habitat", request="5" * 24)
                        turn = get("turn")
                        reply = get("reply")
                        private_scope = reply["company"]["scope"]
                        send(
                            type="studio-lead-queue",
                            request="6" * 24,
                            scope=private_scope,
                            generation=turn["generation"],
                        )
                        self.assertIsNone(get("studio-lead-queue")["page"])
                        send(type="studio-state")
                        self.assertFalse(get("studio-state")["studio"]["lead_queue_available"])
                finally:
                    lab.idle.wait(5)
                    if lab.local_review_worker:
                        lab.local_review_worker.join(5)
                    server.shutdown()
                    thread.join(3)
        finally:
            pilot.close()
        self.assertEqual(store.task(action["id"]), initial)
        self.assertFalse(self.f.connector.calls)

    def test_no_schema_or_cross_account_lead_exposure(self):
        # A fresh owner database has no workflow tables; projection must not
        # initialize them. Another account's records are never loaded.
        with TemporaryDirectory() as directory:
            store = Store(Path(directory) / "fresh.sqlite3")
            store.register("owner2", "+13125550103", "+13125550104", "AC" + "b" * 32, "America/Chicago")
            store.set_provisioned("owner2", verified=True)
            store.receive("owner2", "link", store.begin_link("owner2"))
            pilot = Pilot(store, reasoner=None, sms_adapter=None)
            session = LocalVoiceSession(pilot, "owner2")
            try:
                page = queue.project(session, session.context_generation(), session.generation)
                self.assertEqual(page["workflows"], [])
                self.assertEqual(page["leads"], [])
                with store.read_db() as db:
                    self.assertIsNone(
                        db.execute("SELECT 1 FROM sqlite_master WHERE name='lead_workflows'").fetchone()
                    )
            finally:
                session.close()
                pilot.close()


if __name__ == "__main__":
    unittest.main()
