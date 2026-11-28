"""Exact independent Dropbox metadata workflow; no content or provider writes."""

from contextlib import contextmanager
from dataclasses import asdict
import json
import unittest
from unittest.mock import patch

from cryptography.fernet import Fernet

from imperium.pilot import (
    dropbox_provider as p,
    local_review,
    studio_activity,
    studio_read_targets,
    studio_state,
)
from imperium.pilot.config import build_dropbox_services, configured_dropbox_capabilities
from imperium.pilot.dropbox_connection import DropboxConnectionStore
from imperium.pilot.local_voice import LocalVoiceSession
from imperium.pilot.reply_guard import present
from imperium.pilot.studio_owner import build_owner_pilot
from imperium.pilot.store import Store
from test_pilot_offline_owner import LocalModel
from test_pilot_reasoning import Response
import test_pilot_discord_workflow as peers
import test_pilot_dropbox_provider as fixture


EXACT = f"List Dropbox folder ID {fixture.FOLDER} limit 2"
META = f"Read Dropbox metadata for item ID {fixture.FILE}"
COUNT_FIRST = f"List 2 Dropbox items from folder ID {fixture.FOLDER}"


class DropboxWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.peer = peers.DiscordWorkflowTests()
        self.peer.setUp()
        self.addCleanup(self.peer.doCleanups)
        self.f = self.peer.f
        self.store, self.account = self.f.store, self.f.account
        self.manager = DropboxConnectionStore(
            self.f.path / "dropbox",
            Fernet.generate_key(),
            current_epoch=lambda owner: self.store.read_admission_epoch(p.NAMESPACE, owner),
            on_change=self.store.apply_external_read_connection_change,
            clock=lambda: self.f.now,
        )
        self.manager.publish(
            self.account, expected_revision=0, expected_epoch=self.epoch(), credentials=self.credentials()
        )
        self.http_session = None
        self.f.pilot.dropbox_manager = self.manager
        self.f.pilot.dropbox_connector = self.connector
        self.f.pilot.dropbox_capabilities = dict(p.CAPABILITIES)
        self.f.pilot.capabilities.update(p.CAPABILITIES)

    def credentials(self):
        return {
            "subject": fixture.SUBJECT,
            "root": asdict(fixture.PERSONAL),
            "scopes": sorted(p.SCOPES),
            "items": [
                {"item_id": fixture.FILE, "kind": "file"},
                {"item_id": fixture.FOLDER, "kind": "folder"},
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
            raise AssertionError("Missing Dropbox loopback fixture")
        return p.DropboxReadConnector(
            account,
            grant.subject,
            grant.root,
            grant.revision,
            grant.account_epoch,
            self.manager.load,
            session=self.http_session,
            clock=lambda: self.f.now,
        )

    @contextmanager
    def server(self, responses=None):
        if responses is None:
            responses = fixture.read_page([fixture.file(), fixture.child(), fixture.other()], more=True)
        server = fixture.FixtureServer(responses)
        session = fixture.LocalOnlySession(server)
        self.http_session = session
        try:
            yield server
            self.assertFalse(server.unexpected)
            self.assertEqual(server.pending, [])
            self.assertTrue(all(call["method"] == "POST" for call in server.calls))
        finally:
            self.http_session = None
            session.close()
            server.close()

    def action_count(self):
        with self.store.read_db() as db:
            return db.execute("SELECT COUNT(*) FROM tasks WHERE kind='action'").fetchone()[0]

    def test_exact_signed_partial_page_no_content_or_cursor_revoke(self):
        f = self.f
        peer = self.peer.manager.load(self.account)
        self.assertEqual(f.ingest(EXACT, signed=False), "refused")
        self.assertNotIn(p.FOLDER_LIST, f.pilot.model_capabilities(self.account))
        with self.server() as http:
            action = f.plan(EXACT, p.FOLDER_LIST, fixture.FOLDER_ARGS)
            self.assertEqual(action["state"], "proposed")
            self.assertEqual(action["args"]["arguments"], fixture.FOLDER_ARGS)
            f.drain()
            self.assertFalse(http.calls)
            self.assertEqual(f.ingest("APPROVE " + action["id"], signed=False), "refused")
            self.assertEqual(f.ingest("APPROVE " + action["id"]), "accepted")
            f.drain()
            saved = self.store.task(action["id"])
            self.assertEqual(saved["state"], "verified", saved)
            data = saved["result"]["data"]
            self.assertFalse(data["complete"])
            self.assertEqual(len(data["entries"]), 2)
            self.assertIn(fixture.PRIVATE_NAME, json.dumps(data))
            for value in (
                fixture.PRIVATE_CURSOR,
                "PRIVATE PROPERTY",
                "PRIVATE LOCKHOLDER",
                "Omitted private.pdf",
                "PRIVATE OWNER",
                "DO NOT STORE HASH",
            ):
                self.assertNotIn(value, json.dumps(saved))
            self.assertNotIn(fixture.PRIVATE_NAME, json.dumps(f.sent))
            self.assertNotIn(
                fixture.PRIVATE_NAME, json.dumps(self.store.history(self.account, for_reasoning=True))
            )
            self.assertEqual(f.ingest("APPROVE " + action["id"]), "accepted")
            f.drain()
            self.assertEqual(len(http.calls), 5)
        self.revoke()
        self.assertIsNone(self.store.task(action["id"])["result"])
        self.assertEqual(self.peer.manager.load(self.account), peer)

    def test_routing_wrong_type_compound_unconfigured_and_receipt_guard(self):
        f = self.f
        self.assertEqual(
            f.pilot.external_selection(self.store.account(self.account), COUNT_FIRST).operation.name,
            p.FOLDER_LIST,
        )
        for text in (
            EXACT.replace(fixture.FOLDER, fixture.OTHER),
            EXACT.replace(fixture.FOLDER, fixture.FILE),
            EXACT + " and send email",
            "List Dropbox folder Work",
        ):
            self.assertEqual(f.ingest(text), "accepted")
            f.drain()
            self.assertEqual(self.action_count(), 0)
        with self.server(
            [fixture.account_response(), fixture.metadata_response(), fixture.account_response()]
        ) as http:
            action = f.plan(META, p.METADATA_GET, fixture.META_ARGS)
            self.assertEqual(action["state"], "proposed")
            self.assertFalse(http.calls)
            f.ingest("APPROVE " + action["id"])
            f.drain()
            self.assertEqual(self.store.task(action["id"])["state"], "verified")
            self.assertNotIn("entries", self.store.task(action["id"])["result"]["data"])
            self.assertEqual(len(http.calls), 3)
        self.revoke()
        f.pilot.dropbox_capabilities = {}
        for operation in p.CAPABILITIES:
            f.pilot.capabilities.pop(operation)
        f.pilot.dropbox_manager = f.pilot.dropbox_connector = None
        prior = len(f.reasoning.calls)
        f.ingest(EXACT)
        f.drain()
        self.assertEqual(len(f.reasoning.calls), prior)
        self.assertTrue(any("Dropbox read isn't available" in m["body"] for m in f.sent))
        self.assertEqual(
            present("I retrieved your Dropbox files.", {}, channel="sms", user_text=EXACT).reason,
            "source-result",
        )
        self.assertIsNone(
            present("A Dropbox file has an ID.", {}, channel="sms", user_text="What is Dropbox?").reason
        )

    def test_chooser_exact_item_kind_and_copy_only(self):
        session = LocalVoiceSession(self.f.pilot, self.account)
        self.addCleanup(session.close)
        page = studio_read_targets.project(
            session, p.NAMESPACE, session.context_generation(), session.generation
        )
        choices = {row["commands"][0]["text"]: row["commands"] for row in page["targets"]}
        self.assertEqual(choices[META], [{"label": "Prepare item metadata", "text": META}])
        self.assertEqual(
            choices[f"Read Dropbox metadata for item ID {fixture.FOLDER}"][1],
            {"label": "Prepare 10-item page", "text": COUNT_FIRST.replace("List 2", "List 10")},
        )
        self.assertNotIn(fixture.TOKEN, json.dumps(page))
        self.assertNotIn(fixture.SUBJECT, json.dumps(page))
        self.assertEqual(self.action_count(), 0)
        self.assertFalse(self.f.reasoning.calls)

    def test_local_review_and_offline_hidden(self):
        f = self.f
        f.pilot.sms_adapter = None
        session = LocalVoiceSession(f.pilot, self.account)
        self.addCleanup(session.close)
        session.local_review_enabled = True
        self.assertEqual(
            studio_state.snapshot(session, external_execution=True)["dropbox"]["state"], "connected"
        )
        f.reasoning.response = Response(
            {"reply": "", "action": {"name": p.FOLDER_LIST, "arguments": fixture.FOLDER_ARGS}}
        )

        def transport(endpoint, request, headers, timeout, cancellation, **kwargs):
            cancellation.check()
            return f.reasoning.post(endpoint, json=request, headers=headers, timeout=timeout)

        with patch("imperium.pilot.reasoning._stream_local", side_effect=transport), self.server() as http:
            reply = session.generate(EXACT, *session.begin(EXACT))
            action = reply["action_id"]
            review = local_review.prepare(session, action)
            self.assertEqual(review["arguments"], fixture.FOLDER_ARGS)
            self.assertFalse(http.calls)
            self.assertEqual(local_review.approve(session, action, review["digest"]), "approved")
            self.assertTrue(local_review.run_approved(f.pilot, self.account, action))
            status = local_review.status(session, action)
            self.assertTrue(status["verified"])
            self.assertNotIn(fixture.PRIVATE_NAME, status["receipt"])
            self.assertIn(
                fixture.PRIVATE_NAME, json.dumps(studio_activity.detail(session, action, 0)["result"])
            )
            self.assertFalse(local_review.run_approved(f.pilot, self.account, action))
            self.assertEqual(len(http.calls), 5)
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
        self.assertNotIn("dropbox", studio_state.snapshot(private, external_execution=True))
        with patch("requests.Session.send", side_effect=AssertionError("offline provider call")) as outbound:
            answer = private.generate(EXACT, *private.begin(EXACT))
            self.assertIn("connected apps", answer["text"])
            self.assertFalse(model.calls)
            self.assertEqual(outbound.call_count, 0)

    def test_config_key_independence_and_closed_operation(self):
        path = self.f.path / "configured-dropbox"
        ref = "VANCE_DROPBOX_FIXTURE_ENCRYPTION_KEY"
        config = {
            "state_directory": str(path),
            "dropbox": {"enabled": True, "operations": list(p.CAPABILITIES), "encryption_key_env": ref},
        }
        store = Store(path / "pilot.sqlite3", clock=lambda: self.f.now)
        store.register("owner", "+15555550101", "+15555550202", "AC" + "a" * 32, "America/Chicago")
        store.set_provisioned("owner", verified=True)
        with store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
        key = Fernet.generate_key().decode()
        with patch.dict("os.environ", {ref: key, "VANCE_PEER_KEY": key}):
            manager, _, offered = build_dropbox_services(config, store)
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
            with self.assertRaisesRegex(ValueError, "dropbox-key-not-independent"):
                build_dropbox_services(config | {"discord": {"encryption_key_env": "VANCE_PEER_KEY"}}, store)
            with self.assertRaisesRegex(ValueError, "invalid-dropbox-profile"):
                configured_dropbox_capabilities(
                    config | {"dropbox": config["dropbox"] | {"operations": ["dropbox.file.download"]}}
                )
