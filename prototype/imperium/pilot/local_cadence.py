"""Opt-in local acoustic timing adapter; no emotion, identity or tool inference.

The only outputs are the existing reversible cadence adjustments. A pinned
local VAD measures speech/silence; PCM and short-lived scalar windows remain
in RAM. A host must explicitly admit a single-source local capture and retire
it on overlap, echo, speaker/context change, or consent withdrawal. A mono
microphone by itself cannot reliably establish speaker count or identity.
"""

from collections import deque
from dataclasses import dataclass
import math
from queue import Empty, Full, Queue
from statistics import median
import struct
import threading
import time

from .audio import PcmFrame, SAMPLE_RATE, TurnBinding
from .expression import CadenceAdjustment
from .voice_activity import WINDOW_SAMPLES


PROTOCOL = "vance-local-acoustic-cadence-v1"
MAX_FRAME_BYTES = 3200
MAX_AUDIO_SAMPLES = SAMPLE_RATE * 30
MAX_WINDOW_AGE = 1.5
_WINDOW_COUNT = 192  # 6.144 seconds at 32 ms per VAD window
_MEASUREMENT_STEP = 4


@dataclass(frozen=True)
class _Window:
    phase: str
    rms: float
    clipped: int
    end_at: float


@dataclass(frozen=True)
class _MeasuredCadence:
    binding: TurnBinding
    captured_end_at: float
    extra_silence_ms: int
    speed_factor: float


def _measure(windows, binding):
    """Reject ambiguous/noisy windows before considering internal speech gaps.

    A pause requires speech on both sides. Trailing silence, low volume by
    itself, background noise, or uncertain VAD never suggests a change.
    """
    if len(windows) < 32:
        return None
    speech = [window.rms for window in windows if window.phase == "speech"]
    quiet = [window.rms for window in windows if window.phase == "quiet"]
    ambiguity = len(windows) - len(speech) - len(quiet)
    if (
        len(speech) < 20
        or len(quiet) < 10
        or ambiguity / len(windows) > 0.35
        or any(window.clipped > 5 for window in windows)
        or median(speech) < 100
    ):
        return None
    # A robust speech/quiet energy comparison is a reliability gate, not a
    # vocal characteristic or confidence in the person's mental state.
    quiet_floor = max(1.0, sorted(quiet)[math.floor((len(quiet) - 1) * 0.75)])
    if median(speech) / quiet_floor < 4:
        return None
    phases = [window.phase for window in windows]
    gaps = []
    index = 0
    while index < len(phases):
        if phases[index] != "quiet":
            index += 1
            continue
        start = index
        while index < len(phases) and phases[index] == "quiet":
            index += 1
        length = index - start
        # A measured 160–900 ms internal pause, with at least 128 ms
        # of speech in the adjacent 512 ms on each side. The exact timing
        # is approximate because VAD has its own transition hysteresis.
        if (
            5 <= length <= 28
            and phases[max(0, start - 16) : start].count("speech") >= 4
            and phases[index : index + 16].count("speech") >= 4
        ):
            gaps.append(length)
    if len(gaps) < 2:
        return None
    duty = len(speech) / len(windows)
    # An unusually fragmented rhythm earns at most 200 ms more patience.
    # Slow delivery is narrower still, never derived from amplitude alone.
    return _MeasuredCadence(binding, windows[-1].end_at, 200, 0.9 if len(gaps) >= 3 and duty <= 0.65 else 1.0)


