"""Exact Outlook Mail admission, reviewed reads, in-app data and revocation."""

from contextlib import contextmanager
import json
import unittest
from unittest.mock import patch

from cryptography.fernet import Fernet

from imperium.pilot import (
    outlook_mail_provider as p,
    local_review,
    studio_activity,
    studio_read_targets,
    studio_state,
)
from imperium.pilot.config import build_outlook_mail_services, configured_outlook_mail_capabilities
from imperium.pilot.outlook_mail_connection import OutlookMailConnectionStore
from imperium.pilot.local_voice import LocalVoiceSession
from imperium.pilot.reply_guard import present
from imperium.pilot.studio_owner import build_owner_pilot
from imperium.pilot.store import Store
from test_pilot_offline_owner import LocalModel
from test_pilot_reasoning import Response
import test_pilot_google_tasks_workflow as peers
import test_pilot_outlook_mail_provider as fixture


EXACT = f'Read Outlook Mail messages from folder ID "{fixture.FOLDER}" limit 2'
META = f'Read Outlook Mail metadata for folder ID "{fixture.FOLDER}"'
COUNT_FIRST = f'Read 2 Outlook Mail messages from folder ID "{fixture.FOLDER}"'


class OutlookWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.peer = peers.TasksWorkflowTests()
        self.peer.setUp()
        self.addCleanup(self.peer.doCleanups)
        self.f = self.peer.f
        self.store, self.account = self.f.store, self.f.account
        self.manager = OutlookMailConnectionStore(
            self.f.path / "outlook-mail",
            Fernet.generate_key(),
            current_epoch=lambda owner: self.store.read_admission_epoch(p.NAMESPACE, owner),
            on_change=self.store.apply_external_read_connection_change,
            clock=lambda: self.f.now,
        )
        self.manager.publish(
            self.account, expected_revision=0, expected_epoch=self.epoch(), credentials=self.credentials()
        )
        self.http_session = None
        self.f.pilot.outlook_mail_manager = self.manager
        self.f.pilot.outlook_mail_connector = self.connector
        self.f.pilot.outlook_mail_capabilities = dict(p.CAPABILITIES)
        self.f.pilot.capabilities.update(p.CAPABILITIES)

    def credentials(self):
        return {
            "subject": fixture.SUBJECT,
            "tenant_id": fixture.TENANT,
            "scopes": sorted(p.SCOPES),
            "folder_ids": [fixture.FOLDER],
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
            raise AssertionError("Missing Outlook loopback fixture")
        return p.OutlookMailConnector(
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
            responses = fixture.page_reads([fixture.message()], continuation=fixture.CONTINUATION)
        server = fixture.FixtureServer(responses)
        session = fixture.LocalSession(server)
        self.http_session = session
        try:
            yield server
            self.assertFalse(server.unexpected)
            self.assertEqual(server.responses, [])
            self.assertTrue(all(call["method"] == "GET" for call in server.calls))
        finally:
            self.http_session = None
            session.close()
            server.close()

    def action_count(self):
        with self.store.read_db() as db:
            return db.execute("SELECT COUNT(*) FROM tasks WHERE kind='action'").fetchone()[0]

    def test_saved_folder_chooser_quoted_exact_opaque_target_only(self):
        session = LocalVoiceSession(self.f.pilot, self.account)
        self.addCleanup(session.close)
        result = studio_read_targets.project(
            session, p.NAMESPACE, session.context_generation(), session.generation
        )
        self.assertEqual(
            result["targets"],
            [
                {
                    "label": f"Folder 1 · …{fixture.FOLDER[-6:]}",
                    "commands": [
                        {"label": "Prepare folder metadata", "text": META},
                        {"label": "Prepare 5-message page", "text": COUNT_FIRST.replace("Read 2", "Read 5")},
                    ],
                }
            ],
        )
        encoded = json.dumps(result)
        for private in (fixture.TOKEN, fixture.SUBJECT, fixture.TENANT, fixture.PRIVATE_ADDRESS):
            self.assertNotIn(private, encoded)
        self.assertFalse(self.f.reasoning.calls)
        self.assertEqual(self.action_count(), 0)

    def test_exact_signed_page_partial_no_raw_model_revoke_peers(self):
        f = self.f
        before = self.peer.peers() + (self.peer.manager.load(self.account),)
        self.assertEqual(f.ingest(EXACT, signed=False), "refused")
        self.assertNotIn(p.MESSAGES_LIST, f.pilot.model_capabilities(self.account))
        with self.server() as http:
            action = f.plan(EXACT, p.MESSAGES_LIST, fixture.PAGE_ARGS)
            self.assertEqual(action["state"], "proposed")
            self.assertEqual(action["args"]["arguments"], fixture.PAGE_ARGS)
            f.drain()
            self.assertFalse(http.calls)
            self.assertEqual(f.ingest("APPROVE " + action["id"], signed=False), "refused")
            self.assertEqual(f.ingest("APPROVE " + action["id"]), "accepted")
            f.drain()
            saved = self.store.task(action["id"])
            self.assertEqual(saved["state"], "verified", saved)
            data = saved["result"]["data"]
            self.assertFalse(data["complete"])
            self.assertFalse(data["bodies_retrieved"])
            self.assertFalse(data["recipient_authorized"])
            self.assertIn(fixture.PRIVATE_SUBJECT, json.dumps(data))
            for value in (fixture.PRIVATE_SUBJECT, fixture.PRIVATE_ADDRESS, fixture.CONTINUATION):
                self.assertNotIn(value, json.dumps(f.sent))
                self.assertNotIn(value, json.dumps(self.store.history(self.account, for_reasoning=True)))
            self.assertNotIn(fixture.CONTINUATION, json.dumps(saved))
            self.assertEqual(f.ingest("APPROVE " + action["id"]), "accepted")
            f.drain()
            self.assertEqual(len(http.calls), 7)
        self.revoke()
        self.assertIsNone(self.store.task(action["id"])["result"])
        self.assertEqual(self.peer.peers() + (self.peer.manager.load(self.account),), before)

    def test_routing_wrong_target_and_unconfigured_no_claim(self):
        f = self.f
        self.assertEqual(
            f.pilot.external_selection(self.store.account(self.account), COUNT_FIRST).operation.name,
            p.MESSAGES_LIST,
        )
        for text in (
            EXACT.replace(fixture.FOLDER, fixture.OTHER),
            EXACT + " and send email",
            "Read Outlook Mail Inbox",
        ):
            self.assertEqual(f.ingest(text), "accepted")
            f.drain()
            self.assertEqual(self.action_count(), 0)
        with self.server(fixture.metadata_reads()) as http:
            action = f.plan(META, p.FOLDER_GET, fixture.FOLDER_ARGS)
            self.assertEqual(action["state"], "proposed")
            f.drain()
            self.assertFalse(http.calls)
            f.ingest("APPROVE " + action["id"])
            f.drain()
            self.assertEqual(self.store.task(action["id"])["state"], "verified")
            self.assertNotIn("messages", self.store.task(action["id"])["result"]["data"])
            self.assertEqual(len(http.calls), 5)
        self.revoke()
        f.pilot.outlook_mail_capabilities = {}
        for operation in p.CAPABILITIES:
            f.pilot.capabilities.pop(operation)
        f.pilot.outlook_mail_manager = f.pilot.outlook_mail_connector = None
        prior = len(f.reasoning.calls)
        f.ingest(EXACT)
        f.drain()
        self.assertEqual(len(f.reasoning.calls), prior)
        self.assertTrue(any("Outlook Mail read isn't available" in message["body"] for message in f.sent))
        self.assertEqual(
            present("I retrieved your Outlook Mail messages.", {}, channel="sms", user_text=EXACT).reason,
            "source-result",
        )

    def test_local_review_and_offline_hide_basic_metadata(self):
        f = self.f
        f.pilot.sms_adapter = None
        session = LocalVoiceSession(f.pilot, self.account)
        self.addCleanup(session.close)
        session.local_review_enabled = True
        snapshot = studio_state.snapshot(session, external_execution=True)
        self.assertEqual(snapshot["outlook_mail"]["state"], "connected")
        f.reasoning.response = Response(
            {"reply": "", "action": {"name": p.MESSAGES_LIST, "arguments": fixture.PAGE_ARGS}}
        )

        def transport(endpoint, request, headers, timeout, cancellation, **kwargs):
            cancellation.check()
            return f.reasoning.post(endpoint, json=request, headers=headers, timeout=timeout)

        with patch("imperium.pilot.reasoning._stream_local", side_effect=transport), self.server() as http:
            reply = session.generate(EXACT, *session.begin(EXACT))
            action = reply["action_id"]
            review = local_review.prepare(session, action)
            self.assertEqual(review["arguments"], fixture.PAGE_ARGS)
            self.assertFalse(http.calls)
            self.assertEqual(local_review.approve(session, action, review["digest"]), "approved")
            self.assertTrue(local_review.run_approved(f.pilot, self.account, action))
            status = local_review.status(session, action)
            self.assertTrue(status["verified"])
            self.assertNotIn(fixture.PRIVATE_ADDRESS, status["receipt"])
            self.assertIn(
                fixture.PRIVATE_ADDRESS, json.dumps(studio_activity.detail(session, action, 0)["result"])
            )
            self.assertFalse(local_review.run_approved(f.pilot, self.account, action))
            self.assertEqual(len(http.calls), 7)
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
        self.assertNotIn("outlook_mail", studio_state.snapshot(private, external_execution=True))
        with patch("requests.Session.send", side_effect=AssertionError("offline provider call")) as outbound:
            answer = private.generate(EXACT, *private.begin(EXACT))
            self.assertIn("connected apps", answer["text"])
            self.assertFalse(model.calls)
            self.assertEqual(outbound.call_count, 0)

    def test_config_exact_operations_and_peer_key_rejected(self):
        path = self.f.path / "configured-outlook"
        ref = "VANCE_OUTLOOK_MAIL_FIXTURE_ENCRYPTION_KEY"
        config = {
            "state_directory": str(path),
            "outlook_mail": {"enabled": True, "operations": list(p.CAPABILITIES), "encryption_key_env": ref},
        }
        store = Store(path / "pilot.sqlite3", clock=lambda: self.f.now)
        store.register("owner", "+15555550101", "+15555550202", "AC" + "a" * 32, "America/Chicago")
        store.set_provisioned("owner", verified=True)
        with store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
        key = Fernet.generate_key().decode()
        with patch.dict("os.environ", {ref: key, "VANCE_PEER_KEY": key}):
            manager, _, offered = build_outlook_mail_services(config, store)
            self.assertEqual(offered, p.CAPABILITIES)
            with self.assertRaisesRegex(ValueError, "local-owner-provider-not-connected"):
                build_owner_pilot(config, store, None, "owner")
            manager.publish(
                "owner",
                expected_revision=0,
                expected_epoch=store.read_admission_epoch(p.NAMESPACE, "owner"),
                credentials=self.credentials(),
            )
            pilot = build_owner_pilot(config, store, None, "owner")
            self.addCleanup(pilot.close)
            self.assertEqual(pilot.external_capabilities, p.CAPABILITIES)
            with self.assertRaisesRegex(ValueError, "outlook-key-not-independent"):
                build_outlook_mail_services(
                    config | {"microsoft_todo": {"encryption_key_env": "VANCE_PEER_KEY"}}, store
                )
            with self.assertRaisesRegex(ValueError, "invalid-outlook-profile"):
                configured_outlook_mail_capabilities(
                    config
                    | {"outlook_mail": config["outlook_mail"] | {"operations": ["outlook.messages.send"]}}
                )
