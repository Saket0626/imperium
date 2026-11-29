"""Small deterministic count-only oracle unit tests; no renderer or network."""

import unittest

from analyze_pocket_prebuffer_frontier import (
    QUANTUM,
    default_start,
    frontier,
    replay,
    trace,
    uninterrupted_start,
)


def sample(arrivals, end=1000):
    return trace("fixture", "synthetic", [{"ms": ms, "samples": count} for ms, count in arrivals], end)


class PrebufferFrontierTests(unittest.TestCase):
    def test_clean_trace_never_waits_beyond_baseline(self):
        item = sample([(0, 2048), (32, 2048), (64, 2048)], 70)
        value = frontier(item)
        self.assertEqual(value["zero_gap_extra_startup_ms"], 0)
        self.assertTrue(all(option["extra_startup_ms"] == 0 for option in value["oracle"]))
        self.assertTrue(all(option["exact_count"] for option in value["oracle"]))

    def test_known_stall_only_moves_wait_before_start(self):
        item = sample([(0, 2048), (32, 2048), (900, 2048)], 910)
        baseline = replay(item, default_start(item))
        start = uninterrupted_start(item)
        self.assertGreater(baseline["total_interleaved_gap_ms"], 600)
        self.assertEqual(replay(item, start)["total_interleaved_gap_ms"], 0)
        self.assertGreater(replay(item, start - QUANTUM)["total_interleaved_gap_ms"], 0)
        self.assertEqual(replay(item, start)["samples_rendered"], item.samples)
        self.assertFalse(replay(item, start, stop=start + QUANTUM)["completion_ack"])

    def test_complete_short_clip_waits_for_end(self):
        item = sample([(0, 1000)], 120)
        self.assertEqual(default_start(item), item.end)
        self.assertEqual(uninterrupted_start(item), item.end)
        self.assertEqual(replay(item, item.end)["samples_rendered"], 1000)

    def test_invalid_arrivals_rejected(self):
        for values, end in (
            ([(40, 100), (20, 100)], 100),
            ([(0, 2049)], 100),
            ([(0, True)], 100),
            ([(100, 100)], 10),
            ([(float("nan"), 100)], 100),
        ):
            with self.subTest(values=values), self.assertRaises(ValueError):
                sample(values, end)


if __name__ == "__main__":
    unittest.main()
