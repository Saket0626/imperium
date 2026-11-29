"""Exact whole-turn gratitude closes voice without new model/work claims."""

from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from imperium.pilot.local_voice import LocalVoiceSession
from imperium.pilot.store import Store, utc
from imperium.pilot.studio_owner import build_owner_pilot


class FixtureReasoner:
    def __init__(self):
        self.calls = []
        self.plan = {"reply": "Here is the ordinary explanation.", "action": None}

    def respond(self, **context):
        self.calls.append(context["history"])
        return self.plan, {"total_tokens": 8}


@contextmanager
def session_fixture(*, offline, profile):
    with TemporaryDirectory(prefix="vance-gratitude-") as folder:
        store = Store(Path(folder) / "pilot.sqlite3")
        store.register("owner", "+13125550101", "+13125550102", "AC" + "1" * 32, "America/Chicago")
        store.set_provisioned("owner", verified=True)
        with store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
        store.set_preferences("owner", {"communication": {"wording_profile": profile}})
        reasoner = FixtureReasoner()
        pilot = build_owner_pilot(
            {"state_directory": folder},
            store,
            reasoner,
            "owner",
            allow_local_only=True,
            offline=offline,
            daily_model_calls=20,
        )
        session = LocalVoiceSession(pilot, "owner")
        session.local_review_enabled = True
        session.local_reminders_enabled = True
        try:
            with patch("requests.Session.send", side_effect=AssertionError("outside provider")) as http:
                yield session, store, reasoner
                assert not http.called
        finally:
            session.close()
            pilot.close()


class VoiceGratitudeControlTests(unittest.TestCase):
    def turn(self, session, text, *, heard=True):
        generation, event_id, token = session.begin(text)
        reply = session.generate(text, generation, event_id, token)
        if heard:
            self.assertTrue(session.acknowledge(reply["generation"], len(reply["text"]), complete=True))
        return reply, event_id

    def test_exact_gratitude_preserves_three_profiles_in_connected_and_offline_voice(self):
        for offline in (False, True):
            for profile, expected in (
                ("butler", "Of course."),
                ("robotic", "Understood."),
                ("friend", "All right."),
            ):
                with (
                    self.subTest(offline=offline, profile=profile),
                    session_fixture(offline=offline, profile=profile) as (session, store, model),
                ):
                    for text in ("Thanks.", "Thank you!", "Goodbye."):
                        reply, event_id = self.turn(session, text)
                        self.assertEqual(reply["text"], expected)
                        self.assertIsNone(reply["action_id"])
                        self.assertEqual(reply["timing"]["model_ms"], 0.0)
                        self.assertTrue(reply["timing"]["suppress_work_progress"])
                        self.assertNotIn("?", reply["text"])
                        with store.read_db() as db:
                            self.assertEqual(
                                db.execute(
                                    "SELECT content FROM messages WHERE event_id=? AND role='user'",
                                    (event_id,),
                                ).fetchone()[0],
                                text,
                            )
                    self.assertEqual(model.calls, [])
                    with store.read_db() as db:
                        self.assertEqual(db.execute("SELECT COUNT(*) FROM tasks").fetchone()[0], 0)
                        self.assertEqual(db.execute("SELECT COUNT(*) FROM schedules").fetchone()[0], 0)

    def test_mixed_and_quoted_gratitude_remain_ordinary_model_intake(self):
        for offline in (False, True):
            with (
                self.subTest(offline=offline),
                session_fixture(offline=offline, profile="friend") as (session, _store, model),
            ):
                for text in ("Thanks, tell me about a telescope.", 'Explain what "thank you" means.'):
                    reply, _ = self.turn(session, text)
                    self.assertEqual(reply["text"], "Here is the ordinary explanation.")
                    self.assertFalse(reply["timing"].get("suppress_work_progress", False))
                    self.assertEqual(model.calls[-1][-1]["content"], text)
                self.assertEqual(len(model.calls), 2)

    def test_gratitude_does_not_cancel_or_approve_pending_local_reminder(self):
        with session_fixture(offline=True, profile="friend") as (session, store, model):
            model.plan = {
                "reply": "",
                "action": {
                    "name": "reminder.create",
                    "arguments": {"at": utc(store.clock() + 900), "text": "Review notes"},
                },
            }
            pending, _ = self.turn(session, "Remind me in five minutes to review notes.", heard=False)
            action = pending["action_id"]
            self.assertIsNotNone(action)
            before = store.task(action)
            self.assertNotEqual(before["state"], "verified")
            reply, _ = self.turn(session, "Thank you.")
            self.assertEqual(reply["text"], "All right.")
            self.assertIsNone(reply["action_id"])
            self.assertTrue(reply["timing"]["suppress_work_progress"])
            self.assertEqual(store.task(action), before)
            self.assertEqual(len(model.calls), 1)
            with store.read_db() as db:
                self.assertEqual(db.execute("SELECT COUNT(*) FROM tasks").fetchone()[0], 1)
                self.assertEqual(db.execute("SELECT COUNT(*) FROM schedules").fetchone()[0], 0)


if __name__ == "__main__":
    unittest.main()
