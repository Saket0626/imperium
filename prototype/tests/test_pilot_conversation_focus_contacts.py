"""Exact recipient questions and handoff sources cannot cross ordinary focus."""

from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from imperium.pilot import contacts, studio_conversation_focus as focus
from imperium.pilot.local_voice import SCHEMA as VOICE_SCHEMA
from imperium.pilot.store import Store, VOICE_HANDOFF_KEY, encode


OWNER = "owner"
REQUEST = 'Draft an email to Alex with subject "Arrival" and body "Ten minutes late."'
ANSWER = "Use recipient@example.test"
QUESTION = "Which exact email address should I use for Alex?"


class ConversationFocusContactTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.now = 1794844800.0
        self.store = Store(Path(tmp.name) / "pilot.sqlite3", clock=lambda: self.now)
        self.store.register(
            OWNER, "+13125550101", "+13125550102", "123456", "America/Chicago", sms_provider="bandwidth"
        )
        self.store.set_provisioned(OWNER, verified=True)
        with self.store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id=?", (OWNER,))
            db.executescript(focus.SCHEMA)
            db.executescript(VOICE_SCHEMA)
            db.execute(
                "INSERT INTO local_voice_sessions VALUES(?,?,0,?)",
                ("fixture-session", OWNER, self.now + 1000),
            )

    def turn(self, db, event, text, *, played=False):
        self.now += 1
        prior = db.execute(
            "SELECT COALESCE(MAX(id),0) FROM messages WHERE account_id=?", (OWNER,)
        ).fetchone()[0]
        db.execute(
            "INSERT INTO messages(account_id,event_id,role,content,created,intake_timezone,prior_message_id) VALUES(?,?,'user',?,?,?,?)",
            (OWNER, event, text, self.now, "America/Chicago", prior),
        )
        db.execute("INSERT INTO normal_turns VALUES(?,?,0)", (OWNER, event))
        focus.bind_new_turn(db, OWNER, event, inserted=True)
        db.execute(
            "INSERT INTO local_voice_turns VALUES(?,?,?,? ,?,NULL,?,NULL,?)",
            (
                event,
                "fixture-session",
                OWNER,
                int(self.now - 1794844800),
                "played" if played else "pending",
                len(QUESTION) if played else 0,
                self.now,
            ),
        )
        if played:
            db.execute(
                "INSERT INTO messages(account_id,event_id,role,content,created) VALUES(?,?,'assistant',?,?)",
                (OWNER, event, QUESTION, self.now),
            )

    def boundary(self, db):
        self.now += 1
        db.execute("INSERT INTO normal_conversation_focus VALUES(?,1,0,?)", (OWNER, self.now))

    def question(self, db, event, options=None):
        account = db.execute("SELECT * FROM accounts WHERE id=?", (OWNER,)).fetchone()
        contacts.record_voice_question(
            db, account, event, options or {"name": "Alex", "choices": {}}, QUESTION, self.now
        )
        contacts.mark_voice_question_played(db, OWNER, event, self.now)

    def answer(self, db, event):
        return contacts.capture_voice_answer(db, OWNER, event, ANSWER, self.now)

    def test_prior_focus_question_not_recalled_same_focus_exact_answer_passes(self):
        with self.store.db() as db:
            self.turn(db, "local-voice:old", REQUEST, played=True)
            self.question(db, "local-voice:old")
            self.boundary(db)
            self.turn(db, "local-voice:answer-without-question", ANSWER)
            self.assertEqual(self.answer(db, "local-voice:answer-without-question"), {})
            self.assertIsNone(contacts.mail_handoff_event(db, OWNER, "local-voice:answer-without-question"))
            self.turn(db, "local-voice:new", REQUEST, played=True)
            self.question(db, "local-voice:new")
            self.turn(db, "local-voice:new-answer", ANSWER)
            self.assertEqual(
                contacts.mail_handoff_event(db, OWNER, "local-voice:new-answer"), "local-voice:new"
            )
            result = self.answer(db, "local-voice:new-answer")
            self.assertIn("mail_recipient_answer", result)
            self.assertNotEqual(result["mail_recipient_answer"], contacts.ANSWER_UNAVAILABLE)
            account = db.execute("SELECT * FROM accounts WHERE id=?", (OWNER,)).fetchone()
            answer = contacts.read_answer(
                db,
                account,
                {"event_id": "local-voice:new-answer", "text": ANSWER, **result},
                self.now,
                spoken=True,
            )
            self.assertEqual(answer.question_event, "local-voice:new")
            self.assertEqual(answer.address, "recipient@example.test")
            self.assertEqual(db.execute("SELECT COUNT(*) FROM tasks").fetchone()[0], 0)

    def test_nested_original_event_and_handoff_sources_must_match_current_focus(self):
        with self.store.db() as db:
            self.turn(db, "local-voice:old-request", REQUEST)
            self.boundary(db)
            self.turn(db, "local-voice:new-readback", "Please repeat the recipient options", played=True)
            opts = {
                "name": "Alex",
                "choices": {},
                "original_event": "local-voice:old-request",
                "original_digest": sha256(REQUEST.encode()).hexdigest(),
            }
            self.question(db, "local-voice:new-readback", opts)
            self.turn(db, "local-voice:new-answer", ANSWER)
            self.assertIsNone(contacts.mail_handoff_event(db, OWNER, "local-voice:new-answer"))
            self.assertEqual(
                self.answer(db, "local-voice:new-answer"),
                {"mail_recipient_answer": contacts.ANSWER_UNAVAILABLE},
            )
            self.turn(db, "local-voice:fresh-original", REQUEST)
            self.turn(db, "local-voice:fresh-readback", "Please repeat the recipient options", played=True)
            opts = {
                **opts,
                "original_event": "local-voice:fresh-original",
                "handoff_sources": ["local-voice:old-request"],
            }
            self.question(db, "local-voice:fresh-readback", opts)
            self.turn(db, "local-voice:fresh-answer", ANSWER)
            self.assertIsNone(contacts.mail_handoff_event(db, OWNER, "local-voice:fresh-answer"))
            self.assertEqual(
                self.answer(db, "local-voice:fresh-answer"),
                {"mail_recipient_answer": contacts.ANSWER_UNAVAILABLE},
            )
            self.turn(db, "local-voice:valid-readback", "Please repeat the recipient options", played=True)
            self.question(
                db, "local-voice:valid-readback", {**opts, "handoff_sources": ["local-voice:fresh-original"]}
            )
            self.turn(db, "local-voice:valid-answer", ANSWER)
            self.assertEqual(
                contacts.mail_handoff_event(db, OWNER, "local-voice:valid-answer"),
                "local-voice:valid-readback",
            )
            self.assertNotEqual(
                self.answer(db, "local-voice:valid-answer").get("mail_recipient_answer"),
                contacts.ANSWER_UNAVAILABLE,
            )

    def test_reused_handoff_and_foreign_conversation_alias_refuse_without_work_mutation(self):
        with self.store.db() as db:
            self.turn(db, "local-voice:old-question", REQUEST, played=True)
            self.question(db, "local-voice:old-question")
            self.boundary(db)
            self.turn(db, "local-voice:handoff", "Text me instead")
            handoff = self.store._enqueue(
                db,
                OWNER,
                "sms",
                {
                    "body": QUESTION,
                    "voice_handoff": True,
                    "mail_handoff": {"event_id": "local-voice:old-question"},
                },
                VOICE_HANDOFF_KEY + "local-voice:handoff",
            )
            db.execute("INSERT OR IGNORE INTO normal_turns VALUES(?,?,0)", (OWNER, handoff))
            focus.bind_alias(db, OWNER, "local-voice:handoff", handoff)
            self.turn(db, "local-voice:answer", ANSWER)
            self.assertIsNone(contacts.mail_handoff_event(db, OWNER, "local-voice:answer"))
            self.assertEqual(
                self.answer(db, "local-voice:answer"), {"mail_recipient_answer": contacts.ANSWER_UNAVAILABLE}
            )
            self.assertEqual(
                db.execute("SELECT state FROM tasks WHERE id=?", (handoff,)).fetchone()[0], "waiting"
            )
            self.turn(db, "local-voice:current-question", REQUEST)
            foreign = self.store._enqueue(
                db,
                OWNER,
                "conversation",
                {"event_id": "local-voice:old-question", "text": REQUEST},
                "local-voice:current-question",
            )
            # The exact deterministic task ID belongs to the newer question
            # key but its positively bound source is deliberately the old one.
            db.execute("INSERT OR IGNORE INTO normal_turns VALUES(?,?,0)", (OWNER, foreign))
            focus.bind_alias(db, OWNER, "local-voice:old-question", foreign)
            db.execute(
                "UPDATE tasks SET state='verified',result=? WHERE id=?",
                (
                    encode(
                        {
                            "reply": QUESTION,
                            "presentation": {"mail_recipient_question": {"name": "Alex", "choices": {}}},
                        }
                    ),
                    foreign,
                ),
            )
            self.turn(db, "local-voice:current-answer", ANSWER)
            self.assertEqual(
                self.answer(db, "local-voice:current-answer"),
                {"mail_recipient_answer": contacts.ANSWER_UNAVAILABLE},
            )


if __name__ == "__main__":
    unittest.main()
