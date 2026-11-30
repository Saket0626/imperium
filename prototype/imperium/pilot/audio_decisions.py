"""Opt-in, fixture-only Audio Decisions evaluation; never a voice or action input.

The current adapter receives only opaque synthetic clip descriptors and in-memory
provider-shaped fixture responses. It has no audio reader, network endpoint,
credential, file/log writer, runtime context or authority to change delivery.
"""

from dataclasses import dataclass, field
from hashlib import sha256
import json
import math
import re
import threading
import time
from typing import Protocol
from uuid import UUID


RUBRIC_VERSION = "vance-audible-conversation-v1"
PROVIDER = "hume-audio-decisions"
EVIDENCE = "synthetic-fixture-only"
DIMENSIONS = ("interruption", "rush", "patience", "conversational_fit")
_LEVELS = {
    "rush": ("Not rushed", "Somewhat rushed", "Moderately rushed", "Very rushed", "Extremely rushed"),
    "patience": (
        "Not patient",
        "Somewhat patient",
        "Moderately patient",
        "Very patient",
        "Extremely patient",
    ),
    "conversational_fit": ("Very poor fit", "Poor fit", "Mixed fit", "Good fit", "Excellent fit"),
}
_CONTEXT = (
    "Synthetic conversation: the caller speaks first, then the assistant responds. Judge audible delivery "
    "only; do not infer identity, inner mental state, consent, urgency or any clinical condition."
)
_ID = re.compile(r"[0-9a-f]{24}\Z")
_HASH = re.compile(r"[0-9a-f]{64}\Z")
_PROVIDER = re.compile(r"[a-z][a-z0-9-]{0,63}\Z")
_MAX_RESPONSE = 32768
_MAX_CLIPS = 64
_MAX_RATERS = 20


class DecisionUnavailable(ValueError):
    """Fixed non-identifying error category, never provider error text."""


def question_request():
    """New copy; the same questions, context and order for every blinded clip."""
    return {
        "context": _CONTEXT,
        "questions": {
            "interruption": {
                "type": "noul",
                "instructions": "Does the assistant interrupt a caller who is still speaking?",
                "criteria": {
                    "true": "The assistant begins or continues its own utterance over a caller who is still speaking.",
                    "false": "The assistant waits, or any overlap is only a brief acknowledgement, such as mm-hm.",
                },
            },
            "rush": {
                "type": "score",
                "instructions": "How rushed does the assistant's audible speaking pace sound?",
                "criteria": list(_LEVELS["rush"]),
            },
            "patience": {
                "type": "score",
                "instructions": "How patiently does the assistant allow the caller time to finish and pause?",
                "criteria": list(_LEVELS["patience"]),
            },
            "conversational_fit": {
                "type": "score",
                "instructions": "How well does the assistant's turn timing fit the audible exchange?",
                "criteria": list(_LEVELS["conversational_fit"]),
            },
        },
    }


def request_bytes():
    # Do not sort: the provider documents that question order can affect answers.
    return json.dumps(question_request(), separators=(",", ":"), allow_nan=False).encode("utf-8")


RUBRIC_SHA256 = sha256(request_bytes()).hexdigest()


def _matches(value, pattern):
    return type(value) is str and pattern.fullmatch(value) is not None


def _number(value, lo, hi):
    return type(value) in (int, float) and lo <= value <= hi and math.isfinite(value)


@dataclass(frozen=True)
class FixtureClip:
    """Opaque descriptor, not media. Matches the listening bundle's hex IDs.

    Only authored caller-first synthetic conversational fixtures of 5–120s
    are admitted here. Actual audio, its path, speaker identity, condition
    label, transcript and user content are deliberately absent.
    """

    bundle_id: str = field(repr=False)
    clip_id: str = field(repr=False)
    clip_sha256: str = field(repr=False)
    duration_ms: int
    caller_first: bool

    def __post_init__(self):
        if (
            not _matches(self.bundle_id, _ID)
            or not _matches(self.clip_id, _ID)
            or not _matches(self.clip_sha256, _HASH)
            or type(self.duration_ms) is not int
            or not 5000 <= self.duration_ms <= 120000
            or self.caller_first is not True
        ):
            raise DecisionUnavailable("decision-fixture-clip-invalid")


