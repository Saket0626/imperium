from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from urllib.parse import parse_qs, urlsplit

from cryptography.fernet import Fernet

from imperium.pilot.contracts import ProviderError
from imperium.pilot.store import Store
from imperium.pilot.telegram_setup import PairCandidate, Pairing, TelegramGrantStore, pair_owner, run_owner
from test_pilot_telegram_transport import (
    NO_WEBHOOK,
    NOW,
    ROUTE,
    TOKEN_FIXTURE,
    chat,
    fixture,
    sender,
    success,
    update,
)
from test_pilot_telegram_transport import accepted


IDENTITY_SETUP = ("getMe", *success(sender(ROUTE.bot_id, True) | {"username": "vance_fixture_bot"}))
OWNER = "+13125550101"


class TelegramSetupTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.now = NOW
        self.store = Store(Path(temp.name) / "pilot.sqlite3", clock=lambda: self.now)
        self.store.register(
            "owner", OWNER, "+13125550102", "123456", "America/Chicago", sms_provider="bandwidth"
        )
        self.store.set_provisioned("owner", verified=True)
        with self.store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
        self.key = Fernet.generate_key()
        self.manager = TelegramGrantStore(self.store, self.key)
        self.epoch = self.store.account("owner")["epoch"]

    def challenge(self, nonce, *, user=ROUTE.user_id, message_id=5, update_id=100):
        return update(
            update_id,
            text="/start " + nonce,
            message_id=message_id,
            date=NOW + 1,
            chat=chat(user),
            **{"from": sender(user)},
        )

    def test_real_pairing_challenge_exact_review_and_protected_grant(self):
        with fixture([IDENTITY_SETUP, NO_WEBHOOK]) as (client, calls, queue):
            lines = []
            nonce = None

            def write(line):
                nonlocal nonce
                lines.append(line)
                if line.startswith("https://t.me/"):
                    nonce = parse_qs(urlsplit(line).query)["start"][0]
                    result = [update(99, text="unrelated private fixture"), self.challenge(nonce)]
                    queue.append(("getUpdates", *success(result)))

            def confirm():
                self.assertTrue(lines[-1].startswith("Type LINK "))
                queue.extend([IDENTITY_SETUP, NO_WEBHOOK, ("getUpdates", *success([self.challenge(nonce)]))])
                return lines[-1].split(" to save", 1)[0].removeprefix("Type ")

            route = pair_owner(
                self.store,
                self.manager,
                "owner",
                TOKEN_FIXTURE,
                ROUTE.bot_id,
                read=confirm,
                write=write,
                session=client._session,
            )
            self.assertEqual(route.user_id, ROUTE.user_id)
            self.assertEqual(route.input_since, NOW + 1)
            self.assertFalse(queue)
            self.assertTrue(
                all("offset" not in payload for method, payload in calls if method == "getUpdates")
            )
            self.assertFalse(any(method == "sendMessage" for method, _ in calls))
            self.assertNotIn(TOKEN_FIXTURE, " ".join(lines))
            self.assertNotIn("unrelated private fixture", " ".join(lines))
            with self.store.read_db() as db:
                protected = db.execute(
                    "SELECT payload FROM telegram_grants WHERE account_id='owner'"
                ).fetchone()[0]
            self.assertNotIn(TOKEN_FIXTURE.encode(), protected)
            self.assertNotIn(str(ROUTE.chat_id).encode(), protected)
            self.now = NOW + 2
            self.assertEqual(self.manager.load("owner", TOKEN_FIXTURE), route)
            self.assertIsNone(self.manager.load("owner", "123456:" + "b" * 32))
            with self.assertRaisesRegex(ProviderError, "telegram-explicit-replacement-required"):
                pair_owner(
                    self.store, self.manager, "owner", TOKEN_FIXTURE, ROUTE.bot_id, session=client._session
                )
            self.assertTrue(self.manager.revoke("owner", route.revision))
            self.assertIsNone(self.manager.load("owner", TOKEN_FIXTURE))

    def test_conflicting_candidates_and_stale_confirmation_do_not_publish(self):
        with fixture([IDENTITY_SETUP, NO_WEBHOOK]) as (client, _, queue):
            pairing = Pairing(
                ROUTE.bot_id,
                TOKEN_FIXTURE,
                current=lambda: True,
                clock=lambda: self.now,
                session=client._session,
            )
            pairing.start()
            queue.append(
                (
                    "getUpdates",
                    *success(
                        [
                            self.challenge(pairing.nonce),
                            self.challenge(pairing.nonce, user=989899, message_id=6, update_id=101),
                        ]
                    ),
                )
            )
            with self.assertRaisesRegex(ProviderError, "telegram-pairing-ambiguous"):
                pairing.poll(wait=0)
            self.assertEqual(self.manager.revision("owner"), 0)
        with fixture([IDENTITY_SETUP, NO_WEBHOOK]) as (client, _, queue):
            pairing = Pairing(
                ROUTE.bot_id,
                TOKEN_FIXTURE,
                current=lambda: True,
                clock=lambda: self.now,
                session=client._session,
            )
            pairing.start()
            queue.append(("getUpdates", *success([self.challenge(pairing.nonce)])))
            pairing.poll(wait=0)
            expires = self.now + 86400
            proof = pairing.review("owner", 0, self.epoch, expires)
            with self.assertRaisesRegex(ProviderError, "telegram-pairing-confirmation-mismatch"):
                pairing.confirm(self.manager, "owner", 0, self.epoch, expires, "LINK wrong")
            with self.store.db() as db:
                db.execute("UPDATE accounts SET epoch=epoch+1 WHERE id='owner'")
            queue.extend(
                [IDENTITY_SETUP, NO_WEBHOOK, ("getUpdates", *success([self.challenge(pairing.nonce)]))]
            )
            with self.assertRaisesRegex(ProviderError, "telegram-grant-review-stale"):
                pairing.confirm(self.manager, "owner", 0, self.epoch, expires, "LINK " + proof)
            self.assertEqual(self.manager.revision("owner"), 0)

    def test_pairing_challenge_never_becomes_a_runtime_conversation_and_remote_model_denied(self):
        candidate = PairCandidate(ROUTE.bot_id, ROUTE.user_id, ROUTE.chat_id, 5, NOW - 1)
        route = self.manager.publish("owner", 0, self.epoch, candidate, TOKEN_FIXTURE, NOW + 86400)
        self.now = NOW + 2
        self.assertEqual(self.manager.load("owner", TOKEN_FIXTURE), route)
        called = []
        with self.assertRaisesRegex(ProviderError, "telegram-local-model-required"):
            run_owner(
                {"reasoning": {"endpoint": "https://example.invalid/paid"}},
                self.store,
                self.manager,
                "owner",
                TOKEN_FIXTURE,
                build_pilot=lambda config: called.append(config),
            )
        self.assertFalse(called)
        with fixture([]) as (client, _, queue):
            from imperium.pilot.telegram_transport import TelegramBotTransport

            runtime = TelegramBotTransport(
                route, TOKEN_FIXTURE, clock=lambda: self.now, session=client._session
            )
            queue.extend(
                [
                    IDENTITY_SETUP,
                    NO_WEBHOOK,
                    ("getUpdates", *success([self.challenge("unused", message_id=6)])),
                ]
            )
            result = runtime.poll(None, wait=0, current=lambda: True)
            self.assertEqual(len(result), 1)
            self.assertIsNone(result[0].incoming)

    def test_bounded_runner_actual_shared_reply_and_no_carrier_claim(self):
        from imperium.pilot.engine import Pilot

        candidate = PairCandidate(ROUTE.bot_id, ROUTE.user_id, ROUTE.chat_id, 5, NOW - 1)
        self.manager.publish("owner", 0, self.epoch, candidate, TOKEN_FIXTURE, NOW + 86400)
        self.now = NOW + 2
        self.store.receive("owner", "unbound-old-carrier-fixture", "Old unbound request")
        elapsed = [0]
        sent = []

        def respond(payload):
            sent.append(payload["text"])
            elapsed[0] = 61  # Stop after the actual accepted reply, not before it.
            return {"ok": True, "result": accepted(payload["text"], message_id=11, date=self.now)}

        responses = [
            IDENTITY_SETUP,
            NO_WEBHOOK,
            ("getUpdates", *success([update(100, text="Hello Vance", message_id=10, date=self.now)])),
            IDENTITY_SETUP,
            ("sendMessage", 200, respond),
        ]
        closed = []
        with fixture(responses) as (client, calls, queue):

            def build(_config):
                return Pilot(
                    self.store,
                    reasoner=SimpleNamespace(
                        respond=lambda **_context: (
                            {"reply": "Hello from our shared assistant.", "action": None},
                            {},
                        )
                    ),
                    sms_adapter=SimpleNamespace(close=lambda: closed.append(True)),
                    capabilities={},
                    daily_model_calls=10,
                )

            run_owner(
                {"reasoning": {"endpoint": "http://127.0.0.1:12345/v1/chat/completions"}},
                self.store,
                self.manager,
                "owner",
                TOKEN_FIXTURE,
                minutes=1,
                build_pilot=build,
                session=client._session,
                clock=lambda: elapsed[0],
            )
            self.assertFalse(queue)
            self.assertEqual(closed, [True])
            self.assertEqual(sent, ["Hello from our shared assistant."])
            self.assertEqual(
                [method for method, _ in calls],
                ["getMe", "getWebhookInfo", "getUpdates", "getMe", "sendMessage"],
            )
            with self.store.read_db() as db:
                old = db.execute(
                    "SELECT state FROM tasks WHERE json_extract(args,'$.event_id')='unbound-old-carrier-fixture'"
                ).fetchone()
                self.assertEqual(old[0], "waiting")
                self.assertEqual(db.execute("SELECT state FROM telegram_sends").fetchone()[0], "accepted")


if __name__ == "__main__":
    unittest.main()
