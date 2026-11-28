"""Explicit quiet/ending controls, never a model or external-work action."""

import unittest

from imperium.pilot.local_voice import LocalVoiceSession
from imperium.pilot.profiles import is_ending
import test_pilot_presence as presence_fixture
import test_pilot_profile_threads as profile_fixture


EXACT = "I'm going to sit quietly now. I'd prefer not to talk any more."


class ExplicitEndingTests(unittest.TestCase):
    def test_closed_literal_endings_not_discussion_or_quoted_intent(self):
        for text in (
            EXACT,
            "I’d prefer not to talk anymore.",
            "I don't want to talk right now.",
            "Let's stop talking, thanks.",
            "I am going to rest for a while. I would prefer not to talk right now.",
            "Good night.",
        ):
            self.assertTrue(is_ending(text), text)
        for text in (
            "I don't want to talk about the meeting.",
            "What if I don't want to talk right now?",
            "Translate ‘I'd prefer not to talk anymore.’",
            "I'd prefer not to talk any more until you email Sam.",
            "I am going to rest for a while. Can you send my email first?",
            "Give me a second",  # a distinct reversible hold command
            "Wait",  # not external cancellation
        ):
            self.assertFalse(is_ending(text), text)

    def test_normal_sms_and_voice_end_without_reasoning_or_work(self):
        fixture = profile_fixture.ProfileThreadTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        calls, effects = len(fixture.calls), list(fixture.effects)
        fixture.say(EXACT)
        self.assertEqual(len(fixture.calls), calls)
        self.assertNotIn("?", fixture.sent[-1])
        self.assertEqual(fixture.effects, effects)
        session = LocalVoiceSession(fixture.pilot, "owner")
        self.addCleanup(session.close)
        reply = session.generate(EXACT, *session.begin(EXACT))
        self.assertIsNone(reply["action_id"])
        self.assertNotIn("?", reply["text"])
        self.assertEqual(len(fixture.calls), calls)
        self.assertEqual(fixture.effects, effects)

    def test_private_company_ending_respects_quiet_without_exit_or_work(self):
        fixture = presence_fixture.PresenceTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        fixture.sms("Company on habitat")
        count = len(fixture.model.contexts)
        work = fixture.actions()
        answer = fixture.sms(EXACT)
        self.assertIn("space", answer["result"]["reply"])
        self.assertNotIn("?", answer["result"]["reply"])
        self.assertEqual(len(fixture.model.contexts), count)
        self.assertEqual(fixture.actions(), work)
        session = LocalVoiceSession(fixture.pilot, "owner")
        self.addCleanup(session.close)
        reply = session.generate(EXACT, *session.begin(EXACT))
        self.assertTrue(reply["company"]["active"])
        self.assertIn("space", reply["text"])
        self.assertIsNone(reply["action_id"])
        self.assertEqual(len(fixture.model.contexts), count)
        self.assertEqual(fixture.actions(), work)


if __name__ == "__main__":
    unittest.main()
