"""Real owner-local To Do review and disposable HTTP action boundary."""

from pathlib import Path
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import patch
from cryptography.fernet import Fernet

from imperium.pilot import todo_create_admission as fence, studio_todo_create as host, local_review
from imperium.pilot.studio_owner import build_owner_pilot
from imperium.pilot.local_voice import LocalVoiceSession
from imperium.pilot.microsoft_todo_create_connection import MicrosoftTodoCreateConnectionStore
from imperium.pilot.microsoft_todo_create_provider import CREATE, NAMESPACE, SCOPES
from imperium.pilot.microsoft_todo_create_plan import command
from imperium.pilot.store import Store
import test_pilot_microsoft_todo_create as fixture


class TodoCreateWorkflow(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory(prefix="vance-todo-owner-fixture-")
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name)
        self.now = time.time()
        self.store = Store(self.path / "pilot.sqlite3", clock=lambda: self.now)
        owner = fixture.ACCOUNT
        self.store.register(owner, "+12025550101", "+12025550102", "AC" + "a" * 32, "UTC")
        self.store.set_provisioned(owner, verified=True)
        with self.store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id=?", (owner,))
        key = Fernet.generate_key()
        initial = fence.current_fence(self.store, owner)
        self.manager = MicrosoftTodoCreateConnectionStore(
            self.path / "microsoft-todo-create",
            key,
            current_epoch=lambda who: fence.admission_epoch(self.store, who),
            on_change=lambda *values: fence.apply_change(
                self.store, *values, expected_owner_epoch=initial.owner_epoch
            ),
            clock=lambda: self.now,
        )
        self.manager.publish(
            owner,
            expected_revision=0,
            expected_epoch=initial.admission_epoch,
            credentials={
                "subject": fixture.SUBJECT,
                "tenant_id": fixture.TENANT,
                "scopes": sorted(SCOPES),
                "list_ids": [fixture.LIST],
                "access_token": fixture.TOKEN,
                "expires_at": self.now + 1800,
            },
        )
        self.key_ref = "VANCE_MICROSOFT_TODO_CREATE_FIXTURE_ENCRYPTION_KEY"
        self.key = key
        self.config = {
            "state_directory": str(self.path),
            "microsoft_todo_create": {
                "enabled": True,
                "operations": [CREATE],
                "client_id": "acacacac-1234-5678-1234-abcdefabcdef",
                "tenant_id": fixture.TENANT,
                "expected_subject": fixture.SUBJECT,
                "encryption_key_env": self.key_ref,
            },
        }
        with patch.dict("os.environ", {self.key_ref: key.decode()}):
            self.pilot = build_owner_pilot(self.config, self.store, None, owner)
        self.addCleanup(self.pilot.close)
        self.session = LocalVoiceSession(self.pilot, owner, browser_live=lambda: True, studio_origin=True)
        self.session.local_review_enabled = True
        self.addCleanup(self.session.close)
        self.provider = fixture.TodoCreateFixture()
        self.provider.setUp()
        self.addCleanup(self.provider.doCleanups)
        self.provider.grant = self.manager.load(owner)
        self.provider.journal = self.pilot.todo_create_journal
        self.provider.now = self.now

    def turn(self, args=None):
        text = command(fixture.ARGS if args is None else args)
        g, e, t = self.session.begin(text, browser_request=f"{self.session.generation + 1:024x}")
        return self.session.generate(text, g, e, t)

    def propose(self):
        result = self.turn()
        action = result["action_id"]
        self.assertIsNotNone(action, result)
        task = self.store.task(action)
        self.assertEqual(task["state"], "proposed")
        self.assertEqual(task["args"]["arguments"], fixture.ARGS)
        self.assertNotIn(CREATE, self.pilot.model_capabilities(fixture.ACCOUNT))
        return action

    def approve(self, action):
        review = local_review.prepare(self.session, action)
        self.assertIsNotNone(review)
        self.assertEqual(local_review.approve(self.session, action, review["digest"]), "approved")
        self.provider.approval = host._approval(self.pilot, self.store.task(action), self.provider.grant)

    def execute(self, action):
        mark = self.store.mark_issuing

        def checked(task):
            result = mark(task)
            self.provider.broker_reserved = result is True and self.store.task(action)["stage"] == "issuing"
            return result

        with patch.object(self.store, "mark_issuing", side_effect=checked), self.provider.server():
            return local_review.run_approved(self.pilot, fixture.ACCOUNT, action)

    def test_exact_review_actual_effect_and_no_carrier_model_or_global_claim(self):
        self.assertEqual(
            host.lists(self.session, self.session.context_generation(), self.session.generation),
            {"list_ids": [fixture.LIST]},
        )
        action = self.propose()
        self.assertFalse(self.store.approve(fixture.ACCOUNT, action))
        self.assertFalse(local_review.run_approved(self.pilot, fixture.ACCOUNT, action))
        self.approve(action)
        self.assertIsNone(self.store.claim())
        self.assertTrue(self.execute(action))
        saved = self.store.task(action)
        self.assertEqual(saved["state"], "verified", saved)
        self.assertTrue(host.central_receipt_matches(saved["result"]))
        self.assertEqual(self.provider.methods().count("POST"), 1)
        self.assertEqual(len(self.provider.created), 1)
        self.assertEqual(self.provider.created[fixture.TASK]["title"], fixture.ARGS["title"])
        self.assertNotIn(fixture.TASK, str(saved["result"]))
        self.assertFalse(local_review.run_approved(self.pilot, fixture.ACCOUNT, action))
        with self.store.read_db() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM tasks WHERE kind='sms'").fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT count(*) FROM usage WHERE provider='model'").fetchone()[0], 0)

    def test_uncertain_does_not_replay_literal(self):
        action = self.propose()
        self.approve(action)
        self.provider.post_mode = "close"
        self.assertTrue(self.execute(action))
        self.assertEqual(self.store.task(action)["state"], "uncertain")
        self.assertEqual(len(self.provider.created), 1)
        self.assertEqual(self.provider.methods().count("POST"), 1)
        reply = self.turn()
        self.assertIsNone(reply["action_id"])
        self.assertIn("unresolved", reply["text"])
        self.assertFalse(local_review.run_approved(self.pilot, fixture.ACCOUNT, action))

    def test_exact_accepted_id_read_only_recovery_after_approval_expiry(self):
        from imperium.pilot import todo_create_recovery as recovery

        action = self.propose()
        self.approve(action)
        self.provider.post_mode = "mismatch"
        self.assertTrue(self.execute(action))
        original = self.store.task(action)
        self.assertEqual(original["state"], "uncertain")
        self.assertEqual(
            self.pilot.todo_create_journal.status(self.provider.approval)["task_id"], fixture.TASK
        )
        self.now += 121
        self.provider.now = self.now
        scope = self.session.context_generation()
        generation = self.session.generation
        from imperium.pilot import studio_activity

        detail = studio_activity.detail(self.session, action, scope)
        self.assertIsNotNone(detail)
        self.assertEqual(detail["state"], "uncertain")
        self.assertNotIn(fixture.TASK, str(detail))
        self.assertTrue(recovery.eligible(self.session, original, scope, generation))
        self.assertEqual(
            recovery.reconcile(
                self.session, action, original["action_digest"], scope, generation, authorized=lambda: False
            ),
            "unavailable",
        )
        with self.provider.server():
            self.assertEqual(
                recovery.reconcile(
                    self.session,
                    action,
                    original["action_digest"],
                    scope,
                    generation,
                    authorized=lambda: True,
                ),
                "verified",
            )
        self.assertEqual(self.provider.methods().count("POST"), 1)
        self.assertEqual(len(self.provider.created), 1)
        result = self.store.task(action)
        self.assertEqual(result["state"], "verified")
        self.assertEqual(result["args"], original["args"])
        self.assertEqual(result["approved_until"], original["approved_until"])
        self.assertTrue(host.central_receipt_matches(result["result"]))
        self.assertFalse(recovery.eligible(self.session, result, scope, generation))

    def test_unmarked_local_turn_and_text_cannot_propose_create(self):
        self.session.close()
        unmarked = LocalVoiceSession(
            self.pilot, fixture.ACCOUNT, browser_live=lambda: True, studio_origin=False
        )
        self.addCleanup(unmarked.close)
        unmarked.local_review_enabled = True
        text = command(fixture.ARGS)
        generation, event, token = unmarked.begin(text, browser_request="1" * 24)
        grant = self.manager.load(fixture.ACCOUNT)
        binding = {"revision": grant.revision, "admission_epoch": grant.account_epoch}
        self.assertIsNone(
            self.store.propose_from_channel(
                fixture.ACCOUNT,
                event,
                CREATE,
                fixture.ARGS,
                current=lambda: True,
                source="voice",
                local_review=True,
                todo_create_binding=binding,
            )
        )
        reply = unmarked.generate(text, generation, event, token)
        self.assertIsNone(reply["action_id"])
        self.assertEqual(self.provider.calls, [])
        with self.store.read_db() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM tasks WHERE kind='action'").fetchone()[0], 0)

    def test_runtime_identity_and_offline_profile_fail_closed(self):
        config = dict(self.config)
        config["microsoft_todo_create"] = dict(
            config["microsoft_todo_create"], expected_subject="34567890-3456-4567-3456-123456789012"
        )
        with patch.dict("os.environ", {self.key_ref: self.key.decode()}):
            mismatched = build_owner_pilot(config, self.store, None, fixture.ACCOUNT, allow_local_only=True)
        self.addCleanup(mismatched.close)
        self.assertIsNone(host.grant_current(mismatched, fixture.ACCOUNT))
        with self.assertRaisesRegex(ValueError, "offline-owner-requires-provider-free"):
            build_owner_pilot(
                self.config, self.store, None, fixture.ACCOUNT, allow_local_only=True, offline=True
            )
        self.assertEqual(self.provider.calls, [])

    def test_revocation_before_dispatch_prevents_effect(self):
        action = self.propose()
        self.approve(action)
        current = fence.current_fence(self.store, fixture.ACCOUNT)
        self.assertIsNotNone(
            fence.apply_change(
                self.store,
                NAMESPACE,
                fixture.ACCOUNT,
                current.admission_epoch,
                2,
                "revoked",
                expected_owner_epoch=current.owner_epoch,
            )
        )
        self.assertFalse(local_review.run_approved(self.pilot, fixture.ACCOUNT, action))
        self.assertEqual(self.provider.calls, [])
        self.assertEqual(self.store.task(action)["state"], "cancelled")


if __name__ == "__main__":
    unittest.main()
