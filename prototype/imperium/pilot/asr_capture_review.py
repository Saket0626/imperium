"""Ephemeral optional transcript review for one authenticated local capture.

The primary capture/recognizer continues normally. This coordinator copies
only eligible, contiguous PCM into bounded RAM; no recording/spooling, queue,
provider request or tool authority. The handler (not the worker) polls and may
present a disagreement only while the exact manual transcript review remains
current. A native final decode cannot be cancelled mid-call; retirement drops
its output and refuses additional capture buffering until it returns.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import math
import threading
import time
from typing import Callable

from .asr_final_review import (
    MAX_PCM,
    MAX_REVIEW_SECONDS,
    FinalRecognitionObservation,
    FinalRecognitionReviewer,
)
from .audio import PcmFrame, TurnBinding
from .voice_capture import CAPTURE_ID

TRANSCRIPT_SHADOW_PROTOCOL = "vance-transcript-shadow-v1"


@dataclass(frozen=True)
class CaptureReviewScope:
    binding: TurnBinding
    capture: str
    generation: int
    context_generation: int
    epoch: int

    def __post_init__(self):
        if (
            type(self.binding) is not TurnBinding
            or type(self.capture) is not str
            or not CAPTURE_ID.fullmatch(self.capture)
            or any(
                type(number) is not int or not 0 <= number < 2**53
                for number in (self.generation, self.context_generation, self.epoch)
            )
        ):
            raise ValueError("asr-review-scope-invalid")


@dataclass(frozen=True)
class CaptureReviewSuggestion:
    scope: CaptureReviewScope
    primary: str = field(repr=False)
    alternate: str = field(repr=False)
    comparison: str
    elapsed_ms: float


class CaptureShadowCoordinator:
    """One bounded capture / one final worker, with no pending work queue."""

    def __init__(self, reviewer: FinalRecognitionReviewer, *, clock=time.monotonic):
        if not isinstance(reviewer, FinalRecognitionReviewer) or not callable(clock):
            raise ValueError("asr-capture-review-configuration")
        self._reviewer = reviewer
        self._clock = clock
        self._lock = threading.Lock()
        self._closed = False
        self._scope: CaptureReviewScope | None = None
        self._buffer = bytearray()
        self._review: tuple[CaptureReviewScope, str, float] | None = None
        self._result: CaptureReviewSuggestion | None = None
        self._worker: threading.Thread | None = None
        self._counts = {
            "started": 0,
            "offered_frames": 0,
            "overflow_or_gap": 0,
            "busy_dropped": 0,
            "launched": 0,
            "published": 0,
            "discarded": 0,
        }

    def _retire_locked(self):
        if self._scope is not None or self._review is not None or self._result is not None:
            self._counts["discarded"] += 1
        self._scope = None
        self._buffer.clear()
        self._review = None
        self._result = None

    def begin(self, scope: CaptureReviewScope):
        """Called only for a host-approved private/manual (non-watch) capture."""
        if type(scope) is not CaptureReviewScope:
            raise ValueError("asr-review-scope-invalid")
        with self._lock:
            self._retire_locked()
            if self._closed:
                return False
            if self._worker is not None:
                self._counts["busy_dropped"] += 1
                return False
            self._scope = scope
            self._counts["started"] += 1
            return True

    def offer(self, scope: CaptureReviewScope, frame: PcmFrame):
        """Mirror only the exact frames already admitted to the primary decoder."""
        with self._lock:
            if self._closed or self._scope != scope:
                return False  # Late/foreign frames cannot destroy another capture.
            if (
                type(frame) is not PcmFrame
                or frame.binding != scope.binding
                or frame.start_sample != len(self._buffer) // 2
                or len(self._buffer) + len(frame.pcm) > MAX_PCM
            ):
                self._counts["overflow_or_gap"] += 1
                self._retire_locked()
                return False
            self._buffer.extend(frame.pcm)
            self._counts["offered_frames"] += 1
            return True

    def _fresh(self, completed_at):
        try:
            now = self._clock()
            return (
                type(now) in (int, float)
                and math.isfinite(now)
                and 0 <= now - completed_at < MAX_REVIEW_SECONDS
            )
        except Exception:
            return False

    def _current_job(self, job: tuple[CaptureReviewScope, str, float]):
        with self._lock:
            return not self._closed and self._review is job and self._fresh(job[2])

    def _decode(self, job: tuple[CaptureReviewScope, str, float], pcm: bytes, critical_detail: bool):
        scope, primary, completed_at = job
        observation: FinalRecognitionObservation | None = None
        try:
            observation = self._reviewer.observe(
                scope.binding,
                pcm,
                primary,
                completed_at=completed_at,
                current=lambda binding: binding == scope.binding and self._current_job(job),
                critical_detail=critical_detail,
            )
        except Exception:
            # Optional native failure cannot disturb the primary transcript.
            pass
        finally:
            with self._lock:
                if (
                    not self._closed
                    and self._review is job
                    and self._fresh(completed_at)
                    and observation is not None
                    and observation.binding == scope.binding
                    and observation.primary == primary
                    and observation.alternate
                    and observation.comparison not in ("agree", "equivalent-clock-format", "alternate-empty")
                ):
                    self._result = CaptureReviewSuggestion(
                        scope, primary, observation.alternate, observation.comparison, observation.elapsed_ms
                    )
                elif self._review is job:
                    self._review = None
                    self._counts["discarded"] += 1
                self._worker = None

    def finish(self, scope: CaptureReviewScope, primary: str, *, completed_at, critical_detail=False):
        """Seal a final Vosk capture; the user is already in manual review."""
        if (
            type(scope) is not CaptureReviewScope
            or type(primary) is not str
            or not 1 <= len(primary) <= 2000
            or "\x00" in primary
            or type(completed_at) not in (int, float)
            or not math.isfinite(completed_at)
            or completed_at < 0
            or type(critical_detail) is not bool
        ):
            raise ValueError("asr-review-finish-invalid")
        with self._lock:
            if self._closed or self._scope != scope:
                return False
            if self._worker is not None or not self._buffer or not self._fresh(completed_at):
                self._retire_locked()
                return False
            pcm = bytes(self._buffer)
            self._buffer.clear()
            self._scope = None
            job = (scope, primary, completed_at)
            self._review = job
            worker = threading.Thread(
                target=self._decode,
                args=(job, pcm, critical_detail),
                name="local-asr-final-review",
                daemon=True,
            )
            self._worker = worker
            try:
                worker.start()
            except RuntimeError:
                self._worker = None
                self._retire_locked()
                return False
            self._counts["launched"] += 1
            return True

    def retire(self, scope: CaptureReviewScope | None = None):
        """On edit/submit/interrupt/context change, discard current data/result.

        Optional exact scope prevents an old dismissal from affecting a newer
        capture. Retirement never alters the separate primary review or work.
        """
        with self._lock:
            if (
                scope is not None
                and self._scope != scope
                and (self._review is None or self._review[0] != scope)
            ):
                return False
            self._retire_locked()
            return True

    def poll(self, scope: CaptureReviewScope, primary: str, *, current: Callable[[CaptureReviewScope], bool]):
        """Host-thread only: take at most one still-current nonbinding suggestion."""
        with self._lock:
            job = self._review
            if job is None or job[0] != scope:
                return None
            if job[1] != primary:
                self._retire_locked()  # edit within this exact review
                return None
            if self._closed or not self._fresh(job[2]):
                self._retire_locked()
                return None
        try:
            allowed = current(scope) is True
        except Exception:
            allowed = False
        with self._lock:
            if self._review is not job:
                return None
            if not allowed or self._closed or not self._fresh(job[2]):
                self._retire_locked()
                return None
            if self._result is None:
                return None
            result = self._result
            self._review = None
            self._result = None
            self._counts["published"] += 1
            return result

    def snapshot(self):
        """Only process state counters, never user text, audio or scopes."""
        with self._lock:
            return {
                **self._counts,
                "buffered_bytes": len(self._buffer),
                "capturing": self._scope is not None,
                "review_pending": self._review is not None,
                "worker_busy": self._worker is not None,
                "closed": self._closed,
            }

    def close(self, timeout=0.1):
        with self._lock:
            self._closed = True
            self._retire_locked()
            worker = self._worker
        self._reviewer.close()
        if worker is not None and worker is not threading.current_thread():
            worker.join(timeout)
        # In-flight native memory is bounded and cannot publish after close.
        with self._lock:
            return self._worker is None
