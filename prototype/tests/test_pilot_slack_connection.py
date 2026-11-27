"""Protected grant and exact owner-literal Slack plan tests."""

from contextlib import closing
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from cryptography.fernet import Fernet

from imperium.pilot import slack_provider as s, slack_plan as plan
from imperium.pilot.contracts import ProviderError
from imperium.pilot.slack_connection import SlackConnectionStore
from imperium.pilot.github_connection import GitHubConnectionStore
import test_pilot_slack_provider as f
import test_pilot_github_provider as g


class SlackConnectionTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name)
        self.key = Fernet.generate_key()
        self.epochs = {s.NAMESPACE: 3, g.gh.NAMESPACE: 4}
        self.now = f.NOW
        self.pending = False
        self.changes = []
        self.creds = {
            "subject": f.SUBJECT,
            "team_id": f.TEAM,
            "bot_id": f.BOT,
            "scopes": sorted(s.SCOPES),
            "channel_ids": [f.OTHER, f.CHANNEL],
            "access_token": f.TOKEN,
            "expires_at": self.now + 600,
        }
        self.manager = self.make(s.NAMESPACE)

    def make(self, namespace):
        cls = SlackConnectionStore if namespace == s.NAMESPACE else GitHubConnectionStore
        return cls(
            self.directory,
            self.key,
            current_epoch=lambda account: self.epochs[namespace] if account == f.ACCOUNT else None,
            on_change=self.change,
            clock=lambda: self.now,
        )

    def change(self, namespace, account, expected_epoch, revision, event):
        self.assertEqual(account, f.ACCOUNT)
        self.assertEqual(self.epochs[namespace], expected_epoch)
        if self.pending:
            raise RuntimeError("fixture publication failed")
        self.epochs[namespace] += 1
        self.changes.append((namespace, revision, event))
        return self.epochs[namespace]

    def publish(self, creds=None):
        return self.manager.publish(
            f.ACCOUNT,
            expected_revision=0,
            expected_epoch=self.epochs[s.NAMESPACE],
            credentials=self.creds if creds is None else creds,
        )

    def test_protected_exact_identity_channel_and_scope_no_plaintext_status(self):
        self.assertEqual(self.publish(), 1)
        grant = self.manager.load(f.ACCOUNT)
        self.assertEqual(grant.team_id, f.TEAM)
        self.assertEqual(grant.bot_id, f.BOT)
        self.assertEqual(grant.subject, f.SUBJECT)
        self.assertEqual(grant.channel_ids, (f.CHANNEL, f.OTHER))
        self.assertEqual(grant.account_epoch, self.epochs[s.NAMESPACE])
        self.assertEqual(grant, self.make(s.NAMESPACE).load(f.ACCOUNT))
        status = self.manager.status(f.ACCOUNT)
        self.assertTrue(status["connected"])
        for value in (f.TOKEN, f.TEAM, f.BOT, f.SUBJECT, f.CHANNEL, f.OTHER):
            self.assertNotIn(value, repr(status))
            self.assertNotIn(value.encode(), self.manager.path.read_bytes())
        self.assertNotIn(f.TOKEN, repr(grant))
        with closing(sqlite3.connect(self.manager.path)) as db:
            row = db.execute("SELECT state,payload FROM read_grants WHERE account=?", (f.ACCOUNT,)).fetchone()
        self.assertEqual(row[0], "connected")
        self.assertIsInstance(row[1], bytes)

    def test_invalid_broad_scope_tokens_ids_and_expiry_refused(self):
        for changes in (
            {"subject": "display name"},
            {"subject": "B123ABC456"},
            {"bot_id": "U123ABC456"},
            {"team_id": "E123ABC456"},
            {"scopes": [s.CHANNELS_HISTORY]},
            {"scopes": [s.CHANNELS_READ, "groups:read"]},
            {"scopes": [s.CHANNELS_READ, "chat:write"]},
            {"scopes": [s.CHANNELS_READ, s.CHANNELS_READ]},
            {"channel_ids": []},
            {"channel_ids": [f.CHANNEL, f.CHANNEL]},
            {"channel_ids": ["G123ABC456"]},
            {"channel_ids": ["D123ABC456"]},
            {"channel_ids": ["https://slack.com/archives/" + f.CHANNEL]},
            {"access_token": "xoxp-user-token-disallowed"},
            {"access_token": "xoxe-refresh-token-disallowed"},
            {"access_token": "xapp-app-token-disallowed"},
            {"expires_at": False},
            {"expires_at": float("inf")},
            {"refresh_token": "not retained"},
            {"url": "https://example.test"},
        ):
            with self.subTest(changes=changes), self.assertRaises(ProviderError):
                self.publish(self.creds | changes)
        with self.assertRaisesRegex(ProviderError, "read-grant-expired"):
            self.publish(self.creds | {"expires_at": self.now - 1})
        self.assertIsNone(self.manager.load(f.ACCOUNT))
        self.assertFalse(self.changes)

    def test_admitted_rotating_bot_token_finite_expiry(self):
        self.publish(
            self.creds | {"access_token": "xoxe.xoxb-1-synthetic-fixture", "expires_at": self.now + 60}
        )
        self.assertTrue(self.manager.status(f.ACCOUNT)["connected"])
        self.now += 61
        self.assertIsNone(self.manager.load(f.ACCOUNT))
        self.assertEqual(self.manager.status(f.ACCOUNT)["reason"], "expired")

    def test_pending_recovery_revoke_independent_peer(self):
        peer = self.make(g.gh.NAMESPACE)
        peer.publish(
            f.ACCOUNT,
            expected_revision=0,
            expected_epoch=self.epochs[g.gh.NAMESPACE],
            credentials={
                "subject": g.SUBJECT,
                "scopes": [g.gh.METADATA_READ],
                "repositories": [{"full_name": g.REPO, "id": g.REPO_ID}],
                "access_token": g.TOKEN,
                "expires_at": self.now + 600,
            },
        )
        original = peer.load(f.ACCOUNT)
        self.pending = True
        with self.assertRaisesRegex(ProviderError, "publication-pending"):
            self.publish()
        self.assertIsNone(self.manager.load(f.ACCOUNT))
        self.pending = False
        self.assertEqual(self.make(s.NAMESPACE).recover(f.ACCOUNT), 1)
        admitted = self.manager.load(f.ACCOUNT)
        self.assertIsNotNone(admitted)
        self.manager.revoke(
            f.ACCOUNT, expected_revision=admitted.revision, expected_epoch=admitted.account_epoch
        )
        self.assertIsNone(self.manager.load(f.ACCOUNT))
        self.assertEqual(peer.load(f.ACCOUNT), original)
        with self.assertRaises(ProviderError):
            self.manager.publish(
                f.ACCOUNT,
                expected_revision=admitted.revision,
                expected_epoch=admitted.account_epoch,
                credentials=self.creds,
            )


