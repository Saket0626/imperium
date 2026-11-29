"""Natural Calendar offer positive display and exact source/contact proof fixtures."""

from copy import deepcopy
import unittest
from types import SimpleNamespace

from imperium.pilot import calendar_offer_conversation as natural, contacts, local_review
from imperium.pilot.local_voice import LocalVoiceSession
from imperium.pilot.profiles import validate_communication
from imperium.pilot.store import encode
import test_pilot_studio_calendar_offer as fixture


class NaturalIntentTests(unittest.TestCase):
    def test_recognizes_whole_turn_only(self):
        yes = [
            "Offer both to Joe",
            "Email those times to joe@example.test.",
            "Could you please offer both windows to Joe Smith?",
            "Email Joe those openings",
            "Please send that window by email to Mia.",
        ]
        for value in yes:
            with self.subTest(value=value):
                self.assertTrue(natural.recognizes(value))
        for value in [
            "What does offer both to Joe mean?",
            "Offer both to Joe and tell me the weather",
            "Offer both to Joe for 30 minutes",
            "Email those times to Joe; send something else",
            "Offer both to Joe and Mia",
            'Offer both to "Joe"',
            "Book those times for Joe",
            "Joe@example.test",
            "Tell me about those times",
        ]:
            with self.subTest(value=value):
                self.assertFalse(natural.recognizes(value))
        self.assertEqual(natural.answer_address("Use joe@example.test, please."), "joe@example.test")
        self.assertFalse(natural.answer_recognizes("joe@example.test and Mia"))
        for value in (
            "Offer both to Joe for 30 minutes",
            "Email Joe those times for 30 minutes",
            "Offer both to Joe and Mia",
            "Offer both to Joe and tell me the weather",
            "Offer both for 30 minutes to Joe",
        ):
            self.assertTrue(natural.requires_clarification(value), value)
        for value in (
            "What does offer both to Joe mean?",
            'Offer both to "Joe"',
            "Tell me about those times",
            "Send both versions to Joe",
            "Email those times to joe@example.test",
        ):
            self.assertFalse(natural.requires_clarification(value), value)


