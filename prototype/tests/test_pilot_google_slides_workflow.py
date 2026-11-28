"""Reviewed Slides reads through the authenticated shared pilot and exact host.

Only provider HTTP is synthetic; grant, planner, journal and receipt are live
local code. No external account or provider is contacted.
"""

from contextlib import contextmanager
import json
import unittest
from unittest.mock import patch

from cryptography.fernet import Fernet
from imperium.pilot import (
    google_slides_provider as p,
    local_review,
    studio_activity,
    studio_read_targets,
    studio_state,
)
from imperium.pilot.config import build_slides_services, configured_slides_capabilities
from imperium.pilot.google_slides_connection import GoogleSlidesConnectionStore
from imperium.pilot.local_voice import LocalVoiceSession
from imperium.pilot.reply_guard import present
from imperium.pilot.studio_owner import build_owner_pilot
from imperium.pilot.store import Store
from test_pilot_exact_owner_reads import NoReadyModel
from test_pilot_offline_owner import LocalModel
import test_pilot_dropbox_workflow as peers
import test_pilot_google_slides_provider as fixture


META = f"Read Google Slides metadata for presentation ID {fixture.PRESENTATION}"
EXACT = f"Read Google Slides text from presentation ID {fixture.PRESENTATION} page ID {fixture.PAGE}"


class SlidesWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.peer = peers.DropboxWorkflowTests()
        self.peer.setUp()
        self.addCleanup(self.peer.doCleanups)
        self.f = self.peer.f
        self.store, self.account = self.f.store, self.f.account
        self.manager = GoogleSlidesConnectionStore(
            self.f.path / "google-slides",
            Fernet.generate_key(),
            current_epoch=lambda owner: self.store.read_admission_epoch(p.NAMESPACE, owner),
            on_change=self.store.apply_external_read_connection_change,
            clock=lambda: self.f.now,
        )
        self.manager.publish(
            self.account, expected_revision=0, expected_epoch=self.epoch(), credentials=self.credentials()
        )
        self.http_session = None
        self.f.pilot.google_slides_manager = self.manager
        self.f.pilot.google_slides_connector = self.connector
        self.f.pilot.google_slides_capabilities = dict(p.CAPABILITIES)
        self.f.pilot.capabilities.update(p.CAPABILITIES)

    def credentials(self):
        return {
            "subject": fixture.SUBJECT,
            "scopes": sorted(p.SCOPES),
            "presentations": [
                {"presentation_id": fixture.PRESENTATION, "page_ids": [fixture.PAGE]},
                {"presentation_id": fixture.OTHER, "page_ids": []},
            ],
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
            raise AssertionError("Missing Slides loopback fixture")
        return p.GoogleSlidesConnector(
            account,
            grant.subject,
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
                fixture.page(
                    fixture.shape(fixture.SHAPE, fixture.literal(fixture.PRIVATE_TEXT)), revision=None
                ),
                before=fixture.metadata(revision=None),
            )
        server = fixture.FixtureServer(responses)
        session = fixture.LocalSession(server)
        self.http_session = session
        try:
            yield server
            self.assertFalse(server.unexpected)
            self.assertEqual(server.responses, [])
            self.assertTrue(all(row["method"] == "GET" for row in server.calls))
        finally:
            self.http_session = None
            session.close()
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

    def test_signed_exact_metadata_and_page_no_model_no_early_read(self):
        f = self.f
        self.disable_model()
        peer = self.peer.manager.load(self.account)
        self.assertEqual(f.ingest(EXACT, signed=False), "refused")
        self.assertEqual(f.ingest(EXACT, sender="+15555550999"), "refused")
        self.assertNotIn(p.PAGE_READ, f.pilot.model_capabilities(self.account))
        for text, operation, args, responses, count in (
            (META, p.PRESENTATION_GET, fixture.META_ARGS, fixture.metadata_reads(), 3),
            (EXACT, p.PAGE_READ, fixture.PAGE_ARGS, None, 5),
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
                if operation == p.PAGE_READ:
                    self.assertFalse(saved["result"]["data"]["complete"])
                    self.assertIn(
                        fixture.PRIVATE_TEXT, saved["result"]["data"]["page"]["runs"][0]["text"]["text"]
                    )
                    self.assertEqual(saved["result"]["data"]["page"]["revision_state"], "not-provided")
                self.assertNotIn(fixture.PRIVATE_TITLE, json.dumps(f.sent))
                self.assertNotIn(
                    fixture.PRIVATE_TEXT, json.dumps(self.store.history(self.account, for_reasoning=True))
                )
                f.ingest("APPROVE " + action["id"])
                f.drain()
                self.assertEqual(len(http.calls), count)
        self.no_model()
        self.revoke()
        self.assertIsNone(self.store.task(action["id"])["result"])
        self.assertEqual(self.peer.manager.load(self.account), peer)

    def test_exact_wrong_pair_compound_unconfigured_and_claims(self):
        f = self.f
        for text in (
            EXACT.replace(fixture.PAGE, fixture.SECOND),
            EXACT.replace(fixture.PRESENTATION, fixture.OTHER),
            EXACT + " and email Sam",
            "Read Google Slides from my work deck",
        ):
            self.assertEqual(f.ingest(text), "accepted")
            f.drain()
            self.assertEqual(self.action_count(), 0)
        self.assertEqual(
            present(
                "I retrieved your Google Slides presentation.", {}, channel="sms", user_text=EXACT
            ).reason,
            "source-result",
        )
        self.assertIsNone(
            present(
                "A Google Slides presentation has slides.",
                {},
                channel="sms",
                user_text="What is Google Slides?",
            ).reason
        )
        self.revoke()
        f.pilot.google_slides_capabilities = {}
        for operation in p.CAPABILITIES:
            f.pilot.capabilities.pop(operation)
        f.pilot.google_slides_manager = f.pilot.google_slides_connector = None
        before = len(f.reasoning.calls)
        f.ingest(EXACT)
        f.drain()
        self.assertEqual(len(f.reasoning.calls), before)
        self.assertTrue(any("Google Slides read isn't available" in row["body"] for row in f.sent))

    def test_chooser_exact_pair_masks_and_review_no_provider_or_model(self):
        self.disable_model()
        f = self.f
        f.pilot.sms_adapter = None
        session = LocalVoiceSession(f.pilot, self.account)
        self.addCleanup(session.close)
        session.local_review_enabled = True
        self.assertEqual(
            studio_state.snapshot(session, external_execution=True)["google_slides"]["state"], "connected"
        )
        page = studio_read_targets.project(
            session, p.NAMESPACE, session.context_generation(), session.generation
        )
        rows = {row["commands"][0]["text"]: row for row in page["targets"]}
        self.assertEqual(
            rows[META]["commands"],
            [
                {"label": "Prepare presentation metadata", "text": META},
                {"label": "Prepare saved page 1 text", "text": EXACT},
            ],
        )
        self.assertEqual(len(rows), 2)
        self.assertNotIn(fixture.SUBJECT, json.dumps(page))
        self.assertNotIn(fixture.TOKEN, json.dumps(page))
        self.assertEqual(self.action_count(), 0)
        with self.server() as http:
            reply = session.generate(EXACT, *session.begin(EXACT))
            self.assertEqual(reply["timing"]["model_ms"], 0)
            self.assertEqual(reply["timing"]["planning_path"], "slides-exact-owner-read-review")
            action = reply["action_id"]
            review = local_review.prepare(session, action)
            self.assertEqual(review["arguments"], fixture.PAGE_ARGS)
            self.assertFalse(http.calls)
            self.assertEqual(local_review.approve(session, action, review["digest"]), "approved")
            self.assertTrue(local_review.run_approved(f.pilot, self.account, action))
            status = local_review.status(session, action)
            self.assertTrue(status["verified"])
            self.assertNotIn(fixture.PRIVATE_TEXT, status["receipt"])
            self.assertIn(
                fixture.PRIVATE_TITLE, json.dumps(studio_activity.detail(session, action, 0)["result"])
            )
            self.assertFalse(local_review.run_approved(f.pilot, self.account, action))
            self.assertEqual(len(http.calls), 5)
        self.no_model()
        session.close()
        local_model = LocalModel()
        offline = build_owner_pilot(
            {"state_directory": str(f.path)},
            self.store,
            local_model,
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
        self.assertNotIn("google_slides", studio_state.snapshot(private, external_execution=True))
        with patch("requests.Session.send", side_effect=AssertionError("offline provider call")) as outbound:
            answer = private.generate(EXACT, *private.begin(EXACT))
            self.assertIn("connected apps", answer["text"])
            self.assertFalse(local_model.calls)
            outbound.assert_not_called()

    def test_independent_key_configuration(self):
        path = self.f.path / "configured-slides"
        ref = "VANCE_GOOGLE_SLIDES_FIXTURE_ENCRYPTION_KEY"
        config = {
            "state_directory": str(path),
            "google_slides": {"enabled": True, "operations": list(p.CAPABILITIES), "encryption_key_env": ref},
        }
        store = Store(path / "pilot.sqlite3", clock=lambda: self.f.now)
        store.register("owner", "+15555550101", "+15555550202", "AC" + "a" * 32, "America/Chicago")
        store.set_provisioned("owner", verified=True)
        with store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
        key = Fernet.generate_key().decode()
        with patch.dict("os.environ", {ref: key, "VANCE_PEER_KEY": key}):
            manager, _, offered = build_slides_services(config, store)
            self.assertEqual(offered, p.CAPABILITIES)
            manager.publish(
                "owner",
                expected_revision=0,
                expected_epoch=store.read_admission_epoch(p.NAMESPACE, "owner"),
                credentials=self.credentials(),
            )
            pilot = build_owner_pilot(config, store, None, "owner")
            self.addCleanup(pilot.close)
            self.assertEqual(pilot.google_slides_capabilities, p.CAPABILITIES)
            with self.assertRaisesRegex(ValueError, "slides-key-not-independent"):
                build_slides_services(config | {"dropbox": {"encryption_key_env": "VANCE_PEER_KEY"}}, store)
        with self.assertRaisesRegex(ValueError, "invalid-slides-profile"):
            configured_slides_capabilities(
                config | {"google_slides": config["google_slides"] | {"operations": ["slides.write"]}}
            )


if __name__ == "__main__":
    unittest.main()
