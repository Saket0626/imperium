"""Receipt-bound Studio offers cannot be replaced by ordinary mail revisions."""

from copy import deepcopy
import unittest

from imperium.pilot import local_review, revisions, studio_calendar_offer as offer
from imperium.pilot.store import identity
import test_pilot_studio_calendar_offer as fixture


OWNER = fixture.OWNER


class CalendarOfferRevisionBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.f = fixture.CalendarOfferSourceTests()
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.session, self.store = self.f.session, self.f.store
        text = offer.command(self.f.form())
        result = self.session.generate(text, *self.session.begin(text))
        self.offer_id = result["action_id"]
        self.assertIsNotNone(self.offer_id)
        task = self.store.task(self.offer_id)
        self.assertEqual(task["state"], "proposed")
        self.assertIn("calendar_offer", task["args"])
        self.assertEqual(task["args"]["name"], "gmail.send")

    def snapshot(self):
        with self.store.read_db() as db:
            return {
                "actions": [
                    dict(r) for r in db.execute("SELECT * FROM tasks WHERE kind='action' ORDER BY id")
                ],
                "focus": [dict(r) for r in db.execute("SELECT * FROM revision_focus ORDER BY account_id")],
                "holds": [
                    dict(r) for r in db.execute("SELECT * FROM revision_holds ORDER BY revision_id,target_id")
                ],
                "provider": deepcopy(self.f.f.http.calls),
                "model": len(self.f.f.model.contexts),
            }

    def refused_voice(self, phrase, expected="calendar-offer-fresh-review"):
        ticket = self.session.begin(phrase)
        row = revisions.for_turn(self.store, OWNER, ticket[1])
        self.assertEqual(row["error"], expected)
        self.assertEqual(row["state"], "clarification")
        result = self.session.generate(phrase, *ticket)
        self.assertIsNone(result["action_id"])
        self.assertIn("Calendar open-times offer form", result["text"])
        return result["text"]

    def assert_retired(self, before):
        after = self.snapshot()
        old = next(row for row in before["actions"] if row["id"] == self.offer_id)
        current = next(row for row in after["actions"] if row["id"] == self.offer_id)
        self.assertEqual(current["state"], "cancelled")
        self.assertIsNone(current["approved_until"])
        self.assertEqual(current["error"], "superseded-by-owner-correction")
        # No other changes, including literal payload, approval binding,
        # old hold/focus, model context or provider requests.
        self.assertEqual(
            after, before | {"actions": [current if row == old else row for row in before["actions"]]}
        )
        self.assertEqual(current["args"], old["args"])
        self.assertEqual(current["action_digest"], old["action_digest"])
        self.assertFalse(self.store.approve(OWNER, self.offer_id))

    def test_exact_named_recipient_correction_cancels_pre_dispatch_then_fresh_form(self):
        before = self.snapshot()
        text = self.refused_voice(
            "Actually, send it to Elsie instead.", "calendar-offer-cancelled-for-review"
        )
        self.assertIn("cancelled the original pending", text)
        self.assert_retired(before)
        form = self.f.form() | {"to": "elsie@example.test"}
        text = offer.command(form)
        result = self.session.generate(text, *self.session.begin(text))
        replacement = self.store.task(result["action_id"])
        self.assertNotEqual(replacement["id"], self.offer_id)
        self.assertEqual(replacement["state"], "proposed")
        self.assertIsNone(replacement["approved_until"])
        self.assertIn("calendar_offer", replacement["args"])
        self.assertEqual(replacement["args"]["arguments"]["to"], "elsie@example.test")
        self.assertEqual(self.f.f.http.calls, before["provider"])

    def test_question_about_date_does_not_cancel_and_explicit_cancel_remains_available(self):
        before = self.snapshot()
        self.f.f.model.plan = {"reply": "What date did you have in mind?", "action": None}
        phrase = "Actually, what date?"
        ticket = self.session.begin(phrase)
        self.assertIsNone(revisions.for_turn(self.store, OWNER, ticket[1]))
        result = self.session.generate(phrase, *ticket)
        self.assertIsNone(result["action_id"])
        self.assertEqual(result["text"], self.f.f.model.plan["reply"])
        self.assertEqual(self.snapshot(), before | {"model": before["model"] + 1})
        # Explicit cancellation is still the existing separate operation.
        # A newer turn retires the original review presentation but not the
        # exact cancellation route for that independently selected action.
        digest = self.store.task(self.offer_id)["action_digest"]
        self.assertTrue(local_review.cancel(self.session, self.offer_id, digest))
        self.assertEqual(self.store.task(self.offer_id)["state"], "cancelled")
        self.assertEqual(self.f.f.http.calls, before["provider"])

    def test_approved_marked_offer_remote_exact_material_correction_fences_dispatch_at_intake(self):
        view = local_review.prepare(self.session, self.offer_id)
        self.assertEqual(local_review.approve(self.session, self.offer_id, view["digest"]), "approved")
        self.assertEqual(self.store.task(self.offer_id)["state"], "waiting")
        before = self.snapshot()
        text, event = (
            f"REVISE {self.offer_id}: change the recipient to elsie@example.test",
            "sms-exact-offer-revision",
        )
        self.assertEqual(self.store.receive(OWNER, event, text), "accepted")
        revision = revisions.for_turn(self.store, OWNER, event)
        self.assertEqual(revision["error"], "calendar-offer-cancelled-for-review")
        # The cancellation happens in the authenticated intake, before the
        # worker can dispatch the previously approved offer or even answer.
        self.assert_retired(before)
        # Exercise the normal shared conversation handler without running any
        # independently queued approved action or carrier outbox.
        cid = identity(OWNER, "conversation", event)
        with self.store.db() as db:
            db.execute(
                "UPDATE tasks SET state='running',lease='fixture',lease_until=? WHERE id=?",
                (self.f.f.now + 120, cid),
            )
        self.f.f.pilot._conversation(self.store.task(cid))
        result = self.store.task(cid)["result"]
        self.assertIn("Calendar open-times offer form", result["reply"])
        self.assertIn("cancelled the original pending", result["reply"])
        self.assert_retired(before)
        for _ in range(20):
            if not self.f.f.pilot.run_once():
                break
        self.assertEqual(self.f.f.http.calls, before["provider"])
        self.assertEqual(self.f.f.http.send_count, 0)

    def test_ready_running_offer_cancelled_before_dispatch(self):
        view = local_review.prepare(self.session, self.offer_id)
        self.assertEqual(local_review.approve(self.session, self.offer_id, view["digest"]), "approved")
        with self.store.db() as db:
            db.execute(
                "UPDATE tasks SET state='running',lease='ready-fixture',lease_until=? WHERE id=?",
                (self.f.f.now + 120, self.offer_id),
            )
        before = self.snapshot()
        self.refused_voice("Actually, Friday.", "calendar-offer-cancelled-for-review")
        self.assert_retired(before)

    def test_issuing_uncertain_and_existing_result_not_rewritten(self):
        for state, stage, error in (
            ("running", "issuing", "calendar-offer-outcome-unconfirmed"),
            ("uncertain", "issuing", "calendar-offer-outcome-unconfirmed"),
            ("verified", "issuing", "calendar-offer-existing-result"),
        ):
            with self.subTest(state=state):
                # A disposable simulation of the existing committed central
                # states; no fabricated provider receipt or request.
                with self.store.db() as db:
                    db.execute("UPDATE tasks SET state=?,stage=? WHERE id=?", (state, stage, self.offer_id))
                before = self.snapshot()
                text = self.refused_voice(
                    f"REVISE {self.offer_id}: change the recipient to elsie@example.test", error
                )
                self.assertIn("Check Activity", text)
                self.assertNotIn("cancelled the original pending", text)
                self.assertEqual(self.snapshot(), before)

    def test_non_immediate_ambiguous_repair_never_cancels_older_offer(self):
        phrase = "What time is it?"
        self.session.generate(phrase, *self.session.begin(phrase))
        before = self.snapshot()
        self.refused_voice("Actually, Friday.")
        self.assertEqual(self.snapshot(), before)

    def test_cancelled_protected_offer_remains_boundary_and_replacement_denied(self):
        # If already cancelled, a conversational correction must not fall
        # through to an older, linked availability read / unrelated action.
        self.assertTrue(self.store.cancel(OWNER, self.offer_id))
        before = self.snapshot()
        original = self.store.task(self.offer_id)
        args = original["args"]["arguments"]
        for state in ("ready", "awaiting-details", "effect-verified"):
            self.assertFalse(
                revisions.validate_replacement(
                    {"state": state, "original": original}, "gmail.send", args | {"to": "elsie@example.test"}
                )
            )
        unmarked = deepcopy(original)
        unmarked["args"].pop("calendar_offer")
        self.assertTrue(
            revisions.validate_replacement({"state": "ready", "original": unmarked}, "gmail.send", args)
        )
        self.refused_voice(
            "Actually, change the recipient to elsie@example.test.", "calendar-offer-existing-result"
        )
        self.assertEqual(self.snapshot(), before)


if __name__ == "__main__":
    unittest.main()
