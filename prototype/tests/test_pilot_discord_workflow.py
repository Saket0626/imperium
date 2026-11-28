"""Reviewed Discord server-bot reads use the same executor and privacy fences."""

from contextlib import contextmanager
import json
import unittest
from unittest.mock import patch

from cryptography.fernet import Fernet

from imperium.pilot import (
    discord_provider as p,
    local_review,
    studio_activity,
    studio_read_targets,
    studio_state,
)
from imperium.pilot.config import build_discord_services, configured_discord_capabilities
from imperium.pilot.discord_connection import DiscordConnectionStore
from imperium.pilot.local_voice import LocalVoiceSession
from imperium.pilot.reply_guard import present
from imperium.pilot.studio_owner import build_owner_pilot
from imperium.pilot.store import Store
from test_pilot_offline_owner import LocalModel
from test_pilot_reasoning import Response
import test_pilot_outlook_mail_workflow as peers
import test_pilot_discord_provider as fixture


EXACT = f"Read Discord messages from channel ID {fixture.CHANNEL} limit 3"
META = f"Read Discord metadata for channel ID {fixture.CHANNEL}"
COUNT_FIRST = f"Read 3 Discord messages from channel ID {fixture.CHANNEL}"


class DiscordWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.peer = peers.OutlookWorkflowTests()
        self.peer.setUp()
        self.addCleanup(self.peer.doCleanups)
        self.f = self.peer.f
        self.store, self.account = self.f.store, self.f.account
        self.manager = DiscordConnectionStore(
            self.f.path / "discord-read",
            Fernet.generate_key(),
            current_epoch=lambda owner: self.store.read_admission_epoch(p.NAMESPACE, owner),
            on_change=self.store.apply_external_read_connection_change,
            clock=lambda: self.f.now,
        )
        self.manager.publish(
            self.account, expected_revision=0, expected_epoch=self.epoch(), credentials=self.credentials()
        )
        self.http_session = None
        self.f.pilot.discord_manager = self.manager
        self.f.pilot.discord_connector = self.connector
        self.f.pilot.discord_capabilities = dict(p.CAPABILITIES)
        self.f.pilot.capabilities.update(p.CAPABILITIES)

    def credentials(self, *, scopes=p.SCOPES):
        return {
            "subject": fixture.BOT,
            "guild_id": fixture.GUILD,
            "application_id": fixture.APP,
            "owner_user_id": fixture.OWNER,
            "scopes": sorted(scopes),
            "channel_ids": [fixture.CHANNEL],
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
            raise AssertionError("Missing Discord loopback fixture")
        return p.DiscordReadConnector(
            account,
            grant.subject,
            grant.guild_id,
            grant.application_id,
            grant.owner_user_id,
            grant.revision,
            grant.account_epoch,
            self.manager.load,
            session=self.http_session,
            clock=lambda: self.f.now,
        )

    @contextmanager
    def server(self, responses=None):
        if responses is None:
            responses = fixture.proof_rows() + [fixture.page([fixture.message()])] + fixture.proof_rows()
        server = fixture.FixtureServer(responses)
        session = fixture.LocalOnlySession(server)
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

    def test_saved_channel_suggestions_require_content_scope_for_page(self):
        session = LocalVoiceSession(self.f.pilot, self.account)
        self.addCleanup(session.close)
        page = studio_read_targets.project(
            session, p.NAMESPACE, session.context_generation(), session.generation
        )
        self.assertEqual(
            page["targets"],
            [
                {
                    "label": f"Channel 1 · …{fixture.CHANNEL[-6:]}",
                    "commands": [
                        {"label": "Prepare channel metadata", "text": META},
                        {"label": "Prepare 5-message page", "text": COUNT_FIRST.replace("Read 3", "Read 5")},
                    ],
                }
            ],
        )
        for value in (fixture.TOKEN, fixture.OWNER, fixture.BOT, fixture.GUILD, fixture.APP):
            self.assertNotIn(value, json.dumps(page))
        session.close()
        self.manager.publish(
            self.account,
            expected_revision=self.manager.revision(self.account),
            expected_epoch=self.epoch(),
            credentials=self.credentials(scopes=p.METADATA_SCOPES),
        )
        new_session = LocalVoiceSession(self.f.pilot, self.account)
        self.addCleanup(new_session.close)
        narrow = studio_read_targets.project(
            new_session, p.NAMESPACE, new_session.context_generation(), new_session.generation
        )
        self.assertEqual(
            narrow["targets"][0]["commands"], [{"label": "Prepare channel metadata", "text": META}]
        )
        self.assertEqual(self.action_count(), 0)
        self.assertFalse(self.f.reasoning.calls)

    def test_signed_exact_content_page_inert_receipt_and_revoke(self):
        f = self.f
        peer = self.peer.manager.load(self.account)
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
            self.assertIn(fixture.PRIVATE_TEXT, json.dumps(data))
            self.assertIn(fixture.PRIVATE_TOPIC, json.dumps(data))
            for value in (
                fixture.PRIVATE_TEXT,
                fixture.PRIVATE_TOPIC,
                "PRIVATE AUTHOR",
                "PRIVATE MENTION",
                "private-attachment",
            ):
                self.assertNotIn(value, json.dumps(f.sent))
                self.assertNotIn(value, json.dumps(self.store.history(self.account, for_reasoning=True)))
            self.assertNotIn("PRIVATE AUTHOR", json.dumps(saved))
            self.assertNotIn("private-attachment", json.dumps(saved))
            self.assertEqual(f.ingest("APPROVE " + action["id"]), "accepted")
            f.drain()
            self.assertEqual(len(http.calls), 15)
        self.revoke()
        self.assertIsNone(self.store.task(action["id"])["result"])
        self.assertEqual(self.peer.manager.load(self.account), peer)

    def test_wrong_target_compound_missing_content_scope_and_disconnected(self):
        f = self.f
        self.assertEqual(
            f.pilot.external_selection(self.store.account(self.account), COUNT_FIRST).operation.name,
            p.MESSAGES_LIST,
        )
        for text in (
            EXACT.replace(fixture.CHANNEL, fixture.OTHER),
            EXACT + " and send email",
            "Read Discord channel notices",
        ):
            self.assertEqual(f.ingest(text), "accepted")
            f.drain()
            self.assertEqual(self.action_count(), 0)
        self.manager.publish(
            self.account,
            expected_revision=self.manager.revision(self.account),
            expected_epoch=self.epoch(),
            credentials=self.credentials(scopes=p.METADATA_SCOPES),
        )
        before = len(f.reasoning.calls)
        f.ingest(EXACT)
        f.drain()
        self.assertEqual(len(f.reasoning.calls), before)
        self.assertEqual(self.action_count(), 0)
        with self.server(fixture.proof_rows() + fixture.proof_rows()) as http:
            action = f.plan(META, p.CHANNEL_GET, fixture.META_ARGS)
            self.assertEqual(action["state"], "proposed")
            f.drain()
            self.assertFalse(http.calls)
            f.ingest("APPROVE " + action["id"])
            f.drain()
            self.assertEqual(self.store.task(action["id"])["state"], "verified")
            self.assertEqual(len(http.calls), 14)
        self.revoke()
        f.pilot.discord_capabilities = {}
        for operation in p.CAPABILITIES:
            f.pilot.capabilities.pop(operation)
        f.pilot.discord_manager = f.pilot.discord_connector = None
        before = len(f.reasoning.calls)
        f.ingest(EXACT)
        f.drain()
        self.assertEqual(len(f.reasoning.calls), before)
        self.assertTrue(any("Discord read isn't available" in message["body"] for message in f.sent))
        self.assertEqual(
            present("I retrieved your Discord messages.", {}, channel="sms", user_text=EXACT).reason,
            "source-result",
        )
        self.assertEqual(
            present(
                "Your Discord channel has three new messages.", {}, channel="sms", user_text="Hello"
            ).reason,
            "source-result",
        )
        self.assertIsNone(
            present(
                "A Discord channel has a unique ID.", {}, channel="sms", user_text="What is Discord?"
            ).reason
        )

    def test_local_review_and_offline_privacy(self):
        f = self.f
        f.pilot.sms_adapter = None
        session = LocalVoiceSession(f.pilot, self.account)
        self.addCleanup(session.close)
        session.local_review_enabled = True
        self.assertEqual(
            studio_state.snapshot(session, external_execution=True)["discord"]["state"], "connected"
        )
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
            self.assertNotIn(fixture.PRIVATE_TEXT, status["receipt"])
            self.assertIn(
                fixture.PRIVATE_TEXT, json.dumps(studio_activity.detail(session, action, 0)["result"])
            )
            self.assertFalse(local_review.run_approved(f.pilot, self.account, action))
            self.assertEqual(len(http.calls), 15)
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
        self.assertNotIn("discord", studio_state.snapshot(private, external_execution=True))
        with patch("requests.Session.send", side_effect=AssertionError("offline provider call")) as outbound:
            answer = private.generate(EXACT, *private.begin(EXACT))
            self.assertIn("connected apps", answer["text"])
            self.assertFalse(model.calls)
            self.assertEqual(outbound.call_count, 0)

    def test_key_and_operation_contract(self):
        path = self.f.path / "configured-discord"
        ref = "VANCE_DISCORD_FIXTURE_ENCRYPTION_KEY"
        config = {
            "state_directory": str(path),
            "discord": {"enabled": True, "operations": list(p.CAPABILITIES), "encryption_key_env": ref},
        }
        store = Store(path / "pilot.sqlite3", clock=lambda: self.f.now)
        store.register("owner", "+15555550101", "+15555550202", "AC" + "a" * 32, "America/Chicago")
        store.set_provisioned("owner", verified=True)
        with store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
        key = Fernet.generate_key().decode()
        with patch.dict("os.environ", {ref: key, "VANCE_PEER_KEY": key}):
            manager, _, offered = build_discord_services(config, store)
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
            with self.assertRaisesRegex(ValueError, "discord-key-not-independent"):
                build_discord_services(
                    config | {"outlook_mail": {"encryption_key_env": "VANCE_PEER_KEY"}}, store
                )
            with self.assertRaisesRegex(ValueError, "invalid-discord-profile"):
                configured_discord_capabilities(
                    config | {"discord": config["discord"] | {"operations": ["discord.messages.send"]}}
                )
