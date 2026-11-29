"""Central write admission tests with real disposable owner journal."""

from tempfile import TemporaryDirectory
from pathlib import Path
import unittest

from imperium.pilot.store import Store
from imperium.pilot import todo_create_admission as fence
from imperium.pilot.microsoft_todo_create_provider import NAMESPACE, CREATE


class TodoCreateAdmissionTest(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = Store(Path(self.tmp.name) / "journal.sqlite3")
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
        read_epoch = self.store.read_admission_epoch("microsoft-todo-read", "owner")
        self.assertIsNone(fence.current_fence(self.store, "peer"))
        self.assertIsNone(self.change(initial, 1, bound=False))
        self.assertIsNone(self.change(initial, 1, namespace="microsoft-todo-read"))
        self.assertIsNone(self.change(initial, 2))
        self.assertEqual(self.change(initial, 1), initial.admission_epoch + 1)
        after = fence.current_fence(self.store, "owner")
        self.assertGreater(after.owner_epoch, initial.owner_epoch)
        self.assertEqual(after.revision, 1)
        self.assertEqual(self.change(initial, 1, bound=False), after.admission_epoch)
        self.assertEqual(self.store.read_admission_epoch("microsoft-todo-read", "owner"), read_epoch)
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
                ("proposal", CREATE, "ready", "proposed"),
                ("queued", CREATE, "ready", "waiting"),
                ("issuing", CREATE, "issuing", "running"),
                ("peer-read", "microsoft.todo.lists.list", "ready", "waiting"),
                ("verified", CREATE, "issuing", "verified"),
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
                "verified": "verified",
            },
        )


if __name__ == "__main__":
    unittest.main()
