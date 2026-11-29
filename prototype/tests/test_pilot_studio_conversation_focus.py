"""Authenticated local focus contracts and production provenance intake."""

from dataclasses import replace
import unittest

from imperium.pilot import studio_conversation_focus as focus
from imperium.pilot.local_voice import LocalVoiceSession
import test_pilot_local_review as local_fixture
import test_pilot_offline_owner as offline_fixture


class StudioConversationFocusTests(unittest.TestCase):
    def fixture(self, offline=False):
        f = offline_fixture.OfflineOwnerTests() if offline else local_fixture.LocalReviewTests()
        f.setUp()
        self.addCleanup(f.doCleanups)
        if offline:
            f.build_offline()
        f.session.close()
        self.store = f.store
        self.owner = f.owner if offline else "owner"
        with self.store.db() as db:
            db.executescript(focus.SCHEMA)
        self.f = f
        return f, self.session(f.pilot)

    def session(self, pilot, marked=True):
        s = LocalVoiceSession(pilot, self.owner, browser_live=lambda: True, studio_origin=marked)
        self.addCleanup(s.close)
        return s

    def turn(self, session, text, *, bind=True):
        request = f"{session.generation + 1:024x}"
        generation, event, token = session.begin(text, browser_request=request)
        with self.store.db() as db:
            self.assertEqual(focus.event_serial(db, self.owner, event), focus.current_serial(db, self.owner))
            if not bind:
                # Simulate a historical journal row written before provenance migration.
                db.execute(
                    "DELETE FROM normal_conversation_focus_turns WHERE account_id=? AND event_id=?",
                    (self.owner, event),
                )
        self.f.model.plan = {"reply": "A synthetic ordinary reply.", "action": None}
        frame = session.generate(text, generation, event, token)
        self.assertTrue(session.acknowledge_displayed(generation, request, len(frame["text"])))
        return event

    def preview(self, session):
        return focus.preview(session, session.context_generation(), session.generation)

    def confirm(self, session, pending, **override):
        args = {
            "scope": pending.scope,
            "generation": pending.generation,
            "token": pending.token,
            "confirmed": True,
        }
        return focus.confirm(session, pending, **(args | override))

    def snapshot(self):
        with self.store.read_db() as db:
            return {
                table: [tuple(r) for r in db.execute(f"SELECT * FROM {table} ORDER BY rowid")]
                for table in (
                    "messages",
                    "memories",
                    "normal_turns",
                    "tasks",
                    "accounts",
                    "company_state",
                    "owner_action_links",
                    "action_revisions",
                    "usage",
                )
            }

    def test_review_preserves_journal_facts_work_and_account_scope(self):
        f, session = self.fixture()
        earlier = self.turn(session, "Tell me about a quiet observatory.")
        self.store.remember(
            self.owner, "saved", "Independent saved preference", "manual-fixture", owner_explicit=True
        )
        task = self.store.enqueue(
            self.owner,
            "action",
            {"name": "calendar.create", "arguments": {}},
            "future-work",
            due=f.now + 1000,
        )
        before = self.snapshot()
        pending, view = self.preview(session)
        self.assertEqual(view["previous_dialogue_retained"], True)
        self.assertEqual(view["saved_facts_retained"], True)
        self.assertEqual(view["work_unchanged"], True)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(self.confirm(session, pending, confirmed=False), {"status": "unavailable"})
        self.assertEqual(self.confirm(session, pending, token="a" * 32), {"status": "unavailable"})
        scope, epoch, generation = session.context_generation(), session.epoch, session.generation
        result = self.confirm(session, pending)
        self.assertEqual(result["status"], "started")
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(
            (session.context_generation(), session.epoch, session.generation), (scope, epoch, generation)
        )
        self.assertIsNone(session._repeat_source)
        self.assertEqual(self.confirm(session, pending), {"status": "unavailable"})
        self.assertEqual(self.store.task(task)["state"], "waiting")
        with self.store.read_db() as db:
            self.assertEqual(focus.current_serial(db, self.owner), 1)
            self.assertEqual(focus.event_serial(db, self.owner, earlier), 0)
            self.assertIsNone(focus.reasoning_serial(db, self.owner, earlier))
        fresh = self.turn(session, "A different subject entirely.")
        with self.store.read_db() as db:
            self.assertEqual(focus.reasoning_serial(db, self.owner, fresh), 1)
            self.assertFalse(focus.same_focus(db, self.owner, fresh, earlier))
            self.assertTrue(focus.same_focus(db, self.owner, fresh, fresh))

    def test_positive_intake_and_late_alias_never_rebind_to_new_focus(self):
        _, session = self.fixture()
        legacy = self.turn(session, "Older unmarked ordinary context", bind=False)
        old = self.turn(session, "Known earlier ordinary turn")
        pending, _ = self.preview(session)
        self.assertEqual(self.confirm(session, pending)["status"], "started")
        fresh = self.turn(session, "New ordinary focus")
        with self.store.db() as db:
            self.assertFalse(focus.bind_new_turn(db, self.owner, legacy, inserted=False))
            self.assertFalse(focus.bind_new_turn(db, self.owner, old, inserted=False))
            for alias in ("late-old", "late-unknown", "new-alias"):
                db.execute("INSERT INTO normal_turns VALUES(?,?,0)", (self.owner, alias))
            self.assertTrue(focus.bind_alias(db, self.owner, old, "late-old"))
            self.assertFalse(focus.bind_alias(db, self.owner, legacy, "late-unknown"))
            self.assertTrue(focus.bind_alias(db, self.owner, fresh, "new-alias"))
            self.assertTrue(focus.bind_alias(db, self.owner, fresh, "new-alias"))
            with self.assertRaisesRegex(ValueError, "alias-conflict"):
                focus.bind_alias(db, self.owner, old, "new-alias")
            for event in (old, legacy, "late-old", "late-unknown"):
                self.assertFalse(focus.same_focus(db, self.owner, fresh, event))
            self.assertTrue(focus.same_focus(db, self.owner, fresh, "new-alias"))
            self.assertEqual(focus.event_serial(db, self.owner, "late-old"), 0)
            self.assertIsNone(focus.event_serial(db, self.owner, "late-unknown"))
            self.assertEqual(focus.event_serial(db, self.owner, "new-alias"), 1)
        # A second reset advances independent serial; no message row ID is the cutoff.
        pending, _ = self.preview(session)
        self.assertEqual(self.confirm(session, pending)["status"], "started")
        newest = self.turn(session, "Third focus")
        with self.store.read_db() as db:
            self.assertEqual(focus.current_serial(db, self.owner), 2)
            self.assertFalse(focus.same_focus(db, self.owner, newest, "new-alias"))
            self.assertTrue(focus.same_focus(db, self.owner, newest, newest))

    def test_stale_scope_epoch_session_generation_expiry_and_concurrent_work(self):
        f, session = self.fixture()
        pending, _ = self.preview(session)
        for override in ({"scope": 1}, {"generation": 1}, {"confirmed": 1}):
            self.assertEqual(self.confirm(session, pending, **override), {"status": "unavailable"})
        for modified in (
            replace(pending, account_id="peer"),
            replace(pending, session_id="different"),
            replace(pending, epoch=pending.epoch + 1),
        ):
            self.assertEqual(self.confirm(session, modified), {"status": "unavailable"})
        f.now += focus.REVIEW_SECONDS
        self.assertEqual(self.confirm(session, pending), {"status": "unavailable"})
        f.now -= focus.REVIEW_SECONDS
        other = self.session(f.pilot)
        self.assertIsNone(self.preview(session))
        self.assertEqual(self.confirm(session, pending), {"status": "unavailable"})
        other.close()
        pending, _ = self.preview(session)
        queued = self.store.enqueue(
            self.owner,
            "conversation",
            {"event_id": "queued", "text": "pending ordinary context"},
            "pending-conversation",
        )
        self.assertIsNone(self.preview(session))
        self.assertEqual(self.confirm(session, pending), {"status": "unavailable"})
        self.assertEqual(self.store.task(queued)["state"], "waiting")
        with self.store.db() as db:
            db.execute("UPDATE tasks SET state='cancelled' WHERE id=?", (queued,))
        pending, _ = self.preview(session)
        self.turn(session, "A new turn retires review")
        self.assertEqual(self.confirm(session, pending), {"status": "unavailable"})
        pending, _ = self.preview(session)
        with self.store.db() as db:
            db.execute("UPDATE accounts SET epoch=epoch+1 WHERE id=?", (self.owner,))
        self.assertEqual(self.confirm(session, pending), {"status": "unavailable"})
        with self.store.read_db() as db:
            self.assertEqual(focus.current_serial(db, self.owner), 0)

    def test_offline_current_owner_and_rejoin_serial_persists_without_private_or_legacy(self):
        f, session = self.fixture(offline=True)
        pending, _ = self.preview(session)
        self.assertEqual(self.confirm(session, pending)["status"], "started")
        old = self.turn(session, "Offline now")
        session.close()
        joined = self.session(f.pilot)
        new = self.turn(joined, "Another offline join")
        with self.store.read_db() as db:
            self.assertEqual(focus.reasoning_serial(db, self.owner, new), 1)
            self.assertTrue(focus.same_focus(db, self.owner, new, old))
        # Offline history separately limits to current session as before.
        joined.close()
        legacy = self.session(f.pilot, marked=False)
        self.assertIsNone(self.preview(legacy))
        legacy.close()
        private = self.session(f.pilot)
        generation, event, token = private.begin("Company on private", browser_request="a" * 24)
        frame = private.generate("Company on private", generation, event, token)
        self.assertTrue(private.acknowledge_displayed(generation, "a" * 24, len(frame["text"])))
        self.assertIsNone(self.preview(private))


if __name__ == "__main__":
    unittest.main()
