"""Positive signed carrier delivery and exact saved Calendar continuity."""

from copy import deepcopy
import unittest
import uuid

from imperium.pilot import calendar_offer_text_continuity as text_offer, contacts
from imperium.pilot.local_voice import LocalVoiceSession
from imperium.pilot.service import Application
from imperium.pilot.store import encode, identity
import test_pilot_bandwidth_integration as carrier
import test_pilot_calendar_open_times as fixture
import test_pilot_messages as native_fixture


class TextOfferTests(unittest.TestCase):
    def setUp(self):
        workflow = fixture.OpenTimesWorkflowTests()
        workflow.setUp()
        self.addCleanup(workflow.doCleanups)
        self.workflow = workflow
        self.f = workflow.f
        self.f.session.close()
        self.session = self.f.session = LocalVoiceSession(
            self.f.pilot, "owner", lifetime=1800, browser_live=lambda: True, studio_origin=True
        )
        self.session.local_review_enabled = True
        self.addCleanup(self.session.close)
        self.store = self.f.store
        self.action = workflow.check()
        self.calls = deepcopy(self.f.http.calls)
        self.models = len(self.f.model.contexts)
        c = carrier.BandwidthIntegrationTests()
        c.setUp()
        self.addCleanup(c.doCleanups)
        c.store = self.store
        c.pilot = self.f.pilot
        c.now = self.f.now
        c.adapter.account = self.store.account("owner")["provider_account"]
        self.f.pilot.sms_adapter = lambda _: c.adapter
        c.app = Application(self.f.pilot)
        self.c = c
        self.serial = 0

    def advance(self, seconds=11):
        self.f.now += seconds
        self.c.now = self.f.now

    def drain(self, deliver=True):
        for _ in range(48):
            before = len(self.c.payloads)
            if not self.f.pilot.run_once():
                return
            for i, p in enumerate(self.c.payloads[before:], start=before + 1):
                if deliver:
                    self.assertEqual(self.c.post([self.c.terminal(p["tag"], "message" + str(i))]), "200 OK")
                    self.assertEqual(self.store.task(p["tag"])["state"], "delivered")
            self.advance()
        self.fail("fixture did not drain")

    def turn(self, text, *, deliver=True, drain=True):
        self.serial += 1
        self.advance(1)
        # The provider prefixes the authentic inbound id as bw: on ingress.
        key = f"calendar-text-{self.serial}"
        self.assertEqual(self.c.post([self.c.event(text, key)]), "200 OK")
        if drain:
            self.drain(deliver=deliver)
        task = self.store.task(identity("owner", "conversation", key))
        return task

    def display(self, *, deliver=True):
        task = self.turn(fixture.QUESTION, deliver=deliver)
        self.assertEqual(task["result"]["presentation"]["work_status"]["resolution"], "saved-open-times")
        self.assertIn("Open times:", task["result"]["reply"])
        return task

    def prepare(self, text="Offer both to joe@example.test", *, deliver=True):
        task = self.turn(text, deliver=deliver, drain=False)
        with self.store.read_db() as db:
            args, meta = text_offer.proof(db, "owner", task["args"]["event_id"], self.f.now)
        return task, args, meta

    def test_same_carrier_reviewed_calendar_source(self):
        first = self.turn("Check my calendar November 17, 2026 from 8 AM to noon.")
        action = first["result"]["action"]
        self.assertEqual(self.store.task(action)["state"], "proposed")
        self.turn("APPROVE " + action)
        self.assertEqual(self.store.task(action)["state"], "verified")
        displayed = self.turn("Open times for calendar check " + action)
        self.assertEqual(displayed["result"]["presentation"]["work_status"]["task_id"], action)
        _, args, meta = self.prepare()
        self.assertEqual(meta["availability_action_id"], action)
        self.assertIn("2026-11-17 8:00 AM", args["body"])
        self.assertEqual(self.f.http.send_count, 0)

    def test_local_review_to_signed_text_exact_offer_proof(self):
        display = self.display()
        task, args, meta = self.prepare()
        self.assertEqual(meta["availability_action_id"], self.action)
        self.assertEqual(meta["display_event_id"], display["args"]["event_id"])
        self.assertEqual(args["to"], "joe@example.test")
        self.assertIn("2026-11-17 8:00 AM (UTC-06:00) to 2026-11-17 9:00 AM", args["body"])
        self.assertIn("2026-11-17 10:00 AM (UTC-06:00) to 2026-11-17 12:00 PM", args["body"])
        response = text_offer.respond(self.store, self.store.account("owner"), task)
        self.assertEqual(response["args"], args, response)
        self.assertEqual(response["metadata"], meta)
        self.assertEqual(self.f.http.calls, self.calls)
        self.assertEqual(len(self.f.model.contexts), self.models)

    def test_submitted_or_tampered_parts_do_not_authorize(self):
        self.display(deliver=False)
        task = self.turn("Offer both to joe@example.test", drain=False)
        response = text_offer.respond(self.store, self.store.account("owner"), task)
        self.assertIsNone(response["args"])
        self.assertEqual(response["reply"], text_offer.ERROR)
        self.assertEqual(self.f.http.calls, self.calls)

    def test_complete_delivery_body_and_digest_required(self):
        display = self.display()
        task, args, meta = self.prepare()
        with self.store.db() as db:
            db.execute(
                "UPDATE tasks SET args=json_set(args,'$.status_reply_digest',?) WHERE parent=? AND kind='sms'",
                ("bad", display["id"]),
            )
        with self.store.read_db() as db:
            self.assertFalse(
                text_offer.source_current(
                    db, "owner", task["args"]["event_id"], "gmail.send", args, meta, self.f.now
                )
            )

    def test_provider_time_before_complete_delivery_fails(self):
        display = self.display()
        with self.store.read_db() as db:
            last = max(
                text_offer.parse_provider_time(r[0])
                for r in db.execute(
                    "SELECT json_extract(result,'$.retrieved_at') FROM tasks WHERE parent=? AND kind='sms'",
                    (display["id"],),
                )
            )
        self.serial += 1
        key = f"calendar-text-{self.serial}"
        self.advance(1)
        self.assertEqual(
            self.c.post([self.c.event("Offer both to joe@example.test", key, created=last - 0.5)]), "200 OK"
        )
        task = self.store.task(identity("owner", "conversation", key))
        response = text_offer.respond(self.store, self.store.account("owner"), task)
        self.assertEqual(response["reply"], text_offer.ERROR)
        self.assertIsNone(response["args"])

    def test_stale_recipient_question_never_falls_through_to_generic_mail(self):
        self.display()
        question = self.turn("Offer both to Joe", deliver=False)
        self.assertIn(text_offer.QUESTION, question["result"]["presentation"])
        task = self.turn("joe@example.test", drain=False)
        with self.store.read_db() as db:
            self.assertTrue(text_offer.answer_lane(db, "owner", task["args"]["event_id"], self.f.now))
        response = text_offer.respond(self.store, self.store.account("owner"), task)
        self.assertEqual(response["reply"], text_offer.ERROR)
        self.assertIsNone(response["args"])

    def test_contact_alias_revision_invalidates(self):
        contacts.save(self.store, "owner", "Joe", "joe@example.test")
        self.display()
        task, args, meta = self.prepare("Offer both to Joe")
        self.assertEqual(args["to"], "joe@example.test")
        contacts.save(self.store, "owner", "Joe", "other@example.test")
        with self.store.read_db() as db:
            self.assertFalse(
                text_offer.source_current(
                    db, "owner", task["args"]["event_id"], "gmail.send", args, meta, self.f.now
                )
            )

    def test_source_digest_mutation_and_stale_offer(self):
        self.display()
        task, args, meta = self.prepare()
        changed = deepcopy(self.store.task(self.action)["result"])
        changed["data"]["calendars"]["primary"]["busy"] = []
        with self.store.db() as db:
            db.execute("UPDATE tasks SET result=? WHERE id=?", (encode(changed), self.action))
        with self.store.read_db() as db:
            self.assertFalse(
                text_offer.source_current(
                    db, "owner", task["args"]["event_id"], "gmail.send", args, meta, self.f.now
                )
            )

    def test_stale_source_not_fresh(self):
        self.display()
        task, args, meta = self.prepare()
        self.advance(901)
        with self.store.read_db() as db:
            self.assertFalse(
                text_offer.source_current(
                    db, "owner", task["args"]["event_id"], "gmail.send", args, meta, self.f.now
                )
            )
            self.assertTrue(
                text_offer.source_current(
                    db,
                    "owner",
                    task["args"]["event_id"],
                    "gmail.send",
                    args,
                    meta,
                    self.f.now,
                    require_fresh=False,
                )
            )

    def test_unrelated_literal_address_stays_unbound(self):
        self.display()
        task = self.turn("joe@example.test", drain=False)
        with self.store.read_db() as db:
            self.assertFalse(text_offer.answer_lane(db, "owner", task["args"]["event_id"], self.f.now))
        self.assertIsNone(text_offer.respond(self.store, self.store.account("owner"), task))

    def test_reviewed_exact_send_and_address_question(self):
        self.display()
        question = self.turn("Offer both to Joe")
        self.assertIn(text_offer.QUESTION, question["result"]["presentation"])
        self.assertIn("email address", question["result"]["reply"])
        self.assertEqual(self.f.http.calls, self.calls)
        action_turn = self.turn("joe@example.test")
        action = action_turn["result"]["action"]
        saved = self.store.task(action)
        self.assertEqual(saved["state"], "proposed")
        self.assertTrue(saved["args"]["approval_required"])
        self.assertEqual(saved["args"]["calendar_offer"]["question_event_id"], question["args"]["event_id"])
        self.assertEqual(self.f.http.calls, self.calls)
        self.turn("APPROVE " + action)
        self.assertEqual(self.store.task(action)["state"], "verified")
        self.assertEqual(self.f.http.send_count, 1)
        self.assertEqual(len(self.f.model.contexts), self.models)