class LocalAcousticCadence:
    """One bounded, isolated capture. Optional VAD factory may be SileroActivity.

    ``opt_in`` is independent from Hume/network consent. ``current`` and
    ``reliable_source`` are trusted host gates, not model output. A caller
    must mark source uncertainty before offering a known mixed/echo window.
    """

    def __init__(self, binding, factory, *, opt_in=False, current, reliable_source, clock=time.monotonic):
        if type(binding) is not TurnBinding or not callable(current) or not callable(reliable_source):
            raise ValueError("local-cadence-binding")
        self.binding, self.factory = binding, factory
        self.current, self.reliable_source, self.clock = current, reliable_source, clock
        self.input = Queue(maxsize=3)
        self.lock = threading.Lock()
        self.stop = threading.Event()
        self.done = threading.Event()
        self.idle = threading.Event()
        self.idle.set()
        self.cue = None
        self.next_sample = 0
        self.anchor = None
        self.counts = {"offered": 0, "processed": 0, "windows": 0, "dropped": 0}
        self.thread = None
        self.status = "off"
        if opt_in is True and factory is not None and self._permitted():
            self.status = "local-shadow"
            self.thread = threading.Thread(target=self._run, name="vance-local-cadence", daemon=True)
            self.thread.start()
        else:
            self.done.set()

    @property
    def enabled(self):
        return self.status == "local-shadow" and not self.stop.is_set()

    def _permitted(self):
        try:
            return self.current(self.binding) is True and self.reliable_source(self.binding) is True
        except Exception:
            return False

    def _valid(self):
        return self.enabled and self._permitted()

    def _retire(self, reason):
        self.stop.set()
        with self.lock:
            self.status = reason
            self.cue = None
        while True:
            try:
                self.input.get_nowait()
            except Empty:
                break
        self.idle.set()

    def offer(self, frame, *, source_reliable=True):
        """Nonblocking; no dropped frame may be silently attached to this turn."""
        if not self.enabled:
            return False
        if (
            type(frame) is not PcmFrame
            or frame.binding != self.binding
            or not 0 < len(frame.pcm) <= MAX_FRAME_BYTES
        ):
            # An old capture must never retire or contaminate the new one.
            self.counts["dropped"] += 1
            return False
        if not self._permitted() or source_reliable is not True:
            self._retire("local-cadence-source-uncertain")
            return False
        now = self.clock()
        if not -0.2 <= now - (frame.captured_at + frame.duration) <= MAX_WINDOW_AGE:
            self._retire("local-cadence-stale-frame")
            return False
        if self.anchor is None:
            self.anchor = frame.captured_at
        if (
            frame.start_sample != self.next_sample
            or frame.start_sample + frame.samples > MAX_AUDIO_SAMPLES
            or abs(frame.captured_at - self.anchor - frame.start_sample / SAMPLE_RATE) > 0.05
        ):
            self._retire("local-cadence-discontinuous")
            return False
        self.next_sample += frame.samples
        self.idle.clear()
        try:
            self.input.put_nowait(frame)
            self.counts["offered"] += 1
            return True
        except Full:
            self._retire("local-cadence-backlog")
            return False

    def _run(self):
        recognizer = None
        pending = bytearray()
        windows = deque(maxlen=_WINDOW_COUNT)
        cursor = 0
        try:
            recognizer = self.factory.stream()
            while self._valid():
                try:
                    frame = self.input.get(timeout=0.05)
                except Empty:
                    self.idle.set()
                    continue
                if not self._valid():
                    break
                pending.extend(frame.pcm)
                while len(pending) >= WINDOW_SAMPLES * 2:
                    if not self._valid():
                        break
                    pcm = bytes(pending[: WINDOW_SAMPLES * 2])
                    del pending[: WINDOW_SAMPLES * 2]
                    probability = float(recognizer.probability(pcm))
                    if not math.isfinite(probability) or not 0 <= probability <= 1:
                        raise ValueError("local-cadence-vad-result")
                    values = tuple(value for (value,) in struct.iter_unpack("<h", pcm))
                    rms = math.sqrt(sum(value * value for value in values) / WINDOW_SAMPLES)
                    clipped = sum(abs(value) >= 32760 for value in values)
                    cursor += WINDOW_SAMPLES
                    phase = (
                        "speech" if probability >= 0.65 else "quiet" if probability <= 0.35 else "ambiguous"
                    )
                    windows.append(_Window(phase, rms, clipped, self.anchor + cursor / SAMPLE_RATE))
                    self.counts["windows"] += 1
                    if self.counts["windows"] % _MEASUREMENT_STEP == 0:
                        cue = _measure(tuple(windows), self.binding)
                        valid = self._valid()
                        with self.lock:
                            self.cue = cue if valid and self.enabled else None
                self.counts["processed"] += 1
                if self.input.empty():
                    self.idle.set()
            if self.enabled:
                self._retire("local-cadence-context-retired")
        except Exception:
            self._retire("local-cadence-unavailable")
        finally:
            pending.clear()
            windows.clear()
            if recognizer is not None:
                try:
                    recognizer.close()
                except Exception:
                    pass
            self.done.set()
            self.idle.set()

    def delivery(self, binding, communication, *, explicit_patience=False, allow=True):
        """Current reversible adjustment only; explicit user preferences win."""
        if allow is not True:
            self._retire("local-cadence-opted-out")
            return CadenceAdjustment()
        if (
            binding != self.binding
            or not self._valid()
            or self.counts["offered"] - self.counts["processed"] > 1
            or not self.lock.acquire(blocking=False)
        ):
            return CadenceAdjustment()
        try:
            cue = self.cue
        finally:
            self.lock.release()
        if cue is None or not self._valid() or not 0 <= self.clock() - cue.captured_end_at <= MAX_WINDOW_AGE:
            return CadenceAdjustment()
        try:
            voice = communication["voice"]
            if type(voice["speed_explicit"]) is not bool or type(explicit_patience) is not bool:
                return CadenceAdjustment()
            return CadenceAdjustment(
                extra_silence_ms=0
                if explicit_patience or voice["patience_ms"] is not None
                else cue.extra_silence_ms,
                speed_factor=1.0 if voice["speed_explicit"] else cue.speed_factor,
            )
        except (KeyError, TypeError):
            return CadenceAdjustment()

    def snapshot(self):
        """Operational evidence only: never raw PCM, pitch, pauses or scores."""
        return {"protocol": PROTOCOL, "mode": self.status, **self.counts}

    def close(self, timeout=0.2):
        self._retire("local-cadence-closed")
        if self.thread is not None:
            self.thread.join(max(0, min(1, timeout)))
        return self.done.is_set()
