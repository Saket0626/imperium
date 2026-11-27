"""Pure timing-study gates; not a deployment test."""

import unittest
from dataclasses import replace

from imperium.pilot.audio import TurnBinding
from imperium.pilot.expression import CadenceAdjustment
from study_local_word_timing import RateSample, WordTiming, adjustment, measure


CURRENT = TurnBinding("session", "fixture-source", "current", 10)
NEUTRAL = CadenceAdjustment()


def timings(gaps=(), confidence=0.98):
    result = []
    at = 0.2
    for index in range(9):
        result.append(WordTiming(at, at + 0.24, confidence))
        at += 0.28 + (0.62 if index in gaps else 0)
    return tuple(result)


class TimingStudyTests(unittest.TestCase):
    def setUp(self):
        self.measure_args = dict(
            binding=CURRENT,
            context=2,
            transport_epoch=1,
            observed_at=100.0,
            capture_duration=10.0,
            accepted_final=True,
            reliable_source=True,
            opt_in=True,
        )
        self.args = dict(
            current=CURRENT,
            context=2,
            transport_epoch=1,
            now=100.3,
            opt_in=True,
            reliable_source=True,
            speed_explicit=False,
            user_override=False,
        )
        self.references = tuple(
            RateSample(
                TurnBinding("session", "fixture-source", f"prior-{index}", index),
                2,
                1,
                90.0 + index,
                230.0,
                0,
            )
            for index in range(3)
        )

    def evaluate(self, words, **overrides):
        sample, _ = measure(words, **self.measure_args)
        return adjustment(sample, self.references, **(self.args | overrides))

    def test_rate_and_multiple_internal_gaps_are_both_required(self):
        self.assertEqual(self.evaluate(timings())[0], NEUTRAL)
        self.assertEqual(self.evaluate(timings((4,)))[0], NEUTRAL)
        slow = timings((1, 3, 5))
        changed, reason = self.evaluate(slow)
        self.assertEqual(changed, CadenceAdjustment(speed_factor=0.9))
        self.assertEqual(reason, "slower-observed-timing")
        # Stretching words without internal gaps is not this candidate cue.
        stretched = tuple(WordTiming(w.start * 1.8, w.end * 1.8, w.confidence) for w in timings())
        self.assertEqual(self.evaluate(stretched)[0], NEUTRAL)

    def test_final_confidence_and_time_bounds_fail_closed(self):
        slow = timings((1, 3, 5))
        for override in (
            {"accepted_final": False},
            {"opt_in": False},
            {"reliable_source": False},
            {"capture_duration": 1.0},
            {"observed_at": float("nan")},
        ):
            self.assertIsNone(measure(slow, **(self.measure_args | override))[0])
        self.assertIsNone(measure(timings((1, 3, 5), confidence=0.7), **self.measure_args)[0])
        self.assertIsNone(measure(tuple(reversed(slow)), **self.measure_args)[0])
        self.assertIsNone(measure(slow[:4], **self.measure_args)[0])
        self.assertIsNone(measure(slow[:-1] + (replace(slow[-1], end=float("inf")),), **self.measure_args)[0])

    def test_stale_context_reconnect_transport_source_and_explicit_preferences(self):
        for override in (
            {"speed_explicit": True},
            {"user_override": True},
            {"opt_in": False},
            {"reliable_source": False},
            {"context": 3},
            {"transport_epoch": 2},
            {"now": 101.51},
            {"now": 99.5},
            {"current": replace(CURRENT, turn="new")},
            {"current": replace(CURRENT, speaker="unverified-other")},
            {"current": replace(CURRENT, session="new-session")},
        ):
            self.assertEqual(self.evaluate(timings((1, 3, 5)), **override)[0], NEUTRAL, override)

    def test_baseline_refs_must_be_distinct_recent_prior_same_source_turns(self):
        sample, _ = measure(timings((1, 3, 5)), **self.measure_args)
        invalid = (
            self.references[:2],
            (self.references[0], self.references[0], self.references[1]),
            (
                replace(self.references[0], binding=replace(self.references[0].binding, speaker="other")),
                *self.references[1:],
            ),
            (
                replace(self.references[0], binding=replace(self.references[0].binding, generation=10)),
                *self.references[1:],
            ),
            (replace(self.references[0], transport_epoch=2), *self.references[1:]),
            (replace(self.references[0], observed_at=-400), *self.references[1:]),
            (replace(self.references[0], words_per_minute=float("nan")), *self.references[1:]),
        )
        for references in invalid:
            self.assertEqual(adjustment(sample, references, **self.args)[0], NEUTRAL)

    def test_forged_or_malformed_scalar_cue_cannot_change_delivery(self):
        sample, _ = measure(timings((1, 3, 5)), **self.measure_args)
        for invalid in (
            replace(sample, words_per_minute=float("nan")),
            replace(sample, internal_gaps=True),
            replace(sample, observed_at=float("inf")),
            replace(sample, words_per_minute=-10),
        ):
            self.assertEqual(adjustment(invalid, self.references, **self.args)[0], NEUTRAL)
        duplicate_generation = (
            self.references[0],
            replace(self.references[1], binding=replace(self.references[1].binding, generation=0)),
            self.references[2],
        )
        self.assertEqual(adjustment(sample, duplicate_generation, **self.args)[0], NEUTRAL)