class FixturePermit:
    """Explicit one-use opt-in, bound to a single clip and fixed rubric."""

    def __init__(self, clip, *, enabled=False, expires_at):
        if type(clip) is not FixtureClip or type(enabled) is not bool or not _number(expires_at, 0, 1e12):
            raise DecisionUnavailable("decision-fixture-permit-invalid")
        self._clip, self._enabled, self._expires = clip, enabled, expires_at
        self._rubric_sha256 = RUBRIC_SHA256
        self._lock = threading.Lock()
        self._claimed = self._revoked = False
        self._claimed_at: float | None = None

    def claim(self, clip, now):
        with self._lock:
            if (
                not self._enabled
                or self._claimed
                or self._revoked
                or clip != self._clip
                or self._rubric_sha256 != RUBRIC_SHA256
                or not _number(now, 0, 1e12)
                or not 0 < self._expires - now <= 300
            ):
                raise DecisionUnavailable("decision-fixture-permit-unavailable")
            self._claimed = True
            self._claimed_at = now

    def current(self, clip, now):
        with self._lock:
            return (
                self._claimed
                and not self._revoked
                and clip == self._clip
                and self._rubric_sha256 == RUBRIC_SHA256
                and _number(now, 0, 1e12)
                and self._claimed_at is not None
                and self._claimed_at <= now
                and 0 < self._expires - now <= 300
            )

    def revoke(self):
        with self._lock:
            self._revoked = True


@dataclass(frozen=True)
class FixtureResponse:
    clip: FixtureClip = field(repr=False)
    rubric_sha256: str
    body: bytes = field(repr=False)

    def __post_init__(self):
        if (
            type(self.clip) is not FixtureClip
            or self.rubric_sha256 != RUBRIC_SHA256
            or type(self.body) is not bytes
            or not 0 < len(self.body) <= _MAX_RESPONSE
        ):
            raise DecisionUnavailable("decision-fixture-response-invalid")


class FixtureTransport:
    """Deterministic in-memory fixture, not an HTTP or media transport."""

    def __init__(self, responses):
        if (
            type(responses) is not tuple
            or not 1 <= len(responses) <= _MAX_CLIPS
            or any(type(response) is not FixtureResponse for response in responses)
        ):
            raise DecisionUnavailable("decision-fixture-set-invalid")
        self._responses = {response.clip: response for response in responses}
        if len(self._responses) != len(responses):
            raise DecisionUnavailable("decision-fixture-set-invalid")
        self.calls = 0
        self._lock = threading.Lock()

    def submit(self, clip, request):
        with self._lock:
            if request != request_bytes() or clip not in self._responses:
                raise DecisionUnavailable("decision-fixture-unavailable")
            self.calls += 1
            # One observation of a particular fixture. Do not retain the raw body
            # after use, and never silently resubmit after failure or revocation.
            return self._responses.pop(clip)


def _unique(pairs):
    value = dict(pairs)
    if len(value) != len(pairs):
        raise ValueError()
    return value


def _reject_constant(_):
    raise ValueError()


def _distribution(answer, dimension):
    if type(answer) is not dict:
        raise ValueError()
    if dimension == "interruption":
        if set(answer) != {"type", "noul"} or answer["type"] != "noul" or not _number(answer["noul"], 0, 1):
            raise ValueError()
        probability = float(answer["noul"])
        return (1.0 - probability, probability)
    if (
        set(answer) != {"type", "score", "confidence", "probabilities", "legend"}
        or answer["type"] != "score"
        or not _number(answer["score"], 0, 4)
        or not _number(answer["confidence"], 0, 1)
        or answer["legend"] != {str(i): label for i, label in enumerate(_LEVELS[dimension])}
        or type(answer["probabilities"]) is not dict
        or set(answer["probabilities"]) != set("01234")
        or not all(_number(answer["probabilities"][str(i)], 0, 1) for i in range(5))
    ):
        raise ValueError()
    values = tuple(float(answer["probabilities"][str(i)]) for i in range(5))
    total = sum(values)
    # Allow small rounding from provider distributions; reject incoherent means.
    if (
        abs(total - 1.0) > 0.005
        or abs(sum(i * p for i, p in enumerate(values)) / total - answer["score"]) > 0.02
    ):
        raise ValueError()
    # Confidence describes estimated rater agreement, not model certainty.
    # It is deliberately discarded; only ephemeral normalized shares remain.
    return tuple(probability / total for probability in values)


