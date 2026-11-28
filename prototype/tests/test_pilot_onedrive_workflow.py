"""OneDrive item metadata through the real durable reviewed work path."""

from contextlib import contextmanager
import json
import unittest
from unittest.mock import patch

from cryptography.fernet import Fernet
from imperium.pilot import (
    onedrive_provider as p,
    local_review,
    studio_activity,
    studio_read_targets,
    studio_state,
)
from imperium.pilot.config import build_onedrive_services, configured_onedrive_capabilities
from imperium.pilot.onedrive_connection import OneDriveConnectionStore
from imperium.pilot.local_voice import LocalVoiceSession
from imperium.pilot.reply_guard import present
from imperium.pilot.studio_owner import build_owner_pilot
from imperium.pilot.store import Store
from test_pilot_exact_owner_reads import NoReadyModel
from test_pilot_offline_owner import LocalModel
import test_pilot_asana_workflow as peers
import test_pilot_onedrive_provider as fixture


META = f'Read OneDrive metadata for item ID "{fixture.FOLDER}"'
EXACT = f'Read OneDrive children from folder ID "{fixture.FOLDER}" limit 2'


class OneDriveWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.peer = peers.AsanaWorkflowTests()
        self.peer.setUp()
        self.addCleanup(self.peer.doCleanups)
        self.f = self.peer.f
        self.store, self.account = self.f.store, self.f.account
        self.manager = OneDriveConnectionStore(
            self.f.path / "onedrive",
            Fernet.generate_key(),
            current_epoch=lambda owner: self.store.read_admission_epoch(p.NAMESPACE, owner),
            on_change=self.store.apply_external_read_connection_change,
            clock=lambda: self.f.now,
        )
        self.manager.publish(
            self.account, expected_revision=0, expected_epoch=self.epoch(), credentials=self.credentials()
        )
        self.http_session = None
        self.f.pilot.onedrive_manager = self.manager
        self.f.pilot.onedrive_connector = self.connector
        self.f.pilot.onedrive_capabilities = dict(p.CAPABILITIES)
        self.f.pilot.capabilities.update(p.CAPABILITIES)

    def credentials(self):
        return {
            "subject": fixture.SUBJECT,
            "tenant_id": fixture.TENANT,
            "drive_id": fixture.DRIVE,
            "scopes": sorted(p.SCOPES),
            "items": [
                {"item_id": fixture.FOLDER, "kind": "folder"},
                {"item_id": fixture.FILE, "kind": "file"},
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
            raise AssertionError("Missing OneDrive loopback fixture")
        return p.OneDriveConnector(
            account,
            grant.subject,
            grant.tenant_id,
            grant.drive_id,
            grant.revision,
            grant.account_epoch,
            self.manager.load,
            session=self.http_session,
            clock=lambda: self.f.now,
        )

    @contextmanager
    def server(self, responses=None):
        server = fixture.FixtureServer(
            responses
            if responses is not None
            else fixture.page_reads(
                [fixture.file(fixture.CHILD, fixture.FOLDER, size=9007199254740993)],
                continuation=fixture.NEXT,
            )
        )
        self.http_session = fixture.LocalSession(server)
        try:
            yield server
            self.assertFalse(server.unexpected)
            self.assertEqual(server.responses, [])
        finally:
            self.http_session.close()
            self.http_session = None
            server.close()

    def no_ready_model(self):
        self.model = NoReadyModel()
        self.f.pilot.reasoner = self.model
        self.f.pilot.daily_model_calls = 0

    def action_count(self):
        with self.store.read_db() as db:
            return db.execute("SELECT COUNT(*) FROM tasks WHERE kind='action'").fetchone()[0]

    def test_signed_exact_reads_zero_model_and_no_early_or_duplicate_provider_io(self):
        f = self.f
        self.no_ready_model()
        peer = self.peer.manager.load(self.account)
        self.assertEqual(f.ingest(EXACT, signed=False), "refused")
        self.assertEqual(f.ingest(EXACT, sender="+15555550999"), "refused")
        self.assertNotIn(p.FOLDER_LIST, f.pilot.model_capabilities(self.account))
        for text, op, args, responses, count in (
            (META, p.ITEM_GET, fixture.META_ARGS, fixture.meta_reads(), 7),
            (
                f'Read OneDrive metadata for item ID "{fixture.FILE}"',
                p.ITEM_GET,
                fixture.FILE_ARGS,
                fixture.meta_reads(identifier=fixture.FILE),
                7,
            ),
            (EXACT, p.FOLDER_LIST, fixture.PAGE_ARGS, None, 9),
        ):
            with self.subTest(operation=op), self.server(responses) as http:
                action = f.plan(text, op, args)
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
                data = saved["result"]["data"]
                self.assertEqual(
                    data["item"]["name"]["text"],
                    fixture.PRIVATE_TITLE if args["item_id"] == fixture.FILE else fixture.PRIVATE_FOLDER,
                )
                if op == p.FOLDER_LIST:
                    self.assertFalse(data["complete"])
                    self.assertTrue(data["coverage"]["continuation_reported"])
                    self.assertEqual(data["items"][0]["name"]["text"], fixture.PRIVATE_TITLE)
                    self.assertEqual(data["items"][0]["size_bytes"], "9007199254740993")
                for literal in (
                    fixture.PRIVATE_FOLDER,
                    fixture.PRIVATE_TITLE,
                    fixture.TOKEN,
                    fixture.PRIVATE_OWNER,
                    fixture.PRIVATE_PARENT,
                    fixture.PRIVATE_PATH,
                    fixture.PRIVATE_HASH,
                    fixture.NEXT,
                ):
                    self.assertNotIn(literal, json.dumps(f.sent))
                    self.assertNotIn(
                        literal, json.dumps(self.store.history(self.account, for_reasoning=True))
                    )
                f.ingest("APPROVE " + action["id"])
                f.drain()
                self.assertEqual(len(http.calls), count)
        self.assertEqual(self.model.calls, 0)
        self.revoke()
        self.assertIsNone(self.store.task(action["id"])["result"])
        self.assertEqual(self.peer.manager.load(self.account), peer)

    def test_ambiguity_and_unadmitted_protect_actions_and_ordinary_explanation(self):
        f = self.f
        for text in (
            EXACT.replace(fixture.FOLDER, fixture.UNADMITTED),
            EXACT.replace(fixture.FOLDER, fixture.FILE),
            f'Read OneDrive metadata for item ID "{fixture.CHILD}"',
            EXACT + " and send email",
            EXACT.replace("limit 2", "limit 26"),
            "Read OneDrive children from folder Alpha",
        ):
            self.assertEqual(f.ingest(text), "accepted")
            f.drain()
            self.assertEqual(self.action_count(), 0)
        self.assertFalse(f.google_http.calls)
        account = self.store.account(self.account)
        self.assertIsNone(f.pilot.external_selection(account, "What is cloud storage?"))
        self.assertEqual(
            present("I retrieved your OneDrive file.", {}, channel="sms", user_text=EXACT).reason,
            "source-result",
        )
        self.assertIsNone(
            present(
                "A OneDrive file has a name.", {}, channel="sms", user_text="What is a OneDrive file?"
            ).reason
        )
        self.revoke()
        f.pilot.onedrive_manager = f.pilot.onedrive_connector = None
        f.pilot.onedrive_capabilities = {}
        for op in p.CAPABILITIES:
            f.pilot.capabilities.pop(op)
        before = len(f.reasoning.calls)
        f.ingest(EXACT)
        f.drain()
        self.assertEqual(len(f.reasoning.calls), before)
        self.assertTrue(any("OneDrive read isn't available" in row["body"] for row in f.sent))

    def test_studio_exact_chooser_and_review_then_private_offline(self):
        self.no_ready_model()
        f = self.f
        f.pilot.sms_adapter = None
        session = LocalVoiceSession(f.pilot, self.account)
        self.addCleanup(session.close)
        session.local_review_enabled = True
        self.assertEqual(
            studio_state.snapshot(session, external_execution=True)["onedrive"]["state"], "connected"
        )
        page = studio_read_targets.project(
            session, p.NAMESPACE, session.context_generation(), session.generation
        )
        choices = [row["commands"] for row in page["targets"]]
        self.assertIn(
            [
                {
                    "label": "Prepare item metadata",
                    "text": f'Read OneDrive metadata for item ID "{fixture.FILE}"',
                }
            ],
            choices,
        )
        self.assertIn(
            [
                {"label": "Prepare item metadata", "text": META},
                {"label": "Prepare 10-item page", "text": EXACT.replace("limit 2", "limit 10")},
            ],
            choices,
        )
        self.assertNotIn(fixture.TOKEN, json.dumps(page))
        self.assertNotIn(fixture.SUBJECT, json.dumps(page))
        self.assertEqual(self.action_count(), 0)
        with self.server() as http:
            reply = session.generate(EXACT, *session.begin(EXACT))
            action = reply["action_id"]
            self.assertEqual(reply["timing"]["model_ms"], 0)
            self.assertEqual(reply["timing"]["planning_path"], "onedrive-exact-owner-read-review")
            review = local_review.prepare(session, action)
            self.assertEqual(review["arguments"], fixture.PAGE_ARGS)
            self.assertFalse(http.calls)
            self.assertEqual(local_review.approve(session, action, review["digest"]), "approved")
            self.assertTrue(local_review.run_approved(f.pilot, self.account, action))
            self.assertTrue(local_review.status(session, action)["verified"])
            detail = studio_activity.detail(session, action, 0)["result"]
            self.assertIn(fixture.PRIVATE_TITLE, json.dumps(detail))
            self.assertFalse(local_review.run_approved(f.pilot, self.account, action))
            self.assertEqual(len(http.calls), 9)
        self.assertEqual(self.model.calls, 0)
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
        self.assertNotIn("onedrive", studio_state.snapshot(private, external_execution=True))
        with patch("requests.Session.send", side_effect=AssertionError("offline provider call")) as outbound:
            answer = private.generate(EXACT, *private.begin(EXACT))
            self.assertIn("connected apps", answer["text"])
            self.assertFalse(model.calls)
            outbound.assert_not_called()

    def test_runtime_grant_and_independent_key(self):
        path = self.f.path / "onedrive-config"
        ref = "VANCE_LINEAR_FIXTURE_ENCRYPTION_KEY"
        config = {
            "state_directory": str(path),
            "onedrive": {"enabled": True, "operations": list(p.CAPABILITIES), "encryption_key_env": ref},
        }
        store = Store(path / "pilot.sqlite3", clock=lambda: self.f.now)
        store.register("owner", "+15555550101", "+15555550202", "AC" + "a" * 32, "America/Chicago")
        store.set_provisioned("owner", verified=True)
        with store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
        key = Fernet.generate_key().decode()
        with patch.dict("os.environ", {ref: key, "VANCE_OTHER_KEY": key}):
            manager, _, offered = build_onedrive_services(config, store)
            self.assertEqual(offered, p.CAPABILITIES)
            manager.publish(
                "owner",
                expected_revision=0,
                expected_epoch=store.read_admission_epoch(p.NAMESPACE, "owner"),
                credentials=self.credentials(),
            )
            pilot = build_owner_pilot(config, store, None, "owner")
            self.addCleanup(pilot.close)
            self.assertEqual(pilot.onedrive_capabilities, p.CAPABILITIES)
            with self.assertRaisesRegex(ValueError, "onedrive-key-not-independent"):
                build_onedrive_services(config | {"asana": {"encryption_key_env": "VANCE_OTHER_KEY"}}, store)
        with self.assertRaisesRegex(ValueError, "invalid-onedrive-profile"):
            configured_onedrive_capabilities(
                config | {"onedrive": config["onedrive"] | {"operations": ["onedrive.write"]}}
            )


if __name__ == "__main__":
    unittest.main()
