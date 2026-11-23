"""Explicit loopback host for one PIN-authenticated Bandwidth speech call."""

from collections import Counter, deque
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, field, replace
import json
import os
import secrets
import socket
import sqlite3
import struct
import time
from threading import Event, Lock, Thread

from .audio import PcmFrame, SAMPLE_RATE, TurnBinding
from .bandwidth_media import BandwidthMediaError
from .bandwidth_speech import pronunciation_preview
from .company_controls import voice_capture_policy
from .contracts import ProviderError
from .local_voice import (
    LocalVoiceSession,
    WORK_POLL_SECONDS,
    WORK_PROGRESS_SECONDS,
    _sqlite_busy,
    _WorkProgress,
)
from .phone_echo import PhoneEcho
from .profiles import render_event, validate_communication
from .recognition import RecognitionError, RecognitionWorker
from .revisions import spoken_correction
from .sqlite_reads import scoped_readers
from .store import (
    VOICE_HANDOFF_DELIVERED_WITHOUT_ROUTE,
    VOICE_HANDOFF_STALE_QUESTION_REPLIES,
    VOICE_HANDOFF_TTL,
)
from .voice_endpoint import EndpointPolicy
from .voice_interruption import (
    InterruptionGate,
    NASAL_BACKCHANNELS,
    SegmentOpening,
    bare_clock,
    echo_prefix,
    is_backchannel,
    opening_comparison,
    uncertain_transcript,
    words,
)
from .voice_analysis import CaptureAnalysis, FIXTURES
from .work_status import ForegroundWorkResult


_FRAME_SAMPLES = 1600
_PREROLL_SAMPLES = 1920
_SPEECH_SAMPLES = 1920
_PATIENCE_MS = 720
_WAIT_FOLLOWUP_MS = _PATIENCE_MS + 800
_SHORT_WATCH_SAMPLES = 16000 // 2
_TURN_SAMPLES = 16000 * 30
_PLAY_CHUNK = 320
_PLAY_MAX_BYTES = 8000 * 45
_TICK_SECONDS = 0.02
_KEYPAD_STOP_SECONDS = 2
_PLAYBACK_READ_GRACE = 0.25
_ECHO_TAIL_SECONDS = 0.3
_HANDOFF_POLL_SECONDS = 0.25
_HANDOFF_NOTICE_GRACE_SECONDS = 8
_HANDOFF_PENDING_STATES = {"waiting", "running", "submitted"}
_HANDOFF_NOTICES = {
    "failed": "text_handoff_failed",
    "undelivered": "text_handoff_failed",
    "expired": "text_handoff_failed",
    "uncertain": "text_handoff_uncertain",
    "unavailable": "text_handoff_unavailable",
    "delivered-after-wait": "text_handoff_arrived",
    VOICE_HANDOFF_DELIVERED_WITHOUT_ROUTE: "text_handoff_route_unavailable",
    **VOICE_HANDOFF_STALE_QUESTION_REPLIES,
}
_CALLER_FIRST_AUDIO_GRACE = 1.2
_BACKCHANNEL_CONTINUATION_GRACE = 1.85
_BACKCHANNEL_QUIET_SAMPLES = 16000 * 480 // 1000
_BACKCHANNEL_STABILITY_SAMPLES = 1600
_CONTINUATION_PAUSE_SAMPLES = 16000 * 100 // 1000
_BACKCHANNEL_YIELD_WINDOW = 1.0
_BACKCHANNEL_YIELD_SPEECH = 16000 * 80 // 1000
_BACKCHANNEL_YIELD_QUIET = 0.26
_BACKCHANNEL_YIELD_LIMIT = 0.85
_RECOVERY_SECONDS = 4
_RECOVERY_QUIET_SAMPLES = 16000 * _PATIENCE_MS // 1000
_RECOVERY_FRESH_SECONDS = 0.8
_READBACK_PCM_BYTES = 6 * 32000
_READBACK_WAIT = 1.25
_RESTATEMENT_WINDOW = 10.0
_READBACK_SHORT_REPLIES = {
    ("yes",),
    ("yeah",),
    ("yep",),
    ("yup",),
    ("right",),
    ("correct",),
    ("exactly",),
    ("that's", "right"),
    ("that's", "correct"),
    ("yes", "that's", "right"),
    ("yes", "exactly"),
    ("no",),
    ("nope",),
    ("not", "quite"),
    ("that's", "wrong"),
}


def _voiced(frame):
    energy = sum(sample * sample for (sample,) in struct.iter_unpack("<h", frame.pcm))
    return energy >= frame.samples * 300**2


def _readback_candidate(value, primary, *references):
    if type(value) is not str or not 1 <= len(value) <= 240 or not value.isprintable():
        return None
    tokens = words(value)
    if (
        len(tokens) < 2
        or tokens == words(primary)
        or is_backchannel(tokens)
        or any(echo_prefix(tokens, words(reference)) for reference in references)
    ):
        return None
    return value.strip()


def _decode_readback(decode, pcm, cancelled, future):
    try:
        candidate = None if cancelled.is_set() else decode(pcm, cancelled)
    except Exception:
        candidate = None
    future.set_result(None if cancelled.is_set() else candidate)


def _listen_loopback(handler, upgrade, port=0):
    from websockets.sync.server import serve

    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        if os.name == "nt":
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        listener.bind(("127.0.0.1", port))
        listener.listen(8)
        return serve(
            handler,
            sock=listener,
            process_request=upgrade,
            max_size=4096,
            max_queue=8,
            open_timeout=3,
            close_timeout=1,
        )
    except BaseException:
        listener.close()
        raise


@dataclass
class _ClockPrompt:
    context: int
    intake: tuple = field(repr=False)
    until: float = 0.0


@dataclass
class _Capture:
    """One bounded utterance with the context in force at speech onset."""

    id: str
    started: float
    context: int
    intake: tuple
    start: int
    first_voice_sample: int
    first_voice_at: float
    last_voice_end: int
    last_voice_at: float
    watch: bool
    reference: str = field(repr=False)
    gate: InterruptionGate = field(default_factory=InterruptionGate)
    opening: SegmentOpening = field(default_factory=SegmentOpening, repr=False)
    endpoint: EndpointPolicy = field(default_factory=EndpointPolicy)
    buffer: bytearray = field(default_factory=bytearray, repr=False)
    segments: list[str] = field(default_factory=list, repr=False)
    segment_scores: tuple[float, ...] | None = field(default=(), repr=False)
    cursor: int = 0
    voiced: int = 0
    last_frame: PcmFrame | None = field(default=None, repr=False)
    next_check: int = _PATIENCE_MS
    patience_ms: int | None = None
    finishing_at: float | None = None
    cleared_echo_until: float = 0.0
    playback_filtered: bool = False
    playback_mixed: bool = False
    needs_repeat: bool = False
    resumed_after_pause: bool = False
    analysis_binding: TurnBinding | None = None
    analysis_communication: dict | None = field(default=None, repr=False)
    readback_pcm: bytearray | None = field(default=None, repr=False)
    awaiting_restatement: bool = False
    clock_prompt: _ClockPrompt | None = field(default=None, repr=False)
    later_playback: tuple[int, str] | None = field(default=None, repr=False)

    def later_reference(self, source_end):
        if self.later_playback is None or source_end <= self.later_playback[0]:
            return ""
        return self.later_playback[1]

    def append_segment(self, text: str, scores: tuple[float, ...]):
        self.segments.append(text)
        if self.segment_scores is None:
            return
        units = text.split()
        if len(units) != len(scores) or any(len(words(unit)) != 1 for unit in units):
            self.segment_scores = None
        else:
            self.segment_scores += scores

    def recognized_backchannel(self):
        return (
            not self.playback_filtered
            and not self.gate.contaminated
            and tuple(words(self.endpoint.text)) in NASAL_BACKCHANNELS
        )

    def endpoint_patience(self):
        base = self.patience_ms or _PATIENCE_MS
        if not self.watch:
            return base
        tokens = words(self.endpoint.text)
        waiting = self.gate.confirmed and tokens == ["wait"]
        # Some decoders need more context to surface a short "wait".
        unresolved = (
            not self.gate.confirmed and not tokens and _SPEECH_SAMPLES <= self.voiced <= _SHORT_WATCH_SAMPLES
        )
        return max(base, _WAIT_FOLLOWUP_MS) if waiting or unresolved else base

    def backchannel_quiet(self):
        cursor = self.endpoint.cursor
        return (
            self.start + cursor - self.last_voice_end >= _BACKCHANNEL_QUIET_SAMPLES
            and cursor - self.endpoint.changed_at >= _BACKCHANNEL_STABILITY_SAMPLES
        )


