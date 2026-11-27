"""Study-only final-word timing cue. Deliberately not wired to runtime.

The input source gate is independent of ASR; a mono mic cannot establish
it. No word content, audio, emotions, identity, or tools enter the decision.
The host would have to provide current opt-in and a reliable same-source
capture. No persisted baselines/cues or endpointing changes are permitted.
"""

from dataclasses import dataclass
import math
from statistics import median

from imperium.pilot.audio import TurnBinding
from imperium.pilot.expression import CadenceAdjustment


MAX_CUE_AGE = 1.5
BASELINE_TTL = 300.0
MIN_CONFIDENCE = 0.75
MIN_MEDIAN_CONFIDENCE = 0.90
MIN_WORDS = 6
MAX_WORDS = 80
MIN_BASELINES = 3
MAX_BASELINES = 5


@dataclass(frozen=True)
class WordTiming:
    start: float
    end: float
    confidence: float


@dataclass(frozen=True)
class RateSample:
    binding: TurnBinding
    context: int
    transport_epoch: int
    observed_at: float
    words_per_minute: float
    internal_gaps: int


def measure(
    words: tuple[WordTiming, ...],
    *,
    binding: TurnBinding,
    context: int,
    transport_epoch: int,
    observed_at: float,
    capture_duration: float,
    accepted_final: bool,
    reliable_source: bool,
    opt_in: bool,
) -> tuple[RateSample | None, str]:
    """Measure timestamps only after final recognition and independent source gate."""
    if not (accepted_final is True and reliable_source is True and opt_in is True):
        return None, "source-or-consent"
    if (
        not isinstance(binding, TurnBinding)
        or type(context) is not int
        or context < 0
        or type(transport_epoch) is not int
        or transport_epoch < 0
        or any(
            type(value) not in (int, float) or not math.isfinite(value)
            for value in (observed_at, capture_duration)
        )
        or observed_at < 0
        or not 0 < capture_duration <= 30
        or type(words) is not tuple
        or not MIN_WORDS <= len(words) <= MAX_WORDS
    ):
        return None, "bounds"

    previous_end = 0.0
    gaps = []
    confidences = []
    for word in words:
        if not isinstance(word, WordTiming) or any(
            type(value) not in (int, float) or not math.isfinite(value)
            for value in (word.start, word.end, word.confidence)
        ):
            return None, "invalid-timing"
        if not previous_end <= word.start < word.end <= capture_duration or not 0 <= word.confidence <= 1:
            return None, "invalid-timing"
        if confidences:
            gaps.append(word.start - previous_end)
        previous_end = word.end
        confidences.append(word.confidence)
    if min(confidences) < MIN_CONFIDENCE or median(confidences) < MIN_MEDIAN_CONFIDENCE:
        return None, "low-recognition-confidence"
    elapsed = words[-1].end - words[0].start
    rate = 60 * len(words) / elapsed
    if not 1.6 <= elapsed <= 20 or not 30 <= rate <= 360 or any(gap > 1.5 for gap in gaps):
        return None, "timing-outside-study"
    # Internal gaps need recognized word boundaries on both sides. Trailing
    # silence, capture latency or low volume never count as a slow cue.
    internal = sum(0.32 <= gap <= 0.95 for gap in gaps)
    return RateSample(binding, context, transport_epoch, observed_at, rate, internal), "measured"


def adjustment(
    candidate: RateSample | None,
    references: tuple[RateSample, ...],
    *,
    current: TurnBinding,
    context: int,
    transport_epoch: int,
    now: float,
    opt_in: bool,
    reliable_source: bool,
    speed_explicit: bool,
    user_override: bool,
) -> tuple[CadenceAdjustment, str]:
    """One reversible response speed, never endpoint, interrupt, or action control."""
    neutral = CadenceAdjustment()
    if (
        not (opt_in is True and reliable_source is True)
        or speed_explicit is not False
        or user_override is not False
    ):
        return neutral, "explicit-or-untrusted"
    if (
        not isinstance(candidate, RateSample)
        or candidate.binding != current
        or candidate.context != context
        or candidate.transport_epoch != transport_epoch
        or type(now) not in (float, int)
        or not math.isfinite(now)
        or not _valid_sample(candidate)
        or not 0 <= now - candidate.observed_at <= MAX_CUE_AGE
    ):
        return neutral, "stale-or-different-binding"
    if type(references) is not tuple or not MIN_BASELINES <= len(references) <= MAX_BASELINES:
        return neutral, "insufficient-calibration"
    seen = set()
    generations = set()
    for reference in references:
        if (
            not isinstance(reference, RateSample)
            or not _valid_sample(reference)
            or reference.binding.session != current.session
            or reference.binding.speaker != current.speaker
            or reference.binding.generation >= current.generation
            or reference.context != context
            or reference.transport_epoch != transport_epoch
            or not reference.observed_at <= candidate.observed_at
            or not 0 <= now - reference.observed_at <= BASELINE_TTL
            or reference.binding.turn in seen
            or reference.binding.generation in generations
        ):
            return neutral, "calibration-binding-changed"
        seen.add(reference.binding.turn)
        generations.add(reference.binding.generation)
    baseline = median(reference.words_per_minute for reference in references)
    if candidate.internal_gaps < 2 or candidate.words_per_minute > 0.70 * baseline:
        return neutral, "no-materially-slower-pattern"
    return CadenceAdjustment(speed_factor=0.9), "slower-observed-timing"


def _valid_sample(sample: RateSample) -> bool:
    return (
        isinstance(sample.binding, TurnBinding)
        and type(sample.context) is int
        and sample.context >= 0
        and type(sample.transport_epoch) is int
        and sample.transport_epoch >= 0
        and type(sample.observed_at) in (int, float)
        and math.isfinite(sample.observed_at)
        and sample.observed_at >= 0
        and type(sample.words_per_minute) in (int, float)
        and math.isfinite(sample.words_per_minute)
        and 30 <= sample.words_per_minute <= 360
        and type(sample.internal_gaps) is int
        and 0 <= sample.internal_gaps < MAX_WORDS
    )
