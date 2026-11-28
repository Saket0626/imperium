"""Independent Outlook Calendar exact reads through the shared durable executor."""

from contextlib import contextmanager
import json
import unittest
from unittest.mock import patch

from cryptography.fernet import Fernet
from imperium.pilot import (
    outlook_calendar_provider as p,
    local_review,
    studio_activity,
    studio_read_targets,
    studio_state,
)
from imperium.pilot.config import build_outlook_calendar_services, configured_outlook_calendar_capabilities
from imperium.pilot.outlook_calendar_connection import OutlookCalendarConnectionStore
from imperium.pilot.local_voice import LocalVoiceSession
from imperium.pilot.reply_guard import present
from imperium.pilot.studio_owner import build_owner_pilot
from imperium.pilot.store import Store
from test_pilot_exact_owner_reads import NoReadyModel
from test_pilot_offline_owner import LocalModel
import test_pilot_google_slides_workflow as peers
import test_pilot_outlook_calendar_provider as fixture


META = f'Read Outlook Calendar metadata for calendar ID "{fixture.CALENDAR}"'
EXACT = f'Read Outlook Calendar events from calendar ID "{fixture.CALENDAR}" from {fixture.START} to {fixture.END} limit 2'


class OutlookCalendarWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.peer = peers.SlidesWorkflowTests()
        self.peer.setUp()
        self.addCleanup(self.peer.doCleanups)
        self.f = self.peer.f
        self.store, self.account = self.f.store, self.f.account
        self.manager = OutlookCalendarConnectionStore(
            self.f.path / "outlook-calendar",
            Fernet.generate_key(),
            current_epoch=lambda owner: self.store.read_admission_epoch(p.NAMESPACE, owner),
            on_change=self.store.apply_external_read_connection_change,
            clock=lambda: self.f.now,
        )
        self.manager.publish(
            self.account, expected_revision=0, expected_epoch=self.epoch(), credentials=self.credentials()
        )
        self.http_session = None
        self.f.pilot.outlook_calendar_manager = self.manager
        self.f.pilot.outlook_calendar_connector = self.connector
        self.f.pilot.outlook_calendar_capabilities = dict(p.CAPABILITIES)
        self.f.pilot.capabilities.update(p.CAPABILITIES)

    def credentials(self):
        return {
            "subject": fixture.SUBJECT,
            "tenant_id": fixture.TENANT,
            "scopes": sorted(p.SCOPES),
            "calendar_ids": [fixture.CALENDAR],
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
            raise AssertionError("Missing Outlook Calendar loopback fixture")
        return p.OutlookCalendarConnector(
            account,
            grant.subject,
            grant.tenant_id,
            grant.revision,
            grant.account_epoch,
            self.manager.load,
            session=self.http_session,
            clock=lambda: self.f.now,
        )

    @contextmanager
    def server(self, responses=None):
        if responses is None:
            responses = fixture.page_reads(
                [
                    fixture.event(1, type="occurrence"),
                    fixture.event(2, subject=fixture.PRIVATE_SUBJECT, sensitivity="private"),
                ],
                continuation=fixture.CONTINUATION,
            )
        server = fixture.FixtureServer(responses)
        self.http_session = fixture.LocalSession(server)
        try:
            yield server
            self.assertFalse(server.unexpected)
            self.assertEqual(server.responses, [])
            self.assertTrue(all(row["method"] == "GET" for row in server.calls))
        finally:
            self.http_session.close()
            self.http_session = None
            server.close()

    def action_count(self):
        with self.store.read_db() as db:
            return db.execute("SELECT COUNT(*) FROM tasks WHERE kind='action'").fetchone()[0]

    def disable_model(self):
        self.model = NoReadyModel()
        self.f.pilot.reasoner = self.model
        self.f.pilot.daily_model_calls = 0

    def no_model(self):
        self.assertEqual(self.model.calls, 0)
        self.assertFalse(self.f.reasoning.calls)
        with self.store.read_db() as db:
            self.assertEqual(
                db.execute(
                    "SELECT COUNT(*) FROM usage WHERE provider IN ('reasoning','reasoning-tokens')"
                ).fetchone()[0],
                0,
            )

    def test_signed_exact_metadata_and_event_window_no_model_or_early_read(self):
        f = self.f
        self.disable_model()
        peer = self.peer.manager.load(self.account)
        self.assertEqual(f.ingest(EXACT, signed=False), "refused")
        self.assertEqual(f.ingest(EXACT, sender="+15555550999"), "refused")
        self.assertNotIn(p.EVENTS_LIST, f.pilot.model_capabilities(self.account))
        for text, operation, args, responses, count in (
            (META, p.CALENDAR_GET, fixture.CALENDAR_ARGS, fixture.metadata_reads(), 5),
            (EXACT, p.EVENTS_LIST, fixture.PAGE_ARGS, None, 7),
        ):
            with self.subTest(operation=operation), self.server(responses) as http:
                action = f.plan(text, operation, args)
                self.assertEqual(action["state"], "proposed")
                self.assertEqual(action["args"]["arguments"], args)
                f.drain()
                self.assertFalse(http.calls)
                self.assertEqual(f.ingest("APPROVE " + action["id"], signed=False), "refused")
                self.assertEqual(f.ingest("APPROVE " + action["id"]), "accepted")
                f.drain()
                saved = self.store.task(action["id"])
                self.assertEqual(saved["state"], "verified", saved)
                self.assertEqual(len(http.calls), count)
                if operation == p.EVENTS_LIST:
                    data = saved["result"]["data"]
                    self.assertFalse(data["complete"])
                    self.assertFalse(data["coverage"]["availability_verified"])
                    self.assertEqual(data["start_at"], fixture.START)
                    self.assertEqual(data["events"][0]["subject"]["text"], fixture.NORMAL)
                    self.assertTrue(data["events"][1]["subject_redacted"])
                    self.assertIsNone(data["events"][1]["subject"])
                    for literal in (fixture.PRIVATE_SUBJECT, fixture.CONTINUATION, "PRIVATE_CONTINUATION"):
                        self.assertNotIn(literal, json.dumps(saved))
                self.assertNotIn(fixture.NORMAL, json.dumps(f.sent))
                self.assertNotIn(
                    fixture.NORMAL, json.dumps(self.store.history(self.account, for_reasoning=True))
                )
                f.ingest("APPROVE " + action["id"])
                f.drain()
                self.assertEqual(len(http.calls), count)
        self.no_model()
        self.revoke()
        self.assertIsNone(self.store.task(action["id"])["result"])
        self.assertEqual(self.peer.manager.load(self.account), peer)

    def test_wrong_calendar_or_ambiguous_offset_never_authorizes_old_google_or_mail(self):
        f = self.f
        for text in (
            EXACT.replace(fixture.CALENDAR, fixture.OTHER),
            EXACT.replace("-06:00", ""),
            EXACT + " and send email",
            EXACT.replace(fixture.END, "2027-01-01T00:00:00-06:00"),
            "Read Outlook Calendar events for tomorrow",
        ):
            self.assertEqual(f.ingest(text), "accepted")
            f.drain()
            self.assertEqual(self.action_count(), 0)
        self.assertFalse(f.google_http.calls)
        self.assertEqual(
            present("I retrieved your Outlook Calendar events.", {}, channel="sms", user_text=EXACT).reason,
            "source-result",
        )
        self.assertIsNone(
            present(
                "An Outlook Calendar event has a time.",
                {},
                channel="sms",
                user_text="What is Outlook Calendar?",
            ).reason
        )
        self.revoke()
        f.pilot.outlook_calendar_capabilities = {}
        for operation in p.CAPABILITIES:
            f.pilot.capabilities.pop(operation)
        f.pilot.outlook_calendar_manager = f.pilot.outlook_calendar_connector = None
        before = len(f.reasoning.calls)
        f.ingest(EXACT)
        f.drain()
        self.assertEqual(len(f.reasoning.calls), before)
        self.assertTrue(any("Outlook Calendar read isn't available" in row["body"] for row in f.sent))

    def test_studio_calendar_metadata_chooser_and_explicit_window_review(self):
        self.disable_model()
        f = self.f
        f.pilot.sms_adapter = None
        session = LocalVoiceSession(f.pilot, self.account)
        self.addCleanup(session.close)
        session.local_review_enabled = True
        self.assertEqual(
            studio_state.snapshot(session, external_execution=True)["outlook_calendar"]["state"], "connected"
        )
        page = studio_read_targets.project(
            session, p.NAMESPACE, session.context_generation(), session.generation
        )
        self.assertEqual(
            page["targets"][0]["commands"], [{"label": "Prepare calendar metadata", "text": META}]
        )
        self.assertNotIn(fixture.SUBJECT, json.dumps(page))
        self.assertNotIn(fixture.TOKEN, json.dumps(page))
        self.assertEqual(self.action_count(), 0)
        with self.server() as http:
            reply = session.generate(EXACT, *session.begin(EXACT))
            action = reply["action_id"]
            self.assertEqual(reply["timing"]["model_ms"], 0)
            self.assertEqual(reply["timing"]["planning_path"], "outlook-calendar-exact-owner-read-review")
            review = local_review.prepare(session, action)
            self.assertEqual(review["arguments"], fixture.PAGE_ARGS)
            self.assertFalse(http.calls)
            self.assertEqual(local_review.approve(session, action, review["digest"]), "approved")
            self.assertTrue(local_review.run_approved(f.pilot, self.account, action))
            status = local_review.status(session, action)
            self.assertTrue(status["verified"])
            self.assertNotIn(fixture.NORMAL, status["receipt"])
            detail = studio_activity.detail(session, action, 0)["result"]
            self.assertIn(fixture.NORMAL, json.dumps(detail))
            self.assertNotIn(fixture.PRIVATE_SUBJECT, json.dumps(detail))
            self.assertFalse(local_review.run_approved(f.pilot, self.account, action))
            self.assertEqual(len(http.calls), 7)
        self.no_model()
        session.close()
        model = LocalModel()
        offline = build_owner_pilot(
            {"state_directory": str(f.path)},
            self.store,
            model,
            self.account,
            daily_model_calls=30,
            allow_local_only=True,
            offline=True,
        )
        self.addCleanup(offline.close)
        private = LocalVoiceSession(offline, self.account)
        self.addCleanup(private.close)
        private.local_review_enabled = True
        self.assertIsNone(studio_activity.detail(private, action, 0))
        self.assertNotIn("outlook_calendar", studio_state.snapshot(private, external_execution=True))
        with patch("requests.Session.send", side_effect=AssertionError("offline provider call")) as outbound:
            answer = private.generate(EXACT, *private.begin(EXACT))
            self.assertIn("connected apps", answer["text"])
            self.assertFalse(model.calls)
            outbound.assert_not_called()

    def test_independent_runtime_and_key(self):
        path = self.f.path / "calendar-config"
        ref = "VANCE_OUTLOOK_CALENDAR_FIXTURE_ENCRYPTION_KEY"
        config = {
            "state_directory": str(path),
            "outlook_calendar": {
                "enabled": True,
                "operations": list(p.CAPABILITIES),
                "encryption_key_env": ref,
            },
        }
        store = Store(path / "pilot.sqlite3", clock=lambda: self.f.now)
        store.register("owner", "+15555550101", "+15555550202", "AC" + "a" * 32, "America/Chicago")
        store.set_provisioned("owner", verified=True)
        with store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
        key = Fernet.generate_key().decode()
        with patch.dict("os.environ", {ref: key, "VANCE_OTHER_KEY": key}):
            manager, _, offered = build_outlook_calendar_services(config, store)
            self.assertEqual(offered, p.CAPABILITIES)
            manager.publish(
                "owner",
                expected_revision=0,
                expected_epoch=store.read_admission_epoch(p.NAMESPACE, "owner"),
                credentials=self.credentials(),
            )
            pilot = build_owner_pilot(config, store, None, "owner")
            self.addCleanup(pilot.close)
            self.assertEqual(pilot.outlook_calendar_capabilities, p.CAPABILITIES)
            with self.assertRaisesRegex(ValueError, "outlook-calendar-key-not-independent"):
                build_outlook_calendar_services(
                    config | {"outlook_mail": {"encryption_key_env": "VANCE_OTHER_KEY"}}, store
                )
        with self.assertRaisesRegex(ValueError, "invalid-outlook-calendar-profile"):
            configured_outlook_calendar_capabilities(
                config
                | {
                    "outlook_calendar": config["outlook_calendar"]
                    | {"operations": ["outlook-calendar.write"]}
                }
            )


if __name__ == "__main__":
    unittest.main()
