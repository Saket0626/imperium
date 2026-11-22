"""Ephemeral voice-capture analysis. No tools, durable memory or network setup.

The lab can exercise the real Hume parser against synthetic local transport data.
It cannot issue live permits or construct a Hume network socket.
"""

from __future__ import annotations

from collections import deque
import json
import secrets
import threading
import time
import uuid
from typing import Any

from .audio import PcmFrame, TurnBinding
from .expression import AnalysisPermit, ExpressionSidecar, HumeExpression, cadence


FIXTURES = ("hesitation", "confusion", "lag", "loss", "throttle", "overlap")


class FixtureTransport:
    """No network and no audio retention; results are scripted, not inferred."""

    network = False

    def __init__(self, mode, *, clock=time.monotonic):
        if mode not in FIXTURES:
            raise ValueError("invalid-analysis-fixture")
        self.mode, self.clock = mode, clock
        self.messages: deque[tuple[float, dict[str, Any]]] = deque()
        self.samples, self.measurement = 0, 0
        self.closed = False

    def open(self):
        self.messages.append((self.clock(), {"type": "session.created", "session_id": str(uuid.uuid4())}))

    def send(self, value):
        if self.closed:
            raise RuntimeError("fixture-closed")
        if isinstance(value, bytes):
            self.samples += len(value) // 2
            if self.mode == "loss":
                raise RuntimeError("fixture-provider-loss")
            if self.mode == "throttle":
                result: dict[str, Any] = {"type": "error", "code": "rate_limit"}
            else:
                self.measurement += 1
                end = self.samples // 16
                expressions = (
                    ("hesitation", "confusion")
                    if self.mode in {"overlap", "lag"}
                    else ("confusion" if self.mode == "confusion" else "hesitation",)
                )
                result = {
                    "type": "measurement.result",
                    "measurement_id": self.measurement,
                    "utterance_id": 0,
                    "audio_start_ms": max(0, end - 10000),
                    "audio_end_ms": end,
                    "trigger": "interval",
                    "expressions": [{"name": name, "probability": 0.9} for name in expressions],
                    "voice_attributes": [{"name": "multiple speakers", "probability": 0.9}]
                    if self.mode == "overlap"
                    else [],
                }
            # Bounded even when an intentionally lagging fixture is never drained.
            if len(self.messages) >= 8:
                self.messages.popleft()
            self.messages.append((self.clock() + (2 if self.mode == "lag" else 0), result))
        else:
            message = json.loads(value)
            if message["type"] == "session.update":
                self.messages.append((self.clock(), {**message, "type": "session.updated"}))
            elif message["type"] == "session.close":
                self.messages.clear()
                self.messages.append((self.clock(), {"type": "session.closed"}))

    def receive(self, timeout):
        if self.messages and self.messages[0][0] <= self.clock():
            return json.dumps(self.messages.popleft()[1])
        return None

    def close(self):
        self.closed = True
        self.messages.clear()


