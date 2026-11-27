"""Bounded local decoder work, isolated from voice controls and action authority."""

from collections import deque
from dataclasses import dataclass, field
import math
import threading
import time

from .audio import PcmFrame


_QUEUED_FRAMES = 8
_QUEUED_RESULTS = 8
# A decoder may receive less CPU under inference/browser contention. Keep a
# separate, generous but finite wall bound; a native call that stalls cannot
# leave the authenticated control/UI path in "preparing" indefinitely.
PREPARATION_WALL_SECONDS = 30.0
PREPARATION_CPU_SECONDS = 5.0
_PREPARATION_ERRORS = {
    "capture-recognition-prepare-deadline": "deadline",
    "capture-recognition-prepare-cpu-budget": "cpu-budget",
    "capture-recognition-prepare-cancelled": "cancelled",
}


class RecognitionError(ValueError):
    """Fixed categories only; never decoder text, PCM or provider exceptions."""


@dataclass(frozen=True)
class RecognitionResult:
    serial: int
    capture: str
    kind: str
    source_end_sample: int = 0
    final: bool = False
    text: str = field(default="", repr=False)
    timing: dict = field(default_factory=dict)
    error: str | None = None
    ready_at: float | None = None
    word_confidences: tuple[float, ...] = field(default=(), repr=False)


