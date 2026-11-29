"""Actual durable owner recovery, disposable Google HTTP only, no real actions."""

import json
from threading import Event, Thread
import unittest
from unittest.mock import patch

from imperium.pilot import (
    local_review,
    tasks_create_recovery as recovery,
    tasks_create_admission as fence,
    studio_tasks_create as host,
)
from imperium.pilot.google_tasks_create_provider import GoogleTasksCreateConnector, NAMESPACE
from imperium.pilot.local_voice import LocalVoiceSession
from imperium.pilot.store import encode
from test_pilot_google_tasks_create import Crash
import test_pilot_tasks_create_workflow as workflow

ACCOUNT = workflow.ACCOUNT
TASK = workflow.TASK


class TasksCreateRecoveryWorkflow(unittest.TestCase):
    def setUp(self):
        self.f = workflow.TasksCreateWorkflow()
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.authorized = True

    @property
    def session(self):
        return self.f.session

    def scope(self):
        return self.session.context_generation()

    def action(self):
        action = self.f.propose()
        review = self.f.approve(action)
        return action, review["digest"]

    def run_initial(self, action, mode="mismatch"):
        self.f.provider.post_mode = mode
        self.assertTrue(local_review.run_approved(self.f.pilot, ACCOUNT, action))
        self.assertEqual(self.f.store.task(action)["state"], "uncertain")

    def eligible(self, action, **kwargs):
        return recovery.eligible(
            kwargs.get("session", self.session),
            kwargs.get("task", self.f.store.task(action)),
            kwargs.get("scope", self.scope()),
            kwargs.get("generation", self.session.generation),
        )

    def reconcile(self, action, digest, **kwargs):
        return recovery.reconcile(
            kwargs.get("session", self.session),
            action,
            digest,
            kwargs.get("scope", self.scope()),
            kwargs.get("generation", self.session.generation),
            authorized=kwargs.get("authorized", lambda: self.authorized),
        )

    def audit(self, action):
        with self.f.store.read_db() as db:
            return [
                tuple(row)
                for row in db.execute(
                    "SELECT event,detail FROM activity WHERE account_id=? AND task_id=? AND event=?",
                    (ACCOUNT, action, recovery.AUDIT),
                )
            ]

    def messages(self, action):
        with self.f.store.read_db() as db:
            return [
                tuple(row)
                for row in db.execute(
                    "SELECT role,content FROM messages WHERE account_id=? AND event_id=? ORDER BY role",
                    (ACCOUNT, action),
                )
            ]

    def history(self, action):
        with self.f.store.read_db() as db:
            return [
                tuple(row)
                for row in db.execute(
                    "SELECT event,detail,created FROM activity WHERE account_id=? AND task_id=? ORDER BY rowid",
                    (ACCOUNT, action),
                )
            ]

    def rejoin(self):
        self.session.close()
        self.f.session = LocalVoiceSession(self.f.pilot, ACCOUNT)
        self.f.session.local_review_enabled = True
        self.f.addCleanup(self.f.session.close)

    def assert_verified(self, action):
        task = self.f.store.task(action)
        self.assertEqual(task["state"], "verified")
        self.assertTrue(host.central_receipt_matches(task["result"]))
        self.assertNotIn(TASK, json.dumps(task["result"]))
        self.assertEqual(host.verified_reference(self.f.pilot, task), TASK)
        self.assertEqual(self.audit(action), [(recovery.AUDIT, encode(recovery.AUDIT_DETAIL))])
        self.f.no_carrier_and_no_model()

    def assert_uncertain(self, action):
        self.assertIn(self.f.store.task(action)["state"], {"uncertain", "running"})
        self.assertEqual(self.audit(action), [])
        self.f.no_carrier_and_no_model()

    def test_actual_accepted_mismatch_then_exact_get_only_and_original_audit_preserved(self):
        action, digest = self.action()
        with self.f.provider.server():
            self.run_initial(action)
            before = self.history(action)
            messages = self.messages(action)
            self.assertTrue(self.eligible(action))
            self.assertEqual(self.reconcile(action, digest), "verified")
            self.assertEqual(self.reconcile(action, digest), "unavailable")
            self.assertFalse(self.eligible(action))
        self.assertEqual(self.f.provider.methods(), ["GET", "GET", "POST", "GET", "GET", "GET", "GET", "GET"])
        self.assertEqual(self.messages(action), messages)
        self.assertEqual(self.history(action)[:-1], before)
        self.assert_verified(action)
        self.assertIn("did not create another", recovery.reply_for_status("verified"))
        self.assertEqual(len(self.f.provider.created), 1)

    def test_crash_after_durable_accepted_expired_old_approval_new_session_get_only(self):
        action, digest = self.action()
        with (
            self.f.provider.server(),
            patch.object(GoogleTasksCreateConnector, "_verified", side_effect=Crash),
        ):
            with self.assertRaises(Crash):
                local_review.run_approved(self.f.pilot, ACCOUNT, action)
        original = self.f.store.task(action)
        self.assertEqual((original["state"], original["stage"]), ("running", "issuing"))
        self.assertFalse(self.eligible(action))
        self.f.now += 121
        self.assertLess(original["approved_until"], self.f.now)
        self.rejoin()
        self.assertTrue(self.eligible(action))
        with self.f.provider.server():
            self.assertEqual(self.reconcile(action, digest), "verified")
        self.assertEqual(self.f.provider.methods(), ["GET", "GET", "POST", "GET", "GET", "GET", "GET", "GET"])
        self.assert_verified(action)

    def test_crash_after_encrypted_verified_receipt_expired_old_approval_fresh_get_not_cached(self):
        action, digest = self.action()
        with self.f.provider.server(), patch.object(self.f.store, "finish", side_effect=Crash):
            with self.assertRaises(Crash):
                local_review.run_approved(self.f.pilot, ACCOUNT, action)
        protected = self.f.pilot.tasks_create_journal
        record = protected.recover(ACCOUNT, action)
        self.assertEqual(protected.status(record)["state"], "verified")
        prior = protected.status(record)["last_verified_at"]
        self.f.now += 121
        self.rejoin()
        self.assertTrue(self.eligible(action))
        with self.f.provider.server():
            self.assertEqual(self.reconcile(action, digest), "verified")
        self.assertEqual(
            self.f.provider.methods(),
            ["GET", "GET", "POST", "GET", "GET", "GET", "GET", "GET", "GET", "GET", "GET"],
        )
        self.assertNotEqual(protected.status(record)["last_verified_at"], prior)
        self.assertEqual(protected.status(record)["verified_at"], prior)
        self.assert_verified(action)

    def test_prior_owner_cancellation_preserved_fresh_read_only_verification(self):
        action, digest = self.action()
        with self.f.provider.server():
            self.run_initial(action)
            with self.f.store.db() as db:
                db.execute("BEGIN IMMEDIATE")
                self.f.store._cancel(db, ACCOUNT, action)
            self.assertTrue(self.f.store.cancellation_requested(ACCOUNT, action))
            before = self.history(action)
            self.assertTrue(self.eligible(action))
            self.assertEqual(self.reconcile(action, digest), "verified")
        self.assertTrue(self.f.store.cancellation_requested(ACCOUNT, action))
        self.assertEqual(self.history(action)[:-1], before)
        self.assertEqual(self.f.provider.methods().count("POST"), 1)
        self.assert_verified(action)

    def test_unknown_no_id_never_reads_or_submits(self):
        action, digest = self.action()
        with self.f.provider.server():
            self.run_initial(action, "malformed")
            self.assertFalse(self.eligible(action))
            self.assertEqual(self.reconcile(action, digest), "unavailable")
        self.assertEqual(self.f.provider.methods(), ["GET", "GET", "POST"])
        self.assert_uncertain(action)

    def test_wrong_digest_peer_stale_or_unapproved_scope_no_get(self):
        action, digest = self.action()
        with self.f.provider.server():
            self.run_initial(action)
            count = len(self.f.provider.calls)
            self.assertFalse(self.eligible(action, task=self.f.store.task(action) | {"account_id": "peer"}))
            self.assertFalse(
                self.eligible(action, task=self.f.store.task(action) | {"action_digest": "0" * 64})
            )
            for kwargs in (
                {"scope": self.scope() + 1},
                {"generation": self.session.generation + 1},
                {"authorized": lambda: False},
            ):
                self.assertEqual(self.reconcile(action, digest, **kwargs), "unavailable")
            self.assertEqual(self.reconcile(action, "0" * 64), "unavailable")
            self.assertEqual(len(self.f.provider.calls), count)
            private = "Company on personal"
            reply = self.session.generate(private, *self.session.begin(private))
            self.assertIn("personal", reply["text"])
            self.assertFalse(self.eligible(action))
            self.assertEqual(self.reconcile(action, digest), "unavailable")
            self.assertEqual(len(self.f.provider.calls), count)
        self.assert_uncertain(action)

    def test_durable_original_approval_source_tamper_never_gets(self):
        action, digest = self.action()
        with self.f.provider.server():
            self.run_initial(action)
            task = self.f.store.task(action)
            with self.f.store.db() as db:
                db.execute("UPDATE tasks SET approved_until=approved_until+1 WHERE id=?", (action,))
            self.assertFalse(self.eligible(action))
            self.assertEqual(self.reconcile(action, digest), "unavailable")
            with self.f.store.db() as db:
                db.execute("UPDATE tasks SET approved_until=? WHERE id=?", (task["approved_until"], action))
                db.execute(
                    "UPDATE messages SET content=? WHERE account_id=? AND event_id=? AND role='user'",
                    ("Changed source", ACCOUNT, task["args"]["local_review"]["event_id"]),
                )
            self.assertFalse(self.eligible(action))
            self.assertEqual(self.reconcile(action, digest), "unavailable")
        self.assertEqual(self.f.provider.methods(), ["GET", "GET", "POST"])
        self.assert_uncertain(action)

    def test_wrong_readback_remains_uncertain_no_new_audit(self):
        action, digest = self.action()
        with self.f.provider.server():
            self.run_initial(action)
            before = self.history(action)
            self.f.provider.task_change = {"due": "2027-02-04T00:00:00.000Z"}
            self.assertEqual(self.reconcile(action, digest), "uncertain")
        self.assertEqual(self.f.provider.methods(), ["GET", "GET", "POST", "GET", "GET", "GET"])
        self.assertEqual(self.history(action), before)
        self.assert_uncertain(action)

    def test_stop_mid_get_retires_result_without_central_mutation(self):
        action, digest = self.action()
        with self.f.provider.server():
            self.run_initial(action)
            generation = self.session.generation

            def stop():
                self.authorized = False
                self.session.interrupt()

            self.f.provider.list_callback = stop
            self.assertEqual(self.reconcile(action, digest), "unavailable")
            self.assertGreater(self.session.generation, generation)
        self.assertEqual(self.f.provider.methods().count("POST"), 1)
        self.assert_uncertain(action)

    def test_revoke_mid_read_cannot_publish_or_rebind(self):
        action, digest = self.action()
        with self.f.provider.server():
            self.run_initial(action)

            def revoke():
                state = fence.current_fence(self.f.store, ACCOUNT)
                fence.apply_change(
                    self.f.store,
                    NAMESPACE,
                    ACCOUNT,
                    state.admission_epoch,
                    state.revision + 1,
                    "revoked",
                    expected_owner_epoch=state.owner_epoch,
                )

            self.f.provider.list_callback = revoke
            self.assertEqual(self.reconcile(action, digest), "unavailable")
        self.assertFalse(self.eligible(action))
        self.assertEqual(self.f.provider.methods().count("POST"), 1)
        self.assert_uncertain(action)

    def test_concurrent_recovery_one_read_and_one_generic_cas(self):
        action, digest = self.action()
        entered = Event()
        release = Event()
        out = []
        with self.f.provider.server():
            self.run_initial(action)

            def block_once():
                self.f.provider.list_callback = None
                entered.set()
                self.assertTrue(release.wait(5))

            self.f.provider.list_callback = block_once
            thread = Thread(target=lambda: out.append(self.reconcile(action, digest)), daemon=True)
            thread.start()
            try:
                self.assertTrue(entered.wait(5))
                self.assertEqual(self.reconcile(action, digest), "busy")
            finally:
                release.set()
                thread.join(10)
            self.assertFalse(thread.is_alive())
            self.assertEqual(out, ["verified"])
        self.assertEqual(self.f.provider.methods(), ["GET", "GET", "POST", "GET", "GET", "GET", "GET", "GET"])
        self.assert_verified(action)


if __name__ == "__main__":
    unittest.main()
