"""Actual authenticated WS/Store, scripted recognition; no native model/audio."""

import unittest
from unittest.mock import patch

from imperium.pilot.local_voice import LocalVoiceSession
from probe_post_drain_echo_review import REPLY, RESEARCH_PATCH_PRESENT, run_case


class Recognizer:
    text = REPLY

    def __init__(self, model):
        self.reset()

    def reset(self):
        self.frames = 0

    def feed(self, pcm):
        self.frames += 1
        return True, self.text if self.frames == 1 else ""

    def flush(self):
        return ""


@unittest.skipUnless(RESEARCH_PATCH_PRESENT, "rejected lab candidate requires isolated research patch")
class PostDrainEchoTransport(unittest.TestCase):
    def test_fresh_completed_exact_echo_is_review_only_even_with_auto(self):
        baseline = run_case(
            object(), bytes(3200), candidate=False, phase="fresh", recognizer_cls=Recognizer, paced=False
        )
        recovered = run_case(
            object(), bytes(3200), candidate=True, phase="fresh", recognizer_cls=Recognizer, paced=False
        )
        self.assertFalse(baseline["confirmed"])
        self.assertTrue(recovered["post_drain_review"] and recovered["manual_final"])
        self.assertEqual(recovered["transcript"], REPLY)
        self.assertEqual(recovered["original_state"], "played")
        self.assertEqual(recovered["original_heard"], len(REPLY))
        self.assertEqual(recovered["user_messages"], 1)
        self.assertEqual(recovered["tasks"], 0)

    def test_partial_early_and_old_overlap_keep_existing_echo_behavior(self):
        for phase in ("partial", "early", "old-overlap"):
            with self.subTest(phase=phase):
                row = run_case(
                    object(), bytes(3200), candidate=True, phase=phase, recognizer_cls=Recognizer, paced=False
                )
                self.assertFalse(row["confirmed"] or row["post_drain_review"] or row["manual_final"])

    def test_failed_full_ack_does_not_arm_recovery(self):
        original = LocalVoiceSession.acknowledge

        def fail(session, generation, heard, *, complete=False):
            if complete:
                session.history_persisted = False
                return False
            return original(session, generation, heard, complete=complete)

        with patch.object(LocalVoiceSession, "acknowledge", fail):
            row = run_case(
                object(), bytes(3200), candidate=True, phase="failed", recognizer_cls=Recognizer, paced=False
            )
        self.assertFalse(row["confirmed"] or row["post_drain_review"])
        self.assertEqual(row["original_heard"], 0)

    def test_silence_backchannel_and_normal_question_unchanged(self):
        for text, confirmed in (
            ("", False),
            ("mm hm", False),
            ("could you stay", True),
            ("actually Friday", True),
        ):
            with self.subTest(text=text), patch.object(Recognizer, "text", text):
                row = run_case(
                    object(),
                    bytes(3200),
                    candidate=True,
                    phase="fresh",
                    recognizer_cls=Recognizer,
                    paced=False,
                    automatic=False,
                )
                self.assertEqual(row["confirmed"], confirmed)
                self.assertFalse(row["post_drain_review"])
                self.assertEqual(row["manual_final"], confirmed)


if __name__ == "__main__":
    unittest.main()
