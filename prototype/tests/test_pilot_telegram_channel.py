"""Actual shared Pilot + signed-in-provider-shaped disposable Telegram HTTP."""

from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from cryptography.fernet import Fernet

from imperium.pilot.contracts import ProviderError
from imperium.pilot.engine import Pilot
from imperium.pilot.google import CAPABILITIES, EncryptedTokenStore, GoogleConnector, SCOPES
from imperium.pilot.store import Store
from imperium.pilot.telegram_channel import CURSOR_MAX_AGE, TelegramChannel
from imperium.pilot.telegram_transport import OwnerRoute, TelegramBotTransport
from test_pilot_google import GoogleHTTP
from test_pilot_telegram_transport import (
    IDENTITY,
    NO_WEBHOOK,
    NOW,
    ROUTE,
    TOKEN_FIXTURE,
    accepted,
    chat,
    fixture,
    message,
    sender,
    success,
    update,
)


OWNER = "+13125550101"
PAYLOAD = {"to": "sam@example.test", "subject": "Practice", "body": "Are you free Thursday?"}


def polled(updates):
    return [IDENTITY, NO_WEBHOOK, ("getUpdates", *success(updates))]


def send_reply(identifier, captured):
    def respond(payload):
        captured[identifier] = payload["text"]
        return {"ok": True, "result": accepted(payload["text"], message_id=identifier)}

    return [IDENTITY, ("sendMessage", 200, respond)]


class TelegramChannelTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.now = NOW
        self.store = Store(self.root / "pilot.sqlite3", clock=lambda: self.now)
        self.store.register(
            "owner", OWNER, "+13125550102", "123456", "America/Chicago", sms_provider="bandwidth"
        )
        self.store.set_provisioned("owner", verified=True)
        with self.store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
        self.tokens = EncryptedTokenStore(self.root / "tokens", Fernet.generate_key())
        self.tokens.save(
            "owner",
            {
                "access_token": "fixture-token",
                "refresh_token": "fixture-refresh",
                "expires_at": NOW + 3600,
                "scopes": list(SCOPES),
                "email": "owner@example.test",
                "subject": "fixture-owner",
            },
        )
        self.google = GoogleHTTP()
        self.sms_calls = []
        self.plan = {"reply": "We can talk about the workshop.", "action": None}
        self.contexts = []
        self.active = True

    def model(self, **context):
        self.contexts.append(context)
        return self.plan.copy(), {}

    def create(self, client):
        channel = TelegramChannel(
            self.store, "owner", OWNER, client, authorized=lambda route: self.active and route == client.route
        )
        pilot = Pilot(
            self.store,
            reasoner=SimpleNamespace(respond=self.model),
            sms_adapter=lambda account: self.sms_calls.append(account),
            connector=lambda account: GoogleConnector(
                account, self.tokens, session=self.google, clock=lambda: self.now
            ),
            daily_model_calls=20,
            capabilities=CAPABILITIES,
            local_token_store=self.tokens,
            messages={"owner": channel},
        )
        return pilot, channel

    def drain(self, pilot):
        for _ in range(20):
            if not pilot.run_telegram_once("owner"):
                due = self.rows(
                    "SELECT MIN(due) AS due FROM tasks WHERE kind='sms' AND state='waiting' AND error='telegram-pacing-deferred'"
                )[0]["due"]
                if due is not None and due > self.now:
                    self.now = due
                    continue
                break
        else:
            self.fail("test work did not drain")

    def rows(self, sql, args=()):
        with self.store.read_db() as db:
            return [dict(row) for row in db.execute(sql, args).fetchall()]

    def test_poll_shared_context_and_accepted_reply_not_delivered(self):
        captured = {}
        with fixture(
            polled([update(100, text="Let's talk about woodworking.", message_id=5)])
            + send_reply(6, captured)
        ) as (client, calls, queue):
            pilot, channel = self.create(client)
            self.assertTrue(channel.poll_once(wait=0))
            self.drain(pilot)
            self.assertEqual(captured[6], self.plan["reply"])
            sent = self.rows("SELECT * FROM telegram_sends")[0]
            task = self.store.task(sent["operation"])
            self.assertEqual(
                (sent["state"], sent["provider_message_id"], task["state"]), ("accepted", 6, "submitted")
            )
            self.assertEqual(task["result"]["delivery"], "unknown")
            self.assertEqual(task["result"]["provider_message_id"], "6")
            self.assertEqual(self.rows("SELECT next_offset FROM telegram_cursors"), [{"next_offset": 101}])
            # A real provider-shaped reply points at the exact previously
            # accepted bot message; the shared history survives across polls.
            prior = message(6, captured[6], **{"from": sender(ROUTE.bot_id, True), "date": NOW})
            queue.extend(
                polled(
                    [update(101, text="And what tool first?", message_id=8, date=NOW, reply_to_message=prior)]
                )
                + send_reply(9, captured)
            )
            self.plan = {"reply": "Start with a good measuring tape.", "action": None}
            self.assertTrue(channel.poll_once(wait=0))
            self.drain(pilot)
            self.assertEqual(captured[9], self.plan["reply"])
            self.assertEqual(self.store.task(sent["operation"])["state"], "delivered")
            self.assertTrue(any("woodworking" in str(item) for item in self.contexts[-1]["history"]))
            self.assertTrue(any("workshop" in str(item) for item in self.contexts[-1]["history"]))
            self.assertFalse(self.sms_calls or queue)
            self.assertEqual(
                [payload.get("offset") for method, payload in calls if method == "getUpdates"], [None, 101]
            )

    def test_exact_reply_to_review_approves_once_wrong_or_plain_does_not(self):
        captured = {}
        self.plan = {"reply": "", "action": {"name": "gmail.send", "arguments": PAYLOAD}}
        prompt = 'Email sam@example.test with subject "Practice" and body "Are you free Thursday?"'
        with fixture(polled([update(100, text=prompt, message_id=5)]) + send_reply(6, captured)) as (
            client,
            _calls,
            queue,
        ):
            pilot, channel = self.create(client)
            channel.poll_once(wait=0)
            self.drain(pilot)
            actions = self.rows("SELECT id,state FROM tasks WHERE kind='action'")
            self.assertEqual(len(actions), 1)
            task_id = actions[0]["id"]
            self.assertEqual(actions[0]["state"], "proposed")
            self.assertIn(task_id, captured[6])
            self.assertEqual(self.google.send_count, 0)
            wrong = message(6, captured[6] + " changed", **{"from": sender(ROUTE.bot_id, True), "date": NOW})
            queue.extend(
                polled(
                    [update(101, text=f"APPROVE {task_id}", message_id=8, date=NOW, reply_to_message=wrong)]
                )
                + send_reply(9, captured)
            )
            channel.poll_once(wait=0)
            self.drain(pilot)
            self.assertEqual(self.google.send_count, 0)
            self.assertEqual(self.store.task(task_id)["state"], "proposed")
            self.assertEqual(
                self.rows("SELECT reply_event_id FROM telegram_sends WHERE provider_message_id=6"),
                [{"reply_event_id": None}],
            )
            queue.extend(
                polled([update(102, text=f"APPROVE {task_id}", message_id=10, date=NOW)])
                + send_reply(11, captured)
            )
            channel.poll_once(wait=0)
            self.drain(pilot)
            self.assertEqual(self.google.send_count, 0)
            self.assertEqual(self.store.task(task_id)["state"], "proposed")
            exact = message(6, captured[6], **{"from": sender(ROUTE.bot_id, True), "date": NOW})
            queue.extend(
                polled(
                    [update(103, text=f"APPROVE {task_id}", message_id=12, date=NOW, reply_to_message=exact)]
                )
            )
            # Pacing can supersede the separate approval acknowledgment once
            # the verified action completes. Its preflight identity read is
            # still allowed, but the dispatch check refuses the stale notice.
            queue.extend([IDENTITY] + send_reply(13, captured))
            channel.poll_once(wait=0)
            # Neither inbound approval nor the resulting reviewed execution
            # and outbound status may escape the dedicated Telegram route.
            self.assertIsNone(self.store.claim())
            self.assertEqual(self.google.send_count, 0)
            self.drain(pilot)
            self.assertEqual(self.store.task(task_id)["state"], "verified")
            self.assertEqual(self.google.send_count, 1)
            sent_mail = self.google.parsed("sent1")
            self.assertEqual(sent_mail["To"], PAYLOAD["to"])
            self.assertEqual(sent_mail["Subject"], PAYLOAD["subject"])
            self.assertEqual(sent_mail.get_payload(decode=True).decode().strip(), PAYLOAD["body"])
            self.assertFalse(queue)
            self.assertIn("sent", captured[13].lower())
            # A repeated native message (new update ID) remains a duplicate;
            # no model, send, approval or external effect is repeated.
            queue.extend(
                polled(
                    [update(104, text=f"APPROVE {task_id}", message_id=12, date=NOW, reply_to_message=exact)]
                )
            )
            self.assertEqual(channel.poll_once(wait=0), ("duplicate",))
            self.drain(pilot)
            self.assertEqual(self.google.send_count, 1)
            self.assertFalse(self.sms_calls or queue)

    def test_cursor_restart_dedup_and_revocation(self):
        with fixture(polled([update(100, text="Hello", message_id=5)])) as (client, calls, queue):
            _, channel = self.create(client)
            self.assertIsNotNone(channel.binding())
            original = channel.journal.advance
            channel.journal.advance = lambda *_args: False
            with self.assertRaisesRegex(ProviderError, "telegram-cursor-save-unverified"):
                channel.poll_once(wait=0)
            channel.journal.advance = original
            self.assertEqual(len(self.rows("SELECT * FROM receipts WHERE telegram_sent_at IS NOT NULL")), 1)
            queue.extend(
                polled(
                    [
                        update(100, text="Hello", message_id=5),
                        update(101, text="unrelated", message_id=6, chat=chat(987654)),
                    ]
                )
            )
            self.assertEqual(channel.poll_once(wait=0), ("duplicate", "filtered"))
            self.assertEqual(self.rows("SELECT next_offset FROM telegram_cursors"), [{"next_offset": 102}])
            self.active = False
            with self.assertRaisesRegex(ProviderError, "telegram-route-expired"):
                channel.poll_once(wait=0)
            self.assertEqual(sum(method == "getUpdates" for method, _ in calls), 2)

    def test_scoped_worker_does_not_claim_old_carrier_and_recovers_exact_api_acceptance(self):
        captured = {}
        # A prior independent inbound text remains queued, without a native binding.
        self.store.receive("owner", "old-carrier-receipt", "Old carrier request")
        old_task = self.rows("SELECT id,state FROM tasks WHERE kind='conversation'")[0]["id"]
        with fixture(polled([update(100, text="Hello", message_id=5)]) + send_reply(6, captured)) as (
            client,
            _calls,
            queue,
        ):
            pilot, channel = self.create(client)
            channel.poll_once(wait=0)
            self.drain(pilot)
            self.assertEqual(self.store.task(old_task)["state"], "waiting")
            send = self.rows("SELECT * FROM telegram_sends")[0]
            task = self.store.task(send["operation"])
            self.assertEqual(task["state"], "submitted")
            # Reconstruct the crash boundary: exact acceptance committed but
            # the shared task state still has its old issuing lease.
            with self.store.db() as db:
                db.execute(
                    "UPDATE tasks SET state='running',result=NULL,lease='dead-worker',lease_until=? WHERE id=?",
                    (NOW - 1, send["operation"]),
                )
            self.assertFalse(pilot.run_telegram_once("owner"))
            recovered = self.store.task(send["operation"])
            self.assertEqual(recovered["state"], "submitted")
            self.assertEqual(recovered["result"]["recovered_from"], "persisted-api-acceptance")
            self.assertEqual(recovered["result"]["delivery"], "unknown")
            self.assertEqual(self.store.task(old_task)["state"], "waiting")
            self.assertFalse(queue or self.sms_calls)

    def test_general_worker_leaves_telegram_work_for_exact_route_and_recovers_receipt(self):
        captured = {}
        with fixture(polled([update(100, text="Hello", message_id=5)]) + send_reply(6, captured)) as (
            client,
            _calls,
            queue,
        ):
            pilot, channel = self.create(client)
            self.assertTrue(channel.poll_once(wait=0))
            queued = self.rows("SELECT id,state FROM tasks WHERE kind='conversation'")[0]
            self.assertIsNone(self.store.claim())
            self.assertEqual(self.store.task(queued["id"])["state"], "waiting")
            self.assertFalse(self.contexts or self.sms_calls or captured)
            self.drain(pilot)
            self.assertEqual(captured[6], self.plan["reply"])
            send = self.rows("SELECT * FROM telegram_sends")[0]
            with self.store.db() as db:
                db.execute(
                    "UPDATE tasks SET state='running',result=NULL,lease='dead-worker',lease_until=? WHERE id=?",
                    (NOW - 1, send["operation"]),
                )
            self.assertIsNone(self.store.claim())
            recovered = self.store.task(send["operation"])
            self.assertEqual(recovered["state"], "submitted")
            self.assertEqual(recovered["result"]["recovered_from"], "persisted-api-acceptance")
            self.assertEqual(recovered["result"]["delivery"], "unknown")
            self.assertFalse(queue or self.sms_calls)

    def test_poll_lease_bot_uniqueness_and_old_offset_retired_without_ack(self):
        with fixture(polled([update(100, text="Hello", message_id=5)])) as (client, _, queue):
            _, channel = self.create(client)
            channel.poll_once(wait=0)
            nonce = channel.journal.lease(channel.poll_key)
            with self.assertRaisesRegex(ProviderError, "telegram-poller-busy"):
                channel.poll_once(wait=0)
            channel.journal.release(channel.poll_key, nonce)
            with self.store.db() as db:
                db.execute("UPDATE telegram_cursors SET last_poll=?", (NOW - CURSOR_MAX_AGE,))
            queue.extend(polled([]))
            channel.poll_once(wait=0)
            self.assertEqual(self.rows("SELECT next_offset FROM telegram_cursors"), [{"next_offset": None}])
            other = OwnerRoute(
                client.route.bot_id, 998877, 998877, 1, client.route.input_since, client.route.expires_at
            )
            self.store.register(
                "other", "+13125550103", "+13125550104", "123456", "America/Chicago", sms_provider="bandwidth"
            )
            self.store.set_provisioned("other", verified=True)
            with self.store.db() as db:
                db.execute("UPDATE accounts SET enabled=1 WHERE id='other'")
            alternate = TelegramBotTransport(other, TOKEN_FIXTURE, session=client._session, clock=lambda: NOW)
            with self.assertRaisesRegex(ValueError, "telegram-route-not-admitted"):
                TelegramChannel(self.store, "other", "+13125550103", alternate, authorized=lambda _: True)

    def test_uncertain_submission_never_replays_and_chat_pacing_refunds_attempt(self):
        captured = {}
        with fixture(polled([update(100, text="Hello", message_id=5)]) + send_reply(6, captured)) as (
            client,
            calls,
            queue,
        ):
            pilot, channel = self.create(client)
            channel.poll_once(wait=0)
            self.drain(pilot)
            queue.extend(polled([update(101, text="Another question", message_id=8, date=NOW)]))
            channel.poll_once(wait=0)
            self.assertTrue(pilot.run_telegram_once("owner"))  # conversation
            self.assertTrue(pilot.run_telegram_once("owner"))  # pacing, no POST
            self.assertEqual(sum(method == "sendMessage" for method, _ in calls), 1)
            paced = self.rows("SELECT id,attempts,due FROM tasks WHERE error='telegram-pacing-deferred'")[0]
            self.assertEqual(paced["attempts"], 0)
            self.now = paced["due"]
            queue.extend([IDENTITY, ("sendMessage", 500, {"ok": False, "error_code": 500})])
            self.drain(pilot)
            task = self.store.task(paced["id"])
            self.assertEqual(task["state"], "uncertain")
            self.assertEqual(
                self.rows("SELECT state FROM telegram_sends WHERE operation=?", (paced["id"],)),
                [{"state": "uncertain"}],
            )
            self.now += 120
            self.assertFalse(pilot.run_telegram_once("owner"))
            self.assertEqual(sum(method == "sendMessage" for method, _ in calls), 2)
            self.assertFalse(queue or self.sms_calls)


if __name__ == "__main__":
    unittest.main()
