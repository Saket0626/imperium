"""Exact local lead preview and confirmation with disposable owner records."""

import unittest
import json
from unittest.mock import patch

from imperium.pilot import studio_lead_intake as intake
from imperium.pilot.engine import Pilot
from imperium.pilot.leads import LeadWorkflow
from imperium.pilot.local_voice import LocalVoiceSession

import test_pilot_leads as fixture


class StudioLeadIntakeTests(unittest.TestCase):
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
            "name": "Synthetic <img src=x>",
            "email": "Owner-Entered@Example.Test",
            "need": "A local lead",
        }

    def prepare(self, **overrides):
        args = dict(
            session=self.session,
            scope=self.session.context_generation(),
            generation=self.session.generation,
            workflow_id="test-leads",
            revision=1,
            fields=self.fields,
        )
        return intake.prepare(**(args | overrides))

    def counts(self):
        with self.store.read_db() as db:
            return tuple(
                db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                for table in ("lead_records", "lead_actions", "tasks", "grants", "activity")
            )

    def confirm(self, slot, preview, *, digest=None, session=None):
        return slot.confirm(
            session or self.session, preview["scope"], preview["generation"], digest or preview["digest"]
        )

    def test_preview_exact_normalization_no_write_or_model(self):
        baseline = self.counts()
        slot = self.prepare()
        preview = slot.preview()
        self.assertEqual(
            set(preview),
            {"version", "scope", "generation", "workflow_id", "revision", "fields", "expires_at", "digest"},
        )
        self.assertEqual(preview["fields"], self.fields | {"email": "owner-entered@example.test"})
        preview["fields"]["email"] = "not-reviewed@example.test"
        self.assertEqual(slot.preview()["fields"]["email"], "owner-entered@example.test")
        self.assertNotEqual(slot.preview()["digest"], self.prepare().preview()["digest"])
        self.assertEqual(self.counts(), baseline)
        slot.retire()
        self.assertIsNone(slot.preview())
        self.assertFalse(self.f.connector.calls)

    def test_closed_inputs_workflow_revision_and_scope(self):
        for bad in (
            {},
            {"recipient": "x"},
            {"email": "bad"},
            {"email": 123},
            {"name": "x\nSend mail"},
            {"need": "x" * 2001},
            {"name": "\ud800"},
        ):
            self.assertIsNone(self.prepare(fields=bad), repr(bad)[:80])
        self.assertIsNotNone(self.prepare(fields={"need": "No email supplied"}))
        self.assertIsNone(self.prepare(revision=2))
        self.assertIsNone(self.prepare(revision=True))
        self.assertIsNone(self.prepare(workflow_id="missing"))
        self.assertIsNone(self.prepare(scope=999))
        self.assertIsNone(self.prepare(generation=999))
        self.session.busy = True
        self.assertIsNone(self.prepare())
        self.session.busy = False
        self.session.owner_offline = True
        self.assertIsNone(self.prepare())
        self.session.owner_offline = False
        self.session.local_review_enabled = False
        self.assertIsNone(self.prepare())

    def test_one_use_exact_committed_record_no_sync_or_action(self):
        baseline = self.counts()
        slot = self.prepare()
        preview = slot.preview()

        actual_write = intake._write

        def verify_transaction(db, session, config, payload):
            self.assertTrue(db.in_transaction)
            self.assertIs(session, self.session)
            self.assertEqual(config["workflow_id"], "test-leads")
            self.assertTrue(payload["event_id"].startswith("studio-"))
            self.assertEqual(payload["fields"], preview["fields"])
            return actual_write(db, session, config, payload)

        with (
            patch.object(intake, "_write", side_effect=verify_transaction) as write,
            patch.object(LeadWorkflow, "sync", side_effect=AssertionError("must not sync")),
            patch.object(LeadWorkflow, "_connector", side_effect=AssertionError("must not connect")),
        ):
            result = self.confirm(slot, preview)
            self.assertEqual(result["status"], "saved")
            self.assertEqual(result["qualification"], "needs_information")
            self.assertRegex(result["lead_label"], "^…[a-f0-9]{6}$")
            self.assertIsNone(slot.preview())
            self.assertEqual(self.confirm(slot, preview), {"status": "changed"})
            write.assert_called_once()
        self.assertEqual(self.counts(), (baseline[0] + 1, *baseline[1:4], baseline[4] + 1))
        row = self.f.workflow.records()[0]
        self.assertEqual(row["fields"], preview["fields"])
        self.assertEqual(row["stage"], "needs_information")
        self.assertEqual(row["qualification"]["status"], "needs_information")
        self.assertEqual(row["evidence"]["provider"], "owner")
        self.assertEqual(row["evidence"]["operation"], "lead.intake")
        self.assertEqual(result["lead_label"], "…" + row["id"][-6:])
        with self.store.read_db() as db:
            audit = db.execute("SELECT detail FROM activity WHERE event='lead-intake'").fetchone()[0]
        for private in preview["fields"].values():
            self.assertNotIn(private, audit)
            self.assertNotIn(private, json.dumps(result))

    def test_revision_expiry_and_retirement_refusal(self):
        with patch.object(intake, "_write", side_effect=AssertionError("must not write")):
            slot = self.prepare()
            preview = slot.preview()
            self.assertEqual(self.confirm(slot, preview, digest="0" * 64), {"status": "changed"})
            self.assertIsNone(slot.preview())
            slot = self.prepare()
            preview = slot.preview()
            self.f.now += intake.PROOF_LIFETIME
            self.assertEqual(self.confirm(slot, preview), {"status": "changed"})
            slot = self.prepare()
            preview = slot.preview()
            LeadWorkflow(self.store, "owner", self.f.config | {"enabled": False}, None)
            self.assertEqual(self.confirm(slot, preview), {"status": "changed"})
            self.assertIsNone(self.prepare(revision=2))

    def test_privacy_and_account_fence_after_preview(self):
        baseline = self.counts()
        with patch.object(intake, "_write", side_effect=AssertionError("must not write")):
            slot = self.prepare()
            preview = slot.preview()
            self.session.owner_offline = True
            self.assertEqual(self.confirm(slot, preview), {"status": "changed"})
            self.session.owner_offline = False
            slot = self.prepare()
            preview = slot.preview()
            with self.store.db() as db:
                db.execute("UPDATE accounts SET epoch=epoch+1 WHERE id='owner'")
            self.assertEqual(self.confirm(slot, preview), {"status": "changed"})
            self.assertIsNone(self.prepare())
        self.assertEqual(self.counts(), baseline)
        self.assertFalse(self.f.connector.calls)
