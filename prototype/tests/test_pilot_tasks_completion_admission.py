"""Central write admission tests with real disposable owner journal."""

from tempfile import TemporaryDirectory
from pathlib import Path
import unittest
from cryptography.fernet import Fernet
from imperium.pilot.contracts import ProviderError
from imperium.pilot.google_tasks_completion_connection import GoogleTasksCompletionConnectionStore
from imperium.pilot import (
    tasks_create_admission as create_fence,
    todo_create_admission as todo_fence,
    tasks_reschedule_admission as date_fence,
)

from imperium.pilot.store import Store
from imperium.pilot import tasks_completion_admission as fence
from imperium.pilot.google_tasks_completion_provider import NAMESPACE, COMPLETE, SCOPES


class TasksCompletionAdmissionTest(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = Store(Path(self.tmp.name) / "pilot.sqlite3")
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
        date_before = date_fence.current_fence(self.store, "owner")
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
        for peer_module, before in (
            (create_fence, create_before),
            (todo_fence, todo_before),
            (date_fence, date_before),
        ):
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
                ("proposal", COMPLETE, "ready", "proposed"),
                ("queued", COMPLETE, "ready", "waiting"),
                ("issuing", COMPLETE, "issuing", "running"),
                ("peer-read", "tasks.list.get", "ready", "waiting"),
                ("peer-create", "tasks.task.create", "ready", "waiting"),
                ("peer-todo", "microsoft.todo.task.create", "ready", "waiting"),
                ("peer-date", "tasks.task.reschedule", "ready", "waiting"),
                ("verified", COMPLETE, "issuing", "verified"),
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
                "peer-date": "waiting",
                "verified": "verified",
            },
        )

    def test_real_protected_cas_stage_and_revocation(self):
        owner = "owner"
        first = fence.current_fence(self.store, owner)
        key = Fernet.generate_key()

        def manager(callback):
            return GoogleTasksCompletionConnectionStore(
                Path(self.tmp.name) / "google-tasks-completion",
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
        from imperium.pilot.google_tasks_completion_setup import revoke_owner_tasks_completion

        result = revoke_owner_tasks_completion(
            self.store,
            bound,
            owner,
            current_fence=lambda account: fence.current_fence(self.store, account),
            confirm=lambda account, revision: account == owner and revision == unbound.revision(owner),
        )
        self.assertTrue(result["locally_revoked"])
        self.assertFalse(result["provider_revoked"])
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

    def test_real_central_two_review_setup_and_exact_metadata_http(self):
        from imperium.pilot.google_tasks_completion_setup import setup_owner_tasks_completion
        from imperium.pilot.google_sheets_oauth import TokenCandidate
        from test_pilot_google_tasks_setup import reads, LocalSession, EMAIL
        from test_pilot_google_tasks_provider import (
            FixtureServer,
            TOKEN,
            LIST,
            SUBJECT,
            IDENTITY_PATH,
            META_PATH,
        )

        owner = "owner"
        prior = fence.current_fence(self.store, owner)
        manager = GoogleTasksCompletionConnectionStore(
            Path(self.tmp.name) / NAMESPACE,
            Fernet.generate_key(),
            current_epoch=lambda account: fence.admission_epoch(self.store, account),
            on_change=lambda *args: fence.apply_change(
                self.store, *args, expected_owner_epoch=prior.owner_epoch
            ),
            clock=self.store.clock,
        )
        server = FixtureServer(reads() + reads())
        server.thread.start()
        reviews = []

        def initial(review):
            reviews.append(("initial", review.tasklist_ids))
            return review.expected_email == EMAIL and review.grants_only_completion_locally

        def final(review):
            reviews.append(("final", review.tasklist_ids))
            return review.verified_subject == SUBJECT and review.grants_only_completion_locally

        try:
            with LocalSession(server) as session:
                result = setup_owner_tasks_completion(
                    self.store,
                    manager,
                    owner,
                    (LIST,),
                    EMAIL,
                    current_fence=lambda account: fence.current_fence(self.store, account),
                    completion_host_ready=lambda: True,
                    confirm_initial=initial,
                    acquire_candidate=lambda _: TokenCandidate(TOKEN, SCOPES, self.store.clock() + 1800),
                    confirm_admission=final,
                    session=session,
                )
            self.assertEqual(reviews, [("initial", (LIST,)), ("final", (LIST,))])
            self.assertEqual(
                [call["path"] for call in server.calls], [IDENTITY_PATH, META_PATH, IDENTITY_PATH] * 2
            )
            self.assertTrue(all(call["method"] == "GET" for call in server.calls))
            self.assertFalse(server.unexpected)
            self.assertEqual(server.responses, [])
            self.assertTrue(result["saved_authorization"])
            self.assertFalse(result["completion_action_verified"])
            self.assertEqual(manager.load(owner).subject, SUBJECT)
            current = fence.current_fence(self.store, owner)
            with self.store.read_db() as db:
                self.assertTrue(
                    fence.current(
                        db, owner, {"revision": current.revision, "admission_epoch": current.admission_epoch}
                    )
                )
        finally:
            server.close()
