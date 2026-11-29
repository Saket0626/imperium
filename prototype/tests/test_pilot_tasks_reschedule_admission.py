"""Central write admission tests with real disposable owner journal."""

from tempfile import TemporaryDirectory
from pathlib import Path
import unittest
from dataclasses import replace
from cryptography.fernet import Fernet
from imperium.pilot.contracts import ProviderError
from imperium.pilot.google_tasks_reschedule_connection import GoogleTasksRescheduleConnectionStore
from imperium.pilot import tasks_create_admission as create_fence, todo_create_admission as todo_fence
from imperium.pilot.local_voice import LocalVoiceSession
from imperium.pilot import local_review
from imperium.pilot.google_tasks_reschedule_provider import source_reference
import test_pilot_tasks_create_workflow as create_workflow

from imperium.pilot.store import Store
from imperium.pilot import tasks_reschedule_admission as fence
from imperium.pilot.google_tasks_reschedule_provider import NAMESPACE, RESCHEDULE, SCOPES


class TasksRescheduleAdmissionTest(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = Store(Path(self.tmp.name) / "journal.sqlite3")
        with self.store.db() as db:
            fence.migrate(db)
        self.store.register("owner", "+12025550101", "+12025550102", "AC" + "a" * 32, "UTC")
        self.store.register("peer", "+12025550103", "+12025550104", "AC" + "b" * 32, "UTC")
        with self.store.db() as db:
            db.execute("UPDATE accounts SET enabled=1,provisioned=1 WHERE id='owner'")

    def change(self, state, revision, event="connected", *, bound=True, namespace=NAMESPACE):
        return fence.apply_change(
            self.store,
            namespace,
            "owner",
            state.admission_epoch,
            revision,
            event,
            expected_owner_epoch=state.owner_epoch if bound else None,
        )

    def test_bound_cas_replay_and_independent_read_grant(self):
        initial = fence.current_fence(self.store, "owner")
        create_before = create_fence.current_fence(self.store, "owner")
        todo_before = todo_fence.current_fence(self.store, "owner")
        read_epoch = self.store.read_admission_epoch("google-tasks-read", "owner")
        self.assertIsNone(fence.current_fence(self.store, "peer"))
        self.assertIsNone(self.change(initial, 1, bound=False))
        self.assertIsNone(self.change(initial, 1, namespace="google-tasks-read"))
        self.assertIsNone(self.change(initial, 2))
        self.assertEqual(self.change(initial, 1), initial.admission_epoch + 1)
        after = fence.current_fence(self.store, "owner")
        self.assertGreater(after.owner_epoch, initial.owner_epoch)
        self.assertEqual(after.revision, 1)
        self.assertEqual(self.change(initial, 1, bound=False), after.admission_epoch)
        self.assertEqual(self.store.read_admission_epoch("google-tasks-read", "owner"), read_epoch)
        for peer_module, before in ((create_fence, create_before), (todo_fence, todo_before)):
            peer = peer_module.current_fence(self.store, "owner")
            self.assertEqual(
                (peer.admission_epoch, peer.revision, peer.event),
                (before.admission_epoch, before.revision, before.event),
            )
        with self.store.read_db() as db:
            self.assertTrue(
                fence.current(db, "owner", {"revision": 1, "admission_epoch": after.admission_epoch})
            )
            self.assertFalse(
                fence.current(db, "peer", {"revision": 1, "admission_epoch": after.admission_epoch})
            )
            self.assertFalse(
                fence.current(db, "owner", {"revision": True, "admission_epoch": after.admission_epoch})
            )
        self.assertIsNone(self.change(initial, 2))
        self.assertEqual(self.change(after, 2, "revoked"), after.admission_epoch + 1)
        with self.store.read_db() as db:
            self.assertFalse(
                fence.current(db, "owner", {"revision": 1, "admission_epoch": after.admission_epoch})
            )

    def test_epoch_race_and_route_change_cannot_resurrect(self):
        initial = fence.current_fence(self.store, "owner")
        with self.store.db() as db:
            db.execute("UPDATE accounts SET epoch=epoch+1 WHERE id='owner'")
        self.assertIsNone(self.change(initial, 1))
        latest = fence.current_fence(self.store, "owner")
        self.assertEqual(self.change(latest, 1), latest.admission_epoch + 1)
        connected = fence.current_fence(self.store, "owner")
        with self.store.db() as db:
            db.execute("UPDATE accounts SET provisioned=0 WHERE id='owner'")
            db.execute("UPDATE accounts SET provisioned=1 WHERE id='owner'")
        changed = fence.current_fence(self.store, "owner")
        self.assertGreater(changed.admission_epoch, connected.admission_epoch)
        with self.store.read_db() as db:
            for epoch in (connected.admission_epoch, changed.admission_epoch):
                self.assertFalse(fence.current(db, "owner", {"revision": 1, "admission_epoch": epoch}))
        self.assertIsNone(self.change(latest, 1, bound=False))
        self.assertEqual(self.change(changed, 2), changed.admission_epoch + 1)

    def test_retire_only_write_work_never_claim_issuing_cancelled(self):
        first = fence.current_fence(self.store, "owner")
        self.change(first, 1)
        connected = fence.current_fence(self.store, "owner")
        with self.store.db() as db:
            for id_, operation, stage, state in (
                ("proposal", RESCHEDULE, "ready", "proposed"),
                ("queued", RESCHEDULE, "ready", "waiting"),
                ("issuing", RESCHEDULE, "issuing", "running"),
                ("peer-read", "tasks.list.get", "ready", "waiting"),
                ("peer-create", "tasks.task.create", "ready", "waiting"),
                ("peer-todo", "microsoft.todo.task.create", "ready", "waiting"),
                ("verified", RESCHEDULE, "issuing", "verified"),
            ):
                db.execute(
                    "INSERT INTO tasks(id,account_id,kind,args,state,due,created,expires,epoch,stage) "
                    "VALUES(?,'owner','action',json_object('name',?),?,0,0,9999999999,?,?)",
                    (id_, operation, state, connected.owner_epoch, stage),
                )
        self.change(connected, 2, "revoked")
        with self.store.read_db() as db:
            actual = dict(db.execute("SELECT id,state FROM tasks"))
        self.assertEqual(
            actual,
            {
                "proposal": "cancelled",
                "queued": "cancelled",
                "issuing": "uncertain",
                "peer-read": "waiting",
                "peer-create": "waiting",
                "peer-todo": "waiting",
                "verified": "verified",
            },
        )

    def test_real_protected_cas_stage_and_revocation(self):
        owner = "owner"
        first = fence.current_fence(self.store, owner)
        key = Fernet.generate_key()

        def manager(callback):
            return GoogleTasksRescheduleConnectionStore(
                Path(self.tmp.name) / "google-tasks-reschedule",
                key,
                clock=lambda: 1000.0,
                current_epoch=lambda account: fence.admission_epoch(self.store, account),
                on_change=callback,
            )

        creds = {
            "subject": "fixture-subject",
            "scopes": sorted(SCOPES),
            "tasklist_ids": ["FixtureList"],
            "access_token": "fixture-reschedule-token",
            "expires_at": 2000.0,
        }
        unbound = manager(lambda *args: fence.apply_change(self.store, *args))
        with self.assertRaises(ProviderError):
            unbound.publish(
                owner, expected_epoch=first.admission_epoch, expected_revision=0, credentials=creds
            )
        self.assertIsNone(unbound.load(owner))
        self.assertEqual(fence.current_fence(self.store, owner), first)
        # Explicit local revoke retires abandoned stage, not a late unapproved publish.
        bound = manager(
            lambda *args: fence.apply_change(self.store, *args, expected_owner_epoch=first.owner_epoch)
        )
        bound.revoke(owner, expected_revision=unbound.revision(owner), expected_epoch=first.admission_epoch)
        removed = fence.current_fence(self.store, owner)
        self.assertEqual(removed.event, "revoked")
        self.assertIsNone(bound.load(owner))
        next_manager = manager(
            lambda *args: fence.apply_change(self.store, *args, expected_owner_epoch=removed.owner_epoch)
        )
        next_manager.publish(
            owner,
            expected_epoch=removed.admission_epoch,
            expected_revision=removed.revision,
            credentials=creds,
        )
        grant = next_manager.load(owner)
        self.assertEqual(grant.tasklist_ids, ("FixtureList",))
        self.assertEqual(unbound.load(owner), grant)
        self.assertIsNone(next_manager.load("peer"))
        with self.store.db() as db:
            db.execute("UPDATE accounts SET provisioned=0 WHERE id='owner'")
            db.execute("UPDATE accounts SET provisioned=1 WHERE id='owner'")
        self.assertIsNone(next_manager.load(owner))


class ExactSourceProofTests(unittest.TestCase):
    def setUp(self):
        self.fixture = create_workflow.TasksCreateWorkflow()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        f = self.fixture
        f.session.close()
        f.session = LocalVoiceSession(
            f.pilot, create_workflow.ACCOUNT, browser_live=lambda: True, studio_origin=True
        )
        f.session.local_review_enabled = True
        self.addCleanup(f.session.close)
        action = f.propose()
        f.approve(action)
        with f.provider.server():
            self.assertTrue(local_review.run_approved(f.pilot, create_workflow.ACCOUNT, action))
        self.action, self.store, self.owner = action, f.store, create_workflow.ACCOUNT
        self.journal = f.pilot.tasks_create_journal
        self.approval = self.journal.recover(self.owner, action)
        self.state = self.journal.status(self.approval)
        with self.store.db() as db:
            fence.migrate(db)
        self.before = fence.current_fence(self.store, self.owner)
        self.assertEqual(
            fence.apply_change(
                self.store,
                NAMESPACE,
                self.owner,
                self.before.admission_epoch,
                1,
                "connected",
                expected_owner_epoch=self.before.owner_epoch,
            ),
            self.before.admission_epoch + 1,
        )
        f.session.close()

    def proof(self, approval=None, state=None):
        with self.store.read_db() as db:
            return fence.source_current(
                db, self.owner, approval or self.approval, self.state if state is None else state
            )

    def test_exact_protected_source_survives_epoch_and_session_close(self):
        self.assertTrue(self.proof())
        ref = source_reference(
            self.journal,
            self.owner,
            self.action,
            central_current=lambda approval, state: self.proof(approval, state),
        )
        self.assertEqual(ref.source_operation_id, self.action)
        self.assertEqual(ref.task_id, self.state["task_id"])
        self.assertNotEqual(self.before.owner_epoch, fence.current_fence(self.store, self.owner).owner_epoch)
        self.assertFalse(self.proof(replace(self.approval, task_epoch=self.approval.task_epoch + 1)))
        self.assertFalse(self.proof(state=self.state | {"last_verified_at": "2030-01-01T00:00:00Z"}))
        self.assertFalse(self.proof(state=self.state | {"state": "accepted"}))

    def test_central_tamper_and_create_admission_revoke_denied(self):
        original = self.store.task(self.action)["action_digest"]
        with self.store.db() as db:
            db.execute("UPDATE tasks SET action_digest=? WHERE id=?", ("f" * 64, self.action))
        self.assertFalse(self.proof())
        with self.store.db() as db:
            db.execute(
                "UPDATE tasks SET action_digest=? WHERE id=?",
                (original, self.action),
            )
        self.assertTrue(self.proof())
        # Revocation of original provenance is independent of reschedule admission.
        current = create_fence.current_fence(self.store, self.owner)
        self.assertIsNotNone(
            create_fence.apply_change(
                self.store,
                "google-tasks-create",
                self.owner,
                current.admission_epoch,
                current.revision + 1,
                "revoked",
                expected_owner_epoch=current.owner_epoch,
            )
        )
        self.assertFalse(self.proof())

    def test_deleted_or_wrong_origin_and_erased_receipt_denied(self):
        with self.store.db() as db:
            db.execute(
                "UPDATE studio_session_origins SET mode='offline' WHERE session_id=?",
                (self.approval.session_id,),
            )
        self.assertFalse(self.proof())
        with self.store.db() as db:
            db.execute(
                "UPDATE studio_session_origins SET mode='normal' WHERE session_id=?",
                (self.approval.session_id,),
            )
        self.assertTrue(self.proof())
        with self.store.db() as db:
            db.execute(
                "INSERT INTO privacy_jobs VALUES(?,?,?,?,?,?)",
                ("erase-fixture", self.owner, "test", "complete", 0, "{}"),
            )
            db.execute(
                "INSERT INTO privacy_items VALUES(?,?,?,?)",
                ("erase-fixture", self.owner, self.action, "action"),
            )
        self.assertFalse(self.proof())
        with self.store.db() as db:
            db.execute("DELETE FROM privacy_items WHERE job_id=?", ("erase-fixture",))
        self.assertTrue(self.proof())
        self.journal.erase(self.approval)
        with self.assertRaises(ProviderError):
            source_reference(
                self.journal,
                self.owner,
                self.action,
                central_current=lambda approval, state: self.proof(approval, state),
            )


if __name__ == "__main__":
    unittest.main()
