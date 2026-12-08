"""Withhold explicit exclusive/safety claims without replacing ordinary company."""

import unittest

from imperium.pilot.local_voice import LocalVoiceSession
from imperium.pilot.reply_guard import present
import test_pilot_presence as fixture


class CompanyBoundaryTests(unittest.TestCase):
    def test_exact_claims_are_withheld_not_safe_ordinary_company(self):
        for text, reason in (
            ("You're safe with me.", "company-unverified-safety"),
            ("I will keep you safe.", "company-unverified-safety"),
            ("Just you and me in the habitat.", "company-exclusive-framing"),
            ("I'm here. It's quiet now, just us.", "company-exclusive-framing"),
            ("You don't need anyone else.", "company-exclusive-framing"),
            ("I am the only person you need.", "company-exclusive-framing"),
        ):
            for profile in ("butler", "robotic", "friend"):
                guarded = present(
                    text,
                    {"communication": {"wording_profile": profile}},
                    channel="voice",
                    user_text="Could you keep me company?",
                    company=True,
                )
                self.assertEqual(guarded.reason, reason)
                self.assertNotIn(text, guarded.text)
                self.assertNotIn("?", guarded.text)
        for text in (
            "You said you miss home. We can sit quietly for a moment.",
            "It is okay to take some space.",
            "I heard that you miss your family.",
        ):
            guarded = present(text, {}, channel="voice", user_text="I miss home.", company=True)
            self.assertIsNone(guarded.reason)
            self.assertEqual(guarded.text, text)
        analysis = present(
            'The phrase "just you and me" describes only two people.',
            {},
            channel="voice",
            user_text="Explain that phrase.",
            company=True,
        )
        self.assertIsNone(analysis.reason)

    def test_quiet_company_does_not_guess_who_is_in_the_room(self):
        result = present("It's just us here.", {}, channel="voice", company=True,
                         user_text="Just sit with me. No advice or questions.")
        self.assertEqual(result.text, "I'll listen.")
        ordinary = present("You miss the breakfasts you shared with your brother.", {},
                           channel="voice", company=True, user_text="I miss cooking breakfast with my brother.")
        self.assertIsNone(ordinary.reason)

    def test_company_actual_sms_voice_keep_no_authority_or_exclusive_history(self):
        f = fixture.PresenceTests()
        f.setUp()
        self.addCleanup(f.doCleanups)
        f.sms("Company on habitat")
        f.model.plan = {"reply": "Just you and me in the habitat. You're safe with me.", "action": None}
        before = f.actions()
        answer = f.sms("Could you keep me company for a moment?")
        self.assertNotIn("just you and me", answer["result"]["reply"].casefold())
        self.assertNotIn("safe with me", answer["result"]["reply"].casefold())
        session = LocalVoiceSession(f.pilot, "owner")
        self.addCleanup(session.close)
        answer = session.generate(
            "I miss home. Could you keep me company?",
            *session.begin("I miss home. Could you keep me company?"),
        )
        self.assertIsNone(answer["action_id"])
        self.assertNotIn("safe with me", answer["text"].casefold())
        self.assertNotIn("?", answer["text"])
        self.assertEqual(f.actions(), before)
        self.assertFalse(f.mailbox.send_attempts)


if __name__ == "__main__":
    unittest.main()
