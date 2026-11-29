"""Polite whole-turn speech pauses do not hold, cancel or revise work."""

import unittest

from imperium.pilot import revisions
from imperium.pilot.profiles import render_event
import test_pilot_revisions as existing_revision_fixture
import test_pilot_voice_gratitude_control as owner_fixture


class VoicePauseControlTests(unittest.TestCase):
    def test_closed_voice_only_pause_and_correction_grammar(self):
        for text in (
            "Please give me a second.",
            "Could you give me a second?",
            "Can you please give me a moment?",
            "Give me a moment, please.",
            "Hold on, please.",
            "Please hold on.",
            "One second, please.",
            "Actually, could you give me a second?",
            "Mm, actually, please give me a moment.",
            "Wait, actually hold on, please.",
        ):
            with self.subTest(text=text):
                self.assertEqual(revisions.control_text(text, channel="voice"), "give me a second")
                self.assertFalse(revisions.spoken_correction(text))
                self.assertEqual(revisions.control_text(text, channel="sms"), text)
        self.assertEqual(revisions.control_text("hold on", channel="voice"), "hold on")
        self.assertEqual(
            revisions.control_text("Actually, give me a second.", channel="voice"), "give me a second."
        )
        for text in (
            "Please hold on to the rail.",
            "Could you give me a second copy?",
            "Give me a second to explain.",
            'What does "hold on, please" mean?',
            "Actually, give me a second and move the event to Friday.",
            "Please text Joe instead.",
            "Could we drop it?",
            "Actually, Friday at 2 PM.",
        ):
            with self.subTest(text=text):
                self.assertEqual(revisions.control_text(text, channel="voice"), text)
        self.assertTrue(revisions.spoken_correction("Actually, give me a second and move it to Friday."))
        self.assertTrue(revisions.spoken_correction("Actually, Friday at 2 PM."))
        # The newly admitted explicit owner handoff remains a distinct
        # control, not a request to pause conversation.
        self.assertEqual(
            revisions.control_text("Please text me instead.", channel="voice"), "text me instead"
        )

    def test_pending_calendar_review_remains_exact_and_unheld(self):
        fixture = existing_revision_fixture.RevisionTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        action = fixture.proposal()
        before = fixture.store.task(action)
        self.assertEqual(before["state"], "proposed")
        calls = len(fixture.model.contexts)
        with fixture.store.read_db() as db:
            count = db.execute("SELECT COUNT(*) FROM action_revisions").fetchone()[0]
        for text in (
            "Actually, could you give me a second?",
            "Mm, actually, please give me a moment.",
            "Hold on, please.",
        ):
            result = fixture.turn(text)
            self.assertEqual(result["text"], "I'll wait.")
            self.assertIsNone(result["action_id"])
            self.assertEqual(fixture.store.task(action), before)
            self.assertTrue(result["timing"]["suppress_work_progress"])
            with fixture.store.read_db() as db:
                self.assertFalse(revisions.held(db, action))
                self.assertEqual(db.execute("SELECT COUNT(*) FROM action_revisions").fetchone()[0], count)
                self.assertEqual(
                    db.execute(
                        "SELECT content FROM messages WHERE role='user' ORDER BY id DESC LIMIT 1"
                    ).fetchone()[0],
                    text,
                )
        self.assertEqual(len(fixture.model.contexts), calls)
        self.assertFalse(fixture.calendar.writes)

    def test_actual_online_and_offline_pause_never_uses_model_or_changes_speed(self):
        for offline in (False, True):
            with (
                self.subTest(offline=offline),
                owner_fixture.session_fixture(offline=offline, profile="butler") as (
                    session,
                    store,
                    reasoner,
                ),
            ):
                for text in ("Could you give me a moment?", "Actually, please hold on."):
                    generation, event_id, token = session.begin(text)
                    reply = session.generate(text, generation, event_id, token)
                    expected = (
                        render_event(
                            "pause", preferences=store.account("owner")["preferences"], channel="voice"
                        )
                        if offline
                        else "I'll wait."
                    )
                    self.assertEqual(reply["text"], expected)
                    self.assertIsNone(reply["action_id"])
                    self.assertTrue(reply["timing"]["suppress_work_progress"])
                    self.assertEqual(reply["voice"]["speed"], 1.0)
                    self.assertTrue(
                        session.acknowledge(reply["generation"], len(reply["text"]), complete=True)
                    )
                self.assertEqual(reasoner.calls, [])
                mixed = "Give me a second to explain what happened."
                generation, event_id, token = session.begin(mixed)
                result = session.generate(mixed, generation, event_id, token)
                self.assertEqual(reasoner.calls[-1][-1]["content"], mixed)
                self.assertFalse(result["timing"].get("suppress_work_progress", False))
                self.assertIsNone(result["action_id"])


if __name__ == "__main__":
    unittest.main()
