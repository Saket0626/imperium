"""Opt-in, replaceable expression sidecar. No tools, memory writes or action authority.

The protocol is Hume Expression Measurement v1, not retired EVI prosody messages.
Actual network media needs a separate one-use permit for access, consent, verified
zero-cost resources and retention. Presentation preferences cannot supply it.
"""

from collections import deque
from dataclasses import dataclass, field
import json
import logging
import math
import queue
import threading
import time
from typing import Protocol
import uuid

from .audio import PcmFrame, SAMPLE_RATE, TurnBinding


ENDPOINT = "wss://api.cloud.hume.ai/v1/expression/audio/realtime"
_AUDIO = {"type": "audio/pcm", "encoding": "s16le", "sample_rate": SAMPLE_RATE, "channels": 1}
_MAX_WINDOW_MS = 10000
_CUE_MAX_AGE_SECONDS = 1.5
_PACING_JITTER_SECONDS = 0.025
_UNRELIABLE_RECORDING = ("multiple speakers", "in a crowd", "background noise", "unintelligible")
_WORKER_SLOTS = threading.BoundedSemaphore(2)


class AnalysisUnavailable(Exception):
    """Safe fixed category only; never carry a socket exception, key or raw media."""


class ExpressionTransport(Protocol):
    network: bool

    def open(self): ...
    def send(self, value: str | bytes): ...
    def receive(self, timeout: float) -> str | None: ...
    def close(self): ...


class AnalysisPermit:
    """Ephemeral session-bound authorization, issued outside conversational input.

    A permit funds at most one provider session; failures cannot reconnect/rebill
    it automatically. Media is capped within the explicitly verified free allowance.
    None of these proofs is inferred from a style, expression score or stored memory.
    """

    def __init__(
        self,
        session,
        *,
        expires_at,
        max_audio_ms=10000,
        consent_id=None,
        access_verified=False,
        zero_cost_verified=False,
        retention_verified=False,
        fixture=False,
    ):
        TurnBinding(session, "permit", "permit", 0)
        if (
            type(expires_at) not in (int, float)
            or not math.isfinite(expires_at)
            or type(max_audio_ms) is not int
            or not 10000 <= max_audio_ms <= 30000
            or any(
                type(v) is not bool
                for v in (access_verified, zero_cost_verified, retention_verified, fixture)
            )
            or (consent_id is not None and (type(consent_id) is not str or not 1 <= len(consent_id) <= 128))
        ):
            raise ValueError("invalid-analysis-permit")
        self.session, self.expires_at, self.max_audio_ms = session, expires_at, max_audio_ms
        self._proofs = bool(consent_id) and access_verified and zero_cost_verified and retention_verified
        self.fixture = fixture
        self._claimed = False
        self._revoked = False
        self._lock = threading.Lock()

    def allowed(self, session, network, now):
        with self._lock:
            return (
                session == self.session
                and type(network) is bool
                and self._claimed
                and now < self.expires_at
                and not self._revoked
                and ((self.fixture and not network) or (not self.fixture and network and self._proofs))
            )

    def claim(self, network, now):
        with self._lock:
            # Monotonic deadlines only, at most five minutes from issue/claim.
            # A mistakenly supplied Unix timestamp cannot become indefinite consent.
            if self._claimed or self._revoked or not 0 < self.expires_at - now <= 300:
                raise AnalysisUnavailable("analysis-permit-unavailable")
            if type(network) is not bool or not (
                (self.fixture and not network) or (not self.fixture and network and self._proofs)
            ):
                raise AnalysisUnavailable("analysis-live-gates-unverified")
            self._claimed = True

    def revoke(self):
        with self._lock:
            self._revoked = True


