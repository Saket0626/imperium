"""Natural explicit slower speech remains a preference, not a work correction."""

import unittest

from imperium.pilot import revisions
from imperium.pilot.profiles import (
    parse_preference_command,
    validate_communication,
    voice_slow_request,
    voice_speed_request,
)
import test_pilot_revisions as existing_revision_fixture
import test_pilot_voice_gratitude_control as owner_fixture


class VoiceSlowerControlTests(unittest.TestCase):
    def test_closed_exact_voice_aliases_and_correction_boundaries(self):
        for text in (
            "talk slower",
            "please talk slower",
            "Speak slower, please.",
            "Could you speak more slowly?",
            "Can you please talk more slowly?",
            "Would you speak more slowly!",
        ):
            with self.subTest(text=text):
                self.assertTrue(voice_slow_request(text))
                self.assertEqual(revisions.control_text(text, channel="voice"), "talk slower")
                parsed = parse_preference_command(text, {}, channel="voice")
                self.assertEqual(parsed["preferences"]["communication"]["voice"]["speed"], 0.9)
                self.assertTrue(parsed["preferences"]["communication"]["voice"]["speed_explicit"])
                self.assertFalse(parsed["external_work_authority"])
        for text in (
            "Actually, could you speak more slowly?",
            "Mm, actually, please talk slower.",
            "Wait, actually speak slower, please.",
        ):
            with self.subTest(text=text):
                self.assertEqual(revisions.control_text(text, channel="voice"), "talk slower")
                self.assertFalse(revisions.spoken_correction(text))
                self.assertEqual(revisions.control_text(text, channel="sms"), text)
        for text in (
            'What does "talk slower" mean?',
            "Could you speak more slowly and change the event?",
            "Please talk slower about the appointment.",
            "Slow down.",
            "Actually, Friday at 2 PM.",
            'Actually, write "please talk slower" in the message.',
        ):
            with self.subTest(text=text):
                self.assertFalse(voice_slow_request(text))
                self.assertEqual(revisions.control_text(text, channel="voice"), text)
                self.assertIsNone(parse_preference_command(text, {}, channel="voice"))
        self.assertTrue(revisions.spoken_correction("Actually, Friday at 2 PM."))
        self.assertTrue(revisions.spoken_correction("Actually, speak slower and change it to Friday."))
        self.assertIsNone(parse_preference_command("please talk slower", {}, channel="sms"))
        self.assertIsNotNone(parse_preference_command("talk slower", {}, channel="sms"))

    def test_faster_and_normal_are_closed_whole_turn_controls(self):
        for text, command, expected in (
            ("Talk faster.", "talk faster", 1.1),
            ("Could you talk a little faster?", "talk faster", 1.1),
            ("Would you speak more quickly, please?", "talk faster", 1.1),
            ("Speak at normal speed again.", "normal speaking speed", 1.0),
            ("Could you speak normally again?", "normal speaking speed", 1.0),
            ("Talk at your usual speed, please.", "normal speaking speed", 1.0),
        ):
            with self.subTest(text=text):
                self.assertEqual(voice_speed_request(text), command)
                self.assertEqual(revisions.control_text(text, channel="voice"), command)
                parsed = parse_preference_command(text, {}, channel="voice")
                self.assertEqual(parsed["preferences"]["communication"]["voice"]["speed"], expected)
                self.assertFalse(parsed["external_work_authority"])
                correction = "Actually, " + text
                self.assertFalse(revisions.spoken_correction(correction))
                self.assertEqual(revisions.control_text(correction, channel="voice"), command)
        for text in (
            'What does "talk faster" mean?',
            "Talk faster and change the appointment to Friday.",
            'Actually, write "talk faster" in the message.',
            "Speak normally again about the meeting.",
            "Friday at 2 PM.",
        ):
            self.assertIsNone(voice_speed_request(text))
            self.assertIsNone(parse_preference_command(text, {}, channel="voice"))
        self.assertTrue(revisions.spoken_correction("Actually, talk faster and move it to Friday."))
        self.assertIsNone(parse_preference_command("could you talk faster?", {}, channel="sms"))
        for current, text, expected in (
            (1.97, "talk faster", 2.0),
            (0.53, "talk slower", 0.5),
            (1.8, "normal speaking speed", 1.0),
        ):
            preferences = {"communication": {"voice": {"speed": current}, "wording_profile": "butler"}}
            result = parse_preference_command(text, preferences, channel="voice")
            self.assertEqual(result["preferences"]["communication"]["voice"]["speed"], expected)
            self.assertEqual(result["preferences"]["communication"]["wording_profile"], "butler")

    def test_speed_acknowledgment_preserves_profile_and_exact_saved_value(self):
        replies = set()
        for profile in ("butler", "robotic", "friend"):
            result = parse_preference_command(
                "Could you talk a little faster?",
                {"communication": {"wording_profile": profile}},
                channel="voice",
            )
            self.assertEqual(result["preferences"]["communication"]["wording_profile"], profile)
            self.assertEqual(result["preferences"]["communication"]["voice"]["speed"], 1.1)
            self.assertIn("1.1 times normal", result["reply"])
            self.assertIn("support", result["reply"])
            replies.add(result["reply"])
        self.assertEqual(len(replies), 3)

    def test_pending_calendar_proposal_no_hold_cancellation_or_new_model(self):
        fixture = existing_revision_fixture.RevisionTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        action = fixture.proposal()
        before = fixture.store.task(action)
        self.assertEqual(before["state"], "proposed")
        calls = len(fixture.model.contexts)
        with fixture.store.read_db() as db:
            revisions_before = db.execute("SELECT COUNT(*) FROM action_revisions").fetchone()[0]
        for text, expected in (
            ("Actually, could you speak more slowly?", 0.9),
            ("Mm, actually, please talk slower.", 0.8),
            ("Speak slower, please.", 0.7),
            ("Actually, could you talk a little faster?", 0.8),
            ("Mm, actually, speak normally again.", 1.0),
            ("Could you speak more quickly?", 1.1),
        ):
            reply = fixture.turn(text)
            self.assertIsNone(reply["action_id"])
            self.assertEqual(reply["voice"]["speed"], expected)
            self.assertIn(f"{expected:g}", reply["text"])
            self.assertEqual(fixture.store.task(action), before)
            with fixture.store.read_db() as db:
                self.assertFalse(revisions.held(db, action))
                self.assertEqual(
                    db.execute("SELECT COUNT(*) FROM action_revisions").fetchone()[0], revisions_before
                )
                self.assertEqual(
                    db.execute(
                        "SELECT content FROM messages WHERE role='user' ORDER BY id DESC LIMIT 1"
                    ).fetchone()[0],
                    text,
                )
        self.assertEqual(len(fixture.model.contexts), calls)
        self.assertFalse(fixture.calendar.writes)

    def test_actual_normal_and_offline_speed_saved_and_mixed_request_not_rewritten(self):
        for offline in (False, True):
            with (
                self.subTest(offline=offline),
                owner_fixture.session_fixture(offline=offline, profile="butler") as (
                    session,
                    store,
                    reasoner,
                ),
            ):
                for text, expected in (
                    ("Could you please speak more slowly?", 0.9),
                    ("Actually, talk more slowly.", 0.8),
                    ("Could you talk a little faster?", 0.9),
                    ("Actually, speak at your normal speed again.", 1.0),
                ):
                    generation, event_id, token = session.begin(text)
                    reply = session.generate(text, generation, event_id, token)
                    self.assertEqual(reply["voice"]["speed"], expected)
                    self.assertTrue(reply["voice"]["speed_explicit"])
                    self.assertIsNone(reply["action_id"])
                    saved = validate_communication(store.account("owner")["preferences"]["communication"])
                    self.assertEqual(saved["voice"]["speed"], expected)
                    self.assertTrue(saved["voice"]["speed_explicit"])
                    self.assertEqual(saved["wording_profile"], "butler")
                    self.assertTrue(
                        session.acknowledge(reply["generation"], len(reply["text"]), complete=True)
                    )
                self.assertEqual(reasoner.calls, [])
                mixed = "Could you speak more slowly and tell me about stars?"
                generation, event_id, token = session.begin(mixed)
                reply = session.generate(mixed, generation, event_id, token)
                self.assertEqual(reasoner.calls[-1][-1]["content"], mixed)
                self.assertEqual(reply["voice"]["speed"], 1.0)
                self.assertIsNone(reply["action_id"])


if __name__ == "__main__":
    unittest.main()
