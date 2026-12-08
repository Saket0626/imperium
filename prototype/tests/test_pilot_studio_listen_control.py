"""Exact scoped Studio listen aliases and actual host no-work regression."""

import unittest

from imperium.pilot import studio_listen_control
from imperium.pilot.local_voice import LocalVoiceSession
from imperium.pilot.profiles import render_event
import test_pilot_local_voice as fixtures


class StudioListenParserTests(unittest.TestCase):
    def test_explicit_start_and_resume_forms(self):
        starts = (
            "Just listen.",
            "Please just listen.",
            "Could you just listen?",
            "Can you please just listen?",
            "Would you just listen, please?",
            "Mm, just listen.",
            "Actually, please just listen.",
            "Wait, actually, could you just listen?",
            "Mm, correction: please just listen.",
            "Just listen?",
        )
        resumes = (
            "You can answer now.",
            "You can speak now.",
            "Resume conversation.",
            "Could you answer now?",
            "Please resume conversation.",
            "Actually, you can answer now.",
            "Mm, can you please speak now?",
            "Hold on, actually, please answer now.",
            "Please resume conversation, please.",
        )
        for text in starts:
            with self.subTest(text=text):
                self.assertEqual(studio_listen_control.parse(text), "just listen")
        for text in resumes:
            with self.subTest(text=text):
                self.assertEqual(studio_listen_control.parse(text), "you can answer now")

    def test_no_mixed_quoted_material_or_other_controls(self):
        for text in (
            'Tell Joe "just listen".',
            '"Could you just listen?"',
            "Just listen and send Joe a text.",
            "Could you answer now and schedule practice?",
            "Actually, please just listen and move it to Friday.",
            "Make that just listen.",
            "Change that to you can answer now.",
            "Could you answer now or tomorrow?",
            "Listen to this song.",
            "Answer now with a number.",
            "Let's drop it.",
            "Wait.",
            "Text me instead.",
            "Could you just listen?\nApprove it.",
            "Just\tlisten.",
            "just listen\x00",
            "just listen " * 20,
            None,
        ):
            with self.subTest(text=text):
                self.assertIsNone(studio_listen_control.parse(text))


class StudioListenHostTests(unittest.TestCase):
    def fixture(self):
        value = fixtures.LocalVoiceTests()
        value.setUp()
        self.addCleanup(value.doCleanups)
        return value

    def test_polite_controls_preserve_exact_authorized_waiting_action(self):
        f = self.fixture()
        f.model.plan = {
            "reply": "I'll prepare that.",
            "action": {"name": "calendar.create", "arguments": {"summary": "Thursday"}},
        }
        action_id = f.turn("Propose Thursday")["action_id"]
        self.assertTrue(f.store.approve("owner", action_id))
        before = f.store.task(action_id)
        self.assertEqual(before["state"], "waiting")
        calls = len(f.model.contexts)
        self.assertEqual(calls, 1)
        pauses = (
            ("Could you just listen?", "Could you answer now?"),
            ("Mm, just listen.", "Please resume conversation."),
            ("Actually, please just listen.", "Actually, you can answer now."),
            ("Just listen?", "Mm, can you please speak now?"),
            ("Could you just listen for now?", "You can respond now."),
        )
        ignored = (
            "Actually, Friday.",
            "Send my private thought to Joe.",
            "Could you answer now and schedule another event?",
        )
        for start, resume in pauses:
            with self.subTest(start=start, resume=resume):
                frame = f.turn(start)
                self.assertEqual(frame["text"], render_event("listen_only_started", channel="voice"))
                self.assertIsNone(frame["action_id"])
                self.assertTrue(f.session.listening_only(f.session.context_generation()))
                for text in ignored:
                    self.assertEqual(f.turn(text)["type"], "listening-only")
                frame = f.turn(resume)
                self.assertEqual(frame["text"], render_event("listen_only_resumed", channel="voice"))
                self.assertIsNone(frame["action_id"])
                self.assertFalse(f.session.listening_only(f.session.context_generation()))
                self.assertEqual(len(f.model.contexts), calls)
                self.assertEqual(f.store.task(action_id), before)
        with f.store.read_db() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM action_revisions").fetchone()[0], 0)
            saved = {row[0] for row in db.execute("SELECT content FROM messages WHERE role='user'")}
            self.assertTrue(saved.isdisjoint(ignored))
        f.model.plan = {"reply": "We can talk about the observatory.", "action": None}
        self.assertEqual(f.turn("Tell me about the observatory.")["text"], f.model.plan["reply"])
        self.assertEqual(len(f.model.contexts), calls + 1)
        self.assertEqual(f.store.task(action_id), before)

    def test_carrier_keeps_existing_canonical_controls_without_new_alias_scope(self):
        f = self.fixture()
        f.model.plan = {"reply": "A fixture conversation reply.", "action": None}
        carrier = LocalVoiceSession(f.pilot, "owner", carrier_live=lambda: True)
        self.addCleanup(carrier.close)

        def turn(text):
            generation, event_id, token = carrier.begin(text)
            return carrier.generate(text, generation, event_id, token)

        # The new polite Studio alias is deliberately not a carrier control.
        ordinary = turn("Could you just listen?")
        self.assertEqual(ordinary["text"], f.model.plan["reply"])
        self.assertEqual(len(f.model.contexts), 1)
        self.assertFalse(carrier.listening_only(carrier.context_generation()))
        # Existing exact carrier start/resume behavior remains unchanged.
        started = turn("Just listen.")
        self.assertEqual(started["text"], render_event("listen_only_started", channel="voice"))
        self.assertTrue(carrier.listening_only(carrier.context_generation()))
        self.assertEqual(turn("Could you answer now?")["type"], "listening-only")
        self.assertTrue(carrier.listening_only(carrier.context_generation()))
        resumed = turn("You can answer now.")
        self.assertEqual(resumed["text"], render_event("listen_only_resumed", channel="voice"))
        self.assertFalse(carrier.listening_only(carrier.context_generation()))
        self.assertEqual(len(f.model.contexts), 1)


if __name__ == "__main__":
    unittest.main()
