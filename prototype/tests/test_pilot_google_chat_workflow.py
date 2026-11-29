"""Exact owner Google Chat read through one-use transient Studio transport."""

from contextlib import contextmanager
import json
import unittest
from unittest.mock import patch
from cryptography.fernet import Fernet
from imperium.pilot import (
    google_chat_provider as p,
    local_review,
    studio_activity,
    studio_read_targets,
    transient_read,
)
from imperium.pilot.google_chat_connection import GoogleChatConnectionStore
from imperium.pilot.local_voice import LocalVoiceSession
from imperium.pilot.store import Store
from imperium.pilot.studio_owner import build_owner_pilot
from test_pilot_exact_owner_reads import NoReadyModel
import test_pilot_google_chat_provider as fixture
import test_pilot_google_tasks_workflow as peers

EXACT = f'Read Google Chat space metadata for space ID "{fixture.SPACE}"'


class GoogleChatWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.peer = peers.TasksWorkflowTests()
        self.peer.setUp()
        self.addCleanup(self.peer.doCleanups)
        self.f = self.peer.f
        self.store, self.account = self.f.store, self.f.account
        self.manager = GoogleChatConnectionStore(
            self.f.path / "google-chat",
            Fernet.generate_key(),
            current_epoch=lambda owner: self.store.read_admission_epoch(p.NAMESPACE, owner),
            on_change=self.store.apply_external_read_connection_change,
            clock=lambda: self.f.now,
        )
        self.manager.publish(
            self.account, expected_revision=0, expected_epoch=self.epoch(), credentials=self.credentials()
        )
        self.http_session = None
        self.f.pilot.google_chat_manager = self.manager
        self.f.pilot.google_chat_connector = self.connector
        self.f.pilot.google_chat_capabilities = dict(p.CAPABILITIES)
        self.f.pilot.capabilities.update(p.CAPABILITIES)
        self.f.pilot.reasoner = NoReadyModel()
        self.f.pilot.daily_model_calls = 0

    def epoch(self):
        return self.store.read_admission_epoch(p.NAMESPACE, self.account)

    def credentials(self):
        return {
            "subject": fixture.SUBJECT,
            "scopes": sorted(p.SCOPES),
            "space_ids": [fixture.SPACE],
            "access_token": fixture.TOKEN,
            "expires_at": self.f.now + 1800,
        }

    def revoke(self):
        return self.manager.revoke(
            self.account, expected_revision=self.manager.revision(self.account), expected_epoch=self.epoch()
        )

    def connector(self, account, grant):
        if self.http_session is None:
            raise AssertionError("unexpected Google Chat HTTP")
        return p.GoogleChatConnector(
            account,
            grant.subject,
            grant.revision,
            grant.account_epoch,
            self.manager.load,
            transient_output=True,
            session=self.http_session,
            clock=lambda: self.f.now,
        )

    @contextmanager
    def server(self, responses=None):
        server = fixture.FixtureServer(responses if responses is not None else fixture.reads())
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

    @staticmethod
    def turn(session, text):
        return session.generate(text, *session.begin(text))

    def approve(self, session, text=EXACT):
        reply = self.turn(session, text)
        self.assertEqual(reply["timing"]["model_ms"], 0)
        self.assertEqual(reply["timing"]["planning_path"], "chat-exact-owner-read-review", reply)
        action = reply["action_id"]
        self.assertIsNotNone(action, reply)
        review = local_review.prepare(session, action)
        self.assertEqual(review["arguments"], fixture.META_ARGS)
        self.assertEqual(local_review.approve(session, action, "f" * 64), "unavailable")
        self.assertEqual(local_review.approve(session, action, review["digest"]), "approved")
        slot = transient_read.capture(session, action, p.NAMESPACE, p.PROVIDER)
        self.assertIsNotNone(slot)
        self.addCleanup(slot.close)
        return action, slot

    def assert_no_source_persistence(self):
        with self.store.read_db() as db:
            dump = "\n".join(db.iterdump())
        # The user-entered ID stays as owner-authored command/action pin, not
        # in provider output. Provider literal metadata/evidence never persists.
        for value in (
            fixture.PRIVATE_TITLE,
            fixture.CREATED,
            fixture.TOKEN,
            fixture.SUBJECT,
            fixture.PRIVATE_DOMAIN,
            '"identity_before"',
            '"space_before_response"',
            '"space_type"',
            '"recipient_authorized"',
        ):
            self.assertNotIn(value, dump)
        history = json.dumps(self.store.history(self.account, for_reasoning=True), ensure_ascii=False)
        for value in (
            fixture.PRIVATE_TITLE,
            fixture.CREATED,
            fixture.TOKEN,
            fixture.SPACE,
            fixture.OTHER,
            fixture.SUBJECT,
            fixture.PRIVATE_DOMAIN,
        ):
            self.assertNotIn(value, history)
        self.assertEqual(self.f.pilot.reasoner.calls, 0)

    def test_owner_exact_transient_one_use_generic_audit_and_peer(self):
        session = self.session()
        peer = self.peer.manager.load(self.account)
        chooser = studio_read_targets.project(
            session, p.NAMESPACE, session.context_generation(), session.generation
        )
        self.assertEqual(
            chooser["targets"][0]["commands"], [{"label": "Prepare space metadata", "text": EXACT}]
        )
        with self.server() as http:
            action, slot = self.approve(session)
            self.assertFalse(http.calls)
            self.assertFalse(local_review.run_approved(self.f.pilot, self.account, action))
            self.assertFalse(http.calls)
            self.assertTrue(local_review.run_approved(self.f.pilot, self.account, action, transient=slot))
            task = self.store.task(action)
            self.assertEqual(task["state"], "verified", task)
            self.assertEqual(
                task["result"],
                {
                    "provider": p.PROVIDER,
                    "operation": p.SPACE_GET,
                    "verified": True,
                    "retrieved_at": p._utc(self.f.now),
                    "provider_metadata_persisted": False,
                },
            )
            self.assertEqual(
                [x["path"] for x in http.calls],
                [fixture.IDENTITY_PATH, fixture.SPACE_PATH, fixture.SPACE_PATH, fixture.IDENTITY_PATH],
            )
            with session.lock:
                frame = slot.consume()
                self.assertTrue(slot.presentation_current())
            projection = frame["projection"]
            self.assertEqual(
                projection,
                {
                    "metadata_retention": "transient-only",
                    "space": {
                        "display_name": fixture.PRIVATE_TITLE,
                        "space_type": "SPACE",
                        "created_at": fixture.CREATED,
                    },
                    "ownership_verified": False,
                    "user_membership_verified": False,
                    "recipient_authorized": False,
                    "auto_import": False,
                },
            )
            self.assertNotIn(fixture.SPACE, json.dumps(projection))
            self.assertIsNone(slot.consume())
            status = local_review.status(session, action)
            self.assertTrue(status["verified"])
            self.assertIsNone(status["receipt"])
            self.assertEqual(
                studio_activity.detail(session, action, session.context_generation())["result"],
                task["result"],
            )
            self.assert_no_source_persistence()
        self.assertEqual(self.revoke(), 2)
        self.assertIsNone(self.manager.load(self.account))
        self.assertEqual(self.peer.manager.load(self.account), peer)
        self.assertIsNone(self.store.task(action)["result"])

    def test_scope_stop_or_private_before_read_no_http(self):
        session = self.session()
        action, slot = self.approve(session)
        session.interrupt()
        with patch("requests.Session.send", side_effect=AssertionError("unexpected HTTP")) as outbound:
            local_review.run_approved(self.f.pilot, self.account, action, transient=slot)
            outbound.assert_not_called()
        self.assertIsNone(slot.consume())
        self.turn(session, "Company on habitat")
        with patch("requests.Session.send", side_effect=AssertionError("unexpected HTTP")) as outbound:
            reply = self.turn(session, EXACT)
            self.assertIsNone(reply.get("action_id"), reply)
            outbound.assert_not_called()
        self.assert_no_source_persistence()

    def test_revoked_or_replaced_before_dispatch_does_not_read(self):
        session = self.session()
        action, slot = self.approve(session)
        peer = self.peer.manager.load(self.account)
        self.assertEqual(self.revoke(), 2)
        with patch("requests.Session.send", side_effect=AssertionError("unexpected HTTP")) as outbound:
            local_review.run_approved(self.f.pilot, self.account, action, transient=slot)
            outbound.assert_not_called()
        self.assertIsNone(slot.consume())
        self.assertNotEqual(self.store.task(action)["state"], "verified")
        self.assertEqual(self.peer.manager.load(self.account), peer)
        self.assert_no_source_persistence()

    def test_late_revoke_during_provider_get_discards_every_result(self):
        session = self.session()
        action, slot = self.approve(session)
        peer = self.peer.manager.load(self.account)
        reads = [fixture.verified(), fixture.metadata(hook=self.revoke)]
        with self.server(reads) as http:
            local_review.run_approved(self.f.pilot, self.account, action, transient=slot)
            self.assertEqual(len(http.calls), 2)
        self.assertIsNone(slot.consume())
        self.assertNotEqual(self.store.task(action)["state"], "verified")
        self.assertIsNone(self.manager.load(self.account))
        self.assertEqual(self.peer.manager.load(self.account), peer)
        self.assert_no_source_persistence()

    def test_wrong_literal_no_grant_and_sms_never_dispatch(self):
        # Exercise the signed synthetic carrier before opening a local-only
        # session intentionally disables the SMS adapter.
        self.assertEqual(self.f.ingest(EXACT), "accepted")
        self.f.drain()
        self.assertTrue(any("local VANCE Studio" in row["body"] for row in self.f.sent))
        session = self.session()
        with patch("requests.Session.send", side_effect=AssertionError("unexpected HTTP")) as outbound:
            for wrong in (
                EXACT.replace(fixture.SPACE, fixture.OTHER),
                EXACT.replace(fixture.SPACE, fixture.SPACE.lower()),
            ):
                reply = self.turn(session, wrong)
                self.assertIsNone(reply.get("action_id"), reply)
            self.revoke()
            session.close()
            session = self.session()
            reply = self.turn(session, EXACT)
            self.assertIsNone(reply.get("action_id"), reply)
            outbound.assert_not_called()
        with self.store.read_db() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM tasks WHERE kind='action'").fetchone()[0], 0)
        self.assert_no_source_persistence()

    def test_offline_owner_has_no_provider_read_or_persisted_metadata(self):
        peer = self.peer.manager.load(self.account)
        prior = self.manager.load(self.account)
        offline = build_owner_pilot(
            {"state_directory": str(self.f.path)},
            self.store,
            NoReadyModel(),
            self.account,
            offline=True,
            allow_local_only=True,
        )
        self.addCleanup(offline.close)
        session = LocalVoiceSession(offline, self.account)
        self.addCleanup(session.close)
        with patch("requests.Session.send", side_effect=AssertionError("unexpected HTTP")) as outbound:
            reply = self.turn(session, EXACT)
            self.assertIsNone(reply.get("action_id"), reply)
            self.assertIn("connected apps", reply["text"])
            outbound.assert_not_called()
        self.assertEqual(self.manager.load(self.account), prior)
        self.assertEqual(self.peer.manager.load(self.account), peer)
        self.assert_no_source_persistence()

    def test_retention_config_requires_explicit_host_and_excludes_model(self):
        from imperium.pilot import config as cfg

        profile = {
            "enabled": True,
            "operations": list(p.CAPABILITIES),
            "encryption_key_env": "VANCE_GOOGLE_CHAT_FIXTURE_ENCRYPTION_KEY",
            "client_id": "synthetic-chat-fixture.apps.googleusercontent.com",
            "account_context": "workspace-managed",
        }
        path = self.f.path / "chat-config"
        config = {"state_directory": str(path), "google_chat": profile}
        with self.assertRaises(ValueError):
            cfg.configured_chat_capabilities(config)
        profile["metadata_retention"] = "transient-only"
        original_context = profile["account_context"]
        profile["account_context"] = "personal"
        with self.assertRaises((ValueError, p.ProviderError)):
            cfg.configured_chat_capabilities(config)
        profile["account_context"] = original_context
        for invalid in (
            {"client_id": "not-a-google-client"},
            {"access_token": "fixture"},
            {"encryption_key_env": "VANCE_OTHER_ENCRYPTION_KEY"},
        ):
            with self.assertRaises(ValueError):
                cfg.configured_chat_capabilities(config | {"google_chat": profile | invalid})
        for peer in (
            {"client_id": profile["client_id"]},
            {"encryption_key_env": profile["encryption_key_env"].lower()},
        ):
            with self.assertRaises(ValueError):
                cfg.configured_chat_capabilities(config | {"google_sheets": peer})

        store = Store(path / "pilot.sqlite3", clock=lambda: self.f.now)
        store.register("owner", "+15555550101", "+15555550202", "AC" + "a" * 32, "America/Chicago")
        store.set_provisioned("owner", verified=True)
        with store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
        with patch.dict("os.environ", {profile["encryption_key_env"]: Fernet.generate_key().decode()}):
            manager, _, capabilities = cfg.build_chat_services(config, store)
            self.assertEqual(capabilities, p.CAPABILITIES)
            manager.publish(
                "owner",
                expected_revision=0,
                expected_epoch=store.read_admission_epoch(p.NAMESPACE, "owner"),
                credentials=self.credentials(),
            )
            pilot = build_owner_pilot(config, store, None, "owner")
            self.addCleanup(pilot.close)
            self.assertEqual(pilot.google_chat_capabilities, p.CAPABILITIES)
            self.assertNotIn(p.SPACE_GET, pilot.model_capabilities("owner"))


if __name__ == "__main__":
    unittest.main()
