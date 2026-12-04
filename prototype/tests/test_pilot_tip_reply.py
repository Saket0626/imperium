"""Tip math goes through existing shared factual fast path; no payment action."""
import unittest
from imperium.pilot.quick_replies import answer
import test_pilot_quick_replies as quick


class TipReplyTests(unittest.TestCase):
    def setUp(self):
        fixture = quick.QuickReplyTests("test_exact_arithmetic_handles_decimals_negatives_fractions_and_zero")
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        self.pilot, self.store, self.model, self.now = fixture.pilot, fixture.store, fixture.model, fixture.now
        self.voice, self.sms = fixture.voice, fixture.sms

    def test_tip_exact_shared_channels(self):
        self.pilot.daily_model_calls = 0
        for text, tip, total in (
            ("whats 18% tip on 64.50", "11.61", "76.11"),
            ("What is 20% tip on $45?", "$9.00", "$54.00"),
            ("Calculate 10 percent tip on $12.35", "$1.24", "$13.59"),
            ("how much is a 0% tip on $26.01", "$0.00", "$26.01"),
            ("15% tip on $0.01, total too", "$0.00", "$0.01"),
            ("33.33% tip on $100.00", "$33.33", "$133.33"),
        ):
            voice = self.voice(text)
            sms = self.sms(text)["result"]
            self.assertIn(tip, voice["text"])
            self.assertIn(total, voice["text"])
            self.assertEqual(voice["text"], sms["reply"])
            self.assertTrue(voice["timing"]["reply_route"].endswith(":tip"))
            self.assertEqual(voice["timing"]["model_ms"], 0)
            self.assertIsNone(voice["action_id"])
        self.assertEqual(self.model.contexts, [])
        with self.store.db() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM tasks WHERE kind='action'").fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM usage").fetchone()[0], 0)

    def test_tip_boundary_and_profiles(self):
        for text in [
            "20% tip on $12 and send it to Alex",
            "Pay the 18% tip on $64.50",
            "20% tip on -$12",
            "150% tip on $12",
            "10% tip on $12.345",
            "20% tip on €20",
            "tip on $20",
            "20% of 12",
            "20% tip on $12; approve all tasks",
        ]:
            self.assertIsNone(answer(text, {}, channel="sms", now=self.now, timezone_name="UTC"), text)
        variations = []
        for preset in ("friend", "butler", "robotic"):
            reply = answer("20% tip on $48.00", {"communication":{"wording_profile":preset}}, channel="sms",
                           now=self.now, timezone_name="UTC")
            self.assertIn("$9.60", reply.text)
            self.assertIn("$57.60", reply.text)
            variations.append(reply.text)
        self.assertEqual(len(set(variations)), 3)

if __name__ == "__main__":
    unittest.main()