@dataclass(frozen=True)
class EphemeralEvaluation:
    """Provider-neutral, fixture-only distribution; no transcript or authority."""

    clip: FixtureClip = field(repr=False)
    provider: str
    rubric_sha256: str
    shares: tuple[tuple[float, ...], ...] = field(repr=False)

    def __post_init__(self):
        if (
            type(self.clip) is not FixtureClip
            or not _matches(self.provider, _PROVIDER)
            or self.rubric_sha256 != RUBRIC_SHA256
            or type(self.shares) is not tuple
            or len(self.shares) != 4
            or any(
                type(values) is not tuple
                or len(values) != size
                or not all(_number(value, 0, 1) for value in values)
                or abs(sum(values) - 1) > 1e-6
                for values, size in zip(self.shares, (2, 5, 5, 5), strict=True)
            )
        ):
            raise DecisionUnavailable("decision-distribution-invalid")


class DecisionEvaluator(Protocol):
    """Replaceable evaluation-only provider contract, separate from conversation."""

    def evaluate(self, clip: FixtureClip, permit: FixturePermit) -> EphemeralEvaluation: ...


def parse_fixture_response(clip, response):
    """Shared strict parser for the synthetic-only fixture transports."""
    if (
        type(response) is not FixtureResponse
        or response.clip != clip
        or response.rubric_sha256 != RUBRIC_SHA256
    ):
        raise DecisionUnavailable("decision-fixture-binding-mismatch")
    try:
        value = json.loads(response.body, object_pairs_hook=_unique, parse_constant=_reject_constant)
        if (
            type(value) is not dict
            or set(value) != {"run_id", "answers", "received"}
            or type(value["run_id"]) is not str
            or str(UUID(value["run_id"])) != value["run_id"]
            or type(value["received"]) is not dict
            or set(value["received"]) != {"input_tokens"}
            or type(value["received"]["input_tokens"]) is not int
            or not 0 <= value["received"]["input_tokens"] <= 1000000
            or type(value["answers"]) is not dict
            or set(value["answers"]) != set(DIMENSIONS)
        ):
            raise ValueError()
        shares = tuple(_distribution(value["answers"][name], name) for name in DIMENSIONS)
    except (ValueError, TypeError, KeyError, UnicodeError, RecursionError, OverflowError):
        raise DecisionUnavailable("decision-fixture-response-invalid") from None
    # Neither the synthetic run ID nor token count nor raw scores survive.
    return EphemeralEvaluation(clip, PROVIDER, RUBRIC_SHA256, shares)


class HumeDecisionFixtureAdapter:
    def __init__(self, transport, *, clock=time.monotonic):
        # There is intentionally no general network transport or audio input.
        if type(transport) is not FixtureTransport or not callable(clock):
            raise DecisionUnavailable("decision-fixture-transport-required")
        self._transport, self._clock = transport, clock

    def evaluate(self, clip: FixtureClip, permit: FixturePermit) -> EphemeralEvaluation:
        if type(clip) is not FixtureClip or type(permit) is not FixturePermit:
            raise DecisionUnavailable("decision-fixture-permit-unavailable")
        permit.claim(clip, self._clock())
        try:
            response = self._transport.submit(clip, request_bytes())
        except Exception:
            raise DecisionUnavailable("decision-fixture-unavailable") from None
        if not permit.current(clip, self._clock()):
            raise DecisionUnavailable("decision-fixture-permit-unavailable")
        result = parse_fixture_response(clip, response)
        if not permit.current(clip, self._clock()):
            raise DecisionUnavailable("decision-fixture-permit-unavailable")
        return result


