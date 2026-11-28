"""Disposable explicit Studio-created lead correction/removal; never outbound work."""

import json
import unittest
from unittest.mock import patch

from imperium.pilot import (
    studio_lead_intake as intake,
    studio_lead_lifecycle as lifecycle,
    studio_lead_queue as queue,
)
from imperium.pilot.contracts import Evidence, ProviderError
from imperium.pilot.engine import Pilot
from imperium.pilot.leads import LeadWorkflow
from imperium.pilot.local_voice import LocalVoiceSession

import test_pilot_leads as fixture


class StudioLeadLifecycleTests(unittest.TestCase):
    def setUp(self):
        self.f = fixture.LeadWorkflowTests()
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.store = self.f.store
        self.pilot = Pilot(self.store, reasoner=None, sms_adapter=None)
        self.addCleanup(self.pilot.close)
        self.session = LocalVoiceSession(self.pilot, "owner")
        self.session.local_review_enabled = True
        self.addCleanup(self.session.close)
        self.fields = {
            "name": "Original <img src=x>",
            "email": "test-contact@example.test",
            "need": "Initial need",
        }
        slot = intake.prepare(
            self.session, self.scope(), self.session.generation, "test-leads", 1, self.fields
        )
        self.assertEqual(
            slot.confirm(self.session, self.scope(), self.session.generation, slot.preview()["digest"])[
                "status"
            ],
            "saved",
        )
        self.lead = self.f.workflow.records()[0]

    def scope(self):
        return self.session.context_generation()

    def selection(self, *, session=None, label=None, updated=None):
        session = session or self.session
        from imperium.pilot.store import utc

        return lifecycle.prepare(
            session,
            session.context_generation(),
            session.generation,
            "test-leads",
            label or "…" + self.lead["id"][-6:],
            updated or utc(self.lead["updated"]),
        )

    def review(self, slot, operation, fields=None):
        view = slot.view()
        return slot.review(self.session, view["scope"], view["generation"], view["digest"], operation, fields)

    def confirm(self, slot, view):
        return slot.confirm(self.session, view["scope"], view["generation"], view["digest"])

    def counts(self):
        with self.store.read_db() as db:
            return tuple(
                db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                for table in ("lead_records", "lead_actions", "tasks", "grants")
            )

    def test_exact_correction_preserves_id_provenance_and_no_external_work(self):
        baseline = self.counts()
        slot = self.selection()
        view = slot.view()
        self.assertEqual(view["operation"], "inspect")
        self.assertEqual(view["current_fields"], self.fields)
        self.assertNotIn(self.lead["id"], json.dumps(view))
        new = {"name": "Corrected <script>literal</script>", "email": "NEW@EXAMPLE.TEST"}
        review = self.review(slot, "correct", new)
        self.assertEqual(review["current_fields"], self.fields)
        self.assertEqual(review["proposed_fields"], new | {"email": "new@example.test"})
        self.assertNotEqual(review["digest"], view["digest"])
        self.assertEqual(self.counts(), baseline)
        self.f.now += 1
        with (
            patch.object(LeadWorkflow, "sync", side_effect=AssertionError("must not sync")),
            patch.object(LeadWorkflow, "_connector", side_effect=AssertionError("must not connect")),
        ):
            result = self.confirm(slot, review)
        self.assertEqual(
            result,
            {"status": "corrected", "lead_label": view["lead_label"], "qualification": "needs_information"},
        )
        self.assertEqual(self.confirm(slot, review), {"status": "changed"})
        self.assertEqual(self.counts(), baseline)
        actual = self.f.workflow.records()[0]
        self.assertEqual(actual["id"], self.lead["id"])
        self.assertEqual(actual["source_event"], self.lead["source_event"])
        self.assertEqual(actual["evidence"], self.lead["evidence"])
        self.assertEqual(
            actual["latest_evidence"]["data"], {"source": "local-owner-correction", "channel": "studio"}
        )
        self.assertEqual(actual["fields"], review["proposed_fields"])
        self.assertIsNone(self.selection(), "old row selection must be stale")
        with self.store.read_db() as db:
            dump = "\n".join(db.iterdump())
        self.assertNotIn(self.fields["name"], dump)
        self.assertNotIn(self.fields["need"], dump)
        self.assertNotIn(new["name"], json.dumps(result))
        self.assertFalse(self.f.connector.calls)

    def test_removal_disabled_workflow_tombstones_and_generic_audit(self):
        baseline = self.counts()
        old_slot = self.selection()
        old = self.review(old_slot, "remove")
        LeadWorkflow(self.store, "owner", self.f.config | {"enabled": False}, None)
        self.assertEqual(self.confirm(old_slot, old), {"status": "changed"})
        slot = self.selection()
        self.assertEqual(slot.view()["revision"], 2)
        review = self.review(slot, "remove")
        self.assertEqual(review["current_fields"], self.fields)
        self.assertIsNone(review["proposed_fields"])
        result = self.confirm(slot, review)
        self.assertEqual(result, {"status": "removed", "lead_label": review["lead_label"]})
        self.assertEqual(self.confirm(slot, review), {"status": "changed"})
        self.assertEqual(self.counts(), (baseline[0] - 1, *baseline[1:]))
        self.assertEqual(self.f.workflow.records(), [])
        self.assertIsNone(self.selection())
        with self.store.read_db() as db:
            self.assertTrue(lifecycle.tombstoned(db, "owner", self.lead["id"]))
            self.assertFalse(lifecycle.tombstoned(db, "another-owner", self.lead["id"]))
            audit = db.execute(
                "SELECT detail FROM activity WHERE event IN('lead-intake','studio-lead-lifecycle')"
            ).fetchall()
            self.assertEqual(len(audit), 2)
            dump = "\n".join(db.iterdump())
        self.assertFalse(any(value in dump for key, value in self.fields.items() if key != "email"))
        self.assertNotIn(self.fields["name"], json.dumps(result))
        self.assertFalse(self.f.connector.calls)

    def test_link_created_between_review_and_confirm_blocks_and_preserves_history(self):
        slot = self.selection()
        review = self.review(slot, "remove")
        task = self.f.workflow.propose_followup(
            self.lead["id"], "Synthetic subject", "Synthetic body", "linked", reply=False
        )
        before = self.store.task(task["id"])
        self.assertEqual(self.confirm(slot, review), {"status": "changed"})
        self.assertEqual(self.store.task(task["id"]), before)
        self.lead = self.f.workflow.records()[0]
        for state in ("proposed", "waiting", "uncertain", "verified", "cancelled", "failed"):
            with self.store.db() as db:
                db.execute("UPDATE tasks SET state=? WHERE id=?", (state, task["id"]))
            self.assertIsNone(self.selection(), state)
        self.assertEqual(self.f.workflow.records()[0]["fields"], self.fields)

    def test_no_legacy_record_or_invalid_target_or_stale_scope(self):
        legacy = self.f.intake(event="legacy-owner-input")
        self.lead = legacy
        self.assertIsNone(self.selection())
        self.lead = next(
            row for row in self.f.workflow.records() if row["source_event"].startswith("studio-")
        )
        self.assertIsNone(self.selection(label="…000000"))
        self.assertIsNone(self.selection(updated="2020-01-01T00:00:00+00:00"))
        slot = self.selection()
        self.assertIsNone(self.review(slot, "correct", self.fields), "no-op correction should be refused")
        slot = self.selection()
        self.assertIsNone(self.review(slot, "remove", {"name": "unexpected"}))
        slot = self.selection()
        review = self.review(slot, "remove")
        self.session.owner_offline = True
        self.assertEqual(self.confirm(slot, review), {"status": "changed"})
        self.assertIsNone(self.selection())
        self.session.owner_offline = False
        slot = self.selection()
        review = self.review(slot, "remove")
        self.f.now += lifecycle.PROOF_LIFETIME
        self.assertEqual(self.confirm(slot, review), {"status": "changed"})
        self.assertEqual(len(queue.project(self.session, self.scope(), self.session.generation)["leads"]), 2)

    def test_missing_original_audit_and_broken_historical_link_are_ineligible(self):
        with self.store.db() as db:
            audit = dict(db.execute("SELECT * FROM activity WHERE event='lead-intake'").fetchone())
            db.execute("DELETE FROM activity WHERE event='lead-intake'")
        self.assertIsNone(self.selection())
        with self.store.db() as db:
            db.execute(
                "INSERT INTO activity(account_id,event,detail,created) VALUES(?,?,?,?)",
                (audit["account_id"], audit["event"], audit["detail"], audit["created"]),
            )
        self.assertIsNotNone(self.selection())
        task = self.f.workflow.propose_followup(
            self.lead["id"], "Fixture subject", "Fixture body", "broken-history", reply=False
        )
        with self.store.db() as db:
            db.execute("DELETE FROM lead_actions WHERE task_id=?", (task["id"],))
            # Even if the stage were reset by a later local sync/correction,
            # the surviving broker action and audit must block management.
            db.execute("UPDATE lead_records SET stage='needs_information' WHERE id=?", (self.lead["id"],))
        self.lead = self.f.workflow.records()[0]
        self.assertIsNone(self.selection())
        self.assertEqual(self.store.task(task["id"])["state"], "proposed")

    def test_stale_cli_proposal_and_sync_cannot_restore_old_corrected_fields(self):
        old = self.lead
        slot = self.selection()
        review = self.review(
            slot,
            "correct",
            {"name": "Corrected", "email": "replacement@example.test", "need": "Updated need"},
        )
        self.f.now += 1
        self.assertEqual(self.confirm(slot, review)["status"], "corrected")
        before = self.counts()
        with self.assertRaisesRegex(ProviderError, "lead-record-changed"):
            self.f.workflow._propose(
                old,
                "gmail.send",
                {"to": old["fields"]["email"], "subject": "Old", "body": "Old payload"},
                "old-stale",
            )
        with patch.object(self.f.workflow, "get", return_value=old):
            with self.assertRaisesRegex(ProviderError, "lead-record-changed"):
                self.f.workflow.sync(old["id"])
        self.assertEqual(self.counts(), before)
        self.assertEqual(self.f.workflow.get(old["id"])["fields"]["email"], "replacement@example.test")

    def test_removed_event_cannot_be_reintroduced_by_legacy_intake(self):
        old = self.lead
        slot = self.selection()
        review = self.review(slot, "remove")
        self.assertEqual(self.confirm(slot, review)["status"], "removed")
        from imperium.pilot.store import utc

        before = self.counts()
        with self.assertRaisesRegex(ProviderError, "lead-record-removed"):
            self.f.workflow.intake(
                "owner",
                old["source_event"],
                old["fields"],
                Evidence(
                    "owner",
                    "lead.intake",
                    old["source_event"],
                    utc(self.f.now),
                    {"source": "local-owner-input"},
                ),
            )
        self.assertEqual(self.counts(), before)
