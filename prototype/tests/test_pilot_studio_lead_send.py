"""Exact selected owner lead to separately authorized Gmail fixture."""

import unittest
from copy import deepcopy
from unittest.mock import patch
from imperium.pilot import (
    studio_lead_intake as intake,
    studio_lead_followup as drafts,
    studio_lead_send as send,
    local_review,
)
from imperium.pilot.local_voice import LocalVoiceSession
from imperium.pilot.leads import LeadWorkflow
from imperium.pilot.store import utc
from test_pilot_local_review import LocalReviewTests


class LeadSendTests(unittest.TestCase):
    def setUp(self):
        f = LocalReviewTests()
        f.setUp()
        self.addCleanup(f.doCleanups)
        self.f = f
        self.store = f.store
        self.pilot = f.pilot
        f.session.close()
        self.session = f.session = LocalVoiceSession(
            self.pilot, "owner", browser_live=lambda: True, studio_origin=True
        )
        self.session.local_review_enabled = True
        self.addCleanup(self.session.close)
        self.config = {
            "workflow_id": "test-leads",
            "allowed_sources": ["owner"],
            "allowed_recipients": ["test-contact@example.test"],
            "allowed_calendars": [],
            "required_fields": ["email", "need"],
            "service_categories": [],
        }
        self.workflow = LeadWorkflow(self.store, "owner", self.config, None)
        with self.store.read_db() as db:
            revision = db.execute("SELECT revision FROM lead_workflows WHERE account_id='owner'").fetchone()[
                0
            ]
        slot = intake.prepare(
            self.session,
            *self.binding(),
            "test-leads",
            revision,
            {"email": "test-contact@example.test", "need": "Synthetic quote"},
        )
        self.assertIsNotNone(slot)
        self.assertEqual(
            slot.confirm(self.session, *self.binding(), slot.preview()["digest"])["status"], "saved"
        )
        self.lead = self.workflow.records()[0]
        self.payload = {
            "to": "test-contact@example.test",
            "subject": "Reviewed offer",
            "body": "Hello.\n\nLiteral <b>quote</b> only.",
        }

    def binding(self):
        return self.session.context_generation(), self.session.generation

    def selection(self):
        return drafts.prepare(
            self.session, *self.binding(), "test-leads", "…" + self.lead["id"][-6:], utc(self.lead["updated"])
        )

    def issue(self):
        slot = self.selection()
        self.assertIsNotNone(slot)
        preview = slot.compose(
            self.session,
            *self.binding(),
            slot.view()["digest"],
            self.payload["subject"],
            self.payload["body"],
        )
        intent = send.issue(slot, self.session, *self.binding(), preview["digest"])
        self.assertIsNotNone(intent)
        self.assertIsNone(send.issue(slot, self.session, *self.binding(), preview["digest"]))
        return intent

    def generate(self, intent):
        self.session._lead_send_intent = intent
        text = intent["text"]
        with patch.object(
            self.f.model, "respond", side_effect=AssertionError("model must not see lead payload")
        ):
            return self.session.generate(text, *self.session.begin(text, browser_request="d" * 24))

    def proposal(self):
        result = self.generate(self.issue())
        a = result["action_id"]
        self.assertIsNotNone(a, result)
        review = local_review.prepare(self.session, a)
        self.assertIsNotNone(review)
        self.assertEqual(review["arguments"], self.payload)
        return a, review

    def test_exact_separate_review_and_verified_provider_receipt(self):
        self.store.grant("owner", "gmail.send", {"to": self.payload["to"]}, self.f.now + 900)
        a, p = self.proposal()
        self.assertEqual(self.store.task(a)["state"], "proposed")
        self.assertFalse(self.store.approve("owner", a))
        self.assertFalse(self.pilot.run_once())
        self.assertEqual(self.f.http.send_count, 0)
        self.assertIsNone(self.selection())
        self.assertEqual(local_review.approve(self.session, a, p["digest"]), "approved")
        self.assertTrue(local_review.run_approved(self.pilot, "owner", a))
        self.assertEqual(self.store.task(a)["state"], "verified")
        self.assertEqual(self.f.http.send_count, 1)
        mail = self.f.http.parsed("sent1")
        self.assertEqual(str(mail["To"]), self.payload["to"])
        self.assertEqual(str(mail["Subject"]), self.payload["subject"])
        self.assertEqual(mail.get_body().get_content().replace("\r\n", "\n").strip(), self.payload["body"])
        self.assertFalse(local_review.run_approved(self.pilot, "owner", a))
        self.f.assert_no_carrier()
        with self.store.read_db() as db:
            rows = db.execute("SELECT * FROM lead_actions WHERE lead_id=?", (self.lead["id"],)).fetchall()
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["task_id"], a)

    def test_grant_change_before_approval_blocks(self):
        a, p = self.proposal()
        self.f.tokens.revoke("owner")
        self.assertEqual(local_review.approve(self.session, a, p["digest"]), "unavailable")
        self.assertEqual(self.f.http.calls, [])
        self.assertFalse(local_review.run_approved(self.pilot, "owner", a))

    def test_source_changed_before_proposal_no_link(self):
        intent = self.issue()
        with self.store.db() as db:
            db.execute("UPDATE lead_records SET updated=updated+1 WHERE id=?", (self.lead["id"],))
        self.assertIsNone(self.generate(intent)["action_id"])
        with self.store.read_db() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM lead_actions").fetchone()[0], 0)

    def test_wrong_recipient_and_replay_refuse(self):
        intent = self.issue()
        wrong = deepcopy(intent)
        wrong["args"]["to"] = "other@example.test"
        self.assertIsNone(self.generate(wrong)["action_id"])
        # An old opaque source cannot reenter a later generation.
        self.assertIsNone(self.generate(intent)["action_id"])
        self.assertEqual(self.f.http.calls, [])

    def test_workflow_drift_after_approval_blocks_dispatch(self):
        a, p = self.proposal()
        self.assertEqual(local_review.approve(self.session, a, p["digest"]), "approved")
        with self.store.db() as db:
            db.execute("UPDATE lead_workflows SET revision=revision+1 WHERE account_id='owner'")
        local_review.run_approved(self.pilot, "owner", a)
        self.assertNotEqual(self.store.task(a)["state"], "verified")
        self.assertEqual(self.f.http.calls, [])

    def test_provider_accepted_then_timeout_never_prepares_another(self):
        a, p = self.proposal()
        self.f.http.fail_send = "after"
        self.assertEqual(local_review.approve(self.session, a, p["digest"]), "approved")
        self.assertTrue(local_review.run_approved(self.pilot, "owner", a))
        self.assertEqual(self.f.http.send_count, 1)
        self.assertIn(self.store.task(a)["state"], {"uncertain", "verified"})
        self.assertIsNone(self.selection())
        self.assertFalse(local_review.run_approved(self.pilot, "owner", a))
        self.assertEqual(self.f.http.send_count, 1)

    def test_route_change_after_approval_blocks_external_effect(self):
        a, p = self.proposal()
        self.assertEqual(local_review.approve(self.session, a, p["digest"]), "approved")
        with self.store.db() as db:
            db.execute("UPDATE accounts SET number='+13125550199' WHERE id='owner'")
        local_review.run_approved(self.pilot, "owner", a)
        self.assertNotEqual(self.store.task(a)["state"], "verified")
        self.assertEqual(self.f.http.calls, [])

    def test_reasoning_omits_exact_payload_and_opaque_form(self):
        a, p = self.proposal()
        self.assertEqual(local_review.approve(self.session, a, p["digest"]), "approved")
        self.assertTrue(local_review.run_approved(self.pilot, "owner", a))
        history = str(self.store.history("owner", for_reasoning=True))
        for literal in (
            self.payload["to"],
            self.payload["subject"],
            self.payload["body"],
            self.store.task(a)["args"]["lead_send_source"]["token"],
        ):
            self.assertNotIn(literal, history)

    def test_missing_original_or_linked_audit_blocks(self):
        intent = self.issue()
        with self.store.db() as db:
            row = db.execute("SELECT * FROM activity WHERE event='lead-intake'").fetchone()
            self.assertIsNotNone(row)
            db.execute("DELETE FROM activity WHERE id=?", (row["id"],))
        self.assertIsNone(self.generate(intent)["action_id"])
        with self.store.db() as db:
            db.execute(
                "INSERT INTO activity(id,account_id,task_id,event,detail,created) VALUES(?,?,?,?,?,?)",
                tuple(row[k] for k in ("id", "account_id", "task_id", "event", "detail", "created")),
            )
        a, p = self.proposal()
        self.assertEqual(local_review.approve(self.session, a, p["digest"]), "approved")
        with self.store.db() as db:
            db.execute("DELETE FROM activity WHERE task_id=? AND event='lead-action-proposed'", (a,))
        local_review.run_approved(self.pilot, "owner", a)
        self.assertNotEqual(self.store.task(a)["state"], "verified")
        self.assertEqual(self.f.http.calls, [])
