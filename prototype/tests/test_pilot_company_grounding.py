"""Explicit Company recall claims are sourced, not invented."""

import unittest

from imperium.pilot.company_grounding import unsupported_memory
from imperium.pilot.local_voice import LocalVoiceSession
from imperium.pilot.reply_guard import present
import test_pilot_offline_owner as offline_fixture
import test_pilot_presence as presence_fixture


DISCLOSURE = "I miss Sunday dinners at home."
# Exact raw baseline failure captured in the immutable native reflection report.
INVENTED = (
    "I remember those Sunday dinners—warm table, family around, the smell of food. "
    "Sounds like a good one to look forward to again."
)
RECALL = "I remember you saying you miss your sister."
SISTER = "I miss my sister."


class CompanyGroundingTests(unittest.TestCase):
    def test_only_explicit_memory_claim_blocked_no_canned_reflection(self):
        for profile in ("butler", "robotic", "friend"):
            for channel in ("sms", "voice"):
                prefs = {"communication": {"wording_profile": profile}}
                guarded = present(INVENTED, prefs, channel=channel, user_text=DISCLOSURE, company=True)
                self.assertEqual(guarded.reason, "company-unsubstantiated-memory")
                self.assertNotIn("warm table", guarded.text)
                self.assertNotIn("?", guarded.text)
                self.assertEqual(guarded.evidence["decision"], "withheld")
                raw = "You miss Sunday dinners at home. We can sit quietly or talk about them."
                plain = present(raw, prefs, channel=channel, user_text=DISCLOSURE, company=True)
                self.assertEqual(plain.text, raw)
                self.assertIsNone(plain.reason)
        for raw in (
            "I recall our dinners together.",
            "We remember when we visited your family.",
            "I still remember the smell of the food.",
            "I remember you saying the dinners were delicious.",
            "I remember you said you miss Sunday dinners at home.",
        ):
            self.assertTrue(
                unsupported_memory(raw, DISCLOSURE, history=[{"role": "user", "content": DISCLOSURE}])
            )
        for raw in (
            "Those dinners sound familiar to you.",
            "You said you miss home.",
            "I don't remember that.",
            "I do not recall that.",
            "I remember to check the time before a meeting.",
        ):
            self.assertFalse(unsupported_memory(raw, DISCLOSURE))
        self.assertEqual(present(INVENTED, {}, channel="voice", user_text=DISCLOSURE).text, INVENTED)
        for user, reply in (
            ("Write a short fictional scene.", 'The traveler said, "I remember the old garden."'),
            ("Write a poem.", "The character says, 'I remember the old garden.'"),
            ("Explain that phrase.", 'The phrase "I remember" is about memory.'),
        ):
            self.assertIsNone(present(reply, {}, channel="voice", user_text=user, company=True).reason)

    def test_exact_prior_owner_clause_and_proven_fact_can_support_attributed_recall(self):
        current = "What do you recall about me?"
        history = [
            {"role": "user", "content": SISTER},
            {"role": "assistant", "content": "Normal chat."},
            {"role": "user", "content": current},
        ]
        self.assertFalse(unsupported_memory(RECALL, current, history=history))
        self.assertFalse(
            unsupported_memory('I recall you saying: "I miss my sister."', current, history=history)
        )
        self.assertFalse(
            unsupported_memory(
                'I recall you saying: "I miss my sister." We can sit quietly.', current, history=history
            )
        )
        self.assertTrue(
            unsupported_memory("I remember you saying I miss my sister.", current, history=history)
        )

        for bad in (
            "I remember you saying you miss your brother.",
            "I remember you saying you miss your sister and want to call tomorrow.",
            "I remember you saying you miss your sister—she is on holiday.",
            "I remember our visit together.",
            "I remember you saying you miss your sister. I remember those dinners.",
        ):
            self.assertTrue(unsupported_memory(bad, current, history=history), bad)
        self.assertTrue(
            unsupported_memory(
                RECALL,
                current,
                history=[{"role": "assistant", "content": SISTER}, {"role": "user", "content": current}],
            )
        )
        self.assertTrue(unsupported_memory(RECALL, SISTER, history=[{"role": "user", "content": SISTER}]))
        fact = {
            "content": SISTER,
            "name": "home",
            "source": "private-owner-event",
            "updated": 10,
            "owner_command": 1,
        }
        self.assertFalse(unsupported_memory(RECALL, current, facts=[fact]))
        self.assertTrue(
            unsupported_memory(
                RECALL, current, facts=[{key: value for key, value in fact.items() if key != "owner_command"}]
            )
        )
        self.assertTrue(unsupported_memory(RECALL, current, history=history[:-1]))
        # The old explicit Remember command is not itself a source after forgetting.
        self.assertTrue(
            unsupported_memory(
                RECALL,
                current,
                history=[
                    {"role": "user", "content": "Remember home: " + SISTER},
                    {"role": "user", "content": current},
                ],
            )
        )

    def test_actual_private_sms_voice_facts_forget_and_scope(self):
        f = presence_fixture.PresenceTests()
        f.setUp()
        self.addCleanup(f.doCleanups)
        f.sms(SISTER)  # normal context only
        f.sms("Company on habitat")
        f.model.plan = {"action": None, "reply": RECALL}
        result = f.sms("What do you remember?")
        self.assertNotIn(RECALL, result["result"]["reply"])
        self.assertFalse(any(SISTER in row["content"] for row in f.model.contexts[-1]["history"]))
        # A current owner disclosure does not supply prior evidence.
        result = f.sms(SISTER)
        self.assertNotIn(RECALL, result["result"]["reply"])
        # On a later turn, genuine earlier owner words are a source.
        result = f.sms("What do you remember?")
        self.assertEqual(result["result"]["reply"], RECALL)
        f.sms("Remember home: " + SISTER)
        f.sms("Company recall facts")
        result = f.sms("What do you remember?")
        self.assertEqual(result["result"]["reply"], RECALL)
        self.assertTrue(
            any(
                row.get("owner_command") == 1 and row.get("content") == SISTER
                for row in f.model.contexts[-1]["memories"]
            )
        )
        f.sms("Company recall off")
        result = f.sms("What do you remember?")
        self.assertNotIn(RECALL, result["result"]["reply"])
        f.sms("Company recall facts")
        f.sms("Forget home")
        result = f.sms("What do you remember?")
        self.assertNotIn(RECALL, result["result"]["reply"])
        voice = LocalVoiceSession(f.pilot, "owner")
        self.addCleanup(voice.close)
        f.model.plan = {"action": None, "reply": INVENTED}
        answer = voice.generate(DISCLOSURE, *voice.begin(DISCLOSURE))
        self.assertIsNone(answer["action_id"])
        self.assertNotIn("warm table", answer["text"])
        self.assertEqual(answer["timing"]["model_guard"]["reason"], "company-unsubstantiated-memory")
        self.assertTrue(voice.acknowledge(answer["generation"], len(answer["text"]), complete=True))
        self.assertFalse(f.actions())
        self.assertFalse(f.mailbox.send_attempts)

    def test_actual_offline_owner_same_guard_and_scope(self):
        f = offline_fixture.OfflineOwnerTests()
        f.setUp()
        self.addCleanup(f.doCleanups)
        f.build_offline()
        f.turn(SISTER)
        f.turn("Company on habitat")
        f.model.plan = {"action": None, "reply": RECALL}
        answer = f.turn("What do you remember?")
        self.assertNotIn(RECALL, answer["text"])
        self.assertEqual(answer["timing"]["model_guard"]["reason"], "company-unsubstantiated-memory")
        answer = f.turn(SISTER)
        self.assertNotIn(RECALL, answer["text"])
        self.assertEqual(f.turn("What do you remember?")["text"], RECALL)
        f.turn("Remember home: " + SISTER)
        f.turn("Company recall facts")
        self.assertEqual(f.turn("What do you remember?")["text"], RECALL)
        f.turn("Company recall off")
        self.assertNotIn(RECALL, f.turn("What do you remember?")["text"])
        f.turn("Company recall facts")
        f.turn("Forget home")
        self.assertNotIn(RECALL, f.turn("What do you remember?")["text"])
        f.model.plan = {"action": None, "reply": INVENTED}
        answer = f.turn(DISCLOSURE)
        self.assertEqual(answer["timing"]["model_guard"]["reason"], "company-unsubstantiated-memory")
        self.assertIsNone(answer["action_id"])


if __name__ == "__main__":
    unittest.main()
