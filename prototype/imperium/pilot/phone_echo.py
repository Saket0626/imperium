"""Subtract near-identical recent phone playback on the local socket thread."""

from collections import deque
from dataclasses import asdict, dataclass, replace
import struct
import time

from .audio import PcmFrame, TurnBinding, decode_mulaw


_HISTORY_SAMPLES = 8000
_HISTORY_SECONDS = 1.25
_READBACK_HISTORY_SAMPLES = 8 * 8000
_ANCHOR = 24
_MAX_CANDIDATES = 16
_CONTINUATION_SAMPLES = 1600
_MIXED_CONFIRM_SAMPLES = 640


def _clipped_fit(observed, reference, energy, limit):
    unsaturated = [
        (heard, sent) for heard, sent in zip(observed, reference, strict=True) if abs(heard) < limit
    ]
    if len(unsaturated) < len(observed) // 4:
        return None
    square = sum(sent * sent for _, sent in unsaturated)
    dot = sum(heard * sent for heard, sent in unsaturated)
    if not square or not 0.08 * square <= dot <= 1.25 * square:
        return None
    gain = dot / square
    # Require actual saturation of the submitted waveform. A nearly constant
    # decoded frame is insufficient evidence of a clipped echo match.
    if sum(abs(gain * sent) >= limit for sent in reference) < len(observed) // 20:
        return None
    remaining = sum(
        (heard - max(-limit, min(limit, gain * sent))) ** 2
        for heard, sent in zip(observed, reference, strict=True)
    )
    return gain, 1 - remaining / energy


def _initial_mixed_gain(observed, reference):
    middle = len(observed) // 2
    gains = []
    for section in (slice(None, middle), slice(middle, None)):
        heard, sent = observed[section], reference[section]
        square = sum(value * value for value in sent)
        energy = sum(value * value for value in heard)
        dot = sum(one * other for one, other in zip(heard, sent, strict=True))
        if not square or not 0.08 * square <= dot <= 1.25 * square or dot * dot < 0.80 * square * energy:
            return None
        gains.append(dot / square)
    if abs(gains[0] - gains[1]) <= 0.10 * max(gains):
        return min(gains)
    return None


@dataclass
class _EchoMetrics:
    frames: int = 0
    samples: int = 0
    clipped_frames: int = 0
    continued_frames: int = 0
    mixed_frames: int = 0
    delayed_readback_frames: int = 0
    replaced_readback_frames: int = 0
    max_processing_ms: float = 0.0