class CaptureAnalysis:
    """One capture, one source label and one fenced sidecar; never waits for cues.

    'unverified-input' labels an input stream, not a biometrically verified person.
    A shared microphone still cannot identify or separate people in the room.
    The preferences reader returns no settings for an unauthorized session.
    """

    def __init__(self, session, preferences, *, fixture=None, clock=time.monotonic):
        if fixture is not None and fixture not in FIXTURES:
            raise ValueError("invalid-analysis-fixture")
        self.session, self.preferences, self.fixture, self.clock = session, preferences, fixture, clock
        self.lock = threading.RLock()
        self.binding = None
        self.context = None
        self.sidecar = None
        self.started = 0.0
        self.samples = 0
        self.serial = 0
        self.last_cleanup = True

    def _bound(self, binding):
        # Do not acquire this lock from the sidecar worker (close may join it).
        return binding is not None and binding == self.binding

    def current(self, binding):
        return self._bound(binding) and self._current_preferences(self.context) is not None

    def _current_preferences(self, context):
        try:
            return self.preferences() if context is None else self.preferences(expected_context=context)
        except Exception:
            return None

    @staticmethod
    def _enabled(communication):
        if communication is None:
            return False
        analysis = communication["analysis"]
        return analysis["enabled"] and analysis["provider"] == "hume-expression"

    def start(self, communication, *, allow_analysis=True, context=None):
        self.invalidate()
        with self.lock:
            if self.sidecar and not self.last_cleanup:
                self.last_cleanup = self.sidecar.close(timeout=0)
            self.sidecar = None if self.last_cleanup else self.sidecar
            self.serial += 1
            self.binding = TurnBinding(
                self.session.id, "unverified-input", secrets.token_hex(12), self.serial
            )
            self.context = context
            self.started, self.samples = self.clock(), 0
            if allow_analysis and self.fixture and self.last_cleanup:
                provider = HumeExpression(
                    FixtureTransport(self.fixture, clock=self.clock),
                    AnalysisPermit(
                        self.session.id, expires_at=self.clock() + 60, max_audio_ms=30000, fixture=True
                    ),
                    clock=self.clock,
                )
                self.sidecar = ExpressionSidecar.from_preferences(
                    lambda: self._current_preferences(context),
                    provider,
                    initial_preferences={"communication": communication or {}},
                    current=self._bound,
                    clock=self.clock,
                )
                self.sidecar.start(allow=self._enabled(communication))
            return self.binding

    def offer(self, pcm, *, captured_at=None, communication=None):
        with self.lock:
            if self.binding is None:
                return
            if self.samples == 0:
                # Receipt-time estimate: the first full packet has already been
                # captured. Subsequent positions follow its exact sample clock.
                # This is not an acoustic or cross-device clock measurement.
                self.started = self.clock() - len(pcm) / 32000 if captured_at is None else captured_at
            frame = PcmFrame(self.binding, self.samples, self.started + self.samples / 16000, pcm)
            self.samples += frame.samples
            if self.sidecar and self.sidecar.enabled:
                if self._enabled(communication):
                    self.sidecar.offer(frame)
                else:
                    self.sidecar.invalidate()

    def delivery(self, binding, communication):
        with self.lock:
            if not self._bound(binding) or self.sidecar is None or communication is None:
                return {"extra_silence_ms": 0, "speed_factor": 1.0}
            cue = self.sidecar.take(binding, retain=True, allow=self._enabled(communication))
            if cue is not None and self.context is not None:
                current = self.session.analysis_context_current(self.context)
                if current is False:
                    self.sidecar.invalidate()
                elif current is None:
                    self.sidecar.discard_cue(cue)
                if current is not True:
                    cue = None
            adjustment = cadence(cue, current=binding, now=self.clock())
            # An explicit saved speed always wins, including an explicit 1.0.
            speed = 1.0 if communication["voice"]["speed_explicit"] else adjustment.speed_factor
            return {"extra_silence_ms": adjustment.extra_silence_ms, "speed_factor": speed}

    def snapshot(self):
        with self.lock:
            return {
                "mode": "fixture:" + self.fixture if self.fixture else "off",
                "capture": self.binding.turn if self.binding else None,
                "sidecar": self.sidecar.snapshot() if self.sidecar else None,
                "previous_cleanup_complete": self.last_cleanup,
            }

    def invalidate(self, binding=None):
        with self.lock:
            if binding is not None and not self._bound(binding):
                return
            self.binding = None
            self.context = None
            if self.sidecar:
                self.sidecar.invalidate()
                # Never block the voice loop waiting for a provider thread.
                self.last_cleanup = self.sidecar.close(timeout=0)

    def close(self):
        self.invalidate()
        if self.sidecar:
            self.last_cleanup = self.sidecar.close(timeout=1)
        return self.last_cleanup
