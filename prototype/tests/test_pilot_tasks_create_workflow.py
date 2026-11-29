"""The actual local review broker with a disposable Google Tasks HTTP service."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import patch

from cryptography.fernet import Fernet
from imperium.pilot import tasks_create_admission as fence, studio_tasks_create as host, local_review
from imperium.pilot.google_tasks_create_connection import GoogleTasksCreateConnectionStore
from imperium.pilot.google_tasks_create_provider import CREATE, NAMESPACE, SCOPES
from imperium.pilot.local_voice import LocalVoiceSession
from imperium.pilot.store import Store
from imperium.pilot.studio_owner import build_owner_pilot
import test_pilot_google_tasks_create as fixture
from test_pilot_google_tasks_create import ACCOUNT, SUBJECT, TOKEN, LIST, TASK, ARGS


class TasksCreateWorkflow(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name)
        self.now = time.time()
        self.store = Store(self.path / "pilot.sqlite3", clock=lambda: self.now)
        self.store.register(ACCOUNT, "+12025550101", "+12025550102", "AC" + "a" * 32, "UTC")
        self.store.set_provisioned(ACCOUNT, verified=True)
        with self.store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id=?", (ACCOUNT,))
        self.key = Fernet.generate_key()
        start = fence.current_fence(self.store, ACCOUNT)
        self.manager = GoogleTasksCreateConnectionStore(
            self.path / "google-tasks-create",
            self.key,
            current_epoch=lambda owner: fence.admission_epoch(self.store, owner),
            on_change=lambda *values: fence.apply_change(
                self.store, *values, expected_owner_epoch=start.owner_epoch
            ),
            clock=lambda: self.now,
        )
        self.manager.publish(
            ACCOUNT,
            expected_revision=0,
            expected_epoch=start.admission_epoch,
            credentials={
                "subject": SUBJECT,
                "scopes": sorted(SCOPES),
                "tasklist_ids": [LIST],
                "access_token": TOKEN,
                "expires_at": self.now + 1800,
            },
        )
        self.config_path = self.path / "config.json"
        self.config = {
            "state_directory": str(self.path),
            "google_tasks_create": {
                "enabled": True,
                "operations": [CREATE],
                "client_id": "1234567890-fixtureclient.apps.googleusercontent.com",
                "client_secrets_file": str(self.path.parent / "fixture-never-open-client.json"),
                "encryption_key_env": "VANCE_GOOGLE_TASKS_CREATE_ENCRYPTION_KEY",
            },
        }
        with patch.dict("os.environ", {"VANCE_GOOGLE_TASKS_CREATE_ENCRYPTION_KEY": self.key.decode()}):
            self.pilot = build_owner_pilot(
                self.config, self.store, None, ACCOUNT, allow_local_only=True, config_path=self.config_path
            )
        self.session = LocalVoiceSession(self.pilot, ACCOUNT)
        self.session.local_review_enabled = True
        self.session.local_reminders_enabled = True
        self.addCleanup(self.session.close)
        self.provider = fixture.TasksCreateFixture()
        self.provider.setUp()
        self.addCleanup(self.provider.doCleanups)
        self.provider.grant = self.pilot.tasks_create_manager.load(ACCOUNT)
        self.provider.journal = self.pilot.tasks_create_journal
        self.provider.now = self.now

    def turn(self, args=ARGS):
        text = host.PREFIX + json.dumps(args, ensure_ascii=False, separators=(",", ":"))
        generation, event, token = self.session.begin(text)
        return self.session.generate(text, generation, event, token)

    def propose(self, args=ARGS):
        r = self.turn(args)
        self.assertIsNotNone(r.get("action_id"), r)
        action = r["action_id"]
        task = self.store.task(action)
        self.assertEqual(task["state"], "proposed")
        self.assertEqual(task["args"]["arguments"], args)
        self.assertEqual(task["args"]["name"], CREATE)
        return action

    def approve(self, action):
        review = local_review.prepare(self.session, action)
        self.assertIsNotNone(review)
        self.assertEqual(local_review.approve(self.session, action, review["digest"]), "approved")
        task = self.store.task(action)
        self.provider.approval = host._approval(self.pilot, task, self.provider.grant)
        return review

    def no_carrier_and_no_model(self):
        with self.store.read_db() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM tasks WHERE kind='sms'").fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT count(*) FROM usage WHERE provider='model'").fetchone()[0], 0)

    def test_actual_complete_review_and_one_external_effect(self):
        self.assertEqual(
            host.lists(self.session, self.session.context_generation(), self.session.generation),
            {"list_ids": [LIST]},
        )
        self.assertNotIn(CREATE, self.pilot.model_capabilities(ACCOUNT))
        self.assertNotIn(CREATE, self.pilot.capabilities)
        action = self.propose()
        self.assertFalse(self.store.approve(ACCOUNT, action))
        self.assertFalse(local_review.run_approved(self.pilot, ACCOUNT, action))
        review = self.approve(action)
        self.assertEqual(review["arguments"], ARGS)
        self.assertIsNone(self.store.claim())
        with self.provider.server():
            self.assertTrue(local_review.run_approved(self.pilot, ACCOUNT, action))
            saved = self.store.task(action)
            self.assertEqual(saved["state"], "verified", saved)
            self.assertTrue(host.central_receipt_matches(saved["result"]))
            self.assertNotIn(TASK, json.dumps(saved["result"]))
            self.assertEqual(self.provider.methods(), ["GET", "GET", "POST", "GET", "GET", "GET"])
            self.assertEqual(self.provider.created[TASK]["title"], ARGS["title"])
            self.assertEqual(self.provider.created[TASK]["due"], "2027-02-03T00:00:00.000Z")
            self.assertFalse(local_review.run_approved(self.pilot, ACCOUNT, action))
            self.assertEqual(local_review.status(self.session, action)["state"], "verified")
            from imperium.pilot import studio_activity, studio_state

            snapshot = studio_state.snapshot(self.session, external_execution=True)
            self.assertTrue(snapshot["external_execution"])
            self.assertTrue(
                next(row for row in snapshot["tasks"] if row["id"] == action)["details_available"]
            )
            detail = studio_activity.detail(self.session, action, self.session.context_generation())
            self.assertEqual(detail["provider_reference"], TASK)
            self.assertEqual(detail["result"], saved["result"])
            history = json.dumps(self.store.history(ACCOUNT, for_reasoning=True), ensure_ascii=False)
            self.assertNotIn(ARGS["title"], history)
            self.assertNotIn(LIST, history)
            self.assertNotIn(TASK, history)
            self.assertEqual(self.provider.methods().count("POST"), 1)
        self.no_carrier_and_no_model()

    def test_denial_wrong_list_and_expired_review_no_requests(self):
        wrong = self.turn(ARGS | {"tasklist_id": "Other_list"})
        self.assertIsNone(wrong.get("action_id"), wrong)
        action = self.propose()
        review = local_review.prepare(self.session, action)
        self.assertEqual(local_review.approve(self.session, action, "d" * 64), "unavailable")
        self.assertEqual(local_review.approve(self.session, action, review["digest"]), "approved")
        self.now += 121
        self.assertFalse(local_review.run_approved(self.pilot, ACCOUNT, action))
        self.assertEqual(self.provider.calls, [])
        self.no_carrier_and_no_model()

    def test_lost_response_remains_uncertain_not_reissued(self):
        action = self.propose()
        self.approve(action)
        self.provider.post_mode = "malformed"
        with self.provider.server():
            self.assertTrue(local_review.run_approved(self.pilot, ACCOUNT, action))
            saved = self.store.task(action)
            self.assertEqual(saved["state"], "uncertain", saved)
            self.assertFalse(local_review.run_approved(self.pilot, ACCOUNT, action))
            self.assertEqual(self.provider.methods().count("POST"), 1)
            self.assertEqual(len(self.provider.created), 1)
            self.assertFalse(local_review.status(self.session, action)["verified"])
            repeated = self.turn()
            self.assertIsNone(repeated.get("action_id"), repeated)
            self.assertIn("unresolved", repeated["text"])
            # Uncertainty is durable across a new owner session, not only a UI flag.
            self.session.close()
            self.session = LocalVoiceSession(self.pilot, ACCOUNT)
            self.session.local_review_enabled = True
            self.addCleanup(self.session.close)
            repeated = self.turn()
            self.assertIsNone(repeated.get("action_id"), repeated)
            self.assertIn("unresolved", repeated["text"])
            distinct = self.turn(ARGS | {"title": "A different literal task"})
            self.assertIsNotNone(distinct.get("action_id"), distinct)
            self.assertEqual(self.provider.methods().count("POST"), 1)
        self.no_carrier_and_no_model()

    def test_revocation_before_and_after_acceptance(self):
        action = self.propose()
        self.approve(action)

        def revoke():
            state = fence.current_fence(self.store, ACCOUNT)
            fence.apply_change(
                self.store,
                NAMESPACE,
                ACCOUNT,
                state.admission_epoch,
                state.revision + 1,
                "revoked",
                expected_owner_epoch=state.owner_epoch,
            )

        self.provider.post_callback = revoke
        with self.provider.server():
            self.assertTrue(local_review.run_approved(self.pilot, ACCOUNT, action))
            saved = self.store.task(action)
            self.assertEqual(saved["state"], "uncertain", saved)
            self.assertEqual(self.provider.methods().count("POST"), 1)
            self.assertIsNone(local_review.status(self.session, action))
            self.assertFalse(local_review.run_approved(self.pilot, ACCOUNT, action))
        self.no_carrier_and_no_model()

    def test_offline_and_invalid_profile_denied(self):
        with self.assertRaises(ValueError):
            build_owner_pilot(self.config, self.store, None, ACCOUNT, allow_local_only=True, offline=True)
        offline = build_owner_pilot(
            {"state_directory": self.path}, self.store, None, ACCOUNT, allow_local_only=True, offline=True
        )
        self.assertIsNone(host.grant_current(offline, ACCOUNT))
        self.assertIsNone(getattr(offline, "tasks_create_manager", None))


if __name__ == "__main__":
    unittest.main()