@dataclass
class _PlaybackYield:
    """One reversible hold on sending more packets after an early release."""

    armed_until: float
    voiced_samples: int = 0
    paused_at: float | None = None
    last_voice_at: float = 0.0

    def observe(self, frame, voiced, now):
        if (self.paused_at is None and now >= self.armed_until) or (
            self.paused_at is not None and not self.holding(now)
        ):
            return False
        # Use the media clock so replayed packets cannot start or extend the pause.
        media_end = frame.captured_at + frame.duration
        if (
            not voiced
            or not -_BACKCHANNEL_YIELD_QUIET < now - media_end < _BACKCHANNEL_YIELD_QUIET
            or media_end <= self.armed_until - _BACKCHANNEL_YIELD_WINDOW
        ):
            self.voiced_samples = 0
            return False
        self.last_voice_at = min(now, media_end)
        self.voiced_samples += frame.samples
        if self.paused_at is None and self.voiced_samples >= _BACKCHANNEL_YIELD_SPEECH:
            self.paused_at = now
            return True
        return False

    def holding(self, now):
        return (
            self.paused_at is not None
            and now - self.paused_at < _BACKCHANNEL_YIELD_LIMIT
            and now - self.last_voice_at < _BACKCHANNEL_YIELD_QUIET
        )


@dataclass
class _CaptureRecovery:
    """Wait for a fresh boundary without keeping the rejected audio or words."""

    context: int
    started: float
    last_voice_at: float
    deadline: float
    error: str
    analysis_binding = None
    quiet_samples: int = 0


@dataclass
class _StatusAudio:
    event_id: str
    target: str
    text: str = field(repr=False)
    evidence: dict = field(repr=False)
    apply_pronunciations: bool = False
    refreshed_at_submission: bool = False

    def matches(self, snapshot):
        return snapshot is not None and (self.text, self.evidence) == (
            snapshot[0],
            {key: value for key, value in snapshot[1].items() if key != "as_of"},
        )


@dataclass
class _HandoffNotice:
    event: str = field(repr=False)
    state: str


_WorkNotice = tuple[_WorkProgress, str | ForegroundWorkResult, str]


@dataclass
class _SpokenReply:
    generation: int
    carrier_generation: int
    reference: str = field(repr=False)
    audio: bytes = field(repr=False)
    metrics: dict
    action: _WorkProgress | None = None
    progress: _WorkNotice | None = field(default=None, repr=False)
    status: _StatusAudio | _HandoffNotice | None = field(default=None, repr=False)
    handoff_event: str | None = field(default=None, repr=False)
    suppress_work_progress: bool = False
    unadapted: dict | None = field(default=None, repr=False)


@dataclass
class _TextHandoff:
    event: str = field(repr=False)
    deadline: float
    next_read: float = 0.0


@dataclass
class _ReadbackCheck:
    capture: _Capture = field(repr=False)
    timing: dict
    opened_at: float
    cancelled: Event
    result: Future = field(repr=False)
    primary: str | None = field(default=None, repr=False)


