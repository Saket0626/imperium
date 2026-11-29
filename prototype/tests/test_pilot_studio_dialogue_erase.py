"""Exact latest ordinary Studio pair local-journal deletion, no provider."""

from dataclasses import FrozenInstanceError, replace
import json
import unittest

from imperium.pilot import studio_dialogue_erase as erase, studio_recent_dialogue as dialogue
from imperium.pilot.contracts import ProviderError
from imperium.pilot.local_voice import LocalVoiceSession
from imperium.pilot.privacy import blocked
from imperium.pilot.presence import current_db
import test_pilot_local_review as local_fixture
import test_pilot_offline_owner as offline_fixture


OWNER = "owner"
EARLIER = "What makes a brass telescope useful?"
QUESTION = "What do you think of a copper telescope mount?"
ANSWER = "A copper telescope mount is a lovely detail. ✨"
NEXT = "Tell me about a quiet observatory."


class StudioDialogueEraseTests(unittest.TestCase):
    def fixture(self):
        f = local_fixture.LocalReviewTests()
        f.setUp()
        f.session.close()
        self.addCleanup(f.doCleanups)
        f.model.plan = {"reply": ANSWER, "action": None}
        self.f, self.store, self.owner = f, f.store, OWNER
        return f, self.session(f.pilot)

    def session(self, pilot, owner=OWNER, *, marked=True):
        s = LocalVoiceSession(pilot, owner, browser_live=lambda: True, studio_origin=marked)
        s.local_review_enabled = True
        s.studio_presentation_enabled = True
        self.addCleanup(s.close)
        return s

    def turn(self, s, text=QUESTION, *, mode="displayed"):
        request = f"{s.generation + 1:024x}"
        generation, event, token = s.begin(text, browser_request=request)
        frame = s.generate(text, generation, event, token)
        if mode == "displayed":
            self.assertTrue(s.acknowledge_displayed(generation, request, len(frame["text"])))
        elif mode == "played":
            self.assertTrue(s.acknowledge(generation, len(frame["text"]), complete=True))
        elif mode == "partial":
            self.assertTrue(s.acknowledge(generation, 5, complete=False))
            s.interrupt()
        return event, frame

    def preview(self, s):
        return erase.preview(s, s.context_generation(), s.generation)

    def confirm(self, s, pending, **overrides):
        return erase.confirm(
            s,
            pending,
            **(
                {
                    "scope": pending.scope,
                    "generation": pending.generation,
                    "token": pending.token,
                    "digest": pending.digest,
                    "confirmed": True,
                }
                | overrides
            ),
        )

    def messages(self, event):
        with self.store.read_db() as db:
            return [
                tuple(row)
                for row in db.execute(
                    "SELECT role,content FROM messages WHERE account_id=? AND event_id=? ORDER BY id",
                    (self.owner, event),
                )
            ]

    def test_exact_preview_then_delete_tombstone_and_future_recall(self):
        f, s = self.fixture()
        f.model.plan = {"reply": "A brass telescope is an enduring design.", "action": None}
        older, _ = self.turn(s, EARLIER)
        f.model.plan = {"reply": ANSWER, "action": None}
        f.store.remember(OWNER, "kept fact", "Independent saved fact", "owner-fixture", owner_explicit=True)
        event, reply = self.turn(s)
        self.assertIsNotNone(s._repeat_source)
        pending, view = self.preview(s)
        self.assertEqual(view["owner_text"], QUESTION)
        self.assertEqual(view["reply_text"], ANSWER)
        self.assertEqual(view["presentation"], "displayed")
        self.assertNotIn(QUESTION, repr(pending))
        self.assertEqual(len(self.messages(event)), 2)
        with self.assertRaises(FrozenInstanceError):
            pending.scope = 1
        # Preview does not start erasure or change model/action state.
        with self.store.read_db() as db:
            self.assertFalse(blocked(db, OWNER, event))
            before_usage = [tuple(r) for r in db.execute("SELECT * FROM usage")]
            before_turn = tuple(
                db.execute("SELECT * FROM local_voice_turns WHERE event_id=?", (event,)).fetchone()
            )
        self.assertEqual(self.confirm(s, pending, confirmed=False), {"status": "unavailable"})
        self.assertEqual(self.confirm(s, pending, digest="f" * 64), {"status": "unavailable"})
        self.assertEqual(len(self.messages(event)), 2)
        result = self.confirm(s, pending)
        self.assertEqual(
            result,
            {
                "status": "deleted",
                "active_journal_deleted": True,
                "message_rows_removed": 2,
                "physical_erasure_verified": False,
                "external_or_backups_deleted": False,
            },
        )
        self.assertEqual(self.messages(event), [])
        self.assertEqual(len(self.messages(older)), 2)
        self.assertIsNone(s._repeat_source)
        self.assertIsNone(s.copy_source_scope(pending.generation, pending.request_id))
        self.assertEqual(self.confirm(s, pending), {"status": "unavailable"})
        with self.store.read_db() as db:
            self.assertTrue(blocked(db, OWNER, event))
            self.assertFalse(current_db(db, OWNER, event))
            self.assertEqual(
                tuple(db.execute("SELECT * FROM local_voice_turns WHERE event_id=?", (event,)).fetchone()),
                before_turn,
            )
            self.assertEqual([tuple(r) for r in db.execute("SELECT * FROM usage")], before_usage)
            job = db.execute("SELECT state,result FROM privacy_jobs WHERE account_id=?", (OWNER,)).fetchone()
            self.assertEqual(job[0], "complete")
            self.assertNotIn(QUESTION, job[1])
            self.assertNotIn(ANSWER, job[1])
        self.assertEqual(self.store.memories(OWNER)[0]["content"], "Independent saved fact")
        # Even a late in-memory old reply cannot restore the tombstoned row.
        s.reply = reply["text"]
        self.assertFalse(s.acknowledge_displayed(pending.generation, pending.request_id, len(s.reply)))
        self.assertFalse(s.acknowledge(pending.generation, len(s.reply), complete=True))
        s.reply = None
        with self.assertRaisesRegex(ProviderError, "voice-repeat-unavailable"):
            s.repeat("a" * 24, expected_context=s.context_generation(), received_at=self.store.clock())
        with self.assertRaisesRegex(ValueError, "content-erased"):
            self.store.remember(OWNER, "late", "Not restored", event, owner_explicit=True)
        page = dialogue.read(s, s.context_generation(), s.generation)
        self.assertEqual([r["owner_text"] for r in page["entries"]], [EARLIER])
        f.model.plan = {"reply": "A quiet observatory is a pleasant place.", "action": None}
        self.turn(s, NEXT)
        history = json.dumps(f.model.contexts[-1]["history"], ensure_ascii=False)
        self.assertNotIn(QUESTION, history)
        self.assertNotIn(ANSWER, history)
        self.assertIn(EARLIER, history)
        self.assertEqual(f.http.calls, [])

    def test_tombstone_filters_stale_reinserted_fixture_rows_from_history(self):
        f, session = self.fixture()
        event, _ = self.turn(session)
        pending, _ = self.preview(session)
        self.assertEqual(self.confirm(session, pending)["status"], "deleted")
        # Simulate a stale internal restore that retained the exact tombstone.
        # The active journal API and model history still refuse those rows.
        with self.store.db() as db:
            db.executemany(
                "INSERT INTO messages(account_id,event_id,role,content,created) VALUES(?,?,?,?,?)",
                (
                    (OWNER, event, role, text, f.now)
                    for role, text in (("user", QUESTION), ("assistant", ANSWER))
                ),
            )
        self.assertEqual(len(self.messages(event)), 2)
        self.assertNotIn(QUESTION, json.dumps(self.store.history(OWNER, event_id=event, for_reasoning=True)))
        self.assertNotIn(ANSWER, json.dumps(self.store.history(OWNER, for_reasoning=True)))
        self.assertNotIn(
            QUESTION, json.dumps(dialogue.read(session, session.context_generation(), session.generation))
        )
        self.assertIsNone(self.preview(session))

    def test_latest_only_ordinary_positive_provenance_and_no_partial_control_or_legacy(self):
        f, s = self.fixture()
        event, _ = self.turn(s, mode="partial")
        self.assertIsNone(self.preview(s))
        self.assertTrue(self.messages(event))
        self.turn(s, "Reply in text here")
        self.assertIsNone(self.preview(s))
        self.turn(s, QUESTION)
        self.assertIsNotNone(self.preview(s))
        old = s.event_id
        pending, _ = self.preview(s)
        self.turn(s, NEXT)
        self.assertEqual(self.confirm(s, pending), {"status": "unavailable"})
        self.assertEqual(len(self.messages(old)), 2)
        current = s.event_id
        s.close()
        joined = self.session(f.pilot)
        self.assertIsNone(self.preview(joined))
        self.assertEqual(len(self.messages(current)), 2)
        joined.close()
        legacy = self.session(f.pilot, marked=False)
        self.turn(legacy, QUESTION)
        self.assertIsNone(self.preview(legacy))

    def test_scope_expiry_request_owner_and_mutated_pair_refuse(self):
        f, s = self.fixture()
        event, _ = self.turn(s, mode="played")
        pending, view = self.preview(s)
        self.assertEqual(view["presentation"], "playback-acknowledged")
        for override in (
            {"scope": pending.scope + 1},
            {"generation": pending.generation + 1},
            {"token": "b" * 32},
            {"confirmed": 1},
        ):
            self.assertEqual(self.confirm(s, pending, **override), {"status": "unavailable"})
        self.assertEqual(self.confirm(s, replace(pending, account_id="other")), {"status": "unavailable"})
        self.assertEqual(self.confirm(s, replace(pending, request_id="f" * 24)), {"status": "unavailable"})
        f.now += erase.REVIEW_SECONDS
        self.assertEqual(self.confirm(s, pending), {"status": "unavailable"})
        f.now -= erase.REVIEW_SECONDS
        with self.store.db() as db:
            db.execute(
                "UPDATE messages SET content=? WHERE event_id=? AND role='user'",
                (QUESTION + " changed", event),
            )
        self.assertEqual(self.confirm(s, pending), {"status": "unavailable"})
        self.assertEqual(len(self.messages(event)), 2)
        with self.store.db() as db:
            db.execute("UPDATE messages SET content=? WHERE event_id=? AND role='user'", (QUESTION, event))
            db.execute(
                "UPDATE messages SET content=? WHERE event_id=? AND role='assistant'",
                (ANSWER + " changed", event),
            )
        self.assertIsNone(self.preview(s))

    def test_live_peer_owner_context_queued_conversation_and_linked_memory_refuse(self):
        f, s = self.fixture()
        event, _ = self.turn(s)
        pending, _ = self.preview(s)
        other = self.session(f.pilot)
        self.assertIsNone(self.preview(s))
        self.assertEqual(self.confirm(s, pending), {"status": "unavailable"})
        other.close()
        pending, _ = self.preview(s)
        task = self.store.enqueue(
            OWNER,
            "conversation",
            {"event_id": "other-context", "text": "Synthetic pending turn"},
            "queued-other-context",
        )
        self.assertEqual(self.confirm(s, pending), {"status": "unavailable"})
        self.assertEqual(self.store.task(task)["state"], "waiting")
        with self.store.db() as db:
            db.execute("UPDATE tasks SET state='cancelled' WHERE id=?", (task,))
        pending, _ = self.preview(s)
        self.store.remember(OWNER, "derived", "A known linked fact", event, owner_explicit=True)
        self.assertEqual(self.confirm(s, pending), {"status": "unavailable"})
        self.assertIsNone(self.preview(s))
        self.assertEqual(len(self.messages(event)), 2)
        self.assertEqual(self.store.memories(OWNER)[0]["content"], "A known linked fact")

    def test_offline_current_ordinary_pair_and_no_earlier_offline_deletion(self):
        f = offline_fixture.OfflineOwnerTests()
        f.setUp()
        self.addCleanup(f.doCleanups)
        f.build_offline()
        f.session.close()
        self.store, self.owner = f.store, f.owner
        f.model.plan = {"reply": ANSWER, "action": None}
        old = self.session(f.pilot, f.owner)
        older, _ = self.turn(old, EARLIER)
        old.close()
        current = self.session(f.pilot, f.owner)
        event, _ = self.turn(current)
        pending, _ = self.preview(current)
        self.assertEqual(self.confirm(current, pending)["status"], "deleted")
        self.assertEqual(self.messages(event), [])
        self.assertEqual(len(self.messages(older)), 2)
        self.assertIsNone(self.preview(current))
        self.assertEqual(
            dialogue.read(current, current.context_generation(), current.generation)["entries"], []
        )


if __name__ == "__main__":
    unittest.main()
