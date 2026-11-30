"""Cross-channel signed synthetic owner text through exact positive review and Gmail mailbox."""

from copy import deepcopy
import unittest

from imperium.pilot.store import bandwidth_sms_parts, identity, encode, review_text
from imperium.pilot.service import Application
import test_pilot_studio_calendar_offer as studio_fixture
import test_pilot_bandwidth_integration as carrier_fixture


class CalendarOfferCarrierWorkflowTests(unittest.TestCase):
    def setUp(self):
        source = studio_fixture.CalendarOfferSourceTests()
        source.setUp()
        self.addCleanup(source.doCleanups)
        self.source = source
        self.f = source.f
        self.store = source.store
        c = carrier_fixture.BandwidthIntegrationTests()
        c.setUp()
        self.addCleanup(c.doCleanups)
        self.c = c
        c.now = self.f.now
        c.store = self.store
        c.pilot = self.f.pilot
        c.adapter.account = self.store.account("owner")["provider_account"]
        self.f.pilot.sms_adapter = lambda _: c.adapter
        c.app = Application(c.pilot)
        self.saved_calls = deepcopy(self.f.http.calls)
        self.model_calls = len(self.f.model.contexts)

    def advance(self, seconds=1):
        self.f.now += seconds
        self.c.now = self.f.now

    def receive(self, event, text, *, created=None):
        self.advance()
        callback = self.c.event(text, event, created=created)
        self.assertEqual(self.c.post([callback, callback]), "200 OK")
        return identity("owner", "conversation", event)

    def deliver(self, part):
        row = self.store.task(part)
        self.assertIn(row["state"], {"submitted", "delivered"})
        callback = self.c.terminal(part, row["result"]["external_id"])
        self.assertEqual(self.c.post([callback, callback]), "200 OK")
        self.advance()

    def drain(self, *, deliver=True):
        sent = []
        for _ in range(80):
            before = len(self.c.payloads)
            if not self.f.pilot.run_once():
                return sent
            self.advance(11)
            for payload in self.c.payloads[before:]:
                part = payload["tag"]
                sent.append(part)
                if deliver:
                    self.deliver(part)
        self.fail("fixture worker did not quiesce")

    def saved_openings(self, *, deliver=True):
        event = self.receive("text-openings", "Open times for calendar check " + self.source.action)
        parts = self.drain(deliver=deliver)
        task = self.store.task(event)
        self.assertEqual(task["state"], "verified")
        self.assertEqual(task["result"]["presentation"]["work_status"]["resolution"], "saved-open-times")
        self.assertIn("Open times:", task["result"]["reply"])
        self.assertGreaterEqual(len(parts), 2)
        self.assertEqual(self.f.http.calls, self.saved_calls)
        return parts

    def review_parts(self, action):
        with self.store.read_db() as db:
            return [
                row["id"]
                for row in db.execute(
                    "SELECT id FROM tasks WHERE sms_review_action=? ORDER BY created,id", (action,)
                )
            ]

    def offer(self, text="Offer both to joe@example.test", event="natural-offer"):
        conversation = self.receive(event, text)
        self.assertTrue(self.f.pilot.run_once())
        task = self.store.task(conversation)
        self.assertEqual(task["state"], "verified", task)
        action = task["result"].get("action")
        self.assertIsNotNone(action, task["result"])
        return action

    def test_studio_to_signed_text_with_clarification_exact_review_and_one_send(self):
        self.saved_openings()
        question = self.receive("natural-offer-joe", "Offer both to Joe")
        self.drain()
        question_result = self.store.task(question)["result"]
        self.assertIn("email address", question_result["reply"].lower())
        self.assertIn("calendar_offer_text_question", question_result["presentation"])
        self.assertEqual(self.f.http.calls, self.saved_calls)
        action = self.offer("joe@example.test", "natural-address")
        saved = self.store.task(action)
        self.assertEqual(saved["state"], "proposed")
        self.assertTrue(saved["args"]["approval_required"])
        self.assertEqual(saved["args"]["calendar_offer"]["version"], "calendar-offer-text-v1")
        self.assertNotIn("review_format", saved["args"])
        args = saved["args"]["arguments"]
        self.assertEqual(args["to"], "joe@example.test")
        self.assertEqual(args["subject"], "Meeting time options")
        self.assertIn("8:00 AM", args["body"])
        self.assertIn("10:00 AM", args["body"])
        self.assertIn("Availability may have changed", args["body"])
        review = self.drain(deliver=False)
        self.assertGreaterEqual(len(review), 2)
        self.assertEqual(set(review), set(self.review_parts(action)))
        original = review_text(
            "gmail.send",
            args,
            action,
            False,
            self.store.account("owner")["preferences"],
            review_destination=saved["args"].get("review_policy") == "owner-mail-destination-v1",
        )
        self.assertEqual(
            [self.store.task(part)["args"]["body"] for part in review], bandwidth_sms_parts(original)
        )
        for part in review[:-1]:
            self.deliver(part)
        first = self.receive("natural-early-approve", "APPROVE " + action)
        self.drain(deliver=False)
        self.assertEqual(self.store.task(action)["state"], "proposed")
        self.assertIn("approval_refusal", self.store.task(first)["result"]["presentation"])
        self.assertEqual(self.f.http.send_count, 0)
        self.deliver(review[-1])
        self.assertFalse(self.store.approve("owner", action))
        self.receive("natural-approved", "APPROVE " + action)
        self.drain()
        self.assertEqual(self.store.task(action)["state"], "verified")
        self.assertEqual(self.f.http.send_count, 1)
        with self.store.read_db() as db:
            receipt_ids = [
                r["id"]
                for r in db.execute(
                    "SELECT id FROM tasks WHERE kind='sms' AND parent=? AND sms_review_action IS NULL",
                    (action,),
                )
            ]
        self.assertTrue(receipt_ids)
        receipt_parts = [self.store.task(op) for op in receipt_ids]
        self.assertTrue(all(part["state"] == "delivered" for part in receipt_parts))
        self.assertTrue(
            any("I sent your email to joe@example.test" in part["args"]["body"] for part in receipt_parts)
        )
        sent = self.f.http.parsed("sent1")
        self.assertEqual(str(sent["To"]), args["to"])
        self.assertEqual(str(sent["Subject"]), args["subject"])
        self.assertEqual(sent.get_body().get_content().replace("\r\n", "\n").strip(), args["body"])
        self.receive("natural-repeat-approve", "APPROVE " + action)
        self.drain()
        self.assertEqual(self.f.http.send_count, 1)
        self.assertEqual(len(self.f.model.contexts), self.model_calls)

    def test_partial_status_delivery_never_grants_reference(self):
        parts = self.saved_openings(deliver=False)
        self.deliver(parts[0])
        event = self.receive("partial-offer", "Offer both to joe@example.test")
        self.drain()
        result = self.store.task(event)["result"]
        self.assertNotIn("action", result)
        self.assertIn("Nothing was sent", result["reply"])
        self.assertEqual(self.f.http.send_count, 0)
        self.assertEqual(len(self.f.model.contexts), self.model_calls)

    def test_provider_sent_before_delivery_refuses_even_if_arrival_is_later(self):
        parts = self.saved_openings(deliver=False)
        prior = self.f.now
        self.advance(5)
        for part in parts:
            self.deliver(part)
        event = self.receive("delayed-offer", "Offer both to joe@example.test", created=prior)
        self.drain()
        result = self.store.task(event)["result"]
        self.assertNotIn("action", result)
        self.assertEqual(self.f.http.send_count, 0)

    def test_disconnect_removes_text_question_proof_and_prevents_late_answer(self):
        self.saved_openings()
        question = self.receive("disconnect-question", "Offer both to Joe")
        self.drain()
        self.assertIn("calendar_offer_text_question", self.store.task(question)["result"]["presentation"])
        self.assertTrue(self.f.tokens.revoke("owner"))
        self.f.pilot.sync_google_disconnect("owner")
        result = self.store.task(question)["result"]
        self.assertNotIn("calendar_offer_text_question", (result or {}).get("presentation", {}))
        self.assertIsNone(self.store.task(self.source.action)["result"])
        self.assertEqual(self.f.http.send_count, 0)

    def test_approved_offer_revalidates_mutated_source_at_dispatch(self):
        self.saved_openings()
        action = self.offer()
        self.drain()
        self.receive("approved-before-mutation", "APPROVE " + action)
        self.assertTrue(self.f.pilot.run_once())
        self.assertEqual(self.store.task(action)["state"], "waiting")
        result = deepcopy(self.source.saved["result"])
        result["data"]["calendars"]["primary"]["busy"] = []
        with self.store.db() as db:
            db.execute("UPDATE tasks SET result=? WHERE id=?", (encode(result), self.source.action))
        self.drain()
        self.assertEqual(self.store.task(action)["state"], "failed")
        self.assertEqual(self.f.http.send_count, 0)


if __name__ == "__main__":
    unittest.main()