class SlackPlanTests(unittest.TestCase):
    def test_exact_literals_and_limit(self):
        metadata = f"Check Slack metadata for channel ID {f.CHANNEL}."
        self.assertEqual(plan.exact_arguments(metadata, s.CHANNEL_GET), f.ARGS)
        for text, limit in (
            (f"Read recent Slack messages in channel {f.CHANNEL}", 10),
            (f"Read last five Slack messages in channel ID {f.CHANNEL}", 5),
            (f"Read last 5 Slack messages in channel ID '{f.CHANNEL}'", 5),
            (f"Show 15 recent Slack messages for channel ID: {f.CHANNEL}.", 15),
            (f"Read 5 Slack messages from channel ID {f.CHANNEL}.", 5),
            (f"Read five messages from Slack channel ID {f.CHANNEL}.", 5),
        ):
            self.assertEqual(
                plan.exact_arguments(text, s.MESSAGES_RECENT), f.ARGS | {"max_results": limit}, text
            )
        self.assertEqual(plan.canonical_arguments(s.MESSAGES_RECENT, f.ARGS), f.ARGS | {"max_results": 10})

    def test_unsupported_or_wrong_literal_no_guessing(self):
        for text in (
            "Read Slack messages in general",
            f"Read Slack messages from https://slack.com/archives/{f.CHANNEL}",
            f"Read Slack channel ID {f.CHANNEL} or {f.OTHER}",
            f"Read Slack channel ID {f.CHANNEL}/threads",
            f"Read Slack channel ID {f.CHANNEL}.test",
            "Read Slack channel ID G123ABC456",
            f"Read Slack channel ID {f.CHANNEL} or https://slack.com/archives/{f.OTHER}",
            f"Read Slack messages from general or channel ID {f.CHANNEL}",
            f"Read Slack messages from #general and channel ID {f.CHANNEL}",
            f"Read latest Slack messages including threads in channel ID {f.CHANNEL}",
            f"Read Slack messages with attachments in channel ID {f.CHANNEL}",
            f"Read last 300abc Slack messages in channel ID {f.CHANNEL}",
            f"Read last five or seven Slack messages in channel ID {f.CHANNEL}",
            f"Read last 16 Slack messages in channel ID {f.CHANNEL}",
            f"Read last 0 Slack messages in channel ID {f.CHANNEL}",
            f"Read last -5 Slack messages in channel ID {f.CHANNEL}",
            f"Read last 2.5 Slack messages in channel ID {f.CHANNEL}",
            f"Read last 999999999999999999 Slack messages in channel ID {f.CHANNEL}",
            f"Read last 5 or 7 Slack messages in channel ID {f.CHANNEL}",
            f"Read 16 Slack messages in channel ID {f.CHANNEL}",
            f"Read -5 Slack messages in channel ID {f.CHANNEL}",
            f"Read 2.5 Slack messages in channel ID {f.CHANNEL}",
            f"Read last one hundred Slack messages in channel ID {f.CHANNEL}",
            f"Read last dozen Slack messages in channel ID {f.CHANNEL}",
            f"Read 1000 Slack messages in channel ID {f.CHANNEL}",
            f"Read all Slack messages in channel ID {f.CHANNEL}",
            f"Read first 5 Slack messages in channel ID {f.CHANNEL}",
            f"Read Slack messages from last week in channel ID {f.CHANNEL}",
        ):
            self.assertIsNone(plan.exact_arguments(text, s.MESSAGES_RECENT), text)
        self.assertIsNone(
            plan.exact_arguments(f"Update Slack channel ID {f.CHANNEL}", "slack.channel.update")
        )
