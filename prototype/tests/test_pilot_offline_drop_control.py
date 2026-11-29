"""Exact offline topic-ending control without model or work cancellation."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from imperium.pilot import local_review
from imperium.pilot.local_voice import LocalVoiceSession
from imperium.pilot.store import Store, utc
from imperium.pilot.studio_owner import build_owner_pilot


DROP_REPLY = "I'll leave it there. Pending work hasn't been cancelled."


class FixtureReasoner:
    def __init__(self):
        self.calls = []
        self.plan = {"reply": "A normal model reply.", "action": None}

    def respond(self, **context):
        self.calls.append(context["history"])
        return self.plan, {"total_tokens": 8}


class OfflineDropControlTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory(prefix="vance-offline-drop-")
        self.addCleanup(directory.cleanup)
        self.store = Store(Path(directory.name) / "pilot.sqlite3")
        self.store.register("owner", "+13125550101", "+13125550102", "AC" + "1" * 32, "America/Chicago")
        self.store.set_provisioned("owner", verified=True)
        with self.store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
        self.model = FixtureReasoner()
        self.pilot = build_owner_pilot(
            {"state_directory": directory.name},
            self.store,
            self.model,
            "owner",
            daily_model_calls=20,
            allow_local_only=True,
            offline=True,
        )
        self.addCleanup(self.pilot.close)
        self.session = LocalVoiceSession(self.pilot, "owner")
        self.addCleanup(self.session.close)
        self.session.local_review_enabled = True
        self.session.local_reminders_enabled = True
        outbound = patch("requests.Session.send", side_effect=AssertionError("unexpected provider"))
        self.http = outbound.start()
        self.addCleanup(outbound.stop)

    def turn(self, text, *, heard=True):
        generation, event_id, token = self.session.begin(text)
        result = self.session.generate(text, generation, event_id, token)
        if heard and result.get("text"):
            self.assertTrue(
                self.session.acknowledge(result["generation"], len(result["text"]), complete=True)
            )
        return result, event_id

    def assert_drop(self, text):
        result, event = self.turn(text)
        self.assertEqual(result["text"], DROP_REPLY)
        self.assertIsNone(result["action_id"])
        self.assertEqual(result["timing"]["model_ms"], 0.0)
        with self.store.read_db() as db:
            raw = db.execute(
                "SELECT content FROM messages WHERE event_id=? AND role='user'", (event,)
            ).fetchone()
            self.assertEqual(raw[0], text)
        self.assertFalse(self.http.called)

    def test_exact_and_corrected_topic_endings_retain_raw_intake(self):
        for text in (
            "Let's drop it.",
            "lets drop it",
            "Drop it!",
            "Actually, let’s drop it.",
            "Mm, actually, let’s drop it.",
        ):
            with self.subTest(text=text):
                self.assert_drop(text)
        self.assertEqual(self.model.calls, [])
        with self.store.read_db() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM tasks").fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM schedules").fetchone()[0], 0)

    def test_drop_exits_listen_only_without_model_then_normal_chat_works(self):
        self.turn("Just listen.")
        self.assertTrue(self.session.listening_only(self.session.context_generation()))
        generation, event, token = self.session.begin("This is something I just want to say.")
        self.assertIsNone(event)
        self.assertEqual(
            self.session.generate("This is something I just want to say.", generation, event, token)["type"],
            "listening-only",
        )
        self.assert_drop("Drop it.")
        self.assertFalse(self.session.listening_only(self.session.context_generation()))
        self.assertEqual(self.model.calls, [])
        normal, _ = self.turn("What is a telescope?")
        self.assertEqual(normal["text"], "A normal model reply.")
        self.assertEqual(len(self.model.calls), 1)

    def test_mixed_and_quoted_requests_are_not_topic_end_controls(self):
        for text in ("Drop it and tell me about stars.", 'Explain the phrase "drop it".'):
            result, _ = self.turn(text)
            self.assertEqual(result["text"], "A normal model reply.")
            self.assertIsNone(result["action_id"])
        self.assertEqual(len(self.model.calls), 2)

    def test_drop_neither_cancels_pending_review_nor_verified_local_reminder(self):
        self.model.plan = {
            "reply": "",
            "action": {
                "name": "reminder.create",
                "arguments": {"at": utc(self.store.clock() + 900), "text": "Review notes"},
            },
        }
        approved, _ = self.turn("Remind me in five minutes to review notes.", heard=False)
        action = approved["action_id"]
        review = local_review.prepare(self.session, action)
        self.assertEqual(local_review.approve(self.session, action, review["digest"]), "approved")
        self.assertTrue(local_review.run_approved(self.pilot, "owner", action))
        self.assertEqual(self.store.task(action)["state"], "verified")
        self.model.plan = {
            "reply": "",
            "action": {
                "name": "reminder.create",
                "arguments": {"at": utc(self.store.clock() + 900), "text": "Read the book"},
            },
        }
        pending, _ = self.turn("Remind me in ten minutes to read the book.", heard=False)
        pending_id = pending["action_id"]
        saved_pending = self.store.task(pending_id)
        self.assertNotEqual(saved_pending["state"], "verified")
        with self.store.read_db() as db:
            reminders = [dict(row) for row in db.execute("SELECT * FROM studio_reminders ORDER BY action_id")]
            self.assertEqual(len(reminders), 1)
        self.assert_drop("Actually, let's drop it.")
        self.assertEqual(self.store.task(action)["state"], "verified")
        self.assertEqual(self.store.task(pending_id), saved_pending)
        with self.store.read_db() as db:
            self.assertEqual(
                [dict(row) for row in db.execute("SELECT * FROM studio_reminders ORDER BY action_id")],
                reminders,
            )
            self.assertEqual(db.execute("SELECT COUNT(*) FROM schedules").fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM tasks").fetchone()[0], 2)
        self.assertEqual(len(self.model.calls), 2)


if __name__ == "__main__":
    unittest.main()
