"""Optional local speech timing beside recognition; no playback or tool authority.

Audio/state/observations are ephemeral. A speech probability cannot establish
interruption intent, speaker identity, consent, emotion or urgency.
"""

from collections import deque
from dataclasses import dataclass
import hashlib
import math
from pathlib import Path
import queue
import threading
import time

from .audio import PcmFrame, TurnBinding


VERSION = "vance-local-speech-activity-v1"
MODEL_COMMIT = "066409f3d9db45a30d21dfcbf9147826ffdd7052"
MODEL_SHA256 = "1a153a22f4509e292a94e67d6f9b85e8deb25b4988682b7e174c65279d8788e3"
WINDOW_SAMPLES = 512


class SileroActivity:
    """One pinned CPU graph, independent recurrent state for every stream.

    No downloader or remote inference. Optional dependencies are loaded only
    after the explicitly supplied local graph's bytes have been verified.
    """

    def __init__(self, path):
        path = Path(path)
        if not path.is_file() or path.stat().st_size != 2327524:
            raise ValueError("activity-model-unavailable")
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() != MODEL_SHA256:
            raise ValueError("activity-model-hash")
        import numpy as np
        import onnxruntime as ort

        options = ort.SessionOptions()
        options.inter_op_num_threads = options.intra_op_num_threads = 1
        options.log_severity_level = 3
        self.session = ort.InferenceSession(data, providers=["CPUExecutionProvider"], sess_options=options)
        if [(r.name, r.type) for r in self.session.get_inputs()] != [
            ("input", "tensor(float)"),
            ("state", "tensor(float)"),
            ("sr", "tensor(int64)"),
        ]:
            raise ValueError("activity-model-contract")
        self.np = np

    def stream(self):
        return _SileroStream(self.session, self.np)


class _SileroStream:
    def __init__(self, session, np):
        self.session, self.np = session, np
        self.state = np.zeros((2, 1, 128), dtype=np.float32)
        self.context = np.zeros((1, 64), dtype=np.float32)
        self.closed = False

    def probability(self, pcm):
        if self.closed or type(pcm) is not bytes or len(pcm) != WINDOW_SAMPLES * 2:
            raise ValueError("activity-window")
        np = self.np
        values = np.frombuffer(pcm, dtype="<i2").astype(np.float32).reshape(1, -1) / 32768
        output, state = self.session.run(
            None,
            {
                "input": np.concatenate((self.context, values), axis=1),
                "state": self.state,
                "sr": np.array(16000, dtype=np.int64),
            },
        )
        if output.shape != (1, 1) or state.shape != (2, 1, 128) or not np.isfinite(state).all():
            raise ValueError("activity-provider-result")
        probability = float(output[0, 0])
        if not math.isfinite(probability) or not 0 <= probability <= 1:
            raise ValueError("activity-provider-result")
        self.state, self.context = state, values[:, -64:]
        return probability

    def close(self):
        self.closed = True
        self.state.fill(0)
        self.context.fill(0)


@dataclass(frozen=True)
class SpeechObservation:
    binding: TurnBinding
    phase: str
    start_sample: int
    end_sample: int
    observed_at: float
    source_end_at: float


