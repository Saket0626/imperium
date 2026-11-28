"""Disposable exact owner review + transient-only result gate; no provider I/O.

The existing Tasks test grant establishes a real local-review binding. It is
not changed to transient retention in production. A direct generic-audit
fixture commit stands in for the not-yet-wired Store publication branch.
"""

import time
import unittest

from imperium.pilot import google_tasks_provider as provider, local_review, transient_read as transient
from imperium.pilot.contracts import Evidence
from imperium.pilot.local_voice import LocalVoiceSession
from imperium.pilot.store import encode, utc
import test_pilot_google_tasks_workflow as fixture


class TransientReadTests(unittest.TestCase):
    def setUp(self):
        self.fixture = fixture.TasksWorkflowTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.store, self.owner = self.fixture.store, self.fixture.account
        self.pilot = self.fixture.f.pilot
        self.pilot.sms_adapter = None
        self.session = LocalVoiceSession(self.pilot, self.owner)
        self.addCleanup(self.session.close)
        self.session.local_review_enabled = True

    def propose(self):
        reply = self.session.generate(fixture.EXACT, *self.session.begin(fixture.EXACT))
        action_id = reply["action_id"]
        offer = local_review.prepare(self.session, action_id)
        return action_id, offer

    def capture(self, action_id):
        slot = transient.capture(self.session, action_id, provider.NAMESPACE, provider.PROVIDER)
        if slot:
            self.addCleanup(slot.close)
        return slot

    def claim(self):
        action_id, offer = self.propose()
        self.assertIsNone(self.capture(action_id))
        self.assertEqual(local_review.approve(self.session, action_id, offer["digest"]), "approved")
        slot = self.capture(action_id)
        self.assertIsNotNone(slot)
        task = local_review._claim(self.pilot, self.owner, action_id)
        self.assertTrue(slot.dispatch_allowed(task))
        return slot, task

    def audit(self, task):
        return {
            "provider": provider.PROVIDER,
            "operation": task["args"]["name"],
            "verified": True,
            "retrieved_at": utc(self.fixture.f.now),
            "provider_metadata_persisted": False,
        }

    def commit_fixture(self, task, audit):
        # Deliberately not production publication. Existing Store.finish only
        # admits full Evidence today; root will wire the explicit new branch.
        with self.store.db() as db:
            self.assertEqual(
                db.execute(
                    "UPDATE tasks SET state='verified',result=?,lease=NULL WHERE id=? AND state='running'",
                    (encode(audit), task["id"]),
                ).rowcount,
                1,
            )

    def test_exact_approved_binding_detached_projection_and_one_use(self):
        slot, task = self.claim()
        audit = self.audit(task)
        self.assertFalse(slot.dispatch_allowed({**task, "action_digest": "f" * 64}))
        self.assertIsNone(transient.capture(self.session, task["id"], provider.NAMESPACE, "foreign"))
        self.assertIsNone(transient.capture(self.session, "f" * 32, provider.NAMESPACE, provider.PROVIDER))
        other = LocalVoiceSession(self.pilot, self.owner)
        self.addCleanup(other.close)
        other.local_review_enabled = True
        self.assertIsNone(transient.capture(other, task["id"], provider.NAMESPACE, provider.PROVIDER))
        self.commit_fixture(task, audit)
        projection = {
            "metadata_retention": "transient-only",
            "items": [{"title": "PRIVATE ROW <img>"}],
            "count": 1,
        }
        self.assertTrue(slot.publish(projection, audit))
        projection["items"][0]["title"] = "changed after publish"
        self.assertFalse(slot.publish(projection, audit))
        with self.session.lock:
            frame = slot.consume()
            self.assertTrue(slot.presentation_current())
        self.assertEqual(frame["projection"]["items"][0]["title"], "PRIVATE ROW <img>")
        self.assertEqual(frame["action_id"], task["id"])
        self.assertEqual(frame["digest"], task["action_digest"])
        self.assertEqual(frame["scope"], self.session.context_generation())
        self.assertEqual(frame["generation"], self.session.generation)
        self.assertGreater(frame["ttl_ms"], 0)
        self.assertLessEqual(frame["ttl_ms"], 60_000)
        self.assertIsNone(slot.consume())
        self.assertIsNone(slot._payload)
        self.assertNotIn("PRIVATE ROW", repr(slot))
        self.assertEqual(self.store.task(task["id"])["result"], audit)
        with self.store.read_db() as db:
            self.assertIsNone(db.execute("SELECT 1 FROM messages WHERE event_id=?", (task["id"],)).fetchone())
            self.assertFalse(
                db.execute("SELECT 1 FROM tasks WHERE kind='sms' AND parent=?", (task["id"],)).fetchone()
            )
            self.assertNotIn("PRIVATE ROW", "\n".join(db.iterdump()))
        self.assertIsNone(self.fixture.http_session)

    def test_no_publication_before_commit_or_raw_evidence(self):
        slot, task = self.claim()
        audit = self.audit(task)
        self.assertFalse(slot.publish({"metadata_retention": "transient-only", "title": "private"}, audit))
        self.assertIsNone(slot.consume())
        self.assertIsNone(slot._payload)
        slot = self.capture(task["id"])
        self.commit_fixture(task, audit)
        full = Evidence(
            provider.PROVIDER,
            provider.TASKS_LIST,
            "private-provider-ID",
            audit["retrieved_at"],
            {"hash": "PRIVATE HASH"},
        )
        self.assertFalse(slot.publish(full.as_dict(), audit))
        self.assertIsNone(slot.consume())
        self.assertEqual(self.store.task(task["id"])["result"], audit)
        for value in [
            full,
            full.as_dict(),
            {"metadata_retention": "transient-only", "row": "x" * 4097},
            {"metadata_retention": "transient-only", "rows": ["x" * 4096] * 17},
            {"metadata_retention": "transient-only", "x": float("nan")},
            {"metadata_retention": "transient-only", "x": object()},
        ]:
            self.assertIsNone(transient._projection_bytes(value))
        self.assertIsNotNone(
            transient._projection_bytes(
                {"metadata_retention": "transient-only", "x": [1, True, None, "<literal>"]}
            )
        )

    def test_revoke_after_generic_commit_drops_before_presentation(self):
        slot, task = self.claim()
        audit = self.audit(task)
        self.commit_fixture(task, audit)
        self.assertTrue(
            slot.publish(
                {
                    "metadata_retention": "transient-only",
                    "items": [{"metadata_retention": "transient-only", "title": "PRIVATE ROW"}],
                },
                audit,
            )
        )
        self.fixture.revoke()
        self.assertIsNone(slot.consume())
        self.assertFalse(slot.presentation_current())
        self.assertIsNone(slot._payload)

    def test_turn_private_end_offline_and_timer_drop(self):
        slot, task = self.claim()
        audit = self.audit(task)
        self.commit_fixture(task, audit)
        payload = {"metadata_retention": "transient-only", "title": "PRIVATE ROW"}
        short = transient.TransientReadSlot(self.session, slot.binding, lifetime=1.0)
        self.addCleanup(short.close)
        self.assertTrue(short.publish(payload, audit))
        deadline = time.monotonic() + 2
        while short._payload is not None and time.monotonic() < deadline:
            time.sleep(0.01)
        self.assertIsNone(short._payload)
        self.assertIsNone(short.consume())
        self.assertTrue(slot.publish(payload, audit))
        self.session.owner_offline = True
        self.assertIsNone(slot.consume())
        self.session.owner_offline = False
        other = transient.TransientReadSlot(self.session, slot.binding)
        self.addCleanup(other.close)
        self.assertTrue(other.publish(payload, audit))
        reply = self.session.generate("Company on habitat", *self.session.begin("Company on habitat"))
        self.assertTrue(self.session.acknowledge(reply["generation"], len(reply["text"]), complete=True))
        self.assertIsNone(other.consume())
        self.assertFalse(other.presentation_current())
        self.assertIsNone(transient.capture(self.session, task["id"], provider.NAMESPACE, provider.PROVIDER))
        self.session.close()
        self.assertFalse(other.presentation_current())

    def test_final_send_gate_requires_current_generic_audit(self):
        slot, task = self.claim()
        audit = self.audit(task)
        self.commit_fixture(task, audit)
        self.assertTrue(slot.publish({"metadata_retention": "transient-only", "title": "private"}, audit))
        self.assertIsNotNone(slot.consume())
        self.assertTrue(slot.presentation_current())
        with self.store.db() as db:
            db.execute(
                "UPDATE tasks SET result=? WHERE id=?", (encode({**audit, "private_count": 1}), task["id"])
            )
        self.assertFalse(slot.presentation_current())
        self.assertFalse(
            transient.audit_receipt_matches({**audit, "verified": 1}, provider.PROVIDER, provider.TASKS_LIST)
        )
        self.assertFalse(
            transient.audit_receipt_matches(
                {**audit, "provider_metadata_persisted": 0}, provider.PROVIDER, provider.TASKS_LIST
            )
        )
        self.assertFalse(
            transient.audit_receipt_matches(
                {**audit, "retrieved_at": "2026-02-31T10:00:00+00:00"}, provider.PROVIDER, provider.TASKS_LIST
            )
        )
        self.assertTrue(transient.audit_receipt_matches(audit, provider.PROVIDER, provider.TASKS_LIST))
        self.assertTrue(
            transient.audit_receipt_matches(
                {**audit, "retrieved_at": "2026-11-28T10:00:00Z"}, provider.PROVIDER, provider.TASKS_LIST
            )
        )
        self.assertFalse(
            transient.audit_receipt_matches(
                {**audit, "retrieved_at": "2026-11-28T10:00:00-06:00"}, provider.PROVIDER, provider.TASKS_LIST
            )
        )

    def test_explicit_close_after_take_retires_final_send_gate(self):
        slot, task = self.claim()
        audit = self.audit(task)
        self.commit_fixture(task, audit)
        self.assertTrue(slot.publish({"metadata_retention": "transient-only", "title": "PRIVATE ROW"}, audit))
        self.assertFalse(slot.presentation_current())  # no frame has been taken yet
        self.assertIsNotNone(slot.consume())
        self.assertTrue(slot.presentation_current())
        slot.close()  # disconnect/cancel fence can win between take and send
        self.assertFalse(slot.presentation_current())
        self.assertIsNone(slot.consume())
        self.assertIsNone(slot._payload)
        self.assertIsNone(slot._taken_audit)
        self.assertEqual(self.store.task(task["id"])["result"], audit)


if __name__ == "__main__":
    unittest.main()
