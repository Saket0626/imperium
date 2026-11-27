"""Check source-clock A/B measurement plumbing without rendering/model assets."""

import unittest

from imperium.pilot.voice_endpoint import EndpointPolicy
from probe_asr_endpoint_quality import RATE, Case, create_case, estimate, fast_stranding_preview, summarize


class EndpointProbeTests(unittest.TestCase):
    def test_same_gap_annotation_can_detect_partial_and_preserved_continuation(self):
        # Authored first part ends at 1 s, second begins at 2.45 s and ends
        # at 3.4 s. Decoder observations are already available on each tick.
        left, right, end = RATE, RATE * 245 // 100, RATE * 34 // 10
        observations = [
            (cursor, "what is that for" if cursor <= right else "what is that for the meeting tomorrow")
            for cursor in range(1600, RATE * 7, 1600)
        ]
        cautious = estimate(EndpointPolicy, observations, left, right, end)
        shortcut = estimate(fast_stranding_preview(EndpointPolicy), observations, left, right, end)
        self.assertFalse(cautious["false_cutoff"])
        self.assertGreater(cautious["latency_from_source_end_ms"], 0)
        self.assertTrue(shortcut["false_cutoff"])
        self.assertLess(shortcut["latency_from_source_end_ms"], 0)
        self.assertEqual(shortcut["observed_text"], "what is that for")

    def test_explicit_patience_equals_on_both_policies(self):
        left, right, end = RATE, RATE * 245 // 100, RATE * 34 // 10
        observations = [(cursor, "what is that for") for cursor in range(1600, RATE * 7, 1600)]
        choice = {"explicit": True, "patience_ms": 500}
        self.assertEqual(
            estimate(EndpointPolicy, observations, left, right, end, **choice),
            estimate(fast_stranding_preview(EndpointPolicy), observations, left, right, end, **choice),
        )

    def test_source_boundaries_and_variants_are_repeatable(self):
        voice = "synthetic-voice"
        case = Case("gap", "before", "after", 1450)
        parts = {(voice, "before"): b"\x01\x00" * RATE, (voice, "after"): b"\x01\x00" * RATE}
        pcm, left, right, end = create_case(parts, case, voice, "clean")
        self.assertEqual(left, RATE)
        self.assertEqual(right, RATE * 245 // 100)
        self.assertEqual(end, RATE * 345 // 100)
        self.assertEqual(len(pcm), 2 * (end + RATE * 4))
        self.assertEqual(pcm[left * 2 : right * 2], bytes((right - left) * 2))
        noisy = create_case(parts, case, voice, "noise")
        self.assertNotEqual(noisy[0], pcm)
        self.assertEqual(noisy, create_case(parts, case, voice, "noise"))
        self.assertEqual(noisy[1:], (left, right, end))

    def test_rescued_gap_requires_exact_stopped_suffix_not_just_a_later_cutoff(self):
        row = {
            "case": "long-if-gap",
            "voice": "synthetic",
            "variant": "clean",
            "gap_ms": 1450,
            "explicit_same": True,
            "baseline": {"false_cutoff": True, "finish_sample": 200, "stopped_transcript": "let me know if"},
            "current": {
                "false_cutoff": False,
                "finish_sample": 400,
                "stopped_transcript": "Let me know if Thursday works for Joe.",
            },
            "preview": {"false_cutoff": True, "finish_sample": 200, "stopped_transcript": "let me know if"},
        }
        result = summarize([row])["current_vs_baseline"]
        self.assertEqual(result["saved_exact_suffix"], 1)
        row["current"]["stopped_transcript"] = "Let me know if Friday works for Joe."
        result = summarize([row])["current_vs_baseline"]
        self.assertEqual(len(result["saved_continuations"]), 1)
        self.assertEqual(result["saved_exact_suffix"], 0)


if __name__ == "__main__":
    unittest.main()
