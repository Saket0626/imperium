"""Experimental exact spoken wait presentation, never an action or reply ACK.

The worker may mark only an actual admitted ordinary model call. The host
can offer one short public status clip after a real elapsed wait. This
state is session RAM only and deliberately independent of work/journal.
"""

from dataclasses import dataclass
from contextlib import contextmanager
from io import BytesIO
import re
import math
from threading import Lock
import wave

from .policy import contact_decision


PROTOCOL = "vance-reply-wait-audio-v1"
TEXT = "I'm still working on your reply."
MIN_WAIT_SECONDS = 2.0
MAX_CLIP_SAMPLES = 24000 * 4
_QUESTIONS = re.compile(r"^(?:(?:what|why|how|who|where|when|which)\b|tell me about\b|explain\b)", re.I)
_WORK_OR_CONTROL = re.compile(
    r"\b(?:send|email|message|text|call|book|calendar|schedule|remind|cancel|delete|pay|buy|"
    r"create|save|approve|execute|transfer|submit|post|forward|draft|publish|connect|check|lookup|look up|"
    r"search|remember|forget|status|task|review|receipt|company|quiet|mute|listen|wait|pause|stop|"
    r"interrupt|speech|microphone|voice|human channel)\b",
    re.I,
)


def eligible_question(text):
    """Conservative presentation eligibility, not task or fact interpretation."""
    return bool(
        type(text) is str
        and 1 <= len(text) <= 300
        and not any(char in text for char in ('"', "`", ";", ":", "\\", "\n", "\r", "\t"))
        and _QUESTIONS.match(" ".join(text.strip().split()))
        and not _WORK_OR_CONTROL.search(text)
    )


def permits_optional_voice(preferences, now):
    """No urgent exception or proactive claim; fail closed on saved policy."""
    return contact_decision(preferences, now, channel="voice", urgency="routine").get("allowed") is True


@contextmanager
def admitted_model_wait(session, text, capabilities, context):
    """Bracket the actual empty-action offline ordinary reasoning call.

    The session separately proves authenticated recognized speech origin and
    current generation. A missing presentation capability is a no-op.
    """
    begin = getattr(session, "begin_reply_wait", None)
    finish = getattr(session, "finish_reply_wait", None)
    generation = None
    if (
        getattr(session, "owner_offline", False) is True
        and not context
        and type(capabilities) is dict
        and not capabilities
        and eligible_question(text)
        and callable(begin)
        and callable(finish)
    ):
        generation = begin()
    try:
        yield
    finally:
        if generation is not None:
            finish(generation)


def _numeric(value):
    return type(value) in (int, float) and math.isfinite(value)


@dataclass(frozen=True)
class _Wait:
    generation: int
    request: str
    scope: int
    started: float
    offered: bool = False


class ReplyWait:
    """Exactly one current active model wait; late old finally is harmless."""

    def __init__(self):
        self._lock = Lock()
        self._active = None

    def start(self, generation, request, scope, now):
        if (
            type(generation) is not int
            or generation <= 0
            or type(request) is not str
            or not re.fullmatch(r"[a-f0-9]{24}", request)
            or type(scope) is not int
            or scope < 0
            or not _numeric(now)
        ):
            return False
        with self._lock:
            if self._active is not None and generation <= self._active.generation:
                return False
            self._active = _Wait(generation, request, scope, now)
            return True

    def finish(self, generation):
        with self._lock:
            if self._active is not None and self._active.generation == generation:
                self._active = None

    def clear(self):
        with self._lock:
            self._active = None

    def due(self, generation, request, scope, now):
        with self._lock:
            marker = self._active
            return bool(
                marker is not None
                and not marker.offered
                and (generation, request, scope) == (marker.generation, marker.request, marker.scope)
                and now - marker.started >= MIN_WAIT_SECONDS
            )

    def offer(self, generation, request, scope, now, *, permitted, voice_id):
        if (
            permitted is not True
            or not _numeric(now)
            or type(voice_id) is not str
            or not re.fullmatch(r"pocket-[a-z0-9-]{1,32}", voice_id)
        ):
            return None
        with self._lock:
            marker = self._active
            if (
                marker is None
                or marker.offered
                or (generation, request, scope) != (marker.generation, marker.request, marker.scope)
                or now - marker.started < MIN_WAIT_SECONDS
            ):
                return None
            self._active = _Wait(marker.generation, marker.request, marker.scope, marker.started, True)
            return {
                "type": "reply-wait-audio",
                "generation": generation,
                "request": request,
                "scope": scope,
                "voice_id": voice_id,
                "protocol": PROTOCOL,
            }


def valid_wav(audio):
    """Bound preparation to a nonempty 24 kHz signed-mono PCM clip."""
    if type(audio) is not bytes or not 44 < len(audio) <= 44 + MAX_CLIP_SAMPLES * 2:
        return False
    try:
        with wave.open(BytesIO(audio), "rb") as source:
            if (
                source.getnchannels(),
                source.getsampwidth(),
                source.getframerate(),
                source.getcomptype(),
            ) != (1, 2, 24000, "NONE"):
                return False
            frames = source.getnframes()
            if not 1 <= frames <= MAX_CLIP_SAMPLES:
                return False
            body = source.readframes(frames)
            return len(body) == frames * 2 and any(body)
    except (wave.Error, EOFError, ValueError):
        return False
