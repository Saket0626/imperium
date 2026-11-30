"""Verified follow-up stage records a local historical receipt; no new send."""

from copy import deepcopy
import threading
import unittest
from unittest.mock import patch
from imperium.pilot import local_review, studio_lead_outcome as outcome
from imperium.pilot.local_voice import LocalVoiceSession
from imperium.pilot.store import utc, encode
from test_pilot_studio_lead_send import LeadSendTests


class LeadOutcomeTests(unittest.TestCase):
    def setUp(self):
        f = LeadSendTests()
        f.setUp()
        self.addCleanup(f.doCleanups)
        self.f = f
        self.store = f.store
        self.pilot = f.pilot
        self.action, self.review = f.proposal()
        self.assertEqual(local_review.approve(f.session, self.action, self.review["digest"]), "approved")
        self.assertTrue(local_review.run_approved(self.pilot, "owner", self.action))
        self.original = deepcopy(self.store.task(self.action))
        self.assertEqual(self.original["state"], "verified")
        self.calls = deepcopy(f.f.http.calls)
        self.lead = self.row()
        self.assertEqual(self.lead["stage"], "followup_proposed")
        self.reopen()

    def reopen(self):
        self.f.session.close()
        self.session = self.f.session = self.f.f.session = LocalVoiceSession(
            self.pilot, "owner", browser_live=lambda: True, studio_origin=True
        )
        self.session.local_review_enabled = True
        self.addCleanup(self.session.close)

    def row(self):
        with self.store.read_db() as db:
            return dict(db.execute("SELECT * FROM lead_records WHERE id=?", (self.f.lead["id"],)).fetchone())

    def links(self):
        with self.store.read_db() as db:
            return [dict(r) for r in db.execute("SELECT * FROM lead_actions ORDER BY task_id")]

    def binding(self):
        return self.session.context_generation(), self.session.generation

    def selection(self, **overrides):
        values = dict(
            workflow_id=self.lead["workflow_id"],
            lead_label="…" + self.lead["id"][-6:],
            updated_at=utc(self.lead["updated"]),
            task_label="…" + self.action[-6:],
        )
        return outcome.prepare(self.session, *self.binding(), **(values | overrides))

    def confirm(self, slot, digest=None):
        return slot.confirm(self.session, *self.binding(), digest or slot.view()["digest"])

    def assert_no_external(self):
        self.assertEqual(self.store.task(self.action), self.original)
        self.assertEqual(self.f.f.http.calls, self.calls)
        self.assertEqual(self.f.f.http.send_count, 1)
        self.f.f.assert_no_carrier()

    def test_same_record_after_review_expiry_and_restart_exact_local_stage(self):
        self.f.f.now += 701
        original_links = self.links()
        slot = self.selection()
        self.assertIsNotNone(slot)
        view = slot.view()
        self.assertEqual(view["receipt"], "verified-in-sent-mailbox")
        self.assertEqual(view["recipient_delivery"], "unknown")
        self.assertEqual(view["recipient"], self.f.payload["to"])
        self.assertEqual(view["subject"], self.f.payload["subject"])
        self.assertNotIn(self.f.payload["body"], str(view))
        self.assertEqual(self.row(), self.lead)
        self.assertEqual(self.confirm(slot), "recorded")
        self.assertEqual(self.row(), self.lead | {"stage": "followup_verified", "updated": self.f.f.now})
        self.assertEqual(self.links(), original_links)
        self.assertEqual(slot.confirm(self.session, *self.binding(), view["digest"]), "changed")
        self.assertIsNone(self.selection())
        self.reopen()
        self.assertEqual(self.row()["stage"], "followup_verified")
        self.assertIsNone(self.selection())
        self.assert_no_external()

    def test_cancel_wrong_selection_and_stale_preview(self):
        self.assertIsNone(self.selection(task_label="…000000"))
        slot = self.selection()
        self.assertIsNotNone(slot)
        digest = slot.view()["digest"]
        slot.retire()
        self.assertEqual(slot.confirm(self.session, *self.binding(), digest), "changed")
        slot = self.selection()
        self.assertEqual(slot.confirm(self.session, *self.binding(), "f" * 64), "changed")
        self.assertEqual(self.row(), self.lead)
        self.assert_no_external()

    def test_local_task_receipt_tamper_mismatches_independent_receipt(self):
        altered = deepcopy(self.original["result"])
        altered["external_id"] = "other"
        with self.store.db() as db:
            db.execute("UPDATE tasks SET result=? WHERE id=?", (encode(altered), self.action))
        self.assertIsNone(self.selection())
        self.assertEqual(self.row(), self.lead)
        self.assertEqual(self.f.f.http.calls, self.calls)

    def test_independent_receipt_erased_or_revoked_after_preview(self):
        slot = self.selection()
        digest = slot.view()["digest"]
        self.f.f.tokens.revoke("owner")
        self.assertIsNone(slot.view())
        self.assertEqual(slot.confirm(self.session, *self.binding(), digest), "changed")
        self.assertEqual(self.row(), self.lead)
        self.assertEqual(self.f.f.http.calls, self.calls)

    def test_state_uncertain_or_fake_verified_without_audit_refuses(self):
        with self.store.db() as db:
            db.execute("UPDATE tasks SET state='uncertain' WHERE id=?", (self.action,))
        self.assertIsNone(self.selection())
        with self.store.db() as db:
            db.execute("UPDATE tasks SET state='verified' WHERE id=?", (self.action,))
            db.execute("DELETE FROM activity WHERE task_id=? AND event='verified'", (self.action,))
        self.assertIsNone(self.selection())
        self.assertEqual(self.row(), self.lead)

    def test_workflow_route_changed_and_stale_record_cas(self):
        slot = self.selection()
        digest = slot.view()["digest"]
        with self.store.db() as db:
            db.execute("UPDATE lead_workflows SET revision=revision+1 WHERE account_id='owner'")
        self.assertEqual(slot.confirm(self.session, *self.binding(), digest), "changed")
        self.assertIsNone(self.selection())
        with self.store.db() as db:
            db.execute("UPDATE lead_workflows SET revision=revision-1 WHERE account_id='owner'")
            db.execute("UPDATE accounts SET number='+13125550199' WHERE id='owner'")
        self.assertIsNone(self.selection())
        self.assertEqual(self.row(), self.lead)
        self.assertEqual(self.f.f.http.calls, self.calls)

    def test_atomic_rollback_after_cas_and_retry_after_reinspect(self):
        slot = self.selection()
        digest = slot.view()["digest"]
        with patch.object(outcome, "_committed", return_value=False):
            self.assertEqual(slot.confirm(self.session, *self.binding(), digest), "uncertain")
        self.assertEqual(self.row(), self.lead)
        slot = self.selection()
        self.assertEqual(self.confirm(slot), "recorded")
        self.assert_no_external()

    def test_expired_review_and_two_competing_exact_slots(self):
        first = self.selection()
        second = self.selection()
        first_digest = first.view()["digest"]
        second_digest = second.view()["digest"]
        results = []
        guard = threading.Barrier(2)

        def competing(slot, digest):
            guard.wait(2)
            results.append(slot.confirm(self.session, *self.binding(), digest))

        worker = threading.Thread(target=competing, args=(first, first_digest))
        worker.start()
        competing(second, second_digest)
        worker.join(4)
        self.assertFalse(worker.is_alive())
        self.assertEqual(sorted(results), ["changed", "recorded"])
        with self.store.read_db() as db:
            self.assertEqual(
                db.execute(
                    "SELECT count(*) FROM activity WHERE task_id=? AND event='studio-lead-followup-recorded'",
                    (self.action,),
                ).fetchone()[0],
                1,
            )
        self.assert_no_external()

    def test_preview_expiry_and_private_context(self):
        slot = self.selection()
        digest = slot.view()["digest"]
        self.f.f.now += 121
        self.assertEqual(slot.confirm(self.session, *self.binding(), digest), "changed")
        self.assertEqual(self.row(), self.lead)
        slot = self.selection()
        self.assertIsNotNone(slot)
        digest = slot.view()["digest"]
        text = "Company on habitat"
        self.session.generate(text, *self.session.begin(text))
        self.assertEqual(slot.confirm(self.session, *self.binding(), digest), "changed")
        self.assertIsNone(self.selection())
        self.assertEqual(self.row(), self.lead)

    def test_independent_operation_erased_with_current_connection(self):
        slot = self.selection()
        digest = slot.view()["digest"]
        self.f.f.tokens.erase_operations("owner", [self.action])
        self.assertTrue(self.f.f.tokens.status("owner")["connected"])
        self.assertIsNone(self.selection())
        self.assertEqual(slot.confirm(self.session, *self.binding(), digest), "changed")
        self.assertEqual(self.row(), self.lead)
        self.assertEqual(self.f.f.http.calls, self.calls)
