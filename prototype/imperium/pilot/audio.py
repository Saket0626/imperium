"""Bounded audio at the replaceable voice/analysis boundary; no recording or I/O."""

from dataclasses import dataclass, field
import math
import re
import struct


SAMPLE_RATE = 16000
_ID = re.compile(r"[A-Za-z0-9_.:-]{1,128}\Z")


@dataclass(frozen=True)
class TurnBinding:
    session: str
    speaker: str
    turn: str
    generation: int

    def __post_init__(self):
        if any(type(v) is not str or not _ID.fullmatch(v) for v in (self.session, self.speaker, self.turn)):
            raise ValueError("invalid-audio-binding")
        if type(self.generation) is not int or not 0 <= self.generation < 2**53:
            raise ValueError("invalid-audio-generation")


@dataclass(frozen=True)
class PcmFrame:
    binding: TurnBinding
    start_sample: int
    captured_at: float
    pcm: bytes = field(repr=False)

    def __post_init__(self):
        if (
            type(self.binding) is not TurnBinding
            or type(self.start_sample) is not int
            or self.start_sample < 0
            or type(self.captured_at) not in (int, float)
            or not math.isfinite(self.captured_at)
            or self.captured_at < 0
            or type(self.pcm) is not bytes
            or not 2 <= len(self.pcm) <= 320000
            or len(self.pcm) % 2
        ):
            raise ValueError("invalid-pcm16-frame")

    @property
    def samples(self):
        return len(self.pcm) // 2

    @property
    def duration(self):
        return self.samples / SAMPLE_RATE


def decode_mulaw(data):
    """G.711 μ-law octets to signed 16-bit samples (including both zero codes)."""
    if type(data) is not bytes or not 1 <= len(data) <= 80000:
        raise ValueError("invalid-mulaw-frame")
    result = []
    for encoded in data:
        value = (~encoded) & 255
        magnitude = (((value & 15) << 3) + 132) << ((value >> 4) & 7)
        result.append(132 - magnitude if value & 128 else magnitude - 132)
    return result


class Mulaw16k:
    """Continuous 8 kHz μ-law → 16 kHz PCM with deterministic linear interpolation.

    One input sample is held until its neighbour arrives (125 μs lookahead).
    flush repeats the final sample. Feeding arbitrary chunk boundaries produces
    exactly the same bytes as feeding the whole recording, with exactly 2N output
    samples. This changes sample format/rate; it cannot recover lost phone bandwidth.
    A source gap is rejected, never silently joined or filled with invented audio.
    """

    def __init__(self):
        self.input_samples = 0
        self.output_samples = 0
        self._last = None
        self._closed = False

    def feed(self, data, *, source_start):
        if self._closed or type(source_start) is not int or source_start != self.input_samples:
            raise ValueError("audio-stream-gap-or-closed")
        decoded = decode_mulaw(data)
        result: list[int] = []
        for sample in decoded:
            if self._last is not None:
                result.extend((self._last, (self._last + sample) // 2))
            self._last = sample
        self.input_samples += len(decoded)
        self.output_samples += len(result)
        return struct.pack("<" + "h" * len(result), *result)

    def flush(self):
        if self._closed:
            return b""
        self._closed = True
        if self._last is None:
            return b""
        self.output_samples += 2
        return struct.pack("<hh", self._last, self._last)


class PhoneMulawFrames:
    """Preserve capture positions when packetized phone audio crosses the boundary."""

    def __init__(self, binding, captured_start):
        # Validate binding/time without retaining an audio fixture.
        PcmFrame(binding, 0, captured_start, b"\0\0")
        self.binding, self.captured_start = binding, captured_start
        self.decoder = Mulaw16k()

    def _frame(self, pcm, start):
        return PcmFrame(self.binding, start, self.captured_start + start / SAMPLE_RATE, pcm) if pcm else None

    def feed(self, data, *, source_start):
        start = self.decoder.output_samples
        return self._frame(self.decoder.feed(data, source_start=source_start), start)

    def flush(self):
        start = self.decoder.output_samples
        return self._frame(self.decoder.flush(), start)
