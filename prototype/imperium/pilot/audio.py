"""Bounded audio at the replaceable voice/analysis boundary; no recording or I/O."""

from dataclasses import dataclass, field
import math
from itertools import islice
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


class Pcm24kToMulaw:
    """Continuous mono PCM16LE 24 kHz -> 8 kHz G.711 mu-law.

    Matches the existing phone lab's unfiltered 3:1 rate conversion and
    G.711 quantization exactly, regardless of chunk boundaries. It is a
    transport conversion, not a claim of improved intelligibility. Source
    offsets are absolute input samples so gaps and duplicates fail closed.
    """

    def __init__(self):
        self.source_samples = 0
        self.output_samples = 0
        self.closed = False

    @staticmethod
    def _encode(sample):
        # G.711 uses a signed 14-bit value with a 33-unit bias. The
        # arithmetic shift preserves the negative quantizer boundaries.
        sample >>= 2
        mask = 0x7F if sample < 0 else 0xFF
        magnitude = min(abs(sample), 8159) + 33
        segment = max(0, magnitude.bit_length() - 6)
        if segment > 7:
            return 0x7F ^ mask
        return ((segment << 4) | ((magnitude >> (segment + 1)) & 15)) ^ mask

    def feed(self, pcm, *, source_start):
        if (
            self.closed
            or type(source_start) is not int
            or source_start != self.source_samples
            or type(pcm) is not bytes
            or not 2 <= len(pcm) <= 320000
            or len(pcm) % 2
            or self.source_samples + len(pcm) // 2 > 24_000 * 20
        ):
            raise ValueError("invalid-phone-output-frame")
        # Decimation offsets remain anchored at input sample zero across
        # every chunk. No padding, interpolation, or dropped phase at splits.
        start = (-self.source_samples) % 3
        result = bytes(
            self._encode(sample[0])
            for sample in islice(struct.iter_unpack("<h", pcm[start * 2 :]), 0, None, 3)
        )
        self.source_samples += len(pcm) // 2
        self.output_samples += len(result)
        return result

    def finish(self):
        if self.closed or not self.source_samples:
            raise ValueError("invalid-phone-output-end")
        self.closed = True
        if self.output_samples != (self.source_samples + 2) // 3:
            raise ValueError("phone-output-alignment")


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