class _Call:
    """The socket thread owns all transport operations. ASR and reasoning run beside it."""

    def __init__(
        self,
        stream,
        runtime,
        decoder,
        synthesize,
        analysis_fixture=None,
        readback_decoder=None,
        *,
        compare_readback_opening=False,
    ):
        self.stream, self.synthesize = stream, synthesize
        self.session = LocalVoiceSession(
            runtime.pilot,
            runtime.account_id,
            lifetime=min(runtime.max_call_seconds, 1800),
            carrier_live=stream.active,
        )
        self.context, _, _ = voice_capture_policy(self.session.store, self.session.account_id)
        self.context_quiet_samples: int | None = None
        self.context_overlap = False
        self.context_changes = self.context_discarded_samples = 0
        self.capture: _Capture | None = None
        self.recovery: _CaptureRecovery | None = None
        self.recovery_used = False
        self.preroll: deque[PcmFrame] = deque()
        self.preroll_samples = 0
        self.recognition = RecognitionWorker(decoder, prewarmed=True)
        self.analysis = (
            CaptureAnalysis(self.session, self.session.analysis_preferences, fixture=analysis_fixture)
            if analysis_fixture is not None
            else None
        )
        self.reasoning = ThreadPoolExecutor(1, thread_name_prefix="vance-bandwidth-speech")
        self.readback_decoder = readback_decoder
        self.compare_readback_opening = compare_readback_opening
        self.readback_worker: Future | None = None
        self.readback_check: _ReadbackCheck | None = None
        self.restatement_until = 0.0
        self.clock_prompt: _ClockPrompt | None = None
        self.future = self.pending = None
        self.work: _WorkProgress | None = None
        self.progress = None
        self.status: _StatusAudio | _HandoffNotice | None = None
        self.adapted_reply: _SpokenReply | None = None
        self.handoff: _TextHandoff | None = None
        self.handoff_completed = False
        self.playback = b""
        self.playback_started_at: float | None = None
        self.playback_yield: _PlaybackYield | None = None
        self.reference = ""
        self.submitted_reference = ""
        self.echo = PhoneEcho()
        self.last_filtered_sample = 0
        self.play_at = self.echo_until = 0.0
        self.timing: list[dict] = []
        self.interruptions: list[dict] = []
        self.received_frames = 0
        self.max_media_lag_ms = 0.0
        self.recognition_recoveries = 0
        self.turns = self.clears = 0
        self.clear_reasons: Counter[str] = Counter()
        self.withdrawn_progress = 0
        self.withdrawn_status = 0

    def _remember(self, frame):
        self.preroll.append(frame)
        self.preroll_samples += frame.samples
        while self.preroll_samples - self.preroll[0].samples >= _PREROLL_SAMPLES:
            self.preroll_samples -= self.preroll.popleft().samples

    def _change_context(self, context, now):
        if context == self.context:
            return
        self.context = context
        self.context_changes += 1
        self.context_overlap = True
        if self.capture is not None or self.recovery is not None or now < self.echo_until:
            # A new context cannot take over the tail of an in-flight utterance or returned playback.
            self.context_quiet_samples = 0
        self._cancel_readback()
        self._reset_capture()
        self.recovery = None
        self.recovery_used = False
        self.clock_prompt = None
        self.restatement_until = 0.0
        self._clear("voice-context", force=True)

    def _refresh_context(self, now):
        context, muted, review_required = voice_capture_policy(self.session.store, self.session.account_id)
        if muted or review_required:
            self.stream.retire()
            raise BandwidthMediaError("bandwidth-media-session-unavailable")
        self._change_context(context, now)

    def context_frame(self, frame):
        """Admit only media eligible for the current capture context."""
        self._refresh_context(time.monotonic())
        overlap, self.context_overlap = self.context_overlap, False
        if self.context_quiet_samples is not None:
            self.context_discarded_samples += frame.samples
            self.context_quiet_samples = 0 if _voiced(frame) else self.context_quiet_samples + frame.samples
            if self.context_quiet_samples >= _RECOVERY_QUIET_SAMPLES:
                self.context_quiet_samples = None
            return None
        if overlap and frame.start_sample:
            # The converter carries one μ-law sample and its interpolated neighbour across packets.
            self.context_discarded_samples += min(2, frame.samples)
            if frame.samples <= 2:
                return None
            return replace(
                frame,
                start_sample=frame.start_sample + 2,
                captured_at=frame.captured_at + 2 / SAMPLE_RATE,
                pcm=frame.pcm[4:],
            )
        return frame

    def _reset_capture(self):
        self._discard_capture_echo()
        self.capture = None
        self.recognition.cancel()
        if self.analysis is not None:
            self.analysis.invalidate()
        self.preroll.clear()
        self.preroll_samples = 0

    def _discard_capture_echo(self, now=None):
        capture = self.capture
        if capture and capture.cleared_echo_until and (now is None or now >= capture.cleared_echo_until):
            capture.cleared_echo_until = 0.0
            self.echo.reset()
            self.last_filtered_sample = 0

    def _recover_recognition(self, code, frame=None):
        capture = self.capture
        if capture is None or self.recovery_used:
            return False
        now = time.monotonic()
        if frame is not None and not -1 <= now - frame.captured_at <= 1:
            return False
        if code in {"capture-recognition-stale", "capture-recognition-refused"}:
            stats = self.recognition.snapshot()
            queued_age = stats["last_queued_frame_age_ms"]
            if (
                stats["failure"] != "capture-recognition-stale"
                or queued_age is None
                or not -1000 <= queued_age < 1000
            ):
                return False
            code = "capture-recognition-stale"
        elif code != "capture-recognition-backlog":
            return False
        self.recovery = _CaptureRecovery(
            capture.context, capture.started, capture.last_voice_at, now + _RECOVERY_SECONDS, code
        )
        self.recovery_used = True
        self.recognition_recoveries += 1
        self._reset_capture()
        self._clear("recognition-recovery")
        return True

    def _recover_media(self, frame, voiced, now):
        recovery = self.recovery
        assert recovery is not None
        if now >= recovery.deadline:
            raise RecognitionError(recovery.error)
        if not -1 <= now - frame.captured_at <= _RECOVERY_FRESH_SECONDS or voiced:
            recovery.quiet_samples = 0
            if voiced:
                recovery.last_voice_at = frame.captured_at + frame.duration
            return
        recovery.quiet_samples += frame.samples
        if (
            recovery.quiet_samples < _RECOVERY_QUIET_SAMPLES
            or self.future is not None
            or self.recognition.pending()
        ):
            return
        context, muted, review_required = voice_capture_policy(self.session.store, self.session.account_id)
        self.recovery = None
        if context == recovery.context and not (muted or review_required):
            self.pending = None, recovery, {}

    def _feed(self, capture, frame):
        capture.buffer.extend(frame.pcm)
        while len(capture.buffer) >= _FRAME_SAMPLES * 2:
            self._send_to_decoder(capture, frame, _FRAME_SAMPLES * 2)

    def _send_to_decoder(self, capture, frame, size):
        pcm = bytes(capture.buffer[:size])
        del capture.buffer[:size]
        offset = capture.cursor
        captured_at = frame.captured_at + (capture.start + offset - frame.start_sample) / 16000
        packet = PcmFrame(frame.binding, offset, captured_at, pcm)
        if not self.recognition.offer(capture.id, packet):
            raise RecognitionError("capture-recognition-refused")
        if capture.readback_pcm is not None:
            if len(capture.readback_pcm) + len(pcm) <= _READBACK_PCM_BYTES:
                capture.readback_pcm.extend(pcm)
            else:
                capture.readback_pcm = None
        if self.analysis is not None and capture.analysis_binding is not None:
            self.analysis.offer(
                packet.pcm,
                captured_at=packet.captured_at,
                communication=capture.analysis_communication,
            )
        capture.cursor += packet.samples

    def receive(self, frame):
        now = time.monotonic()
        self._discard_capture_echo(now)
        self.received_frames += 1
        self.max_media_lag_ms = max(self.max_media_lag_ms, (now - frame.captured_at - frame.duration) * 1000)
        cleaned = self.echo.reduce(frame, now)
        filtered = cleaned is not frame
        if filtered:
            self.last_filtered_sample = frame.start_sample + frame.samples
            frame = cleaned
        # Sample-weighted RMS over carrier frames. This is an initial lab
        # endpoint; word recognition still gates interruption during a reply.
        voiced = _voiced(frame)
        if self.recovery is not None:
            self._recover_media(frame, voiced, now)
            return
        if (
            self.playback_yield is not None
            and self.playback
            and self.playback_yield.observe(frame, voiced and not filtered, time.monotonic())
        ):
            self.metrics["yielded_after_backchannel"] = True
        capture = self.capture
        if capture and capture.finishing_at is not None:
            self._remember(frame)
            return
        end = frame.start_sample + frame.samples
        if capture is None:
            self._remember(frame)
            if not voiced:
                return
            self._cancel_readback()
            if self.compare_readback_opening and self.pending is not None:
                previous = self.pending[1]
                if isinstance(previous, _Capture) and previous.readback_pcm is not None:
                    self.pending = None
            with self.session.store.read_db() as db:
                context, muted, review_required = voice_capture_policy(
                    self.session.store, self.session.account_id, db=db
                )
                row = db.execute(
                    "SELECT preferences FROM accounts WHERE id=? AND enabled=1 AND epoch=?",
                    (self.session.account_id, self.session.epoch),
                ).fetchone()
            if muted or review_required:
                self._reset_capture()
                self._clear("capture-policy")
                return
            if context != self.context:
                self._change_context(context, now)
                self.context_discarded_samples += frame.samples
                return
            started = self.session.store.clock()
            intake = self.session.store.intake_context(self.session.account_id)
            if self.future is not None and self.future[1].get("status_refresh"):
                self.future[1]["caller_resumed"] = True
            echo_live = now < self.echo_until
            watch = bool(self.future or self.playback or echo_live)
            restatement = now < self.restatement_until
            prefs = json.loads(row["preferences"]) if row else {}
            communication = validate_communication(prefs.get("communication", {}))
            capture = _Capture(
                secrets.token_hex(12),
                started,
                context,
                intake,
                self.preroll[0].start_sample,
                frame.start_sample,
                frame.captured_at,
                end,
                frame.captured_at + frame.duration,
                watch,
                self.submitted_reference if echo_live else "",
                patience_ms=communication["voice"]["patience_ms"],
                readback_pcm=bytearray()
                if self.readback_decoder is not None
                and (self.compare_readback_opening if restatement else watch)
                else None,
                awaiting_restatement=restatement,
                clock_prompt=self.clock_prompt,
            )
            self.recognition.start(capture.id, frame.binding, ordered_host=False)
            self.capture = capture
            if self.analysis is not None and not self.session.listening_only(context):
                capture.analysis_communication = communication
                capture.analysis_binding = self.analysis.start(communication, context=context)
            for packet in self.preroll:
                self._feed(capture, packet)
            self.preroll.clear()
            self.preroll_samples = 0
        else:
            if (
                capture.watch
                and capture.later_playback is None
                and now < self.echo_until
                and self.submitted_reference
                and self.submitted_reference != capture.reference
            ):
                # Recognition queued before the first submitted packet has
                # no evidence of this new reply.
                capture.later_playback = frame.start_sample - capture.start, self.submitted_reference
            self._feed(capture, frame)
        if capture.watch and self.last_filtered_sample > capture.start:
            capture.playback_filtered = True
            capture.playback_mixed |= self.echo.last_mixed_sample > capture.start
        if voiced:
            if frame.start_sample - capture.last_voice_end >= _CONTINUATION_PAUSE_SAMPLES:
                capture.resumed_after_pause = True
            capture.last_voice_end = end
            capture.last_voice_at = frame.captured_at + frame.duration
            capture.voiced += frame.samples
            capture.next_check = capture.patience_ms or _PATIENCE_MS
        if end - capture.start > _TURN_SAMPLES:
            self._reset_capture()
            return
        capture.last_frame = frame
        self._finish_ready_capture(capture, frame)

    def _finish_ready_capture(self, capture, frame):
        # Only received samples count as quiet, even when the carrier stops
        # sending. Decoder catch-up can satisfy an existing endpoint check.
        quiet_ms = (frame.start_sample + frame.samples - capture.last_voice_end) // 16
        if (
            capture.finishing_at is not None
            or quiet_ms < capture.next_check
            or capture.endpoint.cursor < capture.cursor
        ):
            return
        check = capture.endpoint.check(
            secrets.token_hex(12), capture.cursor, quiet_ms, capture.endpoint_patience(), False, 0
        )
        if not check["finish"] and check["retry_ms"] and quiet_ms < 3000:
            capture.next_check = max(quiet_ms + 1, capture.next_check + check["retry_ms"])
            return
        if capture.buffer:
            self._send_to_decoder(capture, frame, len(capture.buffer))
        if not self.recognition.finish(capture.id):
            raise RecognitionError("capture-recognition-refused")
        capture.finishing_at = time.monotonic()
        capture.last_frame = None
        self._discard_capture_echo()

    def _clear_carrier(self, reason):
        sent_audio = self.stream.audio_since_clear
        self.stream.interrupt()
        if not sent_audio:
            return None
        self.clears += 1
        self.clear_reasons[reason] += 1
        return time.monotonic()

    def _clear(self, reason, *, keep_capture_echo=False, preserve_echo_tail=False, force=False):
        self.handoff = None
        if reason != "caller-interruption":
            self.work = None
        if not (force or self.future or self.playback or self.reference or self.pending):
            if not keep_capture_echo:
                self._discard_capture_echo()
            return
        submitted_at = self._clear_carrier(reason)
        self.pending = None
        self.progress = None
        self.status = None
        self.adapted_reply = None
        self.playback, self.reference = b"", ""
        self.playback_yield = None
        if not preserve_echo_tail:
            self.submitted_reference = ""
        self.echo_until = submitted_at + _ECHO_TAIL_SECONDS if preserve_echo_tail and submitted_at else 0.0
        capture = self.capture
        if not preserve_echo_tail:
            if keep_capture_echo and capture and capture.finishing_at is None and self.echo.reference:
                # Already-submitted packets can still return while the caller finishes this utterance.
                capture.cleared_echo_until = (submitted_at or time.monotonic()) + _ECHO_TAIL_SECONDS
            else:
                if capture:
                    capture.cleared_echo_until = 0.0
                self.echo.reset()
                self.last_filtered_sample = 0
        if self.analysis is not None:
            self.analysis.invalidate()
        self.session.interrupt()
        return submitted_at

    def _decode(self, result):
        capture = self.capture
        if capture is None or not self.recognition.current(result):
            return
        if result.error:
            if self._recover_recognition(result.error):
                return
            raise RecognitionError(result.error)
        word_confidences = result.word_confidences if not capture.segments else ()
        if capture.watch:
            capture.opening.observe(result.text, final=result.final or result.kind == "flush")
        if result.text and result.final:
            capture.append_segment(result.text, result.word_confidences)
        if result.kind == "flush":
            word_confidences = capture.segment_scores or ()
        text = " ".join(capture.segments + ([result.text] if result.text and not result.final else []))
        tokens = words(text)
        source_end = result.source_end_sample or capture.cursor
        later_reference = capture.later_reference(source_end)
        if result.kind == "feed":
            capture.endpoint.observe(text, result.source_end_sample)
        if capture.watch and capture.voiced >= _SPEECH_SAMPLES:
            decision = capture.gate.offer(
                text,
                final=result.kind == "flush",
                reply=capture.reference,
                work_update=later_reference,
                playback_filtered=capture.playback_filtered,
                playback_mixed=capture.playback_mixed,
                word_confidences=word_confidences,
            )
            if decision is not None:
                estimated_playback_end = self.stream.estimated_playback_end
                unsent_samples = len(self.playback)
                submitted_at = self._clear("caller-interruption", keep_capture_echo=result.kind == "feed")
                if submitted_at is not None:
                    assert result.ready_at is not None
                    source_ms = (capture.start + source_end - capture.first_voice_sample) / 16
                    self.interruptions.append(
                        {
                            "estimated_onset_to_clear_ms": (submitted_at - capture.first_voice_at) * 1000,
                            "first_voice_to_recognition_source_end_ms": source_ms,
                            "estimated_source_end_to_result_ready_ms": (
                                (result.ready_at - capture.first_voice_at) * 1000 - source_ms
                            ),
                            "result_ready_to_clear_ms": (submitted_at - result.ready_at) * 1000,
                            "estimated_playback_end_to_onset_ms": (
                                capture.first_voice_at - estimated_playback_end
                            )
                            * 1000,
                            "unsent_reply_samples_at_clear": unsent_samples,
                            "recognition_position_samples": source_end,
                            "transcript_review_required": decision["review_required"],
                        }
                    )
                capture.needs_repeat = decision["review_required"]
        if result.kind == "flush":
            accepted = (
                capture.voiced >= _SPEECH_SAMPLES
                and tokens
                and not is_backchannel(tokens)
                and (not capture.watch or capture.gate.confirmed)
            )
            if accepted:
                assert capture.finishing_at is not None
                # A partial can stop playback while the final words
                # still match the assistant's own reply or need another listen.
                echo_uncertain = (
                    capture.needs_repeat
                    or any(
                        echo_prefix(tokens, words(reference))
                        for reference in (capture.reference, later_reference)
                    )
                    or (capture.playback_mixed and capture.opening.unstable)
                )
                short_reply = capture.awaiting_restatement and tuple(tokens) in _READBACK_SHORT_REPLIES
                low_confidence = (
                    capture.watch or capture.awaiting_restatement or spoken_correction(text)
                ) and uncertain_transcript(tokens, word_confidences)
                readback = short_reply or low_confidence or (capture.watch and echo_uncertain)
                compare = (
                    self.compare_readback_opening
                    and not readback
                    and (capture.playback_mixed or capture.awaiting_restatement)
                )
                if capture.awaiting_restatement and not readback and not self.compare_readback_opening:
                    self.restatement_until = 0.0
                if not compare and (self.compare_readback_opening or not readback or echo_uncertain):
                    capture.readback_pcm = None
                self.pending = (
                    None if readback else text,
                    capture,
                    result.timing
                    | {
                        "endpoint_ms": (capture.finishing_at - capture.last_voice_at) * 1000,
                        "endpoint_to_transcript_ms": (time.monotonic() - capture.finishing_at) * 1000,
                        "unclear_restatement": capture.awaiting_restatement
                        and not capture.watch
                        and not short_reply
                        and low_confidence,
                        "clock_answer_check": "pending"
                        if capture.clock_prompt is not None and bare_clock(tokens) is not None
                        else None,
                    },
                )
            elif self.analysis is not None:
                self.analysis.invalidate(capture.analysis_binding)
            # Keep a bounded preroll of packets received during the decoder flush.
            self.capture = None
            self.recognition.cancel()

    def _render(self, reply, token):
        token.check()
        synthesis_start = time.perf_counter()
        audio = self.synthesize(reply, token)
        token.check()
        if type(audio) is not bytes or not 1 <= len(audio) <= _PLAY_MAX_BYTES:
            raise BandwidthMediaError("bandwidth-synthesis-bounds")
        elapsed = (time.perf_counter() - synthesis_start) * 1000
        reference = reply["text"]
        if reply["apply_pronunciations"]:
            reference = pronunciation_preview(reference, reply["voice"]["pronunciations"])
        return reference[:2000], audio, elapsed

    def _generate(
        self,
        text,
        generation,
        event,
        token,
        carrier_generation,
        binding=None,
        *,
        candidate=None,
        retry_event=None,
        clock_answer=None,
    ):
        analysis = self.analysis

        def delivery(communication):
            assert analysis is not None
            return {"delivery": analysis.delivery(binding, communication)}

        adapt = delivery if text is not None and analysis is not None and binding is not None else None
        try:
            return self._generate_reply(
                text,
                generation,
                event,
                token,
                carrier_generation,
                adapt,
                candidate,
                retry_event,
                clock_answer,
            )
        finally:
            if analysis is not None and binding is not None:
                analysis.invalidate(binding)

    def _generate_reply(
        self, text, generation, event, token, carrier_generation, adapt, candidate, retry_event, clock_answer
    ):
        reply = self.session.generate(
            text,
            generation,
            event,
            token,
            defer_status_playback=True,
            analysis_delivery=adapt,
            background_recheck=True,
        )
        if reply["type"] == "playback-pending":
            reply = self.session.prepare_playback(generation, None, include_binding=True)
        if not reply or not self.session.current(generation):
            raise ProviderError("voice-turn-interrupted")
        kind = "reply" if text is not None else "transcript-readback"
        if candidate is not None:
            preferences = self.session.store.account(self.session.account_id)["preferences"]
            reply["text"] = render_event(
                "transcript_candidate",
                f"“{candidate}”. Please repeat or correct that.",
                preferences=preferences,
                channel="voice",
            )
            kind = "candidate-readback"
        elif retry_event is not None:
            preferences = self.session.store.account(self.session.account_id)["preferences"]
            detail = f"{clock_answer} What would you like me to do with that time?" if clock_answer else ""
            reply["text"] = render_event(retry_event, detail, preferences=preferences, channel="voice")

        def render(value):
            voice = value["voice"]
            factor = value.get("delivery", {}).get("speed_factor", 1.0)
            if factor != 1.0:
                value = value | {"voice": voice | {"speed": max(0.5, voice["speed"] * factor)}}
            return self._render(value, token), factor

        (reference, audio, synthesis_ms), speed_factor = render(reply)
        metrics = {
            key: reply["timing"][key]
            for key in ("reasoning_and_proposal_ms", "model_ms", "proposal_ms", "tool_ms")
        }
        status = None
        if "status_target" in reply:
            target = reply["status_target"]
            original = {key: value for key, value in reply["timing"]["work_status"].items() if key != "as_of"}
            status = _StatusAudio(event, target, reply["text"], original, reply["apply_pronunciations"])
            self.session.pilot.sync_google_disconnect(self.session.account_id)
            try:
                latest = self._read_spoken_status(generation, status)
            except sqlite3.OperationalError as error:
                if not _sqlite_busy(error):
                    raise
                # The socket will retry the read within its playback grace.
                latest = status.text, status.evidence, None
            if latest is None:
                raise ProviderError("voice-turn-interrupted")
            if not status.matches(latest):
                message, evidence, preferences = latest
                status = _StatusAudio(
                    event,
                    target,
                    message,
                    {key: value for key, value in evidence.items() if key != "as_of"},
                    reply["apply_pronunciations"],
                )
                communication = validate_communication(preferences.get("communication", {}))
                reply = reply | {"text": message, "voice": communication["voice"]}
                (reference, audio, elapsed), speed_factor = render(reply)
                synthesis_ms += elapsed
                metrics["status_render_attempts"] = 2
            else:
                metrics["status_render_attempts"] = 1
        if adapt is not None:
            metrics["analysis_speed_factor"] = speed_factor
        recheck = reply["timing"].get("work_recheck", {})
        watch_target = recheck.get("target", reply["action_id"])
        action = (
            _WorkProgress(generation, None, event, watch_target, recheck_id=recheck.get("job"))
            if watch_target
            else None
        )
        return _SpokenReply(
            generation,
            carrier_generation,
            reference,
            audio,
            metrics
            | {
                "kind": kind,
                "synthesis_ms": synthesis_ms,
            },
            action=action,
            status=status,
            handoff_event=event if reply["timing"].get("text_handoff") is True else None,
            suppress_work_progress=reply["timing"].get("suppress_work_progress") is True,
            unadapted={key: reply[key] for key in ("text", "voice", "apply_pronunciations")}
            if speed_factor != 1.0
            else None,
        )

    def _render_without_adaptation(self, reply, communication, token):
        value = reply.unadapted
        assert value is not None
        if communication is not None:
            value = value | {"voice": communication["voice"]}
        reference, audio, elapsed = self._render(value, token)
        return replace(
            reply,
            reference=reference,
            audio=audio,
            metrics=reply.metrics
            | {
                "synthesis_ms": reply.metrics["synthesis_ms"] + elapsed,
                "analysis_speed_factor": 1.0,
                "analysis_audio_render_attempts": 2,
            },
            unadapted=None,
        )

    def _read_spoken_status(self, generation, binding):
        try:
            return self.session.status_at_submission(generation, binding.event_id, binding.target)
        except ProviderError as error:
            if error.code != "work-status-context-changed":
                raise
            return None

    def _rerender_status(self, generation, carrier_generation, status, latest, token, *, attempts, submitted):
        message, evidence, preferences = latest
        status = _StatusAudio(
            status.event_id,
            status.target,
            message,
            {key: value for key, value in evidence.items() if key != "as_of"},
            status.apply_pronunciations,
            refreshed_at_submission=True,
        )
        voice = validate_communication(preferences.get("communication", {}))["voice"]
        reference, audio, elapsed = self._render(
            {
                "text": "Update. " + message if submitted else message,
                "voice": voice,
                "apply_pronunciations": status.apply_pronunciations,
            },
            token,
        )
        return _SpokenReply(
            generation,
            carrier_generation,
            reference,
            audio,
            {"kind": "status-refresh", "synthesis_ms": elapsed, "status_render_attempts": attempts + 1},
            status=status,
        )

    def _observe_work(self, work):
        try:
            return self.session.work_progress(work, include_result=True)
        except sqlite3.OperationalError as error:
            if not _sqlite_busy(error):
                raise
            return None

    def _work_current(self, progress):
        work, proof, message = progress
        if work is not self.work:
            return False
        observed = self._observe_work(work)
        if observed is None:
            return None
        _, live = observed
        if isinstance(proof, ForegroundWorkResult):
            return live == proof
        return isinstance(live, tuple) and live[:2] == (proof, message)

    def _generate_work_notice(self, progress: _WorkNotice, generation, carrier_generation, token):
        work, proof, message = progress
        current = self.work
        if current is None or work is not current:
            raise ProviderError("voice-turn-interrupted")
        account = self.session.store.account(self.session.account_id)
        voice = validate_communication(account["preferences"].get("communication", {}))["voice"]
        reference, audio, synthesis_ms = self._render(
            {
                "text": message,
                "voice": voice,
                "apply_pronunciations": False,
            },
            token,
        )
        return _SpokenReply(
            generation,
            carrier_generation,
            reference,
            audio,
            {
                "kind": "work-result" if isinstance(proof, ForegroundWorkResult) else "work-progress",
                "synthesis_ms": synthesis_ms,
            },
            progress=progress,
        )

    def _generate_handoff_notice(self, notice, generation, carrier_generation, token):
        account = self.session.store.account(self.session.account_id)
        preferences = account["preferences"]
        voice = validate_communication(preferences.get("communication", {}))["voice"]
        message = render_event(_HANDOFF_NOTICES[notice.state], preferences=preferences, channel="voice")
        reference, audio, elapsed = self._render(
            {"text": message, "voice": voice, "apply_pronunciations": False}, token
        )
        return _SpokenReply(
            generation,
            carrier_generation,
            reference,
            audio,
            {"kind": "handoff-notice", "synthesis_ms": elapsed},
            status=notice,
        )

    def _poll_work(self, now):
        work = self.work
        if work is None or work.result_checked or now < work.next_poll:
            return
        work.next_poll = now + WORK_POLL_SECONDS
        observed = self._observe_work(work)
        if observed is None:
            return
        watching, live = observed
        if not watching:
            self.work = None
            return
        if live is None:
            work.lease = None
            return
        result = isinstance(live, ForegroundWorkResult)
        if result:
            proof, message, observed_at = live, live.message, now
        else:
            if work.announced:
                return
            proof, message, _ = live
            if proof != work.lease:
                work.lease, work.observed_at = proof, now
            observed_at = work.observed_at
            if now - observed_at < WORK_PROGRESS_SECONDS:
                return
        if (
            self.capture is not None
            or self.future
            or self.pending
            or self.playback
            or self.session.event_id is None
            or now < self.echo_until
        ):
            return
        if not result:
            work.announced = True
        progress = work, proof, message
        future = self.reasoning.submit(
            self._generate_work_notice,
            progress,
            self.session.generation,
            self.stream.generation,
            self.session.token,
        )
        self.future = future, {"observed_at": observed_at, "result_notice": result}

    def _receive_reply(self, reply, timings):
        if reply.carrier_generation != self.stream.generation or not self.session.current(reply.generation):
            return
        if timings.get("cadence_refresh") and (self.capture is not None or self.pending is not None):
            return
        if reply.metrics.get("kind") == "candidate-readback" and (
            self.capture is not None or self.pending is not None
        ):
            return
        if isinstance(reply.status, _HandoffNotice):
            if self.capture or self.pending or self.handoff is None:
                self.handoff = None
                return
            self.first_audio_origin = timings.pop("handoff_observed_at")
        elif reply.progress is not None:
            if self.capture is not None or self.pending is not None or reply.progress[0] is not self.work:
                self.withdrawn_progress += 1
                return
            self.first_audio_origin = timings.pop("observed_at")
            timings.pop("result_notice", None)
        else:
            if (
                isinstance(reply.status, _StatusAudio)
                and reply.status.refreshed_at_submission
                and (timings.get("caller_resumed") or self.capture is not None or self.pending is not None)
            ):
                self.withdrawn_status += 1
                return
            self.first_audio_origin = timings.pop("end_of_speech_at")
            if reply.action is not None or reply.suppress_work_progress:
                self.work = reply.action
            elif (
                isinstance(reply.status, _StatusAudio)
                and self.work is not None
                and reply.status.target == self.work.action_id
                and reply.status.evidence.get("state") == "verified"
            ):
                self.work = None
            self.handoff = (
                _TextHandoff(reply.handoff_event, time.monotonic() + VOICE_HANDOFF_TTL)
                if reply.handoff_event is not None
                else None
            )
        self.generation, self.carrier_generation = reply.generation, reply.carrier_generation
        self.clock_prompt = timings.pop("clock_prompt", None)
        self.reference, self.playback = reply.reference, reply.audio
        self.echo.replace_reply(time.monotonic())
        self.last_filtered_sample = 0
        self.play_at = time.monotonic()
        self.playback_started_at = None
        self.playback_yield = None
        self.progress = reply.progress
        self.status = reply.status
        self.adapted_reply = reply if reply.unadapted is not None else None
        self.metrics = (
            reply.metrics
            | timings
            | {
                "submitted_chunks": 0,
                "submitted_samples": 0,
                "first_submission_ms": None,
                "submission_span_ms": None,
            }
        )
        if self.progress is None:
            self.timing.append(self.metrics)

    def _handoff_audio_current(self, status, now):
        if self.capture or self.pending:
            self.handoff = None
            return False
        return (
            self.handoff is not None
            and self.handoff.event == status.event
            and now < self.handoff.deadline + _HANDOFF_NOTICE_GRACE_SECONDS
            and self._handoff_observation(self.handoff) == status.state
        )

    def _adapted_audio_current(self):
        reply = self.adapted_reply
        if reply is None:
            return True
        communication = self.session.carrier_playback_communication(self.context)
        if communication is not None:
            analysis, voice = communication["analysis"], communication["voice"]
            if (
                analysis["enabled"]
                and analysis["provider"] == "hume-expression"
                and not voice["speed_explicit"]
            ):
                return True
        self.adapted_reply = None
        self.playback, self.status = b"", None
        self.metrics["adapted_audio_withdrawn"] = True
        if self.playback_started_at is not None:
            self._clear_carrier("analysis-preference-changed")
            self.echo.reset()
            self.last_filtered_sample = 0
        elif self.capture is None and self.pending is None and self.future is None:
            self.reference = ""
            future = self.reasoning.submit(
                self._render_without_adaptation, reply, communication, self.session.token
            )
            self.future = (
                future,
                {
                    "end_of_speech_at": self.first_audio_origin,
                    "clock_prompt": self.clock_prompt,
                    "cadence_refresh": True,
                },
            )
        return False

    def _submit_audio(self, now):
        if not self.session.current(self.generation):
            if self.status is not None:
                self.withdrawn_status += 1
            self._clear("voice-context")
            return
        released_after_backchannel = False
        capture = self.capture
        if (
            self.progress is None
            and self.playback_started_at is None
            and capture is not None
            and not isinstance(self.status, _HandoffNotice)
        ):
            backchannel = capture.recognized_backchannel()
            grace = (
                _BACKCHANNEL_CONTINUATION_GRACE
                if backchannel and capture.resumed_after_pause
                else _CALLER_FIRST_AUDIO_GRACE
            )
            if now - self.play_at < grace:
                # A brief acknowledgment can end in quiet or lead into more
                # speech. Only the quiet branch releases before its deadline.
                self.metrics["held_for_caller"] = True
                if not (backchannel and capture.backchannel_quiet()):
                    return
                released_after_backchannel = True
        if self.progress is not None:
            submitted = self.metrics["submitted_chunks"]
            work, proof, _ = self.progress
            work_result = isinstance(proof, ForegroundWorkResult)
            ready = submitted or (self.capture is None and self.pending is None)
            current = self._work_current(self.progress) if ready else False
            if current is None and now - self.play_at < _PLAYBACK_READ_GRACE:
                return
            if current is not True:
                self.withdrawn_progress += 1
                if work_result and ready and self.work is work:
                    self.work = None
                if submitted:
                    self._clear_carrier("work-result-withdrawn" if work_result else "work-progress-withdrawn")
                    self.echo.reset()
                    self.last_filtered_sample = 0
                self.playback, self.progress = b"", None
                return
        status = self.status
        if status is not None:
            latest = None
            try:
                if isinstance(status, _StatusAudio):
                    latest = self._read_spoken_status(self.generation, status)
                    current = status.matches(latest)
                else:
                    current = self._handoff_audio_current(status, now)
            except sqlite3.OperationalError as error:
                if not _sqlite_busy(error):
                    raise
                if now - self.play_at < _PLAYBACK_READ_GRACE:
                    return
                current = False
            if not current:
                self.withdrawn_status += 1
                submitted = bool(self.metrics["submitted_chunks"])
                if submitted:
                    self._clear_carrier("status-withdrawn")
                    self.echo.reset()
                    self.last_filtered_sample = 0
                else:
                    self.reference = ""
                self.playback, self.status = b"", None
                self.adapted_reply = None
                if (
                    isinstance(status, _StatusAudio)
                    and latest is not None
                    and not status.refreshed_at_submission
                    and not (self.capture or self.pending or self.future)
                ):
                    future = self.reasoning.submit(
                        self._rerender_status,
                        self.generation,
                        self.stream.generation,
                        status,
                        latest,
                        self.session.token,
                        attempts=self.metrics["status_render_attempts"],
                        submitted=submitted,
                    )
                    self.future = (
                        future,
                        {"end_of_speech_at": self.first_audio_origin, "status_refresh": True},
                    )
                return
        hold = self.playback_yield
        if hold is not None:
            if hold.holding(now):
                return
            if hold.paused_at is not None or now >= hold.armed_until:
                self.playback_yield = None
        if not self._adapted_audio_current():
            return
        chunk = self.playback[:_PLAY_CHUNK]
        send_started = time.perf_counter()
        if not self.stream.play(self.carrier_generation, chunk):
            return
        if self.progress is not None and isinstance(self.progress[1], ForegroundWorkResult):
            self.progress[0].result_checked = True
        if isinstance(self.status, _HandoffNotice):
            # Sending this notice commits to continuing on the call.
            self.handoff = self.status = None
        sent_at = time.monotonic()
        duration = len(chunk) / 8000
        echo_until = max(sent_at + duration, self.stream.estimated_playback_end) + _ECHO_TAIL_SECONDS
        kind = self.metrics.get("kind")
        if kind in {"transcript-readback", "candidate-readback"}:
            # Both prompts require fresh words even after playback and echo end.
            self.restatement_until = echo_until + _RESTATEMENT_WINDOW
            self.echo.keep_readback_until(self.restatement_until)
        self.echo.submitted(chunk, sent_at)
        self.playback = self.playback[len(chunk) :]
        if not self.playback:
            self.adapted_reply = None
        if not self.playback and kind == "transcript-readback" and self.clock_prompt is not None:
            self.clock_prompt.until = self.restatement_until
        if self.playback_started_at is None:
            self.playback_started_at = sent_at
            self.submitted_reference = self.reference
            if self.metrics.get("held_for_caller"):
                self.metrics["first_audio_hold_ms"] = (sent_at - self.play_at) * 1000
            if released_after_backchannel:
                self.metrics["released_after_backchannel"] = True
                self.playback_yield = _PlaybackYield(sent_at + _BACKCHANNEL_YIELD_WINDOW)
            self.metrics["first_submission_ms"] = (sent_at - self.first_audio_origin) * 1000
            self.metrics["first_transport_submit_ms"] = (time.perf_counter() - send_started) * 1000
            if self.progress is not None:
                self.timing.append(self.metrics)
        # Keep the sample cadence across late polls, but recover at most one
        # poll of delay per chunk. Do not enqueue a backlog after a stall.
        self.play_at = max(self.play_at, sent_at - _TICK_SECONDS) + duration
        self.echo_until = echo_until
        self.metrics["submitted_chunks"] += 1
        self.metrics["submitted_samples"] += len(chunk)
        self.metrics["submission_span_ms"] = (sent_at - self.playback_started_at) * 1000

    def _handoff_observation(self, handoff):
        state = self.session.pilot.voice_handoff_state(self.session.account_id, handoff.event, timeout=0)
        if time.monotonic() < handoff.deadline:
            return state
        if state == "delivered":
            return "delivered-after-wait"
        return "uncertain" if state in _HANDOFF_PENDING_STATES else state

    def _poll_handoff(self, now):
        handoff = self.handoff
        if handoff is None:
            return
        if now >= handoff.deadline + _HANDOFF_NOTICE_GRACE_SECONDS or self.session.event_id != handoff.event:
            self.handoff = None
            return
        # Let the caller continue and allow the submitted acknowledgment time to play.
        if (
            self.capture
            or self.future
            or self.pending
            or self.playback
            or now < max(handoff.next_read, self.echo_until)
        ):
            return
        handoff.next_read = now + _HANDOFF_POLL_SECONDS
        try:
            state = self._handoff_observation(handoff)
            if (state == "delivered" or state in _HANDOFF_NOTICES) and self.session.current(self.generation):
                if state == "delivered":
                    self.handoff_completed = True
                    self.stream.close()
                else:
                    future = self.reasoning.submit(
                        self._generate_handoff_notice,
                        _HandoffNotice(handoff.event, state),
                        self.generation,
                        self.stream.generation,
                        self.session.token,
                    )
                    self.future = future, {"handoff_observed_at": now}
                    return
        except sqlite3.OperationalError as error:
            if not _sqlite_busy(error):
                raise
            return
        if state not in _HANDOFF_PENDING_STATES:
            self.handoff = None

    def _cancel_readback(self):
        if self.readback_check is not None:
            self.readback_check.cancelled.set()
            self.readback_check = None

    def _start_readback_check(self, capture, timing, primary):
        pcm, capture.readback_pcm = capture.readback_pcm, None
        if (
            not pcm
            or self.readback_decoder is None
            or self.capture is not None
            or (self.readback_worker is not None and not self.readback_worker.done())
        ):
            return False
        result: Future = Future()
        cancelled = Event()
        self.readback_worker = result
        self.readback_check = _ReadbackCheck(capture, timing, time.monotonic(), cancelled, result, primary)
        Thread(
            target=_decode_readback,
            args=(self.readback_decoder, bytes(pcm), cancelled, result),
            daemon=True,
            name="vance-phone-readback",
        ).start()
        return True

    def _poll_readback(self, now):
        check = self.readback_check
        if self.readback_worker is not None and self.readback_worker.done():
            self.readback_worker = None
        if check is None:
            return
        elapsed = now - check.opened_at
        if elapsed < _READBACK_WAIT and not check.result.done():
            return
        self._cancel_readback()
        timing = check.timing | {"readback_check_ms": elapsed * 1000}
        if check.primary is not None:
            primary = check.primary
            value = check.result.result() if elapsed < _READBACK_WAIT else None
            valid = type(value) is str and 1 <= len(value) <= 240 and value.isprintable()
            if timing.get("clock_answer_check") == "pending":
                self._finish_clock_answer(primary, check.capture, timing, words(value) if valid else [])
                return
            outcome = "timeout"
            if elapsed < _READBACK_WAIT:
                # Alternate words are never played or admitted in comparison mode.
                outcome, _ = opening_comparison(words(primary), words(value) if valid else [])
            self._start_turn(
                None if outcome in {"opening-disagreement", "clock-disagreement"} else primary,
                check.capture,
                timing | {"opening_comparison": outcome},
            )
            return
        candidate = None
        if elapsed < _READBACK_WAIT:
            capture = check.capture
            candidate = _readback_candidate(
                check.result.result(),
                " ".join(capture.segments),
                capture.reference,
                capture.later_reference(capture.cursor),
            )
        self._start_turn(None, check.capture, timing, candidate=candidate)

    def _finish_clock_answer(self, text, capture, timing, alternate=()):
        prompt: _ClockPrompt | None = capture.clock_prompt
        assert prompt is not None
        decision, answer = "stale", None
        if (
            prompt is self.clock_prompt
            and prompt.context == capture.context
            and prompt.intake == capture.intake
            and time.monotonic() < prompt.until
            and prompt.intake == self.session.store.intake_context(self.session.account_id)
        ):
            decision = "repeat"
            primary = bare_clock(words(text)) if text is not None else None
            if primary is not None and primary[1] and primary == bare_clock(list(alternate)):
                (hour, minute), period = primary
                answer = f"{hour}:{minute} {'a.m.' if period == 'am' else 'p.m.'}"
                decision = "heard"
        self._start_turn(None, capture, timing | {"clock_answer_check": decision}, clock_answer=answer)

    def poll(self, *, packet_authorized=False, keypad_at=None):
        # receive() checks the live grant before accepting the packet. Idle
        # ticks have no such check. Playback and turn admission still recheck.
        if not packet_authorized:
            self.stream.require_live()
        now = time.monotonic()
        if not packet_authorized:
            self._refresh_context(now)
        if (
            keypad_at is not None
            and self.playback_started_at is not None
            and self.playback_started_at <= keypad_at <= now
            and now - keypad_at <= _KEYPAD_STOP_SECONDS
            and (self.playback or self.stream.estimated_playback_end > now)
        ):
            self._cancel_readback()
            self._reset_capture()
            self.clock_prompt = None
            self.recovery = None
            # The stopped reply can still echo into the new capture for a short period.
            self._clear("keypad-stop", force=True, preserve_echo_tail=True)
        self._discard_capture_echo(now)
        self.echo.expire_readback(now)
        if self.recovery is not None and time.monotonic() >= self.recovery.deadline:
            raise RecognitionError(self.recovery.error)
        results = self.recognition.drain()
        for result in results:
            self._decode(result)
            self.recognition.acknowledge(result)
        capture = self.capture
        if (
            results
            and capture
            and (frame := capture.last_frame) is not None
            and -1 <= time.monotonic() - frame.captured_at <= 1
        ):
            try:
                self._finish_ready_capture(capture, frame)
            except RecognitionError as error:
                if not self._recover_recognition(str(error), frame):
                    raise
        if self.capture and self.capture.finishing_at is not None:
            if time.monotonic() - self.capture.finishing_at > 1.5:
                raise RecognitionError("capture-recognition-final-timeout")
        if self.recognition.done.is_set():
            raise RecognitionError("capture-recognition-unavailable")
        if self.future is not None and self.future[0].done():
            future, asr_timing = self.future
            self.future = None
            try:
                reply = future.result()
            except Exception as error:
                if "handoff_observed_at" in asr_timing:
                    self.handoff = None
                elif "observed_at" in asr_timing:
                    self.withdrawn_progress += 1
                    if asr_timing.get("result_notice") and not (
                        isinstance(error, ProviderError) and error.code == "voice-turn-interrupted"
                    ):
                        self.work = None
                elif asr_timing.get("status_refresh"):
                    self.withdrawn_status += 1
                elif asr_timing.get("cadence_refresh"):
                    self.metrics["analysis_audio_refresh_failed"] = True
                elif not isinstance(error, ProviderError) or error.code != "voice-turn-interrupted":
                    raise
            else:
                self._receive_reply(reply, asr_timing)
        now = time.monotonic()
        if self.playback and now >= self.play_at:
            self._submit_audio(now)
        if self.future is None and self.pending is not None:
            text, capture, asr_timing = self.pending
            self.pending = None
            if isinstance(capture, _CaptureRecovery) or not self._start_readback_check(
                capture, asr_timing, text
            ):
                if asr_timing.get("clock_answer_check") == "pending":
                    self._finish_clock_answer(text, capture, asr_timing)
                else:
                    self._start_turn(text, capture, asr_timing)
        self._poll_readback(time.monotonic())
        if self.readback_check is not None:
            return
        self._poll_work(now)
        self._poll_handoff(now)

    def _start_turn(self, text, capture, asr_timing, *, candidate=None, clock_answer=None):
        if self.turns >= 100:
            raise BandwidthMediaError("bandwidth-speech-turn-limit")
        self.handoff = None
        try:
            if text is None:
                generation, event, token = self.session.begin_transcript_readback(
                    expected_context=capture.context, received_at=capture.started
                )
            else:
                generation, event, token = self.session.begin(
                    text,
                    expected_context=capture.context,
                    received_at=capture.started,
                    intake_context=capture.intake,
                )
        except ProviderError as error:
            if error.code != "voice-context-changed":
                raise
            if self.analysis is not None:
                self.analysis.invalidate(capture.analysis_binding)
            return
        if event is None:
            self._clear("listen-only", force=True)
            return
        if text is not None:
            if self.compare_readback_opening and capture.awaiting_restatement:
                self.restatement_until = 0.0
            self.recovery_used = False
        self.clock_prompt = None
        retry_event = None
        clock_check = asr_timing.get("clock_answer_check")
        if clock_check == "stale":
            retry_event = "transcript_clock_context"
        elif clock_check == "heard":
            retry_event = "transcript_clock_heard"
        elif clock_check == "repeat" or asr_timing.get("opening_comparison") == "clock-disagreement":
            retry_event = "transcript_readback_clock"
            asr_timing = asr_timing | {"clock_prompt": _ClockPrompt(capture.context, capture.intake)}
        elif asr_timing.get("unclear_restatement"):
            retry_event = "transcript_readback_retry"
        elif asr_timing.get("opening_comparison") == "opening-disagreement" and capture.awaiting_restatement:
            retry_event = "transcript_readback_rephrase"
        self.turns += 1
        future = self.reasoning.submit(
            self._generate,
            text,
            generation,
            event,
            token,
            self.stream.generation,
            capture.analysis_binding,
            candidate=candidate,
            retry_event=retry_event,
            clock_answer=clock_answer,
        )
        self.future = future, asr_timing | {"end_of_speech_at": capture.last_voice_at}

    def close(self):
        self.stream.close()
        self._cancel_readback()
        if self.analysis is not None:
            self.analysis.invalidate()
        self.session.close()
        self.recognition.close()
        self.reasoning.shutdown(wait=False, cancel_futures=True)
        self.capture, self.pending, self.future = None, None, None
        self.recovery = None
        self.work = self.progress = None
        self.status = None
        self.adapted_reply = None
        self.playback, self.reference = b"", ""
        self.submitted_reference = ""
        self.preroll.clear()
        self.echo.reset()


