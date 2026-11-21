"""Subtract near-identical recent phone playback on the local socket thread."""

from collections import deque
from dataclasses import replace
import struct
import time

from .audio import PcmFrame, decode_mulaw


_HISTORY_SAMPLES = 8000
_HISTORY_SECONDS = 1.25
_ANCHOR = 24
_MAX_CANDIDATES = 16


class PhoneEcho:
    """One reply's submitted μ-law reference. An uncertain match passes through."""

    def __init__(self):
        self.frames = self.samples = 0
        self.max_processing_ms = 0.0
        self.reset()

    def reset(self):
        self.reference: list[int] = []
        self.signs = b""
        self.chunks: deque[tuple[float, int]] = deque()

    def _trim(self, now):
        removed = 0
        while self.chunks and (
            now - self.chunks[0][0] > _HISTORY_SECONDS or len(self.reference) - removed > _HISTORY_SAMPLES
        ):
            removed += self.chunks.popleft()[1]
        if removed:
            del self.reference[:removed]
            self.signs = self.signs[removed:]

    def submitted(self, data, at):
        decoded = decode_mulaw(data)
        self.reference.extend(decoded)
        self.signs += bytes(sample > 0 for sample in decoded)
        self.chunks.append((at, len(decoded)))
        self._trim(at)

    def reduce(self, frame: PcmFrame, now: float) -> PcmFrame:
        self._trim(now)
        if not self.reference or frame.start_sample % 2 or not 240 <= frame.samples <= 1280:
            return frame
        started = time.perf_counter()
        pcm = struct.unpack(f"<{frame.samples}h", frame.pcm)
        observed = pcm[::2]
        energy = sum(value * value for value in observed)
        if energy < len(observed) * 300**2:
            return frame
        match = self._match(observed, energy)
        if match is None:
            self.max_processing_ms = max(self.max_processing_ms, (time.perf_counter() - started) * 1000)
            return frame
        start, gain = match
        residual = []
        for index in range(len(observed)):
            here, after = self.reference[start + index : start + index + 2]
            for sample, echo in ((pcm[index * 2], here), (pcm[index * 2 + 1], (here + after) // 2)):
                residual.append(max(-32768, min(32767, sample - round(gain * echo))))
        self.frames += 1
        self.samples += len(residual)
        self.max_processing_ms = max(self.max_processing_ms, (time.perf_counter() - started) * 1000)
        return replace(frame, pcm=struct.pack(f"<{len(residual)}h", *residual))

    def _match(self, observed, energy):
        signs = bytes(sample > 0 for sample in observed)
        length = len(observed)
        last_start = len(self.reference) - length - 1
        best = None
        best_score = 0.99
        checked: set[int] = set()
        for offset in (length // 4, length // 2, 3 * length // 4):
            anchor = signs[offset : offset + _ANCHOR]
            # A constant run or a single transition is too weak to align.
            if sum(first != second for first, second in zip(anchor, anchor[1:])) < 2:
                continue
            at = self.signs.find(anchor, offset, last_start + offset + _ANCHOR)
            while at >= 0:
                start = at - offset
                if start not in checked:
                    if len(checked) >= _MAX_CANDIDATES:
                        return best
                    checked.add(start)
                    reference = self.reference[start : start + length]
                    square = sum(sample * sample for sample in reference)
                    dot = sum(one * other for one, other in zip(observed, reference, strict=True))
                    if square and 0.08 * square <= dot <= 1.25 * square:
                        score = dot * dot / (square * energy)
                        if score >= best_score:
                            best, best_score = (start, dot / square), score
                at = self.signs.find(anchor, at + 1, last_start + offset + _ANCHOR)
        return best

    def snapshot(self):
        return {
            "frames": self.frames,
            "samples": self.samples,
            "max_processing_ms": self.max_processing_ms,
        }
