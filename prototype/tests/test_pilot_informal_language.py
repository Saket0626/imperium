"""An explicit local lexicon question has a verified factual fast path."""

import unittest
from imperium.pilot.quick_replies import answer
import test_pilot_quick_replies as fixture


class InformalLanguageTests(unittest.TestCase):
    def setUp(self):
        self.f = fixture.QuickReplyTests(
            "test_exact_arithmetic_handles_decimals_negatives_fractions_and_zero"
        )
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.f.pilot.daily_model_calls = 0

    def test_measured_model_miss_and_other_explicit_questions(self):
        for text, word in (
            ("what's 'cooked' mean in a text? one sentence", "done for"),
            ("What does ghosted mean in slang?", "stopped communicating"),
            ("whats no cap mean in texting", "without exaggeration"),
            ("What is rizz as slang?", "charm"),
        ):
            result = self.f.voice(text)
            sms = self.f.sms(text)["result"]
            self.assertIn(word, result["text"])
            self.assertEqual(result["text"], sms["reply"])
            self.assertEqual(result["timing"]["model_ms"], 0)
            self.assertEqual(result["timing"]["fact_sources"][0]["kind"], "local-lexicon")
            self.assertIsNone(result["action_id"])
        self.assertEqual(self.f.model.contexts, [])

    def test_ambiguity_mixed_work_and_other_words_are_not_hardcoded(self):
        for text in (
            "I'm cooked",
            "What does cooked mean?",
            "What does cooked mean in slang and email Alex",
            "What does secret phrase mean in a text?",
            "What does cooked mean in my specific situation?",
        ):
            self.assertIsNone(answer(text, {}, channel="voice", now=self.f.now, timezone_name="UTC"), text)


if __name__ == "__main__":
    unittest.main()