class HumeSocket:
    """Fixed TLS endpoint, no inherited proxy, bounded reads, and no payload logging."""

    network = True

    def __init__(self, api_key):
        if type(api_key) is not str or not 1 <= len(api_key) <= 4096 or any(ord(c) <= 32 for c in api_key):
            raise ValueError("invalid-expression-key")
        self._key = api_key
        self._socket = None

    def open(self):
        if self._socket is not None:
            raise AnalysisUnavailable("analysis-socket-already-open")
        try:
            from websockets.sync.client import connect

            silent = logging.Logger("vance.expression.private", logging.CRITICAL + 1)
            silent.addHandler(logging.NullHandler())
            self._socket = connect(
                ENDPOINT,
                additional_headers={"X-Hume-Api-Key": self._key},
                proxy=None,
                open_timeout=3,
                close_timeout=0.5,
                max_size=65536,
                max_queue=4,
                compression=None,
                logger=silent,
            )
        except Exception:
            raise AnalysisUnavailable("analysis-connect-unavailable") from None

    def send(self, value):
        if self._socket is None:
            raise AnalysisUnavailable("analysis-socket-closed")
        self._socket.send(value)

    def receive(self, timeout):
        if self._socket is None:
            raise AnalysisUnavailable("analysis-socket-closed")
        try:
            return self._socket.recv(timeout=timeout)
        except TimeoutError:
            return None

    def close(self):
        socket, self._socket = self._socket, None
        if socket is not None:
            socket.close()