class NaturalOfferWorkflowTests(unittest.TestCase):
    def setUp(self):
        workflow = fixture.fixture.OpenTimesWorkflowTests()
        workflow.setUp()
        self.addCleanup(workflow.doCleanups)
        self.f = workflow.f
        self.f.session.close()
        self.session = self.f.session = LocalVoiceSession(
            self.f.pilot, "owner", lifetime=1800, browser_live=lambda: True, studio_origin=True
        )
        self.session.local_review_enabled = True
        self.addCleanup(self.session.close)
        self.store = self.f.store
        action = workflow.check()
        self.c = SimpleNamespace(
            action=action,
            saved=self.store.task(action),
            calls=deepcopy(self.f.http.calls),
            model_count=len(self.f.model.contexts),
        )
        self.serial = 0

    def turn(self, text, ack="displayed", defer=True):
        self.serial += 1
        request = f"{self.serial:024x}"
        generation, event, token = self.session.begin(text, browser_request=request)
        reply = self.session.generate(text, generation, event, token, defer_status_playback=defer)
        if reply.get("type") == "playback-pending":
            reply = self.session.prepare_playback(generation, request, monitor_browser=True)
        if ack == "displayed":
            self.assertTrue(self.session.acknowledge_displayed(generation, request, len(reply["text"])))
        elif ack == "played":
            self.assertTrue(self.session.acknowledge(generation, len(reply["text"]), complete=True))
        elif ack == "partial":
            self.assertTrue(self.session.acknowledge(generation, len(reply["text"]) - 1, complete=False))
        return event, reply

    def display(self, ack="displayed"):
        event, reply = self.turn("What open times did my last calendar check show?", ack=ack)
        self.assertEqual(reply["timing"]["work_status"]["resolution"], "saved-open-times")
        self.assertIn("from 8 to 9 a.m.", reply["text"])
        return event, reply

    def rows(self):
        with self.store.read_db() as db:
            return db.execute(
                "SELECT event_id,epoch,proof,acknowledged FROM calendar_offer_conversation_receipts ORDER BY event_id"
            ).fetchall()

    def assert_no_extra_calls(self):
        self.assertEqual(self.f.http.calls, self.c.calls)
        self.assertEqual(len(self.f.model.contexts), self.c.model_count)

    def test_literal_receipt_to_exact_proposal_no_model_or_write(self):
        display_id, _ = self.display(ack="played")
        records = self.rows()
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["event_id"], display_id)
        self.assertNotIn("8:00", records[0]["proof"])
        self.assertNotIn("AM", records[0]["proof"])
        event, reply = self.turn("Email those times to joe@example.test", ack=None)
        action = reply["action_id"]
        self.assertIsNotNone(action, reply)
        task = self.store.task(action)
        self.assertEqual(task["args"]["calendar_offer"]["display_event_id"], display_id)
        args = task["args"]["arguments"]
        self.assertEqual(args["to"], "joe@example.test")
        self.assertIn("2026-11-17 8:00 AM (UTC-06:00) to 2026-11-17 9:00 AM", args["body"])
        self.assertIn("2026-11-17 10:00 AM (UTC-06:00) to 2026-11-17 12:00 PM", args["body"])
        with self.store.read_db() as db:
            self.assertTrue(
                natural.source_current(
                    db, "owner", event, "gmail.send", args, task["args"]["calendar_offer"], self.f.now
                )
            )
        self.assert_no_extra_calls()
        review = local_review.prepare(self.session, action)
        self.assertEqual(review["arguments"], args)
        self.assertEqual(local_review.approve(self.session, action, review["digest"]), "approved")
        self.assertTrue(local_review.run_approved(self.f.pilot, "owner", action))
        self.assertEqual(self.store.task(action)["state"], "verified")
        self.assertEqual(self.f.http.send_count, 1)

    def test_confirmed_contact_revision_fences_dispatch(self):
        contacts.save(self.store, "owner", "Joe", "joe@example.test")
        self.display()
        event, answer = self.turn("Offer both to Joe", ack=None)
        action = answer["action_id"]
        self.assertIsNotNone(action, answer)
        task = self.store.task(action)
        self.assertIsNotNone(task["args"]["calendar_offer"]["contact"])
        review = local_review.prepare(self.session, action)
        self.assertEqual(local_review.approve(self.session, action, review["digest"]), "approved")
        contacts.save(self.store, "owner", "Joe", "wrong@example.test")
        self.assertTrue(local_review.run_approved(self.f.pilot, "owner", action))
        self.assertEqual(self.store.task(action)["state"], "failed")
        self.assert_no_extra_calls()

    def test_unknown_then_literal_answer_after_question_ack(self):
        self.display()
        question_event, question = self.turn("Offer both to Joe")
        self.assertIsNone(question["action_id"])
        self.assertIn("email address for Joe", question["text"])
        self.assertNotIn("calendar_offer_question", question["timing"])
        self.assertEqual(len(self.rows()), 2)
        event, reply = self.turn("joe@example.test", ack=None)
        self.assertIsNotNone(reply["action_id"], reply)
        task = self.store.task(reply["action_id"])
        self.assertEqual(task["args"]["arguments"]["to"], "joe@example.test")
        self.assertEqual(task["args"]["calendar_offer"]["question_event_id"], question_event)
        self.assert_no_extra_calls()

    def test_partial_turn_or_unacknowledged_question_never_selects(self):
        self.display(ack="partial")
        self.assertFalse(self.rows())
        _, reply = self.turn("Offer both to Joe")
        self.assertIsNone(reply["action_id"])
        self.assertIn("complete recent Calendar answer", reply["text"])
        self.assert_no_extra_calls()

    def test_source_mutation_before_approval_rejected(self):
        self.display()
        _, reply = self.turn("Offer both to joe@example.test", ack=None)
        action = reply["action_id"]
        self.assertIsNotNone(action)
        review = local_review.prepare(self.session, action)
        changed = deepcopy(self.c.saved["result"])
        changed["data"]["calendars"]["primary"]["busy"] = []
        with self.store.db() as db:
            db.execute("UPDATE tasks SET result=? WHERE id=?", (encode(changed), self.c.action))
        self.assertEqual(local_review.approve(self.session, action, review["digest"]), "unavailable")
        self.assert_no_extra_calls()

    def test_stale_question_exact_address_refuses_without_model(self):
        self.display()
        self.turn("Offer both to Joe")
        self.f.now += 901
        _, reply = self.turn("joe@example.test")
        self.assertIsNone(reply["action_id"])
        self.assertIn("complete recent Calendar answer", reply["text"])
        self.assert_no_extra_calls()

    def test_stale_or_wrong_number_never_uses_hidden_windows(self):
        # Slow speech shows only one of two; a full played ACK is insufficient.
        account = self.store.account("owner")
        prefs = account["preferences"]
        prefs["communication"] = validate_communication(prefs.get("communication", {}))
        prefs["communication"]["voice"]["speed"] = 0.6
        with self.store.db() as db:
            db.execute("UPDATE accounts SET preferences=? WHERE id=?", (encode(prefs), "owner"))
        event, reply = self.turn("What open times did my last calendar check show?")
        self.assertIn("1 of 2 shown", reply["text"])
        self.assertFalse(self.rows())
        _, reply = self.turn("Offer both to joe@example.test")
        self.assertIsNone(reply["action_id"])
        self.assert_no_extra_calls()

    def test_unsupported_duration_does_not_guess_or_create_generic_proposal(self):
        self.display()
        _, reply = self.turn("Offer both to Joe for 30 minutes")
        self.assertIsNone(reply["action_id"])
        self.assertIn("specific meeting slots", reply["text"])
        self.assertIn("Nothing was sent", reply["text"])
        self.assert_no_extra_calls()

    def test_forged_status_evidence_cannot_capture_model_text(self):
        event, reply = self.display(ack=None)
        with self.store.read_db() as db:
            self.assertIsNone(
                natural.capture_reply(
                    db,
                    "owner",
                    self.session.id,
                    event,
                    self.session.generation,
                    "Invented open times.",
                    reply["timing"],
                    self.f.now,
                )
            )
        self.assertFalse(self.rows())

    def start_new_focus(self):
        from imperium.pilot import studio_conversation_focus as focus

        pending, _ = focus.preview(self.session, self.session.context_generation(), self.session.generation)
        result = focus.confirm(
            self.session,
            pending,
            scope=pending.scope,
            generation=pending.generation,
            token=pending.token,
            confirmed=True,
        )
        self.assertEqual(result["status"], "started")

    def test_ambiguous_short_name_questions_instead_of_using_saved_wrong_address(self):
        contacts.save(self.store, "owner", "Joe", "joe@example.test")
        contacts.save(self.store, "owner", "Joe Smith", "another@example.test")
        self.display()
        _, question = self.turn("Offer both to Joe")
        self.assertIsNone(question["action_id"])
        self.assertIn("email address for Joe", question["text"])
        _, reply = self.turn("Use another@example.test", ack=None)
        self.assertIsNotNone(reply["action_id"])
        self.assertEqual(
            self.store.task(reply["action_id"])["args"]["arguments"]["to"], "another@example.test"
        )
        self.assert_no_extra_calls()

    def test_focus_change_after_question_does_not_capture_unrelated_literal_address(self):
        self.display()
        self.turn("Offer both to Joe")
        self.start_new_focus()
        self.f.model.plan = {"reply": "Noted.", "action": None}
        event, reply = self.turn("joe@example.test")
        self.assertIsNone(reply["action_id"])
        self.assertEqual(reply["text"], "Noted.")
        with self.store.read_db() as db:
            self.assertFalse(natural.answer_lane(db, "owner", event, self.f.now, require_fresh=False))
        self.assertEqual(self.f.http.calls, self.c.calls)

    def test_unrelated_intervening_turn_retires_question_and_literal_is_ordinary(self):
        self.display()
        self.turn("Offer both to Joe")
        self.f.model.plan = {"reply": "An ordinary answer.", "action": None}
        self.turn("Tell me about a blue sky")
        event, reply = self.turn("joe@example.test")
        self.assertIsNone(reply["action_id"])
        self.assertEqual(reply["text"], "An ordinary answer.")
        with self.store.read_db() as db:
            self.assertFalse(natural.answer_lane(db, "owner", event, self.f.now, require_fresh=False))
        self.assertEqual(self.f.http.calls, self.c.calls)

    def test_approved_offer_survives_fresh_focus_and_historical_status_after_expiry(self):
        self.display()
        self.turn("Offer both to Joe")
        event, reply = self.turn("joe@example.test", ack="played")
        action = reply["action_id"]
        self.assertIsNotNone(action)
        review = local_review.prepare(self.session, action)
        self.assertIsNotNone(review)
        self.assertEqual(local_review.approve(self.session, action, review["digest"]), "approved")
        self.start_new_focus()
        self.assertTrue(local_review.run_approved(self.f.pilot, "owner", action))
        task = self.store.task(action)
        self.assertEqual(task["state"], "verified")
        self.f.now += 901
        with self.store.read_db() as db:
            self.assertFalse(
                natural.source_current(
                    db,
                    "owner",
                    event,
                    "gmail.send",
                    task["args"]["arguments"],
                    task["args"]["calendar_offer"],
                    self.f.now,
                )
            )
            self.assertTrue(
                natural.source_current(
                    db,
                    "owner",
                    event,
                    "gmail.send",
                    task["args"]["arguments"],
                    task["args"]["calendar_offer"],
                    self.f.now,
                    require_fresh=False,
                )
            )
        self.assertEqual(local_review.status(self.session, action)["state"], "verified")
        self.assertEqual(self.f.http.send_count, 1)

    def test_google_disconnect_retires_display_and_question_records(self):
        self.display()
        self.turn("Offer both to Joe")
        self.assertEqual(len(self.rows()), 2)
        self.f.tokens.revoke("owner")
        self.f.pilot.sync_google_disconnect("owner")
        self.assertFalse(self.rows())
        self.assert_no_extra_calls()

    def test_old_source_mutation_after_display_denies_proposal(self):
        self.display()
        changed = deepcopy(self.c.saved["result"])
        changed["data"]["calendars"]["primary"]["busy"] = []
        with self.store.db() as db:
            db.execute("UPDATE tasks SET result=? WHERE id=?", (encode(changed), self.c.action))
        _, reply = self.turn("Offer both to joe@example.test")
        self.assertIsNone(reply["action_id"])
        self.assertIn("complete recent Calendar answer", reply["text"])
        self.assert_no_extra_calls()

    def test_question_and_review_use_same_existing_profile_contract(self):
        # Independent fixture state per profile isn't needed: each display is
        # exact with the current profile and the subsequent question is bound.
        from imperium.pilot.profiles import render_event

        for profile in ("butler", "robotic", "friend"):
            with self.subTest(profile=profile):
                preferences = self.store.account("owner")["preferences"]
                preferences["communication"] = validate_communication(preferences.get("communication", {}))
                preferences["communication"]["wording_profile"] = profile
                with self.store.db() as db:
                    db.execute("UPDATE accounts SET preferences=? WHERE id=?", (encode(preferences), "owner"))
                self.display()
                _, q = self.turn("Offer both to Joe")
                self.assertTrue(
                    q["text"].startswith(render_event("mail_recipient_address", "Joe?", preferences, "voice"))
                )
                # Each address is independently selected with a new proof.
                _, r = self.turn(f"{profile}@example.test", ack="played")
                self.assertTrue(
                    r["text"].startswith(render_event("review_ready_native", "", preferences, "voice"))
                )
                self.assertIn("Nothing has been sent", r["text"])
                action = r["action_id"]
                self.assertIsNotNone(action)
                review = local_review.prepare(self.session, action)
                self.assertIsNotNone(review)
                self.assertTrue(local_review.cancel(self.session, action, review["digest"]))
        self.assert_no_extra_calls()


if __name__ == "__main__":
    unittest.main()