class _EchoReference:
    """The submitted waveform and alignments of one reply."""

    def __init__(self, metrics, numeric):
        self.metrics = metrics
        self._numeric = numeric
        self.reset()

    def reset(self):
        self.reference: list[int] = []
        self.signs = b""
        self.chunks: deque[tuple[float, int]] = deque()
        self.first_sample = 0
        self.readback_until = 0.0
        self.alignment: tuple[TurnBinding, int, int, float, int | None] | None = None
        self._mixed_seed: tuple[TurnBinding, int, int, float] | None = None
        self._mixed_alignment = False
        self.last_mixed_sample = 0

    def _trim(self, now):
        removed = 0
        keep_readback = now < self.readback_until
        limit = _READBACK_HISTORY_SAMPLES if keep_readback else _HISTORY_SAMPLES
        while self.chunks and (
            len(self.reference) - removed > limit
            or (not keep_readback and now - self.chunks[0][0] > _HISTORY_SECONDS)
        ):
            removed += self.chunks.popleft()[1]
        if removed:
            del self.reference[:removed]
            self.signs = self.signs[removed:]
            self.first_sample += removed

    def keep_readback_until(self, expires):
        self.readback_until = expires

    def expire_readback(self, now):
        if self.readback_until and now >= self.readback_until:
            self.readback_until = 0.0
            self._trim(now)

    def _recent_start(self, now):
        if now >= self.readback_until:
            return 0
        samples = 0
        for submitted_at, length in reversed(self.chunks):
            if now - submitted_at > _HISTORY_SECONDS:
                break
            samples += length
            if samples >= _HISTORY_SAMPLES:
                break
        return len(self.reference) - min(samples, _HISTORY_SAMPLES)

    def submitted(self, data, at):
        decoded = decode_mulaw(data)
        self.reference.extend(decoded)
        self.signs += bytes(sample > 0 for sample in decoded)
        self.chunks.append((at, len(decoded)))
        self._trim(at)

    def reduce(self, frame: PcmFrame, now: float, *, replaced_readback: bool = False) -> PcmFrame:
        self._trim(now)
        if not self.reference or frame.start_sample % 2 or not 240 <= frame.samples <= 1280:
            return frame
        pcm = struct.unpack(f"<{frame.samples}h", frame.pcm)
        observed = pcm[::2]
        energy = sum(value * value for value in observed)
        quiet = energy < len(observed) * 300**2
        if quiet and (self.alignment is None or energy < len(observed) * 80**2):
            return frame
        recent = self._recent_start(now)
        # Quiet audio can carry audible echo inside an open capture. Only a
        # recent alignment can subtract it. Quiet input cannot seed a match.
        match = None if quiet else self._match(observed, energy)
        if match is not None:
            self._mixed_seed = None
            self._align(frame, match, mixed=False)
        else:
            match = self._continue_alignment(frame, observed)
            if match is not None:
                self.metrics.continued_frames += 1
            elif not quiet and not replaced_readback:
                match = self._match_mixed(frame, observed, energy, recent)
                if match is not None:
                    self._align(frame, match, mixed=True)
        if match is None:
            return frame
        start, gain, limit = match
        if start < recent:
            self.metrics.delayed_readback_frames += 1
        if replaced_readback:
            self.metrics.replaced_readback_frames += 1
        reference = self.reference[start : start + len(observed) + 1]
        if limit is not None:
            # The phone clips before we interpolate to 16 kHz.
            reference = [max(-limit, min(limit, round(gain * sample))) for sample in reference]
            gain = 1
            self.metrics.clipped_frames += 1
        residual = []
        for index, (here, after) in enumerate(zip(reference, reference[1:])):
            for sample, echo in ((pcm[index * 2], here), (pcm[index * 2 + 1], (here + after) // 2)):
                residual.append(max(-32768, min(32767, sample - round(gain * echo))))
        self.metrics.frames += 1
        self.metrics.samples += len(residual)
        if self._mixed_alignment:
            self.metrics.mixed_frames += 1
            self.last_mixed_sample = frame.start_sample + frame.samples
        return replace(frame, pcm=struct.pack(f"<{len(residual)}h", *residual))

    def _align(self, frame, match, *, mixed):
        start, gain, limit = match
        self.alignment = (frame.binding, frame.start_sample, self.first_sample + start, gain, limit)
        self._mixed_alignment = mixed

    def _match_mixed(self, frame, observed, energy, recent):
        np = self._numeric
        if np is None or len(self.reference) - recent <= len(observed):
            return None
        # The extended readback cache is for strong waveform matches and
        # their continuation. Keep the weaker mixed search in its normal window.
        reference = np.asarray(self.reference[recent:], dtype=np.float64)
        length = len(observed)
        # Leave one sample for interpolation at the end of the matched frame.
        dots = np.correlate(reference, np.asarray(observed, dtype=np.float64), mode="valid")[:-1]
        prefix = np.concatenate(([0.0], np.cumsum(reference * reference)))
        squares = prefix[length:-1] - prefix[: -length - 1]
        gains = np.divide(dots, squares, out=np.zeros_like(dots), where=squares > 0)
        scores = np.where((gains >= 0.08) & (gains <= 1.25), dots * gains / energy, 0)
        index = int(scores.argmax())
        if scores[index] < 0.42:
            return None
        start = recent + index
        offset = self.first_sample + start - frame.start_sample // 2
        gain = float(gains[index])
        prior = self._mixed_seed
        self._mixed_seed = frame.binding, frame.start_sample, offset, gain
        # An initial fit can stand on its own only when two disjoint parts
        # agree at the same strong alignment. Weaker fits need another frame.
        if self.alignment is None and scores[index] >= 0.94:
            initial_gain = _initial_mixed_gain(observed, self.reference[start : start + length])
            if initial_gain is not None:
                return start, initial_gain, None
        if prior is None:
            return None
        binding, position, prior_offset, prior_gain = prior
        if (
            binding == frame.binding
            and 0 < frame.start_sample - position <= _MIXED_CONFIRM_SAMPLES
            and offset == prior_offset
            and abs(prior_gain - gain) <= 0.30 * max(prior_gain, gain)
        ):
            return start, min(prior_gain, gain), None
        return None

    def _continue_alignment(self, frame, observed):
        if self.alignment is None:
            return None
        binding, input_start, output_start, gain, limit = self.alignment
        distance = frame.start_sample - input_start
        start = output_start + distance // 2 - self.first_sample
        if (
            binding != frame.binding
            or not 0 < distance <= _CONTINUATION_SAMPLES
            or start < 0
            or start + len(observed) >= len(self.reference)
        ):
            return None
        signal = [sample * gain for sample in self.reference[start : start + len(observed)]]
        if limit is not None:
            signal = [max(-limit, min(limit, sample)) for sample in signal]
        # The recent strong match supplies timing and amplitude. Check both
        # halves at that same position before subtracting from mixed speech.
        middle = len(observed) // 2
        for section in (slice(None, middle), slice(middle, None)):
            predicted, received = signal[section], observed[section]
            square = sum(sample * sample for sample in predicted)
            energy = sum(sample * sample for sample in received)
            dot = sum(a * b for a, b in zip(predicted, received, strict=True))
            if not square or not 0.75 * square <= dot <= 1.25 * square or dot * dot < 0.25 * square * energy:
                return None
        return start, gain, limit

    def _match(self, observed, energy):
        signs = bytes(sample > 0 for sample in observed)
        length = len(observed)
        last_start = len(self.reference) - length - 1
        best: tuple[int, float, int | None] | None = None
        best_score = 0.99
        checked: set[int] = set()
        peak = max(map(abs, observed))
        clipped = observed.count(peak) >= 3 and observed.count(-peak) >= 3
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
                            best, best_score = (start, dot / square, None), score
                    if clipped and best_score < 0.999:
                        fit = _clipped_fit(observed, reference, energy, peak)
                        if fit is not None:
                            gain, score = fit
                            if score >= best_score:
                                best, best_score = (start, gain, peak), score
                at = self.signs.find(anchor, at + 1, last_start + offset + _ANCHOR)
        return best


class PhoneEcho:
    """Filter current playback and at most one recently replaced readback."""

    def __init__(self):
        try:
            import numpy as np
        except ImportError:
            np = None
        self._metrics = _EchoMetrics()
        self._current = _EchoReference(self._metrics, np)
        self._previous_readback: _EchoReference | None = None

    @property
    def reference(self):
        return self._current.reference

    @property
    def last_mixed_sample(self):
        return self._current.last_mixed_sample

    def reset(self):
        self._current.reset()
        self._previous_readback = None

    def replace_reply(self, now):
        self.expire_readback(now)
        if self._current.readback_until and self.reference:
            # A caller can finish their correction while a delayed copy of
            # the prompt is still returning. Keep its alignment independent
            # of the new reply so this tail cannot become another caller turn.
            self._previous_readback = self._current
            self._current = _EchoReference(self._metrics, self._current._numeric)
        else:
            self._current.reset()

    def keep_readback_until(self, expires):
        self._previous_readback = None
        self._current.keep_readback_until(expires)

    def expire_readback(self, now):
        self._current.expire_readback(now)
        if self._previous_readback is not None and now >= self._previous_readback.readback_until:
            self._previous_readback = None

    def submitted(self, data, at):
        self._current.submitted(data, at)

    def reduce(self, frame: PcmFrame, now: float) -> PcmFrame:
        self.expire_readback(now)
        if not self.reference and self._previous_readback is None:
            return frame
        started = time.perf_counter()
        cleaned = self._current.reduce(frame, now)
        if cleaned is frame and self._previous_readback is not None:
            cleaned = self._previous_readback.reduce(frame, now, replaced_readback=True)
        self._metrics.max_processing_ms = max(
            self._metrics.max_processing_ms, (time.perf_counter() - started) * 1000
        )
        return cleaned

    def snapshot(self):
        return asdict(self._metrics)
