"""Conservative no-player prefetch gate; entirely synthetic fixtures."""

import json
import threading
import time
import unittest

from probe_sealed_dialogue_prefetch import DeltaObserver, SealedPcm, candidate, first_range


SENTENCE = "You could take a short break now. "
PLAN = {"action": None, "reply": SENTENCE + "Another option is to read."}


class FakeRenderer:
    def stream(self, text, *, current):
        if current():
            yield b"\x00\x04" * 120


class CandidateTests(unittest.TestCase):
    def test_stable_exact_range_and_json_escapes(self):
        raw = json.dumps(PLAN)
        boundary = raw.index("Another")
        self.assertIsNone(candidate(raw[:boundary]))
        self.assertEqual(candidate(raw[: boundary + 1]), SENTENCE)
        self.assertEqual(candidate(raw), SENTENCE)
        self.assertEqual(first_range(PLAN["reply"]), SENTENCE)
        escaped = json.dumps({"action": None, "reply": 'Try reading "A Quiet Day" for fun. Then relax.'})
        self.assertEqual(candidate(escaped), 'Try reading "A Quiet Day" for fun. ')
        self.assertIsNone(candidate('{"action":null,"reply":"A partial unicode \\u12'))
        self.assertIsNone(candidate(json.dumps({"action": {"name": "gmail.send"}, "reply": PLAN["reply"]})))
        self.assertIsNone(
            candidate(
                json.dumps({"action": None, "reply": "I verified the calendar for you. Enjoy the day."})
            )
        )

    def test_sse_observer_fragmented_and_tool_disabled(self):
        observed = []
        observer = DeltaObserver(observed.append)
        raw = json.dumps(PLAN)
        for cut in (raw[:12], raw[12:30], raw[30:]):
            event = ("data: " + json.dumps({"choices": [{"delta": {"content": cut}}]}) + "\n\n").encode()
            for i in range(0, len(event), 7):
                observer.feed(event[i : i + 7])
        self.assertEqual(observed[-1], raw)
        observer.feed(b'data: {"choices":[{"delta":{"tool_calls":[{}]}}]}\n\n')
        self.assertTrue(observer.disabled)

    def test_no_eligibility_before_final_or_after_scope_retirement(self):
        retired = threading.Event()
        began = time.perf_counter()
        prep = SealedPcm(
            FakeRenderer(),
            SENTENCE,
            lambda: (time.perf_counter() - began) * 1000,
            lambda: not retired.is_set(),
        )
        try:
            self.assertIsNone(prep.eligible("Different exact first range.", 100.0))
            self.assertIsNone(prep.eligible(None, 100.0))
            self.assertGreaterEqual(prep.eligible(SENTENCE, 100.0), 100.0)
            retired.set()
            self.assertIsNone(prep.eligible(SENTENCE, 100.0))
        finally:
            prep.close()
        self.assertEqual(prep.data, b"")


if __name__ == "__main__":
    unittest.main()
