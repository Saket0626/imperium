"""Dedicated Activity broker with actual disposable HTTP and both journals."""

from copy import deepcopy
import unittest
from cryptography.fernet import Fernet
from imperium.pilot import studio_tasks_reschedule as host, tasks_reschedule_admission as fence, local_review
from imperium.pilot import google_tasks_reschedule_provider as p
from imperium.pilot.google_tasks_reschedule_connection import GoogleTasksRescheduleConnectionStore
from imperium.pilot.google_tasks_reschedule_journal import TaskRescheduleJournal
from imperium.pilot.local_voice import LocalVoiceSession
from imperium.pilot.store import encode
import test_pilot_tasks_create_workflow as create
import test_pilot_google_tasks_reschedule as provider

OWNER, SUBJECT, LIST, TASK, TOKEN = (
    provider.ACCOUNT,
    provider.SUBJECT,
    provider.LIST,
    provider.TASK,
    provider.TOKEN,
)
NEW = "2027-02-05"


class RescheduleWorkflow(unittest.TestCase):
    def setUp(self):
        f = create.TasksCreateWorkflow()
        f.setUp()
        self.addCleanup(f.doCleanups)
        self.f = f
        f.session.close()
        f.session = LocalVoiceSession(f.pilot, OWNER, browser_live=lambda: True, studio_origin=True)
        f.session.local_review_enabled = True
        self.addCleanup(f.session.close)
        self.source = f.propose()
        self.source_digest = f.store.task(self.source)["action_digest"]
        f.approve(self.source)
        with f.provider.server():
            self.assertTrue(local_review.run_approved(f.pilot, OWNER, self.source))
        self.current = f.provider.created[TASK]
        f.session.close()
        key = Fernet.generate_key()
        start = fence.current_fence(f.store, OWNER)
        self.manager = GoogleTasksRescheduleConnectionStore(
            f.path / "google-tasks-reschedule",
            key,
            current_epoch=lambda owner: fence.admission_epoch(f.store, owner),
            on_change=lambda *values: fence.apply_change(
                f.store, *values, expected_owner_epoch=fence.current_fence(f.store, OWNER).owner_epoch
            ),
            clock=f.store.clock,
        )
        self.manager.publish(
            OWNER,
            expected_revision=0,
            expected_epoch=start.admission_epoch,
            credentials={
                "subject": SUBJECT,
                "scopes": sorted(p.SCOPES),
                "tasklist_ids": [LIST],
                "access_token": TOKEN,
                "expires_at": f.now + 1800,
            },
        )
        self.journal = TaskRescheduleJournal(f.path / "reschedule-journal", key)
        h = provider.RescheduleFixture()
        self.http = h
        h.current = self.current
        h.journal = self.journal
        h.calls = []
        h.effects = 0
        h.mode = "normal"
        h.patch_hook = None
        h.after_change = None
        h.error = None
        h.approval = None

        class Connector(p.GoogleTasksRescheduleConnector):
            def execute(inner, *args, approval, **kwargs):
                h.approval = approval

                def inspect():
                    task = f.store.task(approval.operation_id)
                    self.assertEqual(task["state"], "running")
                    self.assertEqual(task["stage"], "issuing")
                    self.assertTrue(task["lease"])
                    self.assertEqual(task["args"]["arguments"], approval.args)

                previous = h.patch_hook

                def hook():
                    inspect()
                    if previous:
                        previous()

                h.patch_hook = hook
                try:
                    return super().execute(*args, approval=approval, **kwargs)
                finally:
                    h.patch_hook = previous

        f.pilot.tasks_reschedule_service = host.Service(OWNER, self.manager, self.journal, Connector)
        self.join()

    def join(self):
        self.f.session = LocalVoiceSession(self.f.pilot, OWNER, browser_live=lambda: True, studio_origin=True)
        self.f.session.local_review_enabled = True
        self.addCleanup(self.f.session.close)
        self.session = self.f.session
        self.broker = host.Broker(self.session)

    @property
    def scope(self):
        return self.session.context_generation()

    @property
    def generation(self):
        return self.session.generation

    def preview(self, due=NEW):
        return self.broker.preview(
            self.source, self.source_digest, due, self.scope, self.generation, lambda: True
        )

    def confirm(self, view, **overrides):
        fields = {
            "action": self.source,
            "digest": self.source_digest,
            "token": view["token"],
            "review_digest": view["review_digest"],
            "due": view["new_due_date"],
            "scope": self.scope,
            "generation": self.generation,
            "confirmed": True,
            "authorized": lambda: True,
        } | overrides
        return self.broker.confirm(**fields)

    def methods(self):
        return self.http.methods()

    def test_full_original_source_preview_and_conditional_patch(self):
        original = deepcopy(self.current)
        self.assertIsNone(self.f.pilot.model_capabilities(OWNER).get(p.RESCHEDULE))
        self.assertIsNotNone(host.detail(self.session, self.source, self.scope)["tasks_date_correction"])
        with self.http.server():
            view = self.preview()
            self.assertIsNotNone(view)
            self.assertEqual(self.methods(), ["GET"] * 5)
            self.assertEqual(view["title"], create.ARGS["title"])
            self.assertNotIn(TASK, str(view))
            self.assertNotIn("etag", str(view))
            with self.f.store.read_db() as db:
                self.assertEqual(
                    db.execute("SELECT COUNT(*) FROM tasks WHERE kind='action'").fetchone()[0], 1
                )
            self.http.calls.clear()
            state, correction = self.confirm(view)
            self.assertEqual(state, "verified")
            self.assertIsNotNone(correction)
            self.assertEqual(self.methods(), ["GET"] * 3 + ["PATCH"] + ["GET"] * 3)
            self.assertEqual(self.http.effects, 1)
            task = self.f.store.task(correction)
            self.assertEqual(task["state"], "verified")
            self.assertTrue(task["result"]["provider_accepted"])
            self.assertEqual(
                self.current,
                original
                | {
                    "due": NEW + "T00:00:00.000Z",
                    "etag": "rescheduled-etag",
                    "updated": "2026-11-28T00:00:01Z",
                },
            )
            self.assertEqual(self.confirm(view), ("unavailable", None))
            self.assertIsNone(self.preview())
            self.assertEqual(self.http.effects, 1)
            self.assertIn("verified", host.detail(self.session, correction, self.scope)["receipt"])
            self.assertNotIn(TASK, encode(task))
        self.assertFalse(self.f.store.approve(OWNER, correction))
        self.assertFalse(self.f.store.cancel(OWNER, correction))
        self.assertFalse(self.f.pilot.run_once())
        self.assertEqual(
            {v["id"] for v in host.activities(self.session, self.scope)}, {self.source, correction}
        )

    def test_uncertain_and_fresh_reconcile_is_get_only_observed(self):
        with self.http.server():
            view = self.preview()
            self.http.mode = "close"
            self.http.calls.clear()
            state, correction = self.confirm(view)
            self.assertEqual(state, "uncertain")
            self.assertEqual(self.methods(), ["GET"] * 3 + ["PATCH"])
            self.assertEqual(self.http.effects, 1)
            self.session.close()
            self.join()
            task = self.f.store.task(correction)
            self.assertEqual(task["state"], "uncertain")
            token = self.broker.recovery_offer(
                correction, task["action_digest"], self.scope, self.generation, lambda: True
            )
            self.assertIsNotNone(token)
            self.http.calls.clear()
            out = self.broker.reconcile(
                correction, task["action_digest"], token, self.scope, self.generation, lambda: True
            )
            self.assertEqual(out, ("observed", correction))
            self.assertEqual(self.methods(), ["GET"] * 5)
            self.assertEqual(self.http.effects, 1)
            self.assertFalse(self.f.store.task(correction)["result"]["provider_accepted"])
            self.assertIsNone(
                self.broker.recovery_offer(
                    correction, task["action_digest"], self.scope, self.generation, lambda: True
                )
            )

    def test_cancel_changed_digest_expiry_and_revocation_no_patch(self):
        with self.http.server():
            view = self.preview()
            self.broker.cancel(
                self.source,
                self.source_digest,
                view["token"],
                view["review_digest"],
                self.scope,
                self.generation,
            )
            self.http.calls.clear()
            self.assertEqual(self.confirm(view), ("unavailable", None))
            self.assertEqual(self.http.calls, [])
            view = self.preview()
            self.http.calls.clear()
            self.assertEqual(self.confirm(view, review_digest="d" * 64), ("unavailable", None))
            self.assertEqual(self.http.calls, [])
            view = self.preview()
            self.f.now += 121
            self.http.calls.clear()
            self.assertEqual(self.confirm(view), ("unavailable", None))
            self.assertEqual(self.http.calls, [])
            view = self.preview()
            self.http.calls.clear()
            self.manager.revoke(
                OWNER, expected_revision=1, expected_epoch=fence.admission_epoch(self.f.store, OWNER)
            )
            self.assertEqual(self.confirm(view), ("unavailable", None))
            self.assertEqual(self.http.calls, [])
        self.assertEqual(self.http.effects, 0)

    def test_conditional_rejection_and_changed_source_never_repeat(self):
        with self.http.server():
            view = self.preview()
            self.http.mode = "conditional-conflict"
            self.http.calls.clear()
            state, action = self.confirm(view)
            self.assertEqual(state, "failed")
            self.assertEqual(self.http.effects, 0)
            self.assertEqual(self.methods(), ["GET"] * 3 + ["PATCH"])
            self.assertEqual(self.f.store.task(action)["state"], "failed")
            self.assertIsNotNone(host.detail(self.session, action, self.scope))
            self.assertIsNone(
                self.broker.recovery_offer(
                    action,
                    self.f.store.task(action)["action_digest"],
                    self.scope,
                    self.generation,
                    lambda: True,
                )
            )
            self.http.mode = "normal"
            self.http.calls.clear()
            view = self.preview()
            self.assertIsNotNone(view)
            with self.f.store.db() as db:
                db.execute("UPDATE tasks SET action_digest=? WHERE id=?", ("a" * 64, self.source))
            self.http.calls.clear()
            state, action = self.confirm(view)
            self.assertIn(state, ("unavailable", "changed"))
            self.assertIsNone(action)
            self.assertEqual(self.http.calls, [])

    def test_stop_speech_generation_change_does_not_cancel_approved_work(self):
        with self.http.server():
            view = self.preview()
            original_generation = self.generation
            self.http.calls.clear()
            self.http.patch_hook = lambda: self.session.interrupt()
            state, action = self.confirm(
                view, authorized=lambda: self.generation == original_generation, work_authorized=lambda: True
            )
            self.assertGreater(self.generation, original_generation)
            self.assertEqual(state, "verified")
            self.assertEqual(self.http.effects, 1)
            self.assertEqual(self.methods(), ["GET"] * 3 + ["PATCH"] + ["GET"] * 3)
            self.assertEqual(self.f.store.task(action)["state"], "verified")

    def test_grant_revoked_during_patch_leaves_uncertain_redacted_audit(self):
        with self.http.server():
            view = self.preview()
            self.http.calls.clear()
            self.http.patch_hook = lambda: self.manager.revoke(
                OWNER, expected_revision=1, expected_epoch=fence.admission_epoch(self.f.store, OWNER)
            )
            state, action = self.confirm(view)
            self.assertEqual(state, "uncertain")
            self.assertEqual(self.http.effects, 1)
            self.assertEqual(self.methods(), ["GET"] * 3 + ["PATCH"])
            self.assertEqual(self.f.store.task(action)["state"], "uncertain")
            self.session.close()
            self.join()
            detail = host.detail(self.session, action, self.scope)
            self.assertTrue(detail["correction_evidence_unavailable"])
            self.assertEqual(detail["arguments"], {})
            self.assertIsNone(detail["result"])
            self.assertIsNone(
                self.broker.recovery_offer(
                    action, detail["digest"], self.scope, self.generation, lambda: True
                )
            )
            self.assertEqual(self.http.effects, 1)

    def test_general_worker_never_requeues_reschedule_ready_after_crash(self):
        with self.http.server():
            view = self.preview()
            offer = self.broker.offer
            grant = self.manager.load(OWNER)
            from imperium.pilot.store import identity

            op = identity(OWNER, "action", "studio-reschedule:" + view["token"])
            approval = p.approve(
                grant,
                op,
                offer.preview,
                review_digest=view["review_digest"],
                owner_confirmed=True,
                now=self.f.now,
            )
            self.assertIsNotNone(self.broker._reserve(approval, offer, lambda: True))
            self.f.now += 91
            self.http.calls.clear()
            self.assertIsNone(self.f.store.claim())
            self.assertEqual(self.f.store.task(op)["state"], "failed")
            self.assertEqual(self.http.calls, [])

    def test_no_nonstudio_or_generic_authority(self):
        from imperium.pilot.contracts import ProviderError

        original = self.f.pilot.tasks_reschedule_service
        self.f.pilot.tasks_reschedule_service = None
        with self.http.server():
            self.assertIsNone(self.preview())
            self.assertEqual(self.http.calls, [])
        self.f.pilot.tasks_reschedule_service = original
        self.assertRaises(
            ValueError,
            self.f.store.enqueue,
            OWNER,
            "action",
            {"name": p.RESCHEDULE, "arguments": {"source_operation_id": self.source, "new_due_date": NEW}},
            "forge",
        )
        with self.assertRaises(ProviderError):
            self.f.pilot._action({"args": {"name": p.RESCHEDULE, "arguments": {}}})
