"""Checks for matched synthetic ASR scoring, not fake recognition success."""

import unittest

import benchmark_asr_quality as bench


class AsrQualityGradingTests(unittest.TestCase):
    def test_critical_clock_grade_preserves_period_and_recognizes_digits(self):
        clock = next(case for case in bench.CASES if case.name == "clock")
        self.assertTrue(bench.grade(clock, "Meet Joe on Thursday at 2:30 p.m.")["critical_pass"])
        self.assertTrue(bench.grade(clock, "Meet Joe on Thursday at 2.30pm")["critical_pass"])
        self.assertTrue(bench.grade(clock, "Meet Joe on Thursday at 2 30pm")["critical_pass"])
        self.assertFalse(bench.grade(clock, "Meet Joe on Thursday at 2:30 a.m.")["critical_pass"])
        self.assertFalse(bench.grade(clock, "Meet John Thursday at 2:30 p.m.")["critical_pass"])
        self.assertFalse(bench.grade(clock, "Meet Joe on Thursday at 2:30")["critical_pass"])
        dayparts = next(case for case in bench.CASES if case.name == "dayparts")
        self.assertTrue(bench.grade(dayparts, "Is the meeting at 8am or 8pm?")["critical_pass"])
        self.assertFalse(bench.grade(dayparts, "Is the meeting at 8am or 8am?")["critical_pass"])

    def test_france_failure_remains_failure_and_word_error_not_hidden(self):
        france = next(case for case in bench.CASES if case.name == "france")
        result = bench.grade(france, "what did the capital of friends")
        self.assertFalse(result["critical_pass"])
        self.assertFalse(result["exact_normalized"])
        self.assertEqual(result["word_errors"], 2)
        self.assertTrue(bench.grade(france, "What is the capital of France?")["critical_pass"])

    def test_backchannel_and_noise_do_not_count_as_new_words(self):
        backchannel = next(case for case in bench.CASES if case.name == "backchannel")
        self.assertTrue(bench.grade(backchannel, "Mm-hm.")["critical_pass"])
        self.assertFalse(bench.grade(backchannel, "Stop.")["critical_pass"])
        noise = bench.Case("noise-only", "", ())
        self.assertTrue(bench.grade(noise, "")["critical_pass"])
        result = bench.grade(noise, "Thank you.")
        self.assertEqual(result["word_errors"], 2)
        self.assertFalse(result["critical_pass"])

    def test_disagreement_does_not_claim_alternate_truth_or_confidence(self):
        case = next(case for case in bench.CASES if case.name == "france")
        rows = []
        for index, (primary, alternate) in enumerate(
            [
                ("capital of friends", "capital of France"),
                ("capital of friends", "capital of friends"),
                ("capital of France", "capital of Denmark"),
            ]
        ):
            for engine, text in (("vosk", primary), ("whisper-final", alternate)):
                rows.append(
                    {
                        "clip_id": str(index),
                        "repeat": 1,
                        "engine": engine,
                        "transcript": text,
                        "grade": bench.grade(case, text),
                    }
                )
        result = bench.disagreement(rows)
        self.assertEqual(result["vosk_critical_errors"], 2)
        self.assertEqual(result["disagreement_detected_vosk_errors"], 1)
        self.assertEqual(result["both_critical_wrong"], 1)
        self.assertEqual(result["vosk_only_correct"], 1)
        self.assertEqual(result["whisper_only_correct"], 1)

    def test_noise_variants_are_reproducible_and_phone_bytes_distinct(self):
        case = bench.Case("noise-only", "", ())
        first = list(bench.variants(case, bytes(16000 * 2), False))
        self.assertEqual(first, list(bench.variants(case, bytes(16000 * 2), False)))
        self.assertEqual({name for name, _, _ in first}, set(bench.VARIANTS))
        self.assertTrue(all(len(data) == 16000 * 2 for _, data, _ in first))
        self.assertTrue(all(digest is not None for name, _, digest in first if "phone" in name))
        self.assertNotEqual(first[0][1], next(data for name, data, _ in first if name == "noise-mic"))


if __name__ == "__main__":
    unittest.main()
