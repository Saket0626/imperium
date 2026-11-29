"""Positive owner Studio origin and authenticated text journal continuity."""

import json
import unittest
from types import SimpleNamespace

from imperium.pilot import studio_recent_dialogue as dialogue, studio_calendar_entry
from imperium.pilot.local_voice import LocalVoiceSession
import test_pilot_local_review as local_fixture
import test_pilot_offline_owner as offline_fixture
import test_pilot_telegram_channel as telegram_fixture
import test_pilot_rbm as rcs_fixture
import test_pilot_messages as imessage_fixture
import test_pilot_bandwidth_integration as bandwidth_fixture
from test_pilot_telegram_transport import NOW, ROUTE, fixture, message, sender, update
from test_pilot_studio_calendar_entry import FORM


class RecentDialogueTests(unittest.TestCase):
    def local(self):
        f = local_fixture.LocalReviewTests()
        f.setUp()
        self.addCleanup(f.doCleanups)
        return f

    def studio(self, pilot, owner="owner"):
        s = LocalVoiceSession(pilot, owner, browser_live=lambda: True, studio_origin=True)
        s.local_review_enabled = True
        self.addCleanup(s.close)
        return s

    def turn(self, s, text, presentation="displayed"):
        request = f"{s.generation + 1:024x}"
        g, event, token = s.begin(text, browser_request=request)
        reply = s.generate(text, g, event, token)
        if presentation == "displayed":
            self.assertTrue(s.acknowledge_displayed(g, request, len(reply["text"])))
        elif presentation == "played":
            self.assertTrue(s.acknowledge(g, len(reply["text"]), complete=True))
        elif presentation == "partial":
            self.assertTrue(s.acknowledge(g, 7, complete=False))
            s.interrupt()
        else:
            s.interrupt()
        return event, reply

    def read(self, s):
        return dialogue.read(s, s.context_generation(), s.generation)

    def test_explicit_positive_origins_and_exact_interrupted_prefix_across_rejoin(self):
        f = self.local()
        f.model.plan = {"reply": "A literal model reply for the fixture.", "action": None}
        self.turn(f.session, "Unmarked legacy session")
        f.session.close()
        old = self.studio(f.pilot)
        _, exact = self.turn(old, "Earlier marked dialogue", "displayed")
        _, partial = self.turn(old, "Interrupted synthetic response", "partial")
        self.turn(old, "Never presented", "stopped")
        old.close()
        current = self.studio(f.pilot)
        _, played = self.turn(current, "Current played reply", "played")
        page = self.read(current)
        self.assertEqual(page["version"], dialogue.VERSION)
        self.assertFalse(page["complete"])
        self.assertEqual(page["coverage"], "recent-confirmed-scope")
        rows = page["entries"]
        self.assertEqual(
            [row["owner_text"] for row in rows],
            ["Current played reply", "Interrupted synthetic response", "Earlier marked dialogue"],
        )
        self.assertEqual(
            [row["origin"] for row in rows], ["current-studio", "earlier-studio", "earlier-studio"]
        )
        self.assertEqual(
            [row["presentation"] for row in rows],
            ["playback-acknowledged", "interrupted-prefix", "displayed"],
        )
        self.assertEqual(
            [row["reply_text"] for row in rows], [played["text"], partial["text"][:7], exact["text"]]
        )
        number = len(f.model.contexts)
        self.assertEqual(self.read(current), page)
        self.assertEqual(len(f.model.contexts), number)
        self.assertEqual(f.http.calls, [])
        f.assert_no_carrier()

    def test_work_erased_scope_and_epoch_are_not_dialogue(self):
        f = self.local()
        f.session.close()
        s = self.studio(f.pilot)
        f.model.plan = {"reply": "A synthetic ordinary answer.", "action": None}
        erased, _ = self.turn(s, "Erased owner phrase")
        self.turn(s, "Normal visible phrase")
        _, form = self.turn(s, studio_calendar_entry.command(FORM), "played")
        self.assertIsNotNone(form["action_id"])
        with f.store.db() as db:
            db.execute(
                "INSERT INTO privacy_jobs VALUES('fixture','owner','fixture','complete',?,'{}')", (f.now,)
            )
            db.execute("INSERT INTO privacy_items VALUES('fixture','owner',?,'event')", (erased,))
        self.assertEqual([row["owner_text"] for row in self.read(s)["entries"]], ["Normal visible phrase"])
        self.turn(s, "Company on habitat")
        self.assertIsNone(self.read(s))
        self.turn(s, "Company off")
        self.assertEqual(self.read(s)["entries"], [])
        f.store.revoke("owner", "google")
        self.assertIsNone(self.read(s))
        newer = self.studio(f.pilot)
        self.assertEqual(self.read(newer)["entries"], [])
        self.assertEqual(f.http.calls, [])

    def test_busy_bad_generation_unmarked_and_bounds(self):
        f = self.local()
        with self.assertRaises(ValueError):
            LocalVoiceSession(f.pilot, "owner", studio_origin=True)
        self.assertIsNone(self.read(f.session))
        f.session.close()
        s = self.studio(f.pilot)
        f.model.plan = {"reply": "A" * 1000, "action": None}
        for index in range(10):
            self.turn(s, "Q" * 1000 + str(index))
        page = self.read(s)
        self.assertLessEqual(len(page["entries"]), dialogue.LIMIT)
        self.assertLessEqual(
            sum(len(row["owner_text"]) + len(row["reply_text"]) for row in page["entries"]),
            dialogue.MAX_TOTAL,
        )
        self.assertIsNone(dialogue.read(s, s.context_generation(), s.generation - 1))
        s.begin("One pending question", browser_request="a" * 24)
        self.assertIsNone(self.read(s))
        s.interrupt()

    def test_offline_only_marked_current_session(self):
        f = offline_fixture.OfflineOwnerTests()
        f.setUp()
        self.addCleanup(f.doCleanups)
        f.build_offline()
        f.session.close()
        old = self.studio(f.pilot, f.owner)
        self.turn(old, "Prior offline reply")
        old.close()
        current = self.studio(f.pilot, f.owner)
        self.assertEqual(self.read(current)["entries"], [])
        self.turn(current, "This offline reply")
        page = self.read(current)
        self.assertEqual(page["coverage"], "current-offline-session")
        self.assertEqual([row["owner_text"] for row in page["entries"]], ["This offline reply"])

    def test_authenticated_telegram_saved_reply_and_exact_delivery_not_handset_read(self):
        h = telegram_fixture.TelegramChannelTests()
        h.setUp()
        self.addCleanup(h.doCleanups)
        captured = {}
        with fixture(
            telegram_fixture.polled([update(100, text="First synthetic text", message_id=5)])
            + telegram_fixture.send_reply(6, captured)
        ) as (client, calls, queue):
            pilot, channel = h.create(client)
            self.assertEqual(channel.poll_once(wait=0), ("accepted",))
            h.drain(pilot)
            s = self.studio(pilot)
            first = self.read(s)["entries"]
            self.assertEqual(first[0]["owner_text"], "First synthetic text")
            self.assertEqual(first[0]["presentation"], "reply-recorded-delivery-unverified")
            self.assertEqual(first[0]["origin"], "authenticated-text")
            prior = message(6, captured[6], **{"from": sender(ROUTE.bot_id, True), "date": NOW})
            queue.extend(
                telegram_fixture.polled(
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
                + telegram_fixture.send_reply(9, captured)
            )
            channel.poll_once(wait=0)
            h.drain(pilot)
            page = self.read(s)
            rows = page["entries"]
            self.assertEqual(
                [r["owner_text"] for r in rows], ["Exact authenticated reply", "First synthetic text"]
            )
            self.assertEqual(
                [r["presentation"] for r in rows], ["reply-recorded-delivery-unverified", "delivery-verified"]
            )
            self.assertNotIn(str(ROUTE.bot_id), json.dumps(page))
            self.assertFalse(queue or h.sms_calls)

    def test_rcs_wrong_signature_and_verified_delivery_status(self):
        h = rcs_fixture.RbmTests()
        h.setUp()
        self.addCleanup(h.doCleanups)
        h.plan = {"reply": "An exact synthetic RCS reply.", "action": None}
        self.assertEqual(h.incoming("chat", "A synthetic RCS greeting"), "accepted")
        h.drain()
        s = self.studio(h.pilot)
        row = self.read(s)["entries"][0]
        self.assertEqual(row["owner_text"], "A synthetic RCS greeting")
        self.assertEqual(row["reply_text"], "An exact synthetic RCS reply.")
        self.assertEqual(row["presentation"], "reply-recorded-delivery-unverified")
        operation = h.requests[-1][0]
        self.assertEqual(h.delivery(operation, key="wrong-key"), "refused")
        self.assertEqual(self.read(s)["entries"][0]["presentation"], "reply-recorded-delivery-unverified")
        self.assertIn(h.delivery(operation), {"recorded", "reconciled"})
        self.assertEqual(self.read(s)["entries"][0]["presentation"], "delivery-verified")
        with h.store.db() as db:
            db.execute(
                "UPDATE messages SET content='Changed outside intake' WHERE account_id='owner' AND role='user' AND content='A synthetic RCS greeting'"
            )
        self.assertEqual(self.read(s)["entries"], [])

    def test_imessage_native_id_and_exact_saved_reply(self):
        h = imessage_fixture.SharedMessagesTests()
        h.setUp()
        self.addCleanup(h.doCleanups)
        h.channel = h.make_channel(strict=True)
        h.pilot = h.make_pilot()
        h.plan = {"reply": "Synthetic iMessage response.", "action": None}
        h.intake("imessage-conversation", "Synthetic iMessage greeting", sent_at=h.now)
        h.drain()
        operation = h.outbox[-1][0]
        s = self.studio(h.pilot)
        first = self.read(s)["entries"][0]
        self.assertEqual(
            (first["channel"], first["owner_text"], first["reply_text"]),
            ("imessage", "Synthetic iMessage greeting", "Synthetic iMessage response."),
        )
        self.assertEqual(first["presentation"], "reply-recorded-delivery-unverified")
        self.assertEqual(
            h.delivery(operation, status="accepted", guid=imessage_fixture.NATIVE_GUID), "reconciled"
        )
        self.assertEqual(h.delivery(operation, guid=imessage_fixture.OTHER_GUID), "refused")
        self.assertEqual(self.read(s)["entries"][0]["presentation"], "reply-recorded-delivery-unverified")
        self.assertIn(h.delivery(operation, guid=imessage_fixture.NATIVE_GUID), {"recorded", "reconciled"})
        page = self.read(s)
        self.assertEqual(page["entries"][0]["presentation"], "delivery-verified")
        self.assertNotIn(imessage_fixture.NATIVE_GUID, json.dumps(page))

    def test_bandwidth_signed_owner_text_and_terminal_evidence_only(self):
        h = bandwidth_fixture.BandwidthIntegrationTests()
        h.setUp()
        self.addCleanup(h.doCleanups)
        with h.store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
        h.pilot.reasoner = SimpleNamespace(
            respond=lambda **_: ({"reply": "A synthetic SMS reply.", "action": None}, {})
        )
        h.pilot.daily_model_calls = 20
        self.assertEqual(h.post([h.event("Hello local fixture")], auth=False), "403 Forbidden")
        self.assertEqual(h.post([h.event("Hello local fixture")]), "200 OK")
        for _ in range(10):
            if not h.pilot.run_once():
                break
            h.now += 11
        s = self.studio(h.pilot)
        row = self.read(s)["entries"][0]
        self.assertEqual(
            (row["channel"], row["owner_text"], row["reply_text"]),
            ("sms", "Hello local fixture", "A synthetic SMS reply."),
        )
        self.assertEqual(row["presentation"], "reply-recorded-delivery-unverified")
        operation = h.payloads[-1]["tag"]
        callback = h.terminal(operation, "message" + str(len(h.payloads)))
        self.assertEqual(h.post([callback], auth=False), "403 Forbidden")
        self.assertEqual(self.read(s)["entries"][0]["presentation"], "reply-recorded-delivery-unverified")
        self.assertEqual(h.post([callback]), "200 OK")
        self.assertEqual(self.read(s)["entries"][0]["presentation"], "delivery-verified")


if __name__ == "__main__":
    unittest.main()
