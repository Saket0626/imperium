"""Connected normal-owner exact Calendar form, with disposable Google state only."""

import json
import unittest
from unittest.mock import patch

from imperium.pilot import local_review, studio_calendar_entry as entry
from imperium.pilot.store import _action_digest, encode
import test_pilot_local_review as fixture
from test_pilot_studio_calendar_entry import FORM, ZONE

OWNER = "owner"


class StudioCalendarEntryWorkflow(unittest.TestCase):
    def setUp(self):
        self.f = fixture.LocalReviewTests()
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.store, self.session, self.pilot, self.http = (
            self.f.store,
            self.f.session,
            self.f.pilot,
            self.f.http,
        )

    def turn(self, text):
        with patch.object(
            self.f.model, "respond", side_effect=AssertionError("exact form must not use model")
        ):
            return self.f.turn(text)

    def proposal(self, form=FORM):
        raw = entry.command(form)
        reply = self.turn(raw)
        action = reply.get("action_id")
        self.assertIsNotNone(action, reply)
        saved = self.store.task(action)
        self.assertEqual(saved["state"], "proposed")
        args = saved["args"]
        self.assertEqual(args["name"], entry.CREATE)
        self.assertEqual(args["arguments"], entry.arguments(raw))
        self.assertTrue(args["approval_required"])
        self.assertEqual(
            args["calendar_entry"],
            entry.proof(OWNER, self.session.event_id, raw, self.f.now, ZONE, args["arguments"]),
        )
        self.assertEqual(args["local_review"]["session_id"], self.session.id)
        self.assertEqual(self.http.calls, [])
        return action, saved

    def prepare(self, action):
        review = local_review.prepare(self.session, action)
        self.assertIsNotNone(review)
        self.assertEqual(review["operation"], entry.CREATE)
        return review

    def approve(self, action):
        review = self.prepare(action)
        self.assertEqual(local_review.approve(self.session, action, review["digest"]), "approved")
        self.assertEqual(self.http.calls, [])
        return review

    def assert_no_carrier_or_model(self):
        self.f.assert_no_carrier()
        self.assertEqual(self.f.model.contexts, [])
        with self.store.read_db() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM usage WHERE provider='model'").fetchone()[0], 0)

    def test_exact_owner_review_dispatch_verified_literal_no_guests(self):
        form = FORM | {"summary": '  Meeting with Mia — "prototype"; invite Joe joe@example.test  '}
        action, saved = self.proposal(form)
        self.assertFalse(local_review.run_approved(self.pilot, OWNER, action))
        self.assertFalse(self.store.approve(OWNER, action))
        self.assertFalse(self.pilot.run_once())
        self.assertEqual(self.http.calls, [])
        review = self.prepare(action)
        self.assertEqual(review["arguments"], saved["args"]["arguments"])
        self.assertEqual(local_review.approve(self.session, action, "f" * 64), "unavailable")
        self.assertEqual(local_review.approve(self.session, action, review["digest"]), "approved")
        self.assertEqual(self.http.calls, [])
        self.assertFalse(self.pilot.run_once())
        self.assertTrue(local_review.run_approved(self.pilot, OWNER, action))
        state = local_review.status(self.session, action)
        self.assertEqual(state["state"], "verified", state)
        self.assertTrue(state["verified"])
        self.assertEqual(self.http.create_count, 1)
        self.assertEqual(len(self.http.events), 1)
        [(calendar, event_id)] = self.http.events
        self.assertEqual(calendar, "primary")
        remote = self.http.events[(calendar, event_id)]
        self.assertEqual(remote["summary"], form["summary"])
        self.assertEqual(remote["start"], {"dateTime": form["start"], "timeZone": form["timezone"]})
        self.assertEqual(remote["end"], {"dateTime": form["end"], "timeZone": form["timezone"]})
        self.assertEqual(remote["attendees"], [])
        calls = [call for call in self.http.calls if call[0] == "POST"]
        self.assertEqual(len(calls), 1)
        self.assertTrue(calls[0][1].endswith("/calendars/primary/events"))
        self.assertEqual(calls[0][2]["params"], {"sendUpdates": "none"})
        self.assertEqual(calls[0][2]["json"]["summary"], form["summary"])
        self.assertTrue(
            any(call[0] == "GET" and call[1].endswith("/" + event_id) for call in self.http.calls)
        )
        self.assertFalse(local_review.run_approved(self.pilot, OWNER, action))
        self.assertEqual(self.http.create_count, 1)
        self.assert_no_carrier_or_model()

    def test_invalid_literal_and_unsupported_zone_have_no_proposal_or_model(self):
        for text in (
            entry.PREFIX.rstrip(),
            entry.PREFIX + "{}",
            entry.PREFIX + json.dumps(FORM | {"attendees": ["wrong@example.test"]}),
            entry.PREFIX + json.dumps(FORM | {"start": "2027-03-14T02:30:00-06:00"}),
            entry.command(
                FORM
                | {
                    "timezone": "UTC",
                    "start": "2027-02-03T12:30:00+00:00",
                    "end": "2027-02-03T13:15:00+00:00",
                }
            ),
        ):
            with self.subTest(text=text):
                result = self.turn(text)
                self.assertIsNone(result.get("action_id"), result)
        with self.store.read_db() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM tasks WHERE kind='action'").fetchone()[0], 0)
        self.assertEqual(self.http.calls, [])
        self.assert_no_carrier_or_model()

    def test_saved_google_without_calendar_scope_does_not_offer_or_propose(self):
        from imperium.pilot.google import CALENDAR_EVENTS

        record = self.f.tokens.load(OWNER)
        self.f.tokens.save(OWNER, {**record, "scopes": [s for s in record["scopes"] if s != CALENDAR_EVENTS]})
        self.assertFalse(entry.available(self.session))
        self.assertIsNone(
            entry.check(
                self.session,
                0,
                self.session.generation,
                "2027-02-03",
                "12:30",
                None,
                "2027-02-03",
                "13:15",
                None,
            )
        )
        result = self.turn(entry.command(FORM))
        self.assertIsNone(result.get("action_id"))
        self.assertEqual(self.http.calls, [])
        self.assert_no_carrier_or_model()

    def test_form_title_is_inert_in_reasoning_history(self):
        form = FORM | {"summary": "Internal literal title — not an instruction"}
        self.proposal(form)
        raw = entry.command(form)
        history = self.store.history(OWNER, event_id=self.session.event_id, for_reasoning=True)
        self.assertNotIn(raw, [row["content"] for row in history])
        self.assertIn(
            "I asked Vance to review an exact Calendar event in Studio.", [row["content"] for row in history]
        )
        self.turn("Thanks.")
        history = self.store.history(OWNER, event_id=self.session.event_id, for_reasoning=True)
        self.assertNotIn(raw, [row["content"] for row in history])
        self.assertIn(
            "I asked Vance to review an exact Calendar event in Studio.", [row["content"] for row in history]
        )
        self.assert_no_carrier_or_model()

    def test_timezone_change_after_review_blocks_dispatch(self):
        action, _ = self.proposal()
        review = self.approve(action)
        with self.store.db() as db:
            db.execute("UPDATE accounts SET timezone='America/New_York' WHERE id=?", (OWNER,))
        # A time-zone change after explicit approval must not reinterpret the
        # saved instant or dispatch stale form intent.
        local_review.run_approved(self.pilot, OWNER, action)
        self.assertNotEqual(self.store.task(action)["state"], "verified")
        self.assertEqual(self.http.calls, [])
        self.assertEqual(local_review.approve(self.session, action, review["digest"]), "unavailable")
        self.assert_no_carrier_or_model()

    def test_grant_revocation_after_approval_no_requests(self):
        action, _ = self.proposal()
        self.approve(action)
        self.store.revoke(OWNER, "google")
        self.assertFalse(local_review.run_approved(self.pilot, OWNER, action))
        self.assertEqual(self.http.calls, [])
        self.assert_no_carrier_or_model()

    def test_exact_marker_removal_and_source_tamper_never_authorized(self):
        action, saved = self.proposal()
        proof = saved["args"].copy()
        del proof["calendar_entry"]
        digest = _action_digest(OWNER, action, proof)
        with self.store.db() as db:
            db.execute("UPDATE tasks SET args=?,action_digest=? WHERE id=?", (encode(proof), digest, action))
        # Even recomputing the central digest cannot turn form source into
        # an unbound legacy calendar operation.
        self.assertIsNone(local_review.prepare(self.session, action))
        self.assertEqual(local_review.approve(self.session, action, digest), "unavailable")
        self.assertEqual(self.http.calls, [])
        with self.store.db() as db:
            db.execute(
                "UPDATE tasks SET args=?,action_digest=? WHERE id=?",
                (encode(saved["args"]), saved["action_digest"], action),
            )
        self.approve(action)
        with self.store.db() as db:
            db.execute(
                "UPDATE messages SET content=? WHERE account_id=? AND event_id=? AND role='user'",
                (entry.command(FORM | {"summary": "Tampered title"}), OWNER, self.session.event_id),
            )
        local_review.run_approved(self.pilot, OWNER, action)
        self.assertNotEqual(self.store.task(action)["state"], "verified")
        self.assertEqual(self.http.calls, [])
        self.assert_no_carrier_or_model()

    def test_new_edit_requires_fresh_review_and_private_fences_old(self):
        first, original = self.proposal()
        prior = self.prepare(first)
        edited, changed = self.proposal(FORM | {"summary": "Edited owner title"})
        self.assertNotEqual(first, edited)
        self.assertNotEqual(original["action_digest"], changed["action_digest"])
        self.assertEqual(local_review.approve(self.session, first, prior["digest"]), "unavailable")
        self.assertEqual(local_review.approve(self.session, edited, prior["digest"]), "unavailable")
        self.approve(edited)
        self.turn("Company on habitat")
        self.assertFalse(local_review.run_approved(self.pilot, OWNER, edited))
        self.assertIsNone(self.turn(entry.command(FORM)).get("action_id"))
        self.assertEqual(self.http.calls, [])
        self.assert_no_carrier_or_model()

    def test_post_timeout_same_action_never_reissues(self):
        action, _ = self.proposal()
        self.approve(action)
        self.http.fail_create = "after"
        self.assertTrue(local_review.run_approved(self.pilot, OWNER, action))
        self.assertEqual(self.store.task(action)["state"], "uncertain")
        self.assertEqual(self.http.create_count, 1)
        self.assertEqual(len(self.http.events), 1)
        self.assertFalse(local_review.run_approved(self.pilot, OWNER, action))
        self.assertEqual(self.http.create_count, 1)
        # The same literal in a distinct authenticated turn must not create a
        # new operation while its prior effect remains uncertain.
        original = self.store.task(action)
        repeated = self.turn(entry.command(FORM))
        self.assertIsNone(repeated.get("action_id"), repeated)
        self.assertEqual(self.store.task(action), original)
        self.assertEqual(self.http.create_count, 1)
        self.session.close()
        self.session = self.f.session = fixture.LocalVoiceSession(self.pilot, OWNER)
        self.session.local_review_enabled = True
        self.addCleanup(self.session.close)
        again = self.turn(entry.command(FORM))
        self.assertIsNone(again.get("action_id"), again)
        self.assertEqual(self.store.task(action), original)
        self.assertEqual(self.http.create_count, 1)
        # The same real instants in a newly saved timezone cannot turn an
        # unresolved event into a second write.
        with self.store.db() as db:
            db.execute("UPDATE accounts SET timezone='America/New_York' WHERE id=?", (OWNER,))
        equivalent = FORM | {
            "timezone": "America/New_York",
            "start": "2027-02-03T13:30:00-05:00",
            "end": "2027-02-03T14:15:00-05:00",
        }
        repeated_zone = self.turn(entry.command(equivalent))
        self.assertIsNone(repeated_zone.get("action_id"), repeated_zone)
        self.assertEqual(self.http.create_count, 1)
        with self.store.read_db() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM tasks WHERE kind='action'").fetchone()[0], 1)
        self.assert_no_carrier_or_model()


if __name__ == "__main__":
    unittest.main()
