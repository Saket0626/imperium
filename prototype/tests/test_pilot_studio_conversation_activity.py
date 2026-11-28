"""Metadata-only continuity over existing authenticated fixture routes."""

import json
from types import SimpleNamespace
import unittest

from imperium.pilot.local_voice import LocalVoiceSession
from imperium.pilot import studio_conversation_activity as activity
import test_pilot_messages as imessage
import test_pilot_rbm as rcs
import test_pilot_telegram_channel as telegram
import test_pilot_bandwidth_integration as bandwidth
import test_pilot_offline_owner as offline
from test_pilot_telegram_transport import NOW, ROUTE, fixture, message, sender, update


class ConversationActivityTests(unittest.TestCase):
    def harness(self, cls):
        h = cls()
        h.setUp()
        self.addCleanup(h.doCleanups)
        return h

    def session(self, pilot):
        s = LocalVoiceSession(pilot, "owner")
        self.addCleanup(s.close)
        return s

    def scope(self, s):
        with s.store.read_db() as db:
            row = db.execute(
                "SELECT generation FROM company_state WHERE account_id=?", (s.account_id,)
            ).fetchone()
            return row[0] if row else 0

    def read(self, s):
        page = activity.read(s, self.scope(s), s.generation)
        self.assertIsNotNone(page)
        self.assertEqual(set(page), {"version", "coverage", "complete", "entries"})
        self.assertFalse(page["complete"])
        for row in page["entries"]:
            self.assertEqual(set(row), {"channel", "status", "received_at"})
        return [(r["channel"], r["status"]) for r in page["entries"]]

    def turn(self, s, text, mode):
        g, event, token = s.begin(text)
        reply = s.generate(text, g, event, token)
        self.assertTrue(reply["text"])
        if mode == "display":
            self.assertTrue(s.acknowledge_displayed(g, s.request_id, len(reply["text"])))
        elif mode == "play":
            self.assertTrue(s.acknowledge(g, len(reply["text"]), complete=True))
        else:
            s.interrupt()
        return event

    def test_authenticated_telegram_then_studio_and_exact_owner_reply_delivery(self):
        h = self.harness(telegram.TelegramChannelTests)
        captured = {}
        with fixture(
            telegram.polled([update(100, text="A private synthetic topic", message_id=5)])
            + telegram.send_reply(6, captured)
        ) as (client, calls, queue):
            pilot, channel = h.create(client)
            self.assertEqual(channel.poll_once(wait=0), ("accepted",))
            h.drain(pilot)
            s = self.session(pilot)
            self.assertEqual(self.read(s), [("telegram", "reply-recorded-delivery-unverified")])
            self.turn(s, "Studio synthetic displayed input", "display")
            self.turn(s, "Studio synthetic played input", "play")
            self.turn(s, "Studio synthetic stopped input", "stop")
            self.assertEqual(
                self.read(s),
                [
                    ("studio", "interrupted"),
                    ("studio", "playback-acknowledged"),
                    ("studio", "displayed"),
                    ("telegram", "reply-recorded-delivery-unverified"),
                ],
            )
            prior = message(6, captured[6], **{"from": sender(ROUTE.bot_id, True), "date": NOW})
            queue.extend(
                telegram.polled(
                    [
                        update(
                            101,
                            text="Exact authenticated reply",
                            message_id=8,
                            date=NOW,
                            reply_to_message=prior,
                        )
                    ]
                )
                + telegram.send_reply(9, captured)
            )
            channel.poll_once(wait=0)
            h.drain(pilot)
            self.assertEqual(
                self.read(s),
                [
                    ("telegram", "reply-recorded-delivery-unverified"),
                    ("studio", "interrupted"),
                    ("studio", "playback-acknowledged"),
                    ("studio", "displayed"),
                    ("telegram", "delivery-verified"),
                ],
            )
            raw = json.dumps(activity.read(s, self.scope(s), s.generation))
            for text in ("synthetic", "workshop", "owner", ROUTE.bot_id):
                self.assertNotIn(str(text), raw)
            self.assertFalse(queue or h.sms_calls)

    def test_signed_rcs_callback_and_wrong_signature(self):
        h = self.harness(rcs.RbmTests)
        h.plan = {"reply": "Hello from a synthetic chat.", "action": None}
        self.assertEqual(h.incoming("chat", "A synthetic greeting"), "accepted")
        h.drain()
        s = self.session(h.pilot)
        self.assertEqual(self.read(s), [("rcs", "reply-recorded-delivery-unverified")])
        operation = h.requests[-1][0]
        self.assertEqual(h.delivery(operation, key="wrong-key"), "refused")
        self.assertEqual(self.read(s), [("rcs", "reply-recorded-delivery-unverified")])
        self.assertIn(h.delivery(operation), {"recorded", "reconciled"})
        self.assertEqual(self.read(s), [("rcs", "delivery-verified")])
        with h.store.db() as db:
            db.execute(
                "UPDATE tasks SET result=json_set(result,'$.retrieved_at','not-a-time') WHERE id=?",
                (operation,),
            )
        self.assertEqual(self.read(s), [("rcs", "reply-recorded-delivery-unverified")])

    def test_native_imessage_exact_receipt_and_proof(self):
        h = self.harness(imessage.SharedMessagesTests)
        h.channel = h.make_channel(strict=True)
        h.pilot = h.make_pilot()
        h.plan = {"reply": "Synthetic greeting response.", "action": None}
        h.intake("imessage-conversation", "Synthetic greeting", sent_at=h.now)
        h.drain()
        operation = h.outbox[-1][0]
        s = self.session(h.pilot)
        self.assertEqual(self.read(s), [("imessage", "reply-recorded-delivery-unverified")])
        self.assertEqual(h.delivery(operation, guid=imessage.NATIVE_GUID), "refused")
        self.assertEqual(h.delivery(operation, status="accepted", guid=imessage.NATIVE_GUID), "reconciled")
        self.assertEqual(self.read(s), [("imessage", "reply-recorded-delivery-unverified")])
        self.assertEqual(h.delivery(operation, guid=imessage.OTHER_GUID), "refused")
        self.assertIn(h.delivery(operation, guid=imessage.NATIVE_GUID), {"recorded", "reconciled"})
        self.assertEqual(self.read(s), [("imessage", "delivery-verified")])

    def test_private_scope_closed_session_and_stale_generation(self):
        h = self.harness(imessage.SharedMessagesTests)
        h.plan = {"reply": "Synthetic greeting response.", "action": None}
        s = self.session(h.pilot)
        self.turn(s, "Ordinary synthetic greeting", "display")
        old = s.generation
        self.turn(s, "Company on private-fixture", "display")
        self.assertIsNone(activity.read(s, self.scope(s), s.generation))
        self.turn(s, "Company off", "display")
        self.assertIsNone(activity.read(s, self.scope(s), old))
        self.assertEqual(self.read(s), [])
        s.close()
        self.assertIsNone(activity.read(s, self.scope(s), s.generation))

    def test_authenticated_bandwidth_callback_not_provider_acceptance(self):
        h = self.harness(bandwidth.BandwidthIntegrationTests)
        with h.store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
        h.pilot.reasoner = SimpleNamespace(
            respond=lambda **_: ({"reply": "A synthetic greeting.", "action": None}, {})
        )
        h.pilot.daily_model_calls = 20
        self.assertEqual(h.post([h.event("Hello local fixture")], auth=False), "403 Forbidden")
        self.assertEqual(h.post([h.event("Hello local fixture")]), "200 OK")
        for _ in range(10):
            if not h.pilot.run_once():
                break
            h.now += 11
        s = self.session(h.pilot)
        self.assertEqual(self.read(s), [("sms", "reply-recorded-delivery-unverified")])
        operation = h.payloads[-1]["tag"]
        callback = h.terminal(operation, "message" + str(len(h.payloads)))
        self.assertEqual(h.post([callback], auth=False), "403 Forbidden")
        self.assertEqual(self.read(s), [("sms", "reply-recorded-delivery-unverified")])
        self.assertEqual(h.post([callback]), "200 OK")
        self.assertEqual(self.read(s), [("sms", "delivery-verified")])

    def test_offline_current_session_only_and_no_prior_owner_routes(self):
        h = self.harness(offline.OfflineOwnerTests)
        h.build_offline()
        s = h.session
        self.turn(s, "Old offline greeting", "display")
        self.assertEqual(self.read(s), [("studio", "displayed")])
        s.close()
        current = self.session(h.pilot)
        self.assertEqual(self.read(current), [])
        self.turn(current, "New offline greeting", "play")
        self.assertEqual(self.read(current), [("studio", "playback-acknowledged")])
        page = activity.read(current, self.scope(current), current.generation)
        self.assertEqual(page["coverage"], "current-offline-session")

    def test_erased_wrong_epoch_unknown_channel_omitted(self):
        h = self.harness(imessage.SharedMessagesTests)
        s = self.session(h.pilot)
        self.turn(s, "Visible synthetic greeting", "display")
        self.assertEqual(self.read(s), [("studio", "displayed")])
        with h.store.db() as db:
            event = db.execute(
                "SELECT event_id FROM local_voice_turns WHERE session_id=?", (s.id,)
            ).fetchone()[0]
            db.execute(
                "INSERT INTO privacy_jobs VALUES('fixture','owner','fixture','complete',?,'{}')", (h.now,)
            )
            db.execute("INSERT INTO privacy_items VALUES('fixture','owner',?,'message')", (event,))
            db.execute(
                "INSERT INTO messages(account_id,event_id,role,content,created) VALUES('owner','unknown','user','Unknown fixture channel',?)",
                (h.now,),
            )
            db.execute("INSERT INTO normal_turns VALUES('owner','unknown',?)", (self.scope(s),))
        self.assertEqual(self.read(s), [])
        with h.store.db() as db:
            db.execute("UPDATE accounts SET epoch=epoch+1 WHERE id='owner'")
        self.assertIsNone(activity.read(s, self.scope(s), s.generation))


if __name__ == "__main__":
    unittest.main()
