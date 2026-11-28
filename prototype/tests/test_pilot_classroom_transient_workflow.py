"""Actual Classroom checked HTTP through explicit transient-only local review."""

from contextlib import contextmanager
import json
import unittest
from unittest.mock import patch

from cryptography.fernet import Fernet
from imperium.pilot import (
    google_classroom_provider as p,
    local_review,
    studio_activity,
    studio_read_targets,
    transient_read,
)
from imperium.pilot.config import build_classroom_services, configured_classroom_capabilities
from imperium.pilot.google_classroom_connection import GoogleClassroomConnectionStore
from imperium.pilot.local_voice import LocalVoiceSession
from imperium.pilot.store import Store, utc
from imperium.pilot.studio_owner import build_owner_pilot
from test_pilot_exact_owner_reads import NoReadyModel
import test_pilot_google_classroom_provider as fixture
import test_pilot_google_tasks_workflow as peers


META = f"Read Google Classroom metadata for course ID {fixture.COURSE}"
EXACT = f"Read Google Classroom coursework from course ID {fixture.COURSE} limit 2"


class ClassroomTransientWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.peer = peers.TasksWorkflowTests()
        self.peer.setUp()
        self.addCleanup(self.peer.doCleanups)
        self.f = self.peer.f
        self.store, self.account = self.f.store, self.f.account
        self.manager = GoogleClassroomConnectionStore(
            self.f.path / "google-classroom",
            Fernet.generate_key(),
            current_epoch=lambda owner: self.store.read_admission_epoch(p.NAMESPACE, owner),
            on_change=self.store.apply_external_read_connection_change,
            clock=lambda: self.f.now,
        )
        self.manager.publish(
            self.account, expected_revision=0, expected_epoch=self.epoch(), credentials=self.credentials()
        )
        self.http_session = None
        self.f.pilot.google_classroom_manager = self.manager
        self.f.pilot.google_classroom_connector = self.connector
        self.f.pilot.google_classroom_capabilities = dict(p.CAPABILITIES)
        self.f.pilot.capabilities.update(p.CAPABILITIES)
        self.f.pilot.reasoner = NoReadyModel()
        self.f.pilot.daily_model_calls = 0

    def credentials(self):
        return {
            "subject": fixture.SUBJECT,
            "scopes": sorted(p.SCOPES),
            "course_ids": [fixture.COURSE],
            "access_token": fixture.TOKEN,
            "expires_at": self.f.now + 3600,
        }

    def epoch(self):
        return self.store.read_admission_epoch(p.NAMESPACE, self.account)

    def revoke(self):
        return self.manager.revoke(
            self.account, expected_revision=self.manager.revision(self.account), expected_epoch=self.epoch()
        )

    def connector(self, account, grant):
        if self.http_session is None:
            raise AssertionError("unexpected Classroom HTTP")
        return p.GoogleClassroomConnector(
            account,
            grant.subject,
            grant.revision,
            grant.account_epoch,
            self.manager.load,
            session=self.http_session,
            clock=lambda: self.f.now,
            transient_output=True,
        )

    @contextmanager
    def server(self, responses=None):
        server = fixture.FixtureServer(
            responses
            if responses is not None
            else fixture.page_reads([fixture.work()], continuation=fixture.CONTINUATION)
        )
        server.thread.start()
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
        self.assertEqual(reply["timing"]["planning_path"], "classroom-exact-owner-read-review")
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
        for value in (
            fixture.PRIVATE_COURSE,
            fixture.PRIVATE_TITLE,
            fixture.PRIVATE_DOMAIN,
            fixture.TOKEN,
            fixture.WORK,
            fixture.OTHER,
            fixture.CONTINUATION,
            fixture.MEMBERSHIP_CONTINUATION,
            '"enrollment_before"',
            '"course_before_response"',
            '"page_response"',
        ):
            self.assertNotIn(value, dump)

    def test_actual_checked_metadata_page_is_one_use_transient_only(self):
        session = self.session()
        peer = self.peer.manager.load(self.account)
        page = studio_read_targets.project(
            session, p.NAMESPACE, session.context_generation(), session.generation
        )
        self.assertEqual(
            page["targets"][0]["commands"],
            [
                {"label": "Prepare course metadata", "text": META},
                {"label": "Prepare coursework metadata", "text": EXACT.replace("limit 2", "limit 10")},
            ],
        )
        with self.server() as http:
            action, slot = self.approve(session)
            self.assertFalse(http.calls)
            self.assertFalse(local_review.run_approved(self.f.pilot, self.account, action))
            self.assertFalse(http.calls)
            self.assertTrue(local_review.run_approved(self.f.pilot, self.account, action, transient=slot))
            saved = self.store.task(action)
            self.assertEqual(saved["state"], "verified", saved)
            self.assertEqual(
                saved["result"],
                {
                    "provider": p.PROVIDER,
                    "operation": p.COURSEWORK_LIST,
                    "verified": True,
                    "retrieved_at": p._utc(self.f.now),
                    "provider_metadata_persisted": False,
                },
            )
            self.assertEqual(len(http.calls), 7)
            self.assert_no_source_persistence()
            with session.lock:
                frame = slot.consume()
                self.assertTrue(slot.presentation_current())
            self.assertEqual(frame["projection"]["course"]["name"]["text"], fixture.PRIVATE_COURSE)
            self.assertEqual(frame["projection"]["coursework"][0]["title"]["text"], fixture.PRIVATE_TITLE)
            self.assertEqual(frame["projection"]["coursework_count"], 1)
            self.assertNotIn(fixture.WORK, json.dumps(frame))
            self.assertIsNone(slot.consume())
            status = local_review.status(session, action)
            self.assertTrue(status["verified"])
            self.assertIsNone(status["receipt"])
            detail = studio_activity.detail(session, action, session.context_generation())
            self.assertEqual(detail["result"], saved["result"])
            self.assertNotIn(fixture.PRIVATE_TITLE, json.dumps(detail))
            self.assertFalse(local_review.run_approved(self.f.pilot, self.account, action, transient=slot))
        self.assertEqual(self.f.pilot.reasoner.calls, 0)
        self.assertEqual(self.revoke(), 2)
        self.assertIsNone(self.manager.load(self.account))
        self.assertIsNone(self.store.task(action)["result"])
        self.assertEqual(self.peer.manager.load(self.account), peer)

    def test_sms_and_raw_durable_receipt_cannot_dispatch_or_publish(self):
        self.assertEqual(self.f.ingest(EXACT), "accepted")
        self.f.drain()
        self.assertTrue(any("local VANCE Studio" in row["body"] for row in self.f.sent))
        with self.store.read_db() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM tasks WHERE kind='action'").fetchone()[0], 0)
        session = self.session()
        action, slot = self.approve(session)
        task = local_review._claim(self.f.pilot, self.account, action)
        raw = {
            "provider": p.PROVIDER,
            "operation": p.COURSEWORK_LIST,
            "verified": True,
            "data": {"private": fixture.PRIVATE_TITLE},
        }
        audit = {
            "provider": p.PROVIDER,
            "operation": p.COURSEWORK_LIST,
            "verified": True,
            "retrieved_at": utc(self.f.now),
            "provider_metadata_persisted": False,
        }
        self.assertFalse(self.store.finish(task, "verified", result=raw, transient_audit=True))
        self.assertFalse(self.store.finish(task, "verified", result=audit))
        self.assertFalse(
            self.store.finish(
                task, "verified", result=audit, transient_audit=True, reply=fixture.PRIVATE_TITLE
            )
        )
        self.assertFalse(self.store.finish(task, "failed", result=raw))
        self.assertEqual(self.store.task(action)["state"], "running")
        self.assertTrue(self.store.finish(task, "failed", error="fixture-refused"))
        self.assert_no_source_persistence()
        self.assertFalse(
            slot.publish({"metadata_retention": "transient-only", "private": fixture.PRIVATE_TITLE}, audit)
        )

    def test_scope_loss_after_approval_before_dispatch_no_http(self):
        session = self.session()
        action, slot = self.approve(session)
        session.interrupt()
        with patch(
            "requests.Session.send", side_effect=AssertionError("unexpected provider HTTP")
        ) as outbound:
            local_review.run_approved(self.f.pilot, self.account, action, transient=slot)
            outbound.assert_not_called()
        self.assertIsNone(slot.consume())
        self.assert_no_source_persistence()

    def test_explicit_config_retention_profile_and_independent_key(self):
        path = self.f.path / "classroom-config"
        ref = "VANCE_GOOGLE_CLASSROOM_FIXTURE_ENCRYPTION_KEY"
        profile = {"enabled": True, "operations": list(p.CAPABILITIES), "encryption_key_env": ref}
        config = {"state_directory": str(path), "google_classroom": profile}
        with self.assertRaisesRegex(ValueError, "invalid-classroom-profile"):
            configured_classroom_capabilities(config)
        config = config | {"google_classroom": profile | {"metadata_retention": "transient-only"}}
        store = Store(path / "pilot.sqlite3", clock=lambda: self.f.now)
        store.register("owner", "+15555550101", "+15555550202", "AC" + "a" * 32, "America/Chicago")
        store.set_provisioned("owner", verified=True)
        with store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
        with patch.dict("os.environ", {ref: Fernet.generate_key().decode()}):
            manager, _, offered = build_classroom_services(config, store)
            self.assertEqual(offered, p.CAPABILITIES)
            manager.publish(
                "owner",
                expected_revision=0,
                expected_epoch=store.read_admission_epoch(p.NAMESPACE, "owner"),
                credentials=self.credentials(),
            )
            pilot = build_owner_pilot(config, store, None, "owner")
            self.addCleanup(pilot.close)
            self.assertEqual(pilot.google_classroom_capabilities, p.CAPABILITIES)
            self.assertNotIn(p.COURSEWORK_LIST, pilot.model_capabilities("owner"))


if __name__ == "__main__":
    unittest.main()