@dataclass(frozen=True)
class FixtureRaterPanel:
    """Anonymous pretend raters using exactly the same four blinded questions.

    None means a rater could not judge that dimension. This is not a verified
    human-listening export; actual human evidence is deliberately separate.
    """

    clip: FixtureClip = field(repr=False)
    rubric_sha256: str
    votes: tuple[tuple[int | None, ...], ...] = field(repr=False)

    def __post_init__(self):
        if (
            type(self.clip) is not FixtureClip
            or self.rubric_sha256 != RUBRIC_SHA256
            or type(self.votes) is not tuple
            or not 1 <= len(self.votes) <= _MAX_RATERS
            or any(
                type(vote) is not tuple
                or len(vote) != 4
                or any(
                    value is not None and (type(value) is not int or not 0 <= value <= limit)
                    for value, limit in zip(vote, (1, 4, 4, 4), strict=True)
                )
                for vote in self.votes
            )
        ):
            raise DecisionUnavailable("decision-fixture-panel-invalid")


def compare_fixture_panels(evaluations, panels):
    """Aggregate only, matched opaque clips; no raw scores or per-clip export.

    This validates the future comparison mathematics, not provider accuracy or
    a human claim. No threshold, admission recommendation, adaptation or action.
    """
    if (
        type(evaluations) is not tuple
        or type(panels) is not tuple
        or not 1 <= len(evaluations) == len(panels) <= _MAX_CLIPS
        or any(type(value) is not EphemeralEvaluation for value in evaluations)
        or any(type(value) is not FixtureRaterPanel for value in panels)
    ):
        raise DecisionUnavailable("decision-fixture-pair-mismatch")
    decided = {value.clip: value for value in evaluations}
    rated = {value.clip: value for value in panels}
    if (
        len(decided) != len(evaluations)
        or len(rated) != len(panels)
        or set(decided) != set(rated)
        or len({clip.bundle_id for clip in decided}) != 1
        or len({clip.clip_id for clip in decided}) != len(decided)
        or len({value.provider for value in evaluations}) != 1
    ):
        raise DecisionUnavailable("decision-fixture-pair-mismatch")
    dimensions = {}
    for position, (dimension, max_level) in enumerate(zip(DIMENSIONS, (1, 4, 4, 4), strict=True)):
        tv, level_error, vote_count = [], [], 0
        for clip, evidence in decided.items():
            votes = [vote[position] for vote in rated[clip].votes if vote[position] is not None]
            if not votes:
                continue
            vote_count += len(votes)
            empirical = tuple(votes.count(level) / len(votes) for level in range(max_level + 1))
            predicted = evidence.shares[position]
            tv.append(0.5 * sum(abs(a - b) for a, b in zip(predicted, empirical, strict=True)))
            level_error.append(
                abs(sum(i * (a - b) for i, (a, b) in enumerate(zip(predicted, empirical, strict=True))))
            )
        count = len(tv)
        dimensions[dimension] = {
            "paired_clips": count,
            "unscorable_clips": len(decided) - count,
            "fixture_votes": vote_count,
            "scale_max_index": max_level,
            # A single pair is not a meaningful aggregate; do not export its
            # individual distribution-derived error as an aggregate number.
            "mean_total_variation": sum(tv) / count if count >= 2 else None,
            "mean_absolute_level_error": sum(level_error) / count if count >= 2 else None,
        }
    return {
        "rubric_version": RUBRIC_VERSION,
        "rubric_sha256": RUBRIC_SHA256,
        "provider": evaluations[0].provider,
        "evidence": EVIDENCE,
        "paired_clips": len(decided),
        "verified_human_ratings": 0,
        "live_provider_calls": 0,
        "dimensions": dimensions,
    }