class SpeechActivity:
    """A bounded nonblocking shadow worker for one immutable capture binding."""

    def __init__(self, binding, factory, *, current, clock=time.monotonic):
        if type(binding) is not TurnBinding:
            raise ValueError("activity-binding")
        self.binding, self.factory, self.current, self.clock = binding, factory, current, clock
        self.input: queue.Queue[PcmFrame] = queue.Queue(maxsize=3)
        self.output: deque[SpeechObservation] = deque(maxlen=8)
        self.lock = threading.Lock()
        self.stop = threading.Event()
        self.done = threading.Event()
        self.idle = threading.Event()
        self.idle.set()
        self.status = "shadow"
        self.counts = {"offered": 0, "processed": 0, "windows": 0, "stale": 0, "observations_dropped": 0}
        self.thread = threading.Thread(target=self._run, name="vance-local-activity", daemon=True)
        self.thread.start()

    def _valid(self):
        return not self.stop.is_set() and self.current(self.binding)

    def offer(self, frame):
        if (
            type(frame) is not PcmFrame
            or frame.binding != self.binding
            or len(frame.pcm) > 3200
            or not self._valid()
        ):
            return False
        self.idle.clear()
        try:
            self.input.put_nowait(frame)
            self.counts["offered"] += 1
            return True
        except queue.Full:
            self._fail("activity-backlog")
            return False

    def _fail(self, status):
        self.status = status
        self.stop.set()
        with self.lock:
            self.output.clear()

    def _run(self):
        stream = None
        buffer = bytearray()
        next_sample = 0
        position = 0
        voiced = silent = 0
        active = False
        origin = None
        try:
            stream = self.factory()
            while self._valid():
                try:
                    frame = self.input.get(timeout=0.05)
                except queue.Empty:
                    self.idle.set()
                    continue
                age = self.clock() - (frame.captured_at + frame.duration)
                if (
                    frame.start_sample != next_sample
                    or not -1.000001 <= age <= 0.75
                    or (
                        origin is not None
                        and abs(frame.captured_at - (origin + next_sample / 16000)) > 0.000001
                    )
                    or next_sample + frame.samples > 16000 * 180
                ):
                    self.counts["stale"] += 1
                    self._fail("activity-gap-or-stale")
                    break
                if origin is None:
                    origin = frame.captured_at
                next_sample += frame.samples
                buffer.extend(frame.pcm)
                while len(buffer) >= WINDOW_SAMPLES * 2 and self._valid():
                    pcm = bytes(buffer[: WINDOW_SAMPLES * 2])
                    del buffer[: WINDOW_SAMPLES * 2]
                    probability = stream.probability(pcm)
                    if (
                        type(probability) not in (int, float)
                        or not math.isfinite(probability)
                        or not 0 <= probability <= 1
                    ):
                        raise ValueError("activity-provider-result")
                    self.counts["windows"] += 1
                    position += WINDOW_SAMPLES
                    if self.clock() - (origin + position / 16000) > 0.75:
                        self.counts["stale"] += 1
                        self._fail("activity-gap-or-stale")
                        break
                    voiced = voiced + WINDOW_SAMPLES if probability >= 0.5 else 0
                    silent = silent + WINDOW_SAMPLES if probability < 0.35 else 0
                    phase = None
                    if not active and voiced >= 1536:  # 96 ms confirmed speech activity.
                        active, phase = True, "speech"
                    elif active and silent >= 3072:  # 192 ms below the release threshold.
                        active, phase = False, "silence"
                    if phase and self._valid():
                        observation = SpeechObservation(
                            self.binding,
                            phase,
                            max(0, position - (voiced if active else silent)),
                            position,
                            self.clock(),
                            origin + position / 16000,
                        )
                        with self.lock:
                            if self._valid():
                                if len(self.output) == self.output.maxlen:
                                    self.counts["observations_dropped"] += 1
                                self.output.append(observation)
                if not self.stop.is_set():
                    self.counts["processed"] += 1
                if self.input.empty():
                    self.idle.set()
        except Exception:
            self._fail("activity-unavailable")
        finally:
            buffer.clear()
            while True:
                try:
                    self.input.get_nowait()
                except queue.Empty:
                    break
            if stream is not None:
                try:
                    stream.close()
                except Exception:
                    pass
            self.done.set()
            self.idle.set()

    def drain(self):
        with self.lock:
            result = [
                r
                for r in self.output
                if self._valid()
                and self.clock() - r.observed_at <= 0.75
                and self.clock() - r.source_end_at <= 0.75
            ]
            self.output.clear()
            return result

    def close(self, timeout=0):
        if not self.stop.is_set():
            self._fail("closed")
        self.thread.join(timeout)
        return self.done.is_set()

    def snapshot(self):
        return {"mode": self.status, **self.counts, "cleanup_complete": self.done.is_set()}