class NativeTextOfferTests(unittest.TestCase):
    def setUp(self):
        f = native_fixture.SharedMessagesTests()
        f.setUp()
        self.addCleanup(f.doCleanups)
        f.channel = f.make_channel(strict=True)
        f.pilot = f.make_pilot()
        self.f = f
        self.serial = 0

    def turn(self, text, *, delivered=True, drain=True):
        f = self.f
        self.serial += 1
        f.now += 1
        key = f"native-calendar-{self.serial}"
        f.intake(key, text, sent_at=f.now)
        if drain:
            before = len(f.outbox)
            f.drain()
            if delivered:
                for operation, _ in f.outbox[before:]:
                    guid = str(uuid.uuid4())
                    self.assertEqual(f.delivery(operation, status="accepted", guid=guid), "reconciled")
                    self.assertEqual(f.delivery(operation, guid=guid), "reconciled")
                f.now += 1
        task = f.store.task(identity("owner", "conversation", f.channel._receipt_id(key)))
        return task

    def test_native_strict_delivered_same_thread(self):
        f = self.f
        source = self.turn("Check my calendar November 20, 2026 from 8 AM to noon.")
        action = source["result"]["action"]
        self.assertEqual(f.store.task(action)["state"], "proposed")
        self.turn("APPROVE " + action)
        self.assertEqual(f.store.task(action)["state"], "verified")
        display = self.turn("Open times for calendar check " + action)
        self.assertEqual(display["result"]["presentation"]["work_status"]["resolution"], "saved-open-times")
        args_turn = self.turn("Offer that window to joe@example.test")
        offer = args_turn["result"]["action"]
        task = f.store.task(offer)
        self.assertEqual(task["state"], "proposed")
        self.assertEqual(task["args"]["calendar_offer"]["transport"], "iMessage")
        self.assertEqual(task["args"]["calendar_offer"]["binding"], f.channel.binding())
        self.assertEqual(f.http.send_count, 0)
        self.turn("APPROVE " + offer)
        self.assertEqual(f.store.task(offer)["state"], "verified")
        self.assertEqual(f.http.send_count, 1)
        self.assertFalse(f.sms_attempts)
