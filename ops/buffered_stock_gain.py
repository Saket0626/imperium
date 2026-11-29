"""Research-only complete-WAV linear gain; never used for streaming PCM.

Full-clip peak knowledge is necessary for gain above one without clipping
or a time-varying limiter. No system/app volume or runtime change.
"""

from __future__ import annotations

from array import array
from dataclasses import dataclass
from io import BytesIO
import math
import sys
import wave


VERSION = "buffered-marius-linear-gain-v1"
RATE = 24000
MAX_SAMPLES = RATE * 20
SELECTED = "pocket-marius"
TARGET_RMS = 2500.0
MAX_GAIN = 4.0
PEAK_CEILING = 29490  # about 90% of signed-positive full scale
MIN_RMS = 100.0
MIN_PEAK = 500
MIN_GAIN = 1.25


@dataclass(frozen=True)
class Metrics:
    samples: int
    rms: float
    peak: int


@dataclass(frozen=True)
class Result:
    pcm: bytes
    gain: float
    before: Metrics
    after: Metrics
    reason: str


def samples(pcm):
    if type(pcm) is not bytes or len(pcm) % 2 or not 0 < len(pcm) <= MAX_SAMPLES * 2:
        raise ValueError("invalid-buffered-stock-pcm")
    values = array("h")
    values.frombytes(pcm)
    if values.itemsize != 2:
        raise ValueError("unsupported-pcm-width")
    if sys.byteorder != "little":
        values.byteswap()
    return values


def metrics(values):
    return Metrics(
        samples=len(values),
        rms=math.sqrt(sum(value * value for value in values) / len(values)),
        peak=max(abs(value) for value in values),
    )


def apply(pcm, voice):
    """One constant gain on the entire already-buffered exact PCM clip."""
    values = samples(pcm)
    before = metrics(values)
    gain = 1.0
    reason = "other-stock"
    if voice == SELECTED:
        if before.rms < MIN_RMS or before.peak < MIN_PEAK:
            reason = "insufficient-signal"
        elif before.peak >= PEAK_CEILING or before.rms >= TARGET_RMS:
            reason = "already-loud-or-no-headroom"
        else:
            candidate = min(MAX_GAIN, TARGET_RMS / before.rms, PEAK_CEILING / before.peak)
            if candidate >= MIN_GAIN:
                gain, reason = candidate, "bounded-linear-gain"
            else:
                reason = "small-or-no-benefit"
    if gain == 1.0:
        return Result(pcm, gain, before, before, reason)
    # Constant multiplication only, no per-frame envelope, compressor,
    # limiter, clipping or sample insertion/removal.
    scaled = array("h", (round(value * gain) for value in values))
    after = metrics(scaled)
    if after.samples != before.samples or after.peak > PEAK_CEILING:
        raise AssertionError("buffered-gain-invariant")
    if sys.byteorder != "little":
        scaled.byteswap()
    return Result(scaled.tobytes(), gain, before, after, reason)


def read_wav(wav):
    with wave.open(BytesIO(wav), "rb") as source:
        if (source.getframerate(), source.getsampwidth(), source.getnchannels(), source.getcomptype()) != (
            RATE,
            2,
            1,
            "NONE",
        ):
            raise ValueError("invalid-buffered-stock-wave")
        count = source.getnframes()
        if not 0 < count <= MAX_SAMPLES:
            raise ValueError("invalid-buffered-stock-duration")
        pcm = source.readframes(count)
    if len(pcm) != count * 2 or len(wav) != 44 + len(pcm):
        raise ValueError("noncanonical-buffered-stock-wave")
    return pcm


def wav(pcm):
    # PocketSpeech._closed_wav produces this exact canonical format.
    out = BytesIO()
    with wave.open(out, "wb") as target:
        target.setparams((1, 2, RATE, 0, "NONE", "not compressed"))
        target.writeframes(pcm)
    return out.getvalue()