class BandwidthSpeechHost:
    """Mount an explicit offer locally. Gather callbacks and public ingress stay separate."""

    def __init__(
        self,
        runtime,
        call_id,
        *,
        decoder,
        synthesize,
        analysis_fixture=None,
        readback_decoder=None,
        compare_readback_opening=False,
        keypad_stop=False,
    ):
        if runtime.provider != "bandwidth" or not callable(decoder) or not callable(synthesize):
            raise ValueError("bandwidth-speech-host-configuration")
        if analysis_fixture is not None and analysis_fixture not in FIXTURES:
            raise ValueError("invalid-analysis-fixture")
        if readback_decoder is not None and not callable(readback_decoder):
            raise ValueError("invalid-phone-readback-decoder")
        if type(compare_readback_opening) is not bool or (
            compare_readback_opening and readback_decoder is None
        ):
            raise ValueError("phone-opening-comparison-requires-decoder")
        self.analysis_fixture = analysis_fixture
        self.readback_decoder = readback_decoder
        self.compare_readback_opening = compare_readback_opening
        self.runtime, self.decoder, self.synthesize = runtime, decoder(), synthesize
        prepare = getattr(self.decoder, "prepare", None)
        if callable(prepare):
            prepare()
        self.offer = runtime.adapter.prepare_media(call_id, keypad_stop=keypad_stop)
        self.report: dict | None = None
        self.done = Event()
        self._lock = Lock()
        self._admission = None
        self._keypad_stop = keypad_stop
        self._pending_keypress = None
        self._last_keypress = None

    def request_keypad_stop(self, created):
        """Publish one fresh key press to the serial media loop."""
        age = self.runtime.adapter.clock() - created
        if not self._keypad_stop or not 0 <= age <= _KEYPAD_STOP_SECONDS:
            return
        with self._lock:
            if not self.done.is_set() and (self._last_keypress is None or created > self._last_keypress):
                self._last_keypress = created
                self._pending_keypress = time.monotonic() - age

    def _take_keypress(self):
        with self._lock:
            pending, self._pending_keypress = self._pending_keypress, None
            return pending

    def _upgrade(self, connection, request):
        from websockets.protocol import State

        credentials = request.headers.get_all("Authorization")
        with self._lock:
            try:
                stream = self.offer.open(
                    request.path,
                    credentials[0] if len(credentials) == 1 else None,
                    connection.send,
                    transport_open=lambda: connection.state is State.OPEN,
                )
            except BandwidthMediaError:
                return connection.respond(403, "Refused")
            self._admission = connection, stream
        return None

    def _serve(self, connection):
        from websockets.exceptions import ConnectionClosed
        from websockets.protocol import State

        with self._lock:
            admission, self._admission = self._admission, None
        if admission is None or admission[0] is not connection:
            return
        stream = admission[1]
        call = None
        status = "carrier-stop"
        reason = None
        try:
            with scoped_readers():
                stream.receive(connection.recv(timeout=30))
                decoder, self.decoder = self.decoder, None
                call = _Call(
                    stream,
                    self.runtime,
                    decoder,
                    self.synthesize,
                    self.analysis_fixture,
                    self.readback_decoder,
                    compare_readback_opening=self.compare_readback_opening,
                )
                while not stream.closed and connection.state is State.OPEN:
                    try:
                        packet = connection.recv(timeout=_TICK_SECONDS)
                    except TimeoutError:
                        call.poll(keypad_at=self._take_keypress() if self._keypad_stop else None)
                        continue
                    frame = stream.receive(packet)
                    if not stream.closed and connection.state is State.OPEN:
                        if frame is not None:
                            frame = call.context_frame(frame)
                        if frame is not None:
                            try:
                                call.receive(frame)
                            except RecognitionError as error:
                                if not call._recover_recognition(str(error), frame):
                                    raise
                        call.poll(
                            packet_authorized=True,
                            keypad_at=self._take_keypress() if self._keypad_stop else None,
                        )
            if call.handoff_completed:
                self.runtime.adapter.close_call(self.offer.call_id)
                status = "text-handoff-delivered"
            elif not stream.closed and connection.state is not State.OPEN:
                status = "socket-closed"
        except ConnectionClosed:
            status = "socket-closed"
        except (BandwidthMediaError, RecognitionError, ProviderError, TimeoutError) as error:
            if connection.state is State.OPEN:
                status = "call-ended-by-fence"
                reason = "speech-timeout" if isinstance(error, TimeoutError) else str(error)
            else:
                status = "socket-closed"
        except Exception:
            status = "local-speech-unavailable"
        finally:
            self.decoder = None
            if call is not None:
                call.close()
            else:
                stream.close()
            self.report = {
                "outcome": status,
                "native_stream_id": stream.stream_id,
                "reason": reason,
                "turns": call.turns if call else 0,
                "clear_submissions": call.clears if call else 0,
                "clear_reasons": dict(call.clear_reasons) if call else {},
                "withdrawn_progress": call.withdrawn_progress if call else 0,
                "withdrawn_status": call.withdrawn_status if call else 0,
                "timing": call.timing if call else [],
                "interruptions": call.interruptions if call else [],
                "media_frames": call.received_frames if call else 0,
                "context_changes": call.context_changes if call else 0,
                "context_discarded_samples": call.context_discarded_samples if call else 0,
                "max_local_media_lag_ms": call.max_media_lag_ms if call else None,
                "recognition": call.recognition.snapshot() if call else None,
                "recognition_recoveries": call.recognition_recoveries if call else 0,
                "echo": call.echo.snapshot() if call else None,
                "playback_evidence": "unavailable",
            }
            self.done.set()
        if status == "call-ended-by-fence":
            connection.close(code=1008, reason="Call ended")
        elif status == "local-speech-unavailable":
            connection.close(code=1011, reason="Speech unavailable")

    def listen(self):
        """Return a WebSocket server on an ephemeral loopback port, with no tunnel."""
        return _listen_loopback(self._serve, self._upgrade)