class RecognitionWorker:
    """One decoder thread; ordinary partials can pipeline in a bounded result queue.

    Interruption watches and segment boundaries wait for the host. Reset, feed
    and flush stay ordered. Cancellation fences an in-flight native call's result.
    """

    def __init__(
        self,
        decoder=None,
        *,
        decoder_factory=None,
        clock=time.monotonic,
        on_closed=lambda: None,
        prewarmed=False,
        preparation_timeout=PREPARATION_WALL_SECONDS,
    ):
        if (decoder is None) == (decoder_factory is None) or (
            decoder_factory is not None and (not callable(decoder_factory) or prewarmed)
        ):
            raise RecognitionError("capture-recognition-invalid-decoder")
        if (
            type(preparation_timeout) not in (int, float)
            or not math.isfinite(preparation_timeout)
            or not 0 < preparation_timeout <= PREPARATION_WALL_SECONDS
        ):
            raise RecognitionError("capture-recognition-invalid-preparation-budget")
        self.decoder, self.clock, self.on_closed = decoder, clock, on_closed
        self.decoder_factory = decoder_factory
        self.condition = threading.Condition()
        self.queue: deque = deque()
        self.results: deque[RecognitionResult] = deque()
        self.serial = 0
        self.capture = self.binding = None
        self.closed = self.failed = self.finishing = False
        self.ordered_host = True
        self.waiting = None
        self.waiting_since = None
        self.segment_reset = False
        self.busy = False
        self.operation = None
        self.last_decode_serial = 0
        self.done = threading.Event()
        self.counts = {"offered": 0, "decoded": 0, "discarded": 0, "failures": 0}
        self.times = {
            "last_decode_ms": 0.0,
            "max_decode_ms": 0.0,
            "last_frame_age_ms": None,
            "last_queued_frame_age_ms": None,
            "last_feed_queue_wait_ms": None,
            "max_feed_queue_wait_ms": 0.0,
            "last_host_ack_wait_ms": None,
            "max_host_ack_wait_ms": 0.0,
        }
        self.last_error = None
        self.preparation_state = (
            "preparing"
            if decoder_factory is not None or (not prewarmed and callable(getattr(decoder, "prepare", None)))
            else "ready"
        )
        self.preparation_started = time.perf_counter()
        self.preparation_deadline = time.monotonic() + preparation_timeout
        self.preparation_cancel = threading.Event()
        self.preparation_ms = None
        self.preparation_reason = None
        self.preparation_worker_ms = None
        self.preparation_worker_cpu_ms = None
        self.thread = threading.Thread(target=self._run, name="vance-local-recognition", daemon=True)
        self.thread.start()

    def _clear(self):
        self.counts["discarded"] += len(self.queue) + len(self.results)
        self.queue.clear()
        self.results.clear()
        self.waiting = None
        self.waiting_since = None
        self.segment_reset = False

    def start(self, capture, binding, *, ordered_host=True):
        with self.condition:
            self._expire_preparation_locked()
            if self.closed or self.done.is_set() or self.preparation_state == "unavailable":
                raise RecognitionError("capture-recognition-unavailable")
            if self.preparation_state != "ready":
                raise RecognitionError("capture-recognition-preparing")
            self.serial += 1
            self._clear()
            self.capture, self.binding = capture, binding
            self.ordered_host = ordered_host
            self.failed = self.finishing = False
            self.last_error = None
            self.queue.append((self.serial, capture, "reset", None, None))
            self.condition.notify_all()

    def cancel(self):
        with self.condition:
            self.serial += 1
            self._clear()
            self.capture = self.binding = None
            self.finishing = False
            if not self.closed and not self.done.is_set() and self.preparation_state == "ready":
                self.queue.append((self.serial, None, "reset", None, None))
            self.condition.notify_all()

    def offer(self, capture, frame):
        with self.condition:
            if self.closed or self.failed or capture != self.capture or self.finishing:
                return False
            if type(frame) is not PcmFrame or len(frame.pcm) > 3200:
                raise RecognitionError("capture-recognition-frame")
            if frame.binding != self.binding:
                raise RecognitionError("capture-recognition-binding")
            if len(self.queue) >= _QUEUED_FRAMES:
                raise RecognitionError("capture-recognition-backlog")
            self.queue.append((self.serial, capture, "feed", frame, self.clock()))
            self.counts["offered"] += 1
            self.condition.notify_all()
            return True

    def finish(self, capture):
        with self.condition:
            if self.closed or self.failed or capture != self.capture or self.finishing:
                return False
            # Finish is a single control entry behind accepted audio. It never
            # requires a free media slot or lets later media enter this capture.
            self.finishing = True
            self.queue.append((self.serial, capture, "flush", None, None))
            self.condition.notify_all()
            return True

    def drain(self):
        with self.condition:
            result = list(self.results)
            self.results.clear()
            return result

    def pending(self):
        with self.condition:
            self._expire_preparation_locked()
            return bool(
                (self.preparation_state == "preparing" and not self.closed)
                or self.queue
                or self.results
                or self.busy
                or self.waiting is not None
            )

    def _finish_preparation_locked(self, reason):
        # State, elapsed time and reason are one immutable terminal projection.
        # A worker returning after a host timeout or session close cannot revive it.
        if self.preparation_state != "preparing":
            return
        self.preparation_ms = max(0.0, (time.perf_counter() - self.preparation_started) * 1000)
        self.preparation_reason = reason
        self.preparation_state = "unavailable" if reason else "ready"
        if reason:
            self.preparation_cancel.set()
            self.failed = True
            self.last_error = "capture-recognition-unavailable"
        self.condition.notify_all()

    def _expire_preparation_locked(self):
        if self.preparation_state == "preparing" and time.monotonic() >= self.preparation_deadline:
            self._finish_preparation_locked("deadline")

    def readiness(self):
        with self.condition:
            self._expire_preparation_locked()
            return {
                "state": "unavailable" if self.closed else self.preparation_state,
                "elapsed_ms": self.preparation_ms,
                "reason": self.preparation_reason or ("closed" if self.closed else None),
            }

    def current(self, result):
        with self.condition:
            return not self.closed and result.serial == self.serial and result.capture == self.capture

    def acknowledge(self, result, *, reset_segment=False):
        with self.condition:
            if self.waiting is result:
                if self.waiting_since is not None:
                    elapsed = max(0.0, (self.clock() - self.waiting_since) * 1000)
                    self.times["last_host_ack_wait_ms"] = elapsed
                    self.times["max_host_ack_wait_ms"] = max(self.times["max_host_ack_wait_ms"], elapsed)
                self.waiting = None
                self.waiting_since = None
                self.segment_reset = reset_segment
                self.condition.notify_all()

    def fresh(self, frame):
        if frame is None:
            return True
        age = self.clock() - frame.captured_at
        with self.condition:
            self.times["last_frame_age_ms"] = age * 1000 if math.isfinite(age) else None
        return -1.000001 <= age <= 1.000001

    def _timing(self):
        method = getattr(self.decoder, "timing", None)
        try:
            raw = method() if callable(method) else {}
            return {
                key: raw[key]
                for key in ("asr_feed_ms", "asr_feed_calls", "asr_flush_ms")
                if type(raw.get(key)) in (int, float) and math.isfinite(raw[key]) and 0 <= raw[key] <= 3600000
            }
        except Exception:
            return {}

    def _publish(self, result):
        with self.condition:
            if self.closed or result.serial != self.serial or result.capture != self.capture:
                self.counts["discarded"] += 1
                return False
            self.results.append(result)
            if (
                not self.ordered_host
                and result.kind == "feed"
                and result.error is None
                and not result.final
                and len(self.results) < _QUEUED_RESULTS
            ):
                return False
            self.waiting = result
            self.waiting_since = self.clock()
            while self.waiting is result and not self.closed:
                self.condition.wait()
            reset_segment, self.segment_reset = self.segment_reset, False
            return reset_segment

    def _run(self):
        try:
            with self.condition:
                if self.closed or self.preparation_state == "unavailable":
                    return
            if self.preparation_state == "preparing":
                began, cpu_began = time.perf_counter(), time.thread_time()
                reason = None
                try:
                    if self.preparation_cancel.is_set():
                        raise RecognitionError("capture-recognition-prepare-cancelled")
                    if time.monotonic() >= self.preparation_deadline:
                        raise RecognitionError("capture-recognition-prepare-deadline")
                    if self.decoder_factory is not None:
                        self.decoder = self.decoder_factory()
                        self.decoder_factory = None
                    if self.preparation_cancel.is_set():
                        raise RecognitionError("capture-recognition-prepare-cancelled")
                    if time.monotonic() >= self.preparation_deadline:
                        raise RecognitionError("capture-recognition-prepare-deadline")
                    if time.thread_time() - cpu_began >= PREPARATION_CPU_SECONDS:
                        raise RecognitionError("capture-recognition-prepare-cpu-budget")
                    controlled = getattr(self.decoder, "prepare_controlled", None)
                    prepare = getattr(self.decoder, "prepare", None)
                    if callable(controlled):
                        controlled(self.preparation_cancel.is_set, self.preparation_deadline)
                    elif callable(prepare):
                        prepare()
                    if self.decoder is None:
                        raise RecognitionError("capture-recognition-invalid-decoder")
                    if time.thread_time() - cpu_began >= PREPARATION_CPU_SECONDS:
                        raise RecognitionError("capture-recognition-prepare-cpu-budget")
                except Exception as error:
                    reason = (
                        _PREPARATION_ERRORS.get(str(error), "native-error")
                        if type(error) is RecognitionError
                        else "native-error"
                    )
                finally:
                    with self.condition:
                        self.preparation_worker_ms = max(0.0, (time.perf_counter() - began) * 1000)
                        self.preparation_worker_cpu_ms = max(0.0, (time.thread_time() - cpu_began) * 1000)
                        self._expire_preparation_locked()
                        self._finish_preparation_locked("cancelled" if self.closed else reason)
                with self.condition:
                    if self.closed or self.preparation_state != "ready":
                        return
            while True:
                with self.condition:
                    while not self.queue and not self.closed:
                        self.condition.wait()
                    if self.closed:
                        return
                    serial, capture, kind, frame, queued_at = self.queue.popleft()
                    self.busy = True
                    self.operation = kind
                    if queued_at is not None:
                        elapsed = max(0.0, (self.clock() - queued_at) * 1000)
                        self.times["last_queued_frame_age_ms"] = (queued_at - frame.captured_at) * 1000
                        self.times["last_feed_queue_wait_ms"] = elapsed
                        self.times["max_feed_queue_wait_ms"] = max(
                            self.times["max_feed_queue_wait_ms"], elapsed
                        )
                reset_segment = False
                try:
                    if kind == "reset":
                        self.decoder.reset()
                        continue
                    if kind == "feed" and not self.fresh(frame):
                        raise RecognitionError("capture-recognition-stale")
                    began = time.perf_counter()
                    if kind == "feed":
                        final, text = self.decoder.feed(frame.pcm)
                    else:
                        final, text = True, self.decoder.flush()
                    elapsed = (time.perf_counter() - began) * 1000
                    with self.condition:
                        self.times["last_decode_ms"] = elapsed
                        self.times["max_decode_ms"] = max(self.times["max_decode_ms"] or 0.0, elapsed)
                        self.counts["decoded"] += kind == "feed"
                        self.last_decode_serial = serial
                    if type(text) is not str or len(text) > 2000 or "\x00" in text:
                        raise RecognitionError("capture-transcript-bounds")
                    source_end = frame.start_sample + frame.samples if frame is not None else 0
                    result = RecognitionResult(
                        serial,
                        capture,
                        kind,
                        source_end,
                        bool(final),
                        text,
                        self._timing(),
                        ready_at=self.clock(),
                        word_confidences=getattr(self.decoder, "word_confidences", ()) if final else (),
                    )
                    frame = None
                    reset_segment = self._publish(result)
                    if reset_segment:
                        self.decoder.reset()
                except Exception as error:
                    code = (
                        str(error)
                        if isinstance(error, RecognitionError)
                        and str(error) in {"capture-recognition-stale", "capture-transcript-bounds"}
                        else "capture-recognition-failed"
                    )
                    with self.condition:
                        if serial != self.serial or self.closed:
                            continue
                        self.counts["failures"] += 1
                        self.last_error = code
                        self.failed = True
                        self.queue.clear()
                    self._publish(RecognitionResult(serial, capture, kind, error=code, timing=self._timing()))
                finally:
                    with self.condition:
                        self.busy = False
                        self.operation = None
        finally:
            try:
                self.decoder.reset()
            except Exception:
                pass
            self.decoder = None
            self.decoder_factory = None
            with self.condition:
                self._clear()
                self.closed = True
                self.capture = self.binding = None
            self.done.set()
            self.on_closed()

    def close(self, timeout=0.1):
        with self.condition:
            self._expire_preparation_locked()
            self._finish_preparation_locked("cancelled")
            self.preparation_cancel.set()
            self.closed = True
            self.serial += 1
            self._clear()
            self.capture = self.binding = None
            self.condition.notify_all()
        return self.done.wait(timeout)

    def snapshot(self):
        with self.condition:
            self._expire_preparation_locked()
            return {
                **self.counts,
                **self.times,
                "queued": len(self.queue),
                "queued_results": len(self.results),
                "waiting_for_host": self.waiting is not None,
                "busy": self.busy,
                "operation": self.operation,
                "serial": self.serial,
                "last_decode_serial": self.last_decode_serial,
                "closed": self.closed,
                "done": self.done.is_set(),
                "failure": self.last_error,
                "preparation_state": self.preparation_state,
                "preparation_ms": self.preparation_ms,
                "preparation_reason": self.preparation_reason,
                "preparation_worker_ms": self.preparation_worker_ms,
                "preparation_worker_cpu_ms": self.preparation_worker_cpu_ms,
            }
