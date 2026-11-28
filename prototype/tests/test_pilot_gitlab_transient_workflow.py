"""Actual checked GitLab OAuth/GraphQL HTTP through exact transient review."""

from contextlib import contextmanager
import json
import unittest
from unittest.mock import patch

from cryptography.fernet import Fernet
from imperium.pilot import gitlab_provider as p, local_review, studio_activity, studio_read_targets, transient_read
from imperium.pilot.gitlab_connection import GitLabConnectionStore
from imperium.pilot.config import build_gitlab_services, configured_gitlab_capabilities
from imperium.pilot.local_voice import LocalVoiceSession
from imperium.pilot.store import Store
from imperium.pilot.studio_owner import build_owner_pilot
from test_pilot_exact_owner_reads import NoReadyModel
import test_pilot_gitlab_provider as fixture
import test_pilot_google_tasks_workflow as peers


META = f'Read GitLab project metadata for project path "{fixture.PATH}"'
EXACT = f'Read GitLab issues from project path "{fixture.PATH}" limit 2'


class GitLabTransientWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.peer = peers.TasksWorkflowTests()
        self.peer.setUp()
        self.addCleanup(self.peer.doCleanups)
        self.f = self.peer.f
        self.store, self.account = self.f.store, self.f.account
        self.manager = GitLabConnectionStore(
            self.f.path / "gitlab", Fernet.generate_key(),
            current_epoch=lambda owner: self.store.read_admission_epoch(p.NAMESPACE, owner),
            on_change=self.store.apply_external_read_connection_change, clock=lambda: self.f.now,
        )
        self.manager.publish(self.account, expected_revision=0, expected_epoch=self.epoch(), credentials=self.credentials())
        self.http_session = None
        self.f.pilot.gitlab_manager = self.manager
        self.f.pilot.gitlab_connector = self.connector
        self.f.pilot.gitlab_capabilities = dict(p.CAPABILITIES)
        self.f.pilot.capabilities.update(p.CAPABILITIES)
        self.f.pilot.reasoner = NoReadyModel()
        self.f.pilot.daily_model_calls = 0

    def credentials(self):
        return {
            "subject": fixture.SUBJECT, "client_id": fixture.CLIENT, "scopes": sorted(p.SCOPES),
            "projects": [{"full_path": fixture.PATH, "project_id": fixture.PROJECT}],
            "access_token": fixture.TOKEN, "expires_at": self.f.now + 600,
        }

    def epoch(self):
        return self.store.read_admission_epoch(p.NAMESPACE, self.account)

    def revoke(self):
        return self.manager.revoke(self.account, expected_revision=self.manager.revision(self.account), expected_epoch=self.epoch())

    def connector(self, account, grant):
        if self.http_session is None:
            raise AssertionError("unexpected GitLab HTTP")
        return p.GitLabReadConnector(
            account, grant.subject, grant.client_id, grant.revision, grant.account_epoch,
            self.manager.load, session=self.http_session, clock=lambda: self.f.now, transient_output=True,
        )

    def token(self):
        return fixture.token(fixture.token_value(created_at=int(self.f.now) - 6600))

    def page_reads(self):
        return [self.token(), fixture.project(), fixture.page([fixture.issue()], continuation=True), fixture.project(), self.token()]

    def metadata_reads(self):
        return [self.token(), fixture.project(), fixture.project(), self.token()]

    @contextmanager
    def server(self, responses=None):
        server = fixture.FixtureServer(responses if responses is not None else self.page_reads())
        self.http_session = fixture.LocalSession(server)
        try:
            yield server
            self.assertFalse(server.unexpected)
            self.assertEqual(server.responses, [])
        finally:
            self.http_session.close()
            self.http_session = None
            server.close()

    def session(self):
        self.f.pilot.sms_adapter = None
        session = LocalVoiceSession(self.f.pilot, self.account)
        self.addCleanup(session.close)
        session.local_review_enabled = True
        return session

    def approve(self, session, text=EXACT):
        reply = session.generate(text, *session.begin(text))
        self.assertEqual(reply["timing"]["model_ms"], 0)
        self.assertEqual(reply["timing"]["planning_path"], "gitlab-exact-owner-read-review", reply)
        action = reply["action_id"]
        review = local_review.prepare(session, action)
        self.assertEqual(review["arguments"], fixture.PAGE_ARGS if text == EXACT else fixture.META_ARGS)
        self.assertEqual(local_review.approve(session, action, review["digest"]), "approved")
        slot = transient_read.capture(session, action, p.NAMESPACE, p.PROVIDER)
        self.assertIsNotNone(slot)
        self.addCleanup(slot.close)
        return action, slot

    def assert_no_source_persistence(self):
        with self.store.read_db() as db:
            dump = "\n".join(db.iterdump())
        for value in (fixture.PRIVATE_PROJECT, fixture.PRIVATE_ISSUE, fixture.TOKEN, fixture.ISSUE,
                      fixture.PROJECT, fixture.SUBJECT, fixture.DUE, fixture.ACTIVITY,
                      '"token_before"', '"project_before_response"', '"page_response"'):
            self.assertNotIn(value, dump)

    def test_actual_page_one_use_generic_audit_peer_preserved(self):
        session = self.session()
        peer = self.peer.manager.load(self.account)
        chooser = studio_read_targets.project(session, p.NAMESPACE, session.context_generation(), session.generation)
        self.assertEqual(chooser["targets"][0]["commands"], [
            {"label": "Prepare project metadata", "text": META},
            {"label": "Prepare 10-issue metadata", "text": EXACT.replace("limit 2", "limit 10")},
        ])
        with self.server() as server:
            action, slot = self.approve(session)
            self.assertFalse(server.calls)
            self.assertFalse(local_review.run_approved(self.f.pilot, self.account, action))
            self.assertFalse(server.calls)
            self.assertTrue(local_review.run_approved(self.f.pilot, self.account, action, transient=slot))
            task = self.store.task(action)
            self.assertEqual(task["state"], "verified", task)
            self.assertEqual(task["result"], {"provider": p.PROVIDER, "operation": p.ISSUES_LIST,
                "verified": True, "retrieved_at": p._utc(self.f.now), "provider_metadata_persisted": False})
            self.assertEqual(len(server.calls), 5)
            self.assert_no_source_persistence()
            with session.lock:
                frame = slot.consume()
                self.assertTrue(slot.presentation_current())
            self.assertEqual(frame["projection"]["project"]["name"]["text"], fixture.PRIVATE_PROJECT)
            self.assertEqual(frame["projection"]["issues"][0]["title"]["text"], fixture.PRIVATE_ISSUE)
            self.assertNotIn(fixture.ISSUE, json.dumps(frame))
            self.assertIsNone(slot.consume())
            status = local_review.status(session, action)
            self.assertTrue(status["verified"])
            self.assertIsNone(status["receipt"])
            self.assertEqual(studio_activity.detail(session, action, session.context_generation())["result"], task["result"])
            self.assertFalse(local_review.run_approved(self.f.pilot, self.account, action, transient=slot))
        self.assertEqual(self.f.pilot.reasoner.calls, 0)
        self.assertEqual(self.revoke(), 2)
        self.assertIsNone(self.manager.load(self.account))
        self.assertEqual(self.peer.manager.load(self.account), peer)
        self.assertIsNone(self.store.task(action)["result"])

    def test_sms_no_action_and_scope_loss_no_http(self):
        self.assertEqual(self.f.ingest(EXACT), "accepted")
        self.f.drain()
        self.assertTrue(any("local VANCE Studio" in row["body"] for row in self.f.sent))
        with self.store.read_db() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM tasks WHERE kind='action'").fetchone()[0], 0)
        session = self.session()
        action, slot = self.approve(session)
        session.interrupt()
        with patch("requests.Session.send", side_effect=AssertionError("unexpected HTTP")) as outbound:
            local_review.run_approved(self.f.pilot, self.account, action, transient=slot)
            outbound.assert_not_called()
        self.assertIsNone(slot.consume())
        self.assert_no_source_persistence()

    def test_retention_config_key_and_no_model_catalog(self):
        ref = "VANCE_GITLAB_FIXTURE_ENCRYPTION_KEY"
        profile = {"enabled": True, "operations": list(p.CAPABILITIES), "encryption_key_env": ref}
        path = self.f.path / "gitlab-config"
        config = {"state_directory": str(path), "gitlab": profile}
        with self.assertRaisesRegex(ValueError, "invalid-gitlab-profile"):
            configured_gitlab_capabilities(config)
        profile["metadata_retention"] = "transient-only"
        store = Store(path / "pilot.sqlite3", clock=lambda: self.f.now)
        store.register("owner", "+15555550101", "+15555550202", "AC" + "a" * 32, "America/Chicago")
        store.set_provisioned("owner", verified=True)
        with store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
        with patch.dict("os.environ", {ref: Fernet.generate_key().decode()}):
            manager, _, capabilities = build_gitlab_services(config, store)
            self.assertEqual(capabilities, p.CAPABILITIES)
            manager.publish("owner", expected_revision=0, expected_epoch=store.read_admission_epoch(p.NAMESPACE, "owner"), credentials=self.credentials())
            pilot = build_owner_pilot(config, store, None, "owner")
            self.addCleanup(pilot.close)
            self.assertEqual(pilot.gitlab_capabilities, p.CAPABILITIES)
            self.assertNotIn(p.ISSUES_LIST, pilot.model_capabilities("owner"))


if __name__ == "__main__":
    unittest.main()