def _message(raw):
    def unique(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError()
            result[key] = value
        return result

    def reject_constant(_):
        raise ValueError()

    if type(raw) is not str or len(raw.encode("utf-8")) > 65536:
        raise ValueError()
    result = json.loads(raw, object_pairs_hook=unique, parse_constant=reject_constant)
    if type(result) is not dict:
        raise ValueError()
    return result


def _scores(rows):
    if type(rows) is not list or len(rows) > 512:
        raise ValueError()
    result = {}
    for row in rows:
        if type(row) is not dict:
            raise ValueError()
        name, value = row.get("name"), row.get("probability")
        if (
            type(name) is not str
            or not 1 <= len(name) <= 80
            or name in result
            or any(ord(c) < 32 for c in name)
            or not isinstance(value, (float, int))
            or isinstance(value, bool)
            or not math.isfinite(value)
            or not 0 <= value <= 1
        ):
            raise ValueError()
        result[name] = float(value)
    return result


@dataclass(frozen=True)
class ExpressionCue:
    binding: TurnBinding
    provider_session: str
    measurement_id: int
    start_ms: int
    end_ms: int
    captured_end_at: float
    expressions: dict = field(repr=False)
    voice_attributes: dict = field(repr=False)


def _snapshot_cue(cue):
    """Validate and privately copy the provider-neutral delivery envelope.

    A replaceable provider may return transient mutable score dictionaries.
    Copy them before publication; malformed payloads must not reach cadence.
    """
    if (
        type(cue) is not ExpressionCue
        or type(cue.binding) is not TurnBinding
        or type(cue.provider_session) is not str
        or not 1 <= len(cue.provider_session) <= 128
        or any(not 33 <= ord(char) <= 126 for char in cue.provider_session)
        or any(
            type(value) is not int or not 0 <= value < 2**53
            for value in (cue.measurement_id, cue.start_ms, cue.end_ms)
        )
        or not 0 < cue.end_ms - cue.start_ms <= _MAX_WINDOW_MS
        or type(cue.captured_end_at) not in (int, float)
        or not math.isfinite(cue.captured_end_at)
        or cue.captured_end_at < 0
    ):
        raise ValueError("invalid-analysis-cue")

    def scores(value):
        if type(value) is not dict or len(value) > 512:
            raise ValueError("invalid-analysis-cue")
        return _scores([{"name": name, "probability": score} for name, score in value.items()])

    return ExpressionCue(
        cue.binding,
        cue.provider_session,
        cue.measurement_id,
        cue.start_ms,
        cue.end_ms,
        cue.captured_end_at,
        scores(cue.expressions),
        scores(cue.voice_attributes),
    )


@dataclass(frozen=True)
class CadenceAdjustment:
    extra_silence_ms: int = 0
    speed_factor: float = 1.0
    simplify: bool = False
    neutral_check_in: bool = False


class ExpressionProvider(Protocol):
    """Analysis providers expose only scoped cues and lifecycle, never tool authority."""

    def open(self): ...
    def send(self, frame: PcmFrame): ...
    def poll(self) -> ExpressionCue | None: ...
    def authorized(self, binding: TurnBinding) -> bool: ...
    def revoke(self): ...
    def close(self) -> bool: ...


def cadence(cue, *, current, now, max_age=_CUE_MAX_AGE_SECONDS, explicit=None):
    """Uncertain observations can only suggest bounded, reversible presentation."""
    if explicit or cue is None or cue.binding != current or not 0 <= now - cue.captured_end_at <= max_age:
        return CadenceAdjustment()
    if any(cue.voice_attributes.get(name, 0) >= 0.85 for name in _UNRELIABLE_RECORDING):
        return CadenceAdjustment()
    # These are delivery heuristics to evaluate, not conclusions about inner state.
    hesitation = cue.expressions.get("hesitation", 0) >= 0.8 or cue.expressions.get("uncertainty", 0) >= 0.8
    simplify = cue.expressions.get("confusion", 0) >= 0.8
    return CadenceAdjustment(
        extra_silence_ms=200 if hesitation else 0,
        speed_factor=0.9 if simplify else 1.0,
        simplify=simplify,
        neutral_check_in=simplify,
    )


@dataclass
class _Span:
    binding: TurnBinding
    provider_start: float
    provider_end: float
    captured_start: float
    local_end: int


class HumeExpression:
    """Single worker-owned provider session. A lost/rejected frame retires its clock.

    Retiring the session rather than replaying a throttled frame avoids attaching
    a cue to the wrong local window when accepted provider media time is uncertain.
    No automatic reconnect, replay or budget renewal is performed.
    """

    def __init__(self, transport: ExpressionTransport, permit: AnalysisPermit, *, clock=time.monotonic):
        self.transport, self.permit, self.clock = transport, permit, clock
        self.provider_session = None
        self.sent_ms = 0.0
        self._last_measurement = -1
        self._spans: deque[_Span] = deque(maxlen=32)
        self._active: TurnBinding | None = None
        self._opened = False
        self._first_sent_at = None

    def _fail(self, code):
        self._opened = False
        self._spans.clear()
        self.permit.revoke()
        try:
            self.transport.close()
        except Exception:
            pass
        raise AnalysisUnavailable(code) from None

    def open(self):
        self.permit.claim(self.transport.network, self.clock())
        try:
            self.transport.open()
            created = _message(self.transport.receive(1))
            if created.get("type") != "session.created" or type(created.get("session_id")) is not str:
                raise ValueError()
            uuid.UUID(created["session_id"])
            self.provider_session = created["session_id"]
            self.transport.send(
                json.dumps({"type": "session.update", "audio": _AUDIO, "measurement_timer_ms": 3000})
            )
            updated = _message(self.transport.receive(1))
            if (
                updated.get("type") != "session.updated"
                or updated.get("audio") != _AUDIO
                or updated.get("measurement_timer_ms") != 3000
            ):
                raise ValueError()
            self._opened = True
        except Exception:
            self._fail("analysis-handshake-unverified")

    def authorized(self, binding):
        return self.permit.allowed(binding.session, self.transport.network, self.clock())

    def revoke(self):
        self.permit.revoke()

    def send(self, frame: PcmFrame):
        now = self.clock()
        if not self._opened or not self.permit.allowed(frame.binding.session, self.transport.network, now):
            self._fail("analysis-permit-unavailable")
        if not -0.100001 <= now - frame.captured_at <= 1.000001 or frame.duration > 0.25:
            self._fail("analysis-frame-stale-or-too-large")
        next_ms = self.sent_ms + frame.duration * 1000
        if next_ms > self.permit.max_audio_ms:
            self._fail("analysis-media-cap")
        if self._first_sent_at is not None and now + 0.025 < self._first_sent_at + self.sent_ms / 1000:
            self._fail("analysis-frame-faster-than-realtime")
        if frame.binding != self._active:
            self._spans.clear()
            self._active = frame.binding
        previous = self._spans[-1] if self._spans else None
        if previous and (
            frame.start_sample != previous.local_end
            or abs(
                frame.captured_at
                - (previous.captured_start + (previous.provider_end - previous.provider_start) / 1000)
            )
            > 0.025
        ):
            self._fail("analysis-audio-gap")
        # A second check fences a consent expiry/revocation during preparation.
        if not self.permit.allowed(frame.binding.session, self.transport.network, self.clock()):
            self._fail("analysis-permit-unavailable")
        try:
            self.transport.send(frame.pcm)
        except Exception:
            self._fail("analysis-send-unavailable")
        if self._first_sent_at is None:
            self._first_sent_at = now
        if previous:
            previous.provider_end = next_ms
            previous.local_end += frame.samples
        else:
            self._spans.append(
                _Span(
                    frame.binding,
                    self.sent_ms,
                    next_ms,
                    frame.captured_at,
                    frame.start_sample + frame.samples,
                )
            )
        self.sent_ms = next_ms

    def poll(self):
        if not self.permit.allowed(self.permit.session, self.transport.network, self.clock()):
            self._fail("analysis-permit-unavailable")
        try:
            raw = self.transport.receive(0)
        except Exception:
            self._fail("analysis-receive-unavailable")
        if raw is None:
            return None
        try:
            message = _message(raw)
            kind = message.get("type")
            if kind in {"error", "session.closed"}:
                self._fail("analysis-provider-session-lost")
            if kind != "measurement.result":
                return None
            measurement, utterance = message.get("measurement_id"), message.get("utterance_id")
            start, end = message.get("audio_start_ms"), message.get("audio_end_ms")
            if (
                any(type(v) is not int or v < 0 for v in (measurement, utterance, start, end))
                or start >= end
                or end - start > _MAX_WINDOW_MS
                or end > self.sent_ms + 0.001
                or message.get("trigger") not in {"interval", "speech_ended"}
            ):
                raise ValueError()
            if measurement <= self._last_measurement:
                return None
            self._last_measurement = measurement
            span = next(
                (s for s in self._spans if s.provider_start <= start < end <= s.provider_end + 0.001), None
            )
            if span is None:
                return None
            if self.provider_session is None:
                raise ValueError()
            return ExpressionCue(
                span.binding,
                self.provider_session,
                measurement,
                start,
                end,
                span.captured_start + (end - span.provider_start) / 1000,
                _scores(message.get("expressions")),
                _scores(message.get("voice_attributes")),
            )
        except AnalysisUnavailable:
            raise
        except Exception:
            self._fail("analysis-invalid-measurement")

    def close(self):
        try:
            if self._opened:
                self.transport.send('{"type":"session.close"}')
                deadline = self.clock() + 0.5
                # Drain for at most 0.5 s / 16 messages. Closing never retains scores.
                for _ in range(16):
                    remaining = deadline - self.clock()
                    if remaining <= 0:
                        break
                    raw = self.transport.receive(min(remaining, 0.05))
                    if raw and _message(raw).get("type") == "session.closed":
                        break
        except Exception:
            pass
        finally:
            self._opened = False
            self._spans.clear()
            self.permit.revoke()
            try:
                self.transport.close()
            except Exception:
                return False
        return True


class ExpressionSidecar:
    """Nonblocking producer/consumer boundary; network work runs on one daemon.

    The voice loop only offers bounded frames or takes the latest current cue.
    Queue overflow retires analysis instead of creating gaps in its audio clock.
    Close can report unfinished cleanup; it never claims to kill a blocked thread.
    """

    def __init__(
        self,
        provider: ExpressionProvider,
        *,
        enabled=False,
        current=lambda _: False,
        clock=time.monotonic,
        capacity=8,
        settings_current=lambda: True,
    ):
        if type(enabled) is not bool or type(capacity) is not int or not 1 <= capacity <= 32:
            raise ValueError("invalid-analysis-settings")
        self.provider, self.enabled, self.current, self.clock = provider, enabled, current, clock
        self._settings_current = settings_current
        self._frames: queue.Queue[tuple[PcmFrame, float]] = queue.Queue(maxsize=capacity)
        self._cue: ExpressionCue | None = None
        # One provider session per authorized sidecar. Constant-size watermarks
        # survive cue expiry/discard so later stale observations cannot revive.
        self._provider_session: str | None = None
        self._last_measurement = -1
        self._last_window_end = -1
        self._last_capture_end = -1.0
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._status = "disabled" if not enabled else "idle"
        self._retired_by: str | None = None
        self._counts = {
            "offered": 0,
            "sent": 0,
            "discarded": 0,
            "measurements": 0,
            "cue_dropped_binding": 0,
            "cue_dropped_age": 0,
            "cue_dropped_order": 0,
            "cue_superseded_at_take": 0,
            "cue_fresh_substitution": 0,
            "cue_authorization_unavailable": 0,
        }
        self._max_queue_wait_ms = 0.0
        self._max_capture_to_dispatch_ms = 0.0
        self._cleanup_ok = True
        self._failure_code: str | None = None

    @classmethod
    def from_preferences(cls, preferences, provider, *, initial_preferences=None, **kwargs):
        from .profiles import validate_communication

        read_preferences = preferences if callable(preferences) else lambda: preferences

        def requested(preferences):
            analysis = validate_communication((preferences or {}).get("communication", {}))["analysis"]
            return analysis["enabled"] and analysis["provider"] == "hume-expression"

        def enabled_now():
            return requested(read_preferences())

        enabled = enabled_now() if initial_preferences is None else requested(initial_preferences)
        return cls(provider, enabled=enabled, settings_current=enabled_now, **kwargs)

    def _enabled_now(self):
        try:
            return self.enabled and self._settings_current() is True
        except Exception:
            return False

    def start(self, *, allow=None):
        if not self.enabled:
            return False
        if not (self._enabled_now() if allow is None else allow is True):
            self._retire("disabled")
            return False
        if self._thread is not None or self._stop.is_set():
            return False
        if not _WORKER_SLOTS.acquire(blocking=False):
            self._retire("capacity")
            return False
        self._thread = threading.Thread(target=self._run, name="vance-expression", daemon=True)
        try:
            self._thread.start()
        except Exception:
            self._thread = None
            _WORKER_SLOTS.release()
            self._retire("unavailable")
            return False
        return True

    def offer(self, frame: PcmFrame):
        if type(frame) is not PcmFrame:
            raise ValueError("invalid-pcm16-frame")
        # Capture owns only a bounded in-memory offer. Current preferences are
        # read on the worker before it sends any audio.
        if not self.enabled or self._stop.is_set() or not self.current(frame.binding):
            return False
        with self._lock:
            # A current-binding check can race retirement. Do not enqueue
            # after retirement drains the last retained media.
            if self._stop.is_set():
                return False
            self._counts["offered"] += 1
            try:
                self._frames.put_nowait((frame, self.clock()))
                return True
            except queue.Full:
                pass
        self._retire("backpressure")
        return False

    def _publish_cue(self, returned):
        """Worker-only latest-cue admission; no model/action side effects."""
        try:
            cue = _snapshot_cue(returned)
        except (ValueError, TypeError, AttributeError, OverflowError):
            self._retire("unavailable", failure_code="analysis-invalid-provider-cue")
            return
        if not self.current(cue.binding):
            with self._lock:
                if not self._stop.is_set():
                    self._counts["cue_dropped_binding"] += 1
            return
        changed_session = False
        with self._lock:
            if self._stop.is_set():
                return
            if self._provider_session is None:
                self._provider_session = cue.provider_session
            elif self._provider_session != cue.provider_session:
                # Clear the previous snapshot atomically before retiring. A
                # concurrent take cannot apply it during the retirement gap.
                self._cue = None
                changed_session = True
            if not changed_session:
                if cue.measurement_id <= self._last_measurement:
                    self._counts["cue_dropped_order"] += 1
                    return
                self._last_measurement = cue.measurement_id
                if cue.end_ms < self._last_window_end or cue.captured_end_at < self._last_capture_end:
                    self._counts["cue_dropped_order"] += 1
                    return
                if not 0 <= self.clock() - cue.captured_end_at <= _CUE_MAX_AGE_SECONDS:
                    self._counts["cue_dropped_age"] += 1
                    return
                self._last_window_end = cue.end_ms
                self._last_capture_end = cue.captured_end_at
                self._cue = cue
                self._counts["measurements"] += 1
                return
        if changed_session:
            self._retire("unavailable", failure_code="analysis-provider-session-changed")

    def take(self, binding, *, retain=False, allow=None):
        """Use a current host decision when the caller has verified settings.

        Never return a snapshot superseded or discarded during the local
        authorization check. A fresh same-binding/session replacement may use
        the just-verified authority; otherwise stay neutral without waiting.
        """
        with self._lock:
            cue = self._cue
        try:
            usable = (
                cue is not None
                and not self._stop.is_set()
                and cue.binding == binding
                and 0 <= self.clock() - cue.captured_end_at <= _CUE_MAX_AGE_SECONDS
                and self.enabled
                and (self._enabled_now() if allow is None else allow is True)
                and self.current(binding)
                and self.provider.authorized(binding) is True
                and self.current(binding)
                and 0 <= self.clock() - cue.captured_end_at <= _CUE_MAX_AGE_SECONDS
            )
        except Exception:
            # A replacement provider's local authority check cannot break
            # ordinary conversation or expose its exception text.
            usable = False
            with self._lock:
                self._counts["cue_authorization_unavailable"] += 1
        with self._lock:
            if self._cue is not cue:
                latest = self._cue
                if cue is not None:
                    self._counts["cue_superseded_at_take"] += 1
                # The authority check is bound to this input and provider
                # session, not to a particular cue's measurement ID. Use an
                # already-published, newer, fresh replacement only under that
                # same proven binding; never wait or return the old snapshot.
                if not (
                    usable
                    and cue is not None
                    and latest is not None
                    and not self._stop.is_set()
                    and latest.binding == cue.binding == binding
                    and latest.provider_session == cue.provider_session
                    and latest.measurement_id > cue.measurement_id
                    and 0 <= self.clock() - latest.captured_end_at <= _CUE_MAX_AGE_SECONDS
                ):
                    return None
                cue = latest
                self._counts["cue_fresh_substitution"] += 1
            # Lock contention must not extend a cue's lifetime.
            usable = bool(
                usable and cue is not None and 0 <= self.clock() - cue.captured_end_at <= _CUE_MAX_AGE_SECONDS
            )
            if not retain or not usable:
                self._cue = None
            return cue if usable and not self._stop.is_set() else None

    def invalidate(self):
        """Interruption/reconnect/speaker change: drop all transient context now."""
        self._retire("invalidated")

    def discard_cue(self, cue: ExpressionCue):
        """Drop this measurement independently of newer worker results."""
        with self._lock:
            if self._cue is cue:
                self._cue = None

    def _retire(self, status, *, failure_code=None):
        with self._lock:
            if self._stop.is_set() and status != "closed":
                return
            self._stop.set()
            self._status = status
            if self._retired_by is None:
                self._retired_by = status
            self._cue = None
            self._provider_session = None
            self._last_measurement = -1
            self._last_window_end = -1
            self._last_capture_end = -1.0
            if failure_code is not None:
                self._failure_code = failure_code
        try:
            self.provider.revoke()
        except Exception:
            self._cleanup_ok = False
        while True:
            try:
                self._frames.get_nowait()
                with self._lock:
                    self._counts["discarded"] += 1
            except queue.Empty:
                break

    def _run(self):
        next_frame_at = None
        try:
            if not self._enabled_now() or self._stop.is_set():
                self._retire("disabled")
                return
            self.provider.open()
            with self._lock:
                if not self._stop.is_set():
                    self._status = "connected"
            while not self._stop.is_set():
                try:
                    frame, queued_at = self._frames.get(timeout=0.05)
                except queue.Empty:
                    frame = None
                if frame is not None and next_frame_at is not None:
                    delay = max(0, next_frame_at - self.clock())
                    if self._stop.wait(delay):
                        break
                if self._stop.is_set():
                    break
                if not self._enabled_now():
                    self._retire("disabled")
                    break
                if frame is not None:
                    if not self.current(frame.binding):
                        self._retire("stale-turn")
                        break
                    if self._stop.is_set():
                        break
                    # Count transport time within the frame interval. Keep the
                    # media deadline through small wakeup errors; a real stall
                    # starts a new deadline so the queue cannot burst to catch up.
                    sending_at = self.clock()
                    jitter = min(_PACING_JITTER_SECONDS, frame.duration / 4)
                    if next_frame_at is None or sending_at > next_frame_at + jitter:
                        next_frame_at = sending_at
                    self.provider.send(frame)
                    next_frame_at += frame.duration
                    with self._lock:
                        self._counts["sent"] += 1
                        self._max_queue_wait_ms = max(
                            self._max_queue_wait_ms, (sending_at - queued_at) * 1000
                        )
                        self._max_capture_to_dispatch_ms = max(
                            self._max_capture_to_dispatch_ms, (sending_at - frame.captured_at) * 1000
                        )
                    frame = None
                if self._stop.is_set():
                    break
                cue = self.provider.poll()
                if cue is not None:
                    self._publish_cue(cue)
        except Exception as error:
            # Only fixed adapter categories; never include provider payloads or
            # arbitrary exception text in routine status or logs.
            failure_code = None
            if isinstance(error, AnalysisUnavailable) and str(error) in {
                "analysis-frame-faster-than-realtime",
                "analysis-frame-stale-or-too-large",
                "analysis-audio-gap",
                "analysis-media-cap",
                "analysis-permit-unavailable",
                "analysis-provider-session-lost",
                "analysis-send-unavailable",
            }:
                failure_code = str(error)
            self._retire("unavailable", failure_code=failure_code)
        finally:
            try:
                self._cleanup_ok = self.provider.close() is not False and self._cleanup_ok
            except Exception:
                self._cleanup_ok = False
            finally:
                _WORKER_SLOTS.release()

    def snapshot(self):
        with self._lock:
            return {
                "status": self._status,
                "retired_by": self._retired_by,
                "failure_code": self._failure_code,
                **self._counts,
                "queued": self._frames.qsize(),
                "max_queue_wait_ms": self._max_queue_wait_ms,
                "max_capture_to_dispatch_ms": self._max_capture_to_dispatch_ms,
                "cleanup_complete": (self._thread is None or not self._thread.is_alive())
                and self._cleanup_ok,
            }

    def close(self, timeout=1):
        if type(timeout) not in (int, float) or not math.isfinite(timeout) or not 0 <= timeout <= 5:
            raise ValueError("invalid-analysis-close-timeout")
        self._retire("closed")
        if self._thread is not None:
            self._thread.join(timeout)
            return not self._thread.is_alive() and self._cleanup_ok
        return self._cleanup_ok
