"""Bounded loopback browser voice lab. No provider worker or external executor.

The local CLI authorizes one ephemeral owner session. Transcripts are input, never
permissions. Uses the same Store, profiles, reasoner and exact action proposals as
phone voice. Browser playback and separate text-display acknowledgments enter assistant history.
"""

from __future__ import annotations

import argparse
from contextlib import nullcontext, suppress
from dataclasses import dataclass
from http import HTTPStatus
from importlib.resources import files
import json
import logging
import math
import re
from pathlib import Path
import secrets
import socket
import sqlite3
import struct
import threading
import time
from urllib.parse import parse_qs, urlsplit
from typing import Any

from .audio import TurnBinding
from .asr_capture_review import CaptureReviewScope, CaptureShadowCoordinator, TRANSCRIPT_SHADOW_PROTOCOL
from .asr_final_review import FinalRecognitionReviewer
from . import company_game_session, contacts
from .contracts import ProviderError
from .engine import Pilot
from .local_speech import (
    LocalSpeechError,
    MAX_SECONDS as MAX_SPEECH_SECONDS,
    MAX_TEXT,
    PCM_FRAME_BYTES,
    SAMPLE_RATE as SPEECH_SAMPLE_RATE,
    STREAM_PROTOCOL as SPEECH_STREAM_PROTOCOL,
    PocketSpeech,
)
from .studio_state import PROTOCOL as STUDIO_PROTOCOL, snapshot as studio_snapshot
from .studio_nws_public import PublicForecastPanel
from .studio_crossref_public import PublicDoiPanel
from .studio_openlibrary_public import PublicIsbnPanel
from .studio_learn_public import PublicLearnPanel
from .studio_wikipedia_public import PublicArticlePanel
from .studio_local_checklist import CHECKLIST_HISTORY_REFERENCE as _CHECKLIST_HISTORY_MARKER
from .studio_listen_control import parse as parse_studio_listen_control
from .model_readiness import available, guard as model_readiness_guard
from .presence import _COMPANY_ON, _conversation_reasoner, bind_turn
from .profiles import effective_profile, render_event, validate_communication
from .pronunciation_aliases import (
    Alias,
    PROTOCOL as PRONUNCIATION_PROTOCOL,
    PronunciationConflict,
    aliases_for,
    render_range,
    spoken_reference,
)
from .pocket_voice_catalog import STOCK_VOICES, StockVoiceBank, installed_voices
from .reasoning import Cancellation, ChatReasoner
from .recognition import PREPARATION_CPU_SECONDS, RecognitionError, RecognitionWorker
from .revisions import DROP_CONTROLS, control_name, control_text
from .store import Store, utc
from .voice_conversation import respond
from .voice_repeat import RepeatSource, requested as repeat_requested
from .reply_wait import (
    PROTOCOL as REPLY_WAIT_PROTOCOL,
    TEXT as REPLY_WAIT_TEXT,
    ReplyWait,
    permits_optional_voice,
    valid_wav as valid_wait_wav,
)
from .company_controls import acknowledged_request, local_crew_mute_pending, settle_local_crew_mute
from .company_controls import view as company_view
from .company_controls import voice_capture_policy
from .crew_mute import publish_request, read_request, request_path
from .voice_analysis import CaptureAnalysis, FIXTURES
from .voice_capture import CAPTURE_ID, PROTOCOL, CaptureError, CaptureStream
from .voice_interruption import InterruptionGate, VERSION as INTERRUPTION_VERSION
from .studio_transcript_confidence import AlignedFinalScores
from .voice_activity import SpeechActivity, SileroActivity, VERSION as ACTIVITY_VERSION
from .voice_endpoint import EndpointPolicy, VERSION as ENDPOINT_VERSION
from .work_status import ForegroundWorkResult, capture_spoken_status
from .work_speech import PROTOCOL as WORK_SPEECH_MEDIA_PROTOCOL, WorkSpeechGrant


SCHEMA = """
CREATE TABLE IF NOT EXISTS local_voice_sessions (
 id TEXT PRIMARY KEY, account_id TEXT NOT NULL REFERENCES accounts(id),
 epoch INTEGER NOT NULL, expires REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS local_voice_turns (
 event_id TEXT PRIMARY KEY, session_id TEXT NOT NULL REFERENCES local_voice_sessions(id),
 account_id TEXT NOT NULL REFERENCES accounts(id), generation INTEGER NOT NULL,
 state TEXT NOT NULL, reply TEXT, heard INTEGER NOT NULL DEFAULT 0, action_id TEXT,
 created REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS studio_session_origins (
 session_id TEXT PRIMARY KEY REFERENCES local_voice_sessions(id),
 mode TEXT NOT NULL CHECK(mode IN ('normal','offline'))
);
"""


# Ordinary writes measured under 10 ms in the local watch trace. Keep contention
# waits short because Stop can require both a played-prefix and a journal write.
CONTROL_WRITE_TIMEOUT = 0.05
CREW_PRIORITY_POLL_SECONDS = 0.025
CREW_HEARTBEAT_SECONDS = 1
CREW_HEARTBEAT_PROTOCOL = "vance-crew-heartbeat-v1"
PLAYBACK_PROTOCOL = "vance-status-playback-v1"
BROWSER_STATUS_POLL_SECONDS = 0.1
PRESENTATION_PROTOCOL = "vance-reply-presentation-v1"
DISPLAY_PROTOCOL = "vance-reply-display-v1"
COPY_PROTOCOL = "vance-reply-copy-v1"
WORK_PROGRESS_PROTOCOL = "vance-foreground-work-v1"
WORK_RESULT_PROTOCOL = "vance-foreground-result-v1"
COMPANY_STATUS_PROTOCOL = "vance-company-status-v1"
WORK_PROGRESS_SECONDS = 2.0
WORK_POLL_SECONDS = 0.5
PLAYBACK_RECOVERY_SECONDS = 0.25
_RECEIVE_NOW = object()
_PRIORITY_UNBOUND = object()
_LISTEN_START = {"just listen", "please just listen"}
_LISTEN_RESUME = {"you can answer now", "you can speak now", "resume conversation"}
_LISTEN_CONTROLS = _LISTEN_START | _LISTEN_RESUME
_LISTEN_EXIT = DROP_CONTROLS | {
    "priority mute",
    "human channel",
    "text me instead",
    "company off",
    "company clear",
    "company erase",
}


def _sqlite_busy(error):
    code = getattr(error, "sqlite_errorcode", None)
    return type(code) is int and code & 255 in {sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED}


@dataclass
class _WorkProgress:
    generation: int
    request: str | None
    event_id: str
    action_id: str
    recheck_id: str | None = None
    next_poll: float = 0.0
    lease: str | None = None
    observed_at: float = 0.0
    announced: bool = False
    visible: bool = False
    speech_checked: bool = False
    browser_delivery: tuple[int, str | None] | None = None
    company_scope: int | None = None
    private_recheck: bool = False
    result_offer: ForegroundWorkResult | None = None
    result_checked: bool = False


@dataclass(frozen=True)
class _TranscriptReview:
    capture: str
    text: str
    binding: TurnBinding
    context: int


@dataclass(frozen=True)
class _BrowserStatus:
    generation: int
    request: str | None
    event_id: str
    target: str
    text: str
    evidence: dict[str, Any]


@dataclass(frozen=True)
class _PlayedPrefix:
    event_id: str
    content: str
    journal_reply: bool
    redacted_reference: str | None = None


@dataclass
class _HomeStatusFocus:
    event_id: str
    draft_id: str
    task_id: str
    played_at: float | None = None


class LocalVoiceSession:
    """One owner, one active generation; bounded and independently cancellable."""

    def __init__(
        self, pilot, account_id, *, lifetime=900, carrier_live=None, browser_live=None, studio_origin=False, owner_studio_role=None
    ):
        if type(lifetime) is not int or not 1 <= lifetime <= 1800:
            raise ValueError("local-voice-lifetime")
        self.pilot, self.store, self.account_id = pilot, pilot.store, account_id
        self._carrier_live = carrier_live
        self._transport_live = carrier_live if carrier_live is not None else browser_live
        self.id = secrets.token_hex(16)
        self.lock = threading.RLock()
        self.generation, self.event_id = 0, None
        self.token = Cancellation()
        self.closed = False
        self.close_persisted = False
        self.history_persisted = True
        self.interruption_persisted = True
        self.generation_cleanup = "saved"
        self.busy = False
        self.reply = None
        self.reply_aliases: tuple[Alias, ...] = ()
        self.browser_pronunciations = False
        self.reply_uses_journal = False
        self.reply_private_reference: str | None = None
        self._repeat_candidate: RepeatSource | None = None
        self._repeat_source: RepeatSource | None = None
        self._repeat_active = False
        self._repeat_heard = 0
        self._repeat_media_end = 0
        self._repeat_requests: set[str] = set()
        self._pending_prefix: _PlayedPrefix | None = None
        self.playback_offer: tuple[str, dict[str, Any]] | None = None
        self.browser_status: _BrowserStatus | None = None
        self._calendar_offer_candidate = None
        self._home_status_focus: _HomeStatusFocus | None = None
        self.status_intake: tuple[str, dict[str, str]] | None = None
        self.request_id = None
        self.listening_context: int | None = None
        self.reply_wait_protocol = False
        self.reply_wait_enabled = False
        self._reply_wait = ReplyWait()
        self._reply_wait_origin = None
        self.local_review_enabled = False
        from .site_chat import SiteChat
        self.site_chat = SiteChat(self)
        self.studio_presentation_enabled = False
        self._studio_presentation_turn = None
        self._tasks_draft_preview = None
        self._lead_send_intent = None
        self._tasks_draft_question = None
        self._tasks_draft_answer = None
        self._tasks_draft_lane_generation = None
        self._tasks_draft_retired_generation = None
        self.local_reminders_enabled = False
        self.studio_word_game_enabled = False
        self.owner_offline = getattr(self.pilot, "owner_offline", False) is True
        if self.owner_offline and carrier_live is not None:
            raise ValueError("offline-owner-browser-only")
        self.pilot.sync_google_disconnect(account_id)
        self.pilot.sync_canvas_connection(account_id)
        account = self.store.account(account_id)
        self.crew_profile = account["sms_provider"] == "local"
        if (
            not account["enabled"]
            or not (account["provisioned"] or self.crew_profile)
            or (self.owner_offline and self.crew_profile)
            or (carrier_live is not None and (self.crew_profile or not carrier_live()))
        ):
            raise ValueError("local-voice-owner-route-not-verified")
        if studio_origin is True and (carrier_live is not None or not callable(browser_live)):
            raise ValueError("studio-origin-requires-authenticated-browser")
        self.owner_studio_role_claimed = owner_studio_role is not None
        if owner_studio_role is not None:
            from .studio_owner_role import OwnerStudioRole

            if (
                not isinstance(owner_studio_role, OwnerStudioRole)
                or studio_origin is not True
                or self.crew_profile
                or not owner_studio_role.current(self.store, account_id)
            ):
                raise ValueError("owner-studio-role-requires-authenticated-browser")
        self.epoch = account["epoch"]
        self.started_at = self.store.clock()
        self.expires = self.started_at + lifetime
        with self.store.db() as db:
            db.executescript(SCHEMA)
            if owner_studio_role is not None:
                from .studio_owner_role import SCHEMA as OWNER_ROLE_SCHEMA

                db.executescript(OWNER_ROLE_SCHEMA)
                db.execute("BEGIN IMMEDIATE")
                owner_studio_role.retire_prior(db, self, self.store.clock())
            db.execute(
                "UPDATE local_voice_turns SET reply=NULL,state='interrupted' WHERE state IN ('ready','generating') "
                "AND session_id IN (SELECT id FROM local_voice_sessions WHERE expires<=?)",
                (self.store.clock(),),
            )
            db.execute(
                "INSERT INTO local_voice_sessions VALUES(?,?,?,?)",
                (self.id, account_id, self.epoch, self.expires),
            )
            if studio_origin is True and not self.crew_profile:
                # A new positive origin marker; never infer it for older turns
                # or carrier/legacy sessions lacking this authenticated proof.
                db.execute(
                    "INSERT INTO studio_session_origins VALUES(?,?)",
                    (self.id, "offline" if self.owner_offline else "normal"),
                )
            if self.owner_offline:
                from .offline_owner import mark_session

                mark_session(self.pilot, db, self.id, account_id, self.epoch)
            if owner_studio_role is not None:
                owner_studio_role.bind(db, self)

    def _valid(self, db=None, *, require_transport=True):
        return self._active_session(db, require_transport=require_transport) is not None

    def _active_session(self, db=None, *, preferences=False, require_transport=True):
        if (
            self.closed
            or self.store.clock() >= self.expires
            or (require_transport and self._transport_live is not None and not self._transport_live())
        ):
            return None
        with nullcontext(db) if db is not None else self.store.read_db() as journal:
            fields = "a.preferences" if preferences else "1"
            row = journal.execute(
                f"SELECT {fields} FROM local_voice_sessions s JOIN accounts a ON a.id=s.account_id "
                "WHERE s.id=? AND s.expires>? AND a.enabled=1 AND a.epoch=s.epoch "
                "AND (a.provisioned=1 OR a.sms_provider='local')",
                (self.id, self.store.clock()),
            ).fetchone()
            return row if row is not None and self._reply_context_current(journal) else None

    def _reply_context_current(self, db):
        if self.owner_offline:
            from .offline_owner import session_current

            return session_current(self.pilot, db, self.id, self.account_id, self.epoch)
        return self.pilot.google_reply_current(self.account_id, db)

    def analysis_preferences(self, *, expected_context=None):
        with self.store.read_db() as db:
            row = self._active_session(db, preferences=True)
            if row is None:
                return None
            context, muted, review_required = voice_capture_policy(self.store, self.account_id, db=db)
            if muted or review_required or (expected_context is not None and context != expected_context):
                return None
            return json.loads(row[0])

    def analysis_context_current(self, expected_context) -> bool | None:
        """Check cadence context without waiting. None means the database is busy."""
        if self.closed or self.store.clock() >= self.expires:
            return False
        try:
            with self.store.read_db(timeout=0, snapshot=False) as db:
                context, muted, review_required = voice_capture_policy(self.store, self.account_id, db=db)
                return context == expected_context and not (muted or review_required)
        except sqlite3.Error as error:
            return None if _sqlite_busy(error) else False

    def carrier_playback_communication(self, expected_context):
        """Read the delivery preference without waiting for an analysis worker."""
        try:
            with self.store.read_db(timeout=0) as db:
                context, muted, review = voice_capture_policy(self.store, self.account_id, db=db)
                if context != expected_context or muted or review:
                    return None
                row = db.execute(
                    "SELECT preferences FROM accounts WHERE id=? AND enabled=1 AND epoch=?",
                    (self.account_id, self.epoch),
                ).fetchone()
                if row is not None:
                    return validate_communication(json.loads(row[0]).get("communication", {}))
        except sqlite3.Error:
            pass
        return None

    def current(self, generation, *, require_transport=True):
        # Called inside Store transactions too; read-only WAL connection is safe.
        from .presence import current_db

        if self.closed or generation != self.generation:
            return False
        if self._repeat_active:
            source = self._repeat_source
            try:
                with self.store.read_db(timeout=CONTROL_WRITE_TIMEOUT) as db:
                    return bool(
                        self._active_session(db, require_transport=require_transport) is not None
                        and source is not None
                        and self.reply is not None
                        and source.exact_text(db, self.account_id, self.id) == self.reply
                        and self._repeat_active
                        and generation == self.generation
                    )
            except (sqlite3.Error, ProviderError, OSError, ValueError):
                return False
        if not self._valid(require_transport=require_transport):
            return False
        event_id = self.event_id
        if not event_id:
            return True
        # A context selection can commit during the session and carrier reads.
        with self.store.read_db(snapshot=False) as db:
            return current_db(db, self.account_id, event_id)

    def interrupt(self, *, preserve_repeat=False):
        with self.lock:
            self._lead_send_intent = None
            self._studio_presentation_turn = None
            self._tasks_draft_preview = None
            self._tasks_draft_question = None
            self._tasks_draft_answer = None
            self._tasks_draft_lane_generation = None
            self._tasks_draft_retired_generation = None
            self._reply_wait.clear()
            self._reply_wait_origin = None
            # Only a next-turn teardown of an already complete source can
            # preserve the RAM pointer. A Stop, active replay, failed/pending
            # response, or actual new turn always retires it.
            retained = (
                self._repeat_source
                if preserve_repeat and not self._repeat_active and self.reply is None
                else None
            )
            event_id = None if self._repeat_active or retained is not None else self.event_id
            self._repeat_candidate = None
            self._repeat_source = retained
            self._repeat_active = False
            self._repeat_heard = self._repeat_media_end = 0
            self.reply = None
            self.reply_aliases = ()
            self.reply_private_reference = None
            self.playback_offer = None
            self.browser_status = None
            self._calendar_offer_candidate = None
            self.status_intake = None
            self.generation += 1
            self.event_id = None
            self.request_id = None
            self.token.cancel()
            self.token = Cancellation()
            self.interruption_persisted = self._finish_interrupt(event_id, timeout=CONTROL_WRITE_TIMEOUT)
            return self.generation

    def disqualify_repeat(self, generation):
        """A later host-side work presentation is not replayable dialogue."""
        with self.lock:
            if generation == self.generation:
                self._repeat_candidate = None

    def _remember_complete_reply(self):
        # Called only after the original full playback/display receipt was
        # successfully committed. New input clears the previous candidate.
        self._repeat_source = self._repeat_candidate
        self._repeat_candidate = None

    def copy_source_scope(self, generation, request):
        """Current completed ordinary reply only; never return clipboard text."""
        if type(generation) is not int or type(request) is not str or not CAPTURE_ID.fullmatch(request):
            return None
        with self.lock:
            source = self._repeat_source
            if (
                self._carrier_live is not None
                or self.crew_profile
                or self.busy
                or self._repeat_active
                or self.reply is not None
                or self._pending_prefix is not None
                or source is None
                or source.generation != generation
                or generation != self.generation
                or request != self.request_id
                or self.listening_only(source.scope)
            ):
                return None
            try:
                with self.store.read_db(timeout=CONTROL_WRITE_TIMEOUT) as db:
                    if (
                        self._active_session(db) is not None
                        and source.exact_text(db, self.account_id, self.id) is not None
                    ):
                        return source.scope
            except (sqlite3.Error, ProviderError, OSError, ValueError):
                pass
            return None

    def _finish_repeat(self):
        # A replay is a transient presentation, never a new SQL turn or ACK.
        self._repeat_active = False
        self._repeat_heard = self._repeat_media_end = 0
        self.reply = None
        self.reply_aliases = ()
        self.browser_status = None

    def repeat(self, request_id, *, expected_context, received_at):
        """Return the same last eligible literal reply under a new media generation."""
        if (
            type(request_id) is not str
            or not CAPTURE_ID.fullmatch(request_id)
            or type(expected_context) is not int
            or expected_context < 0
            or type(received_at) not in (int, float)
            or not math.isfinite(received_at)
        ):
            raise ProviderError("voice-repeat-unavailable")
        with self.lock:
            if request_id in self._repeat_requests or len(self._repeat_requests) >= 256:
                raise ProviderError("voice-repeat-unavailable")
            self._repeat_requests.add(request_id)
            source = self._repeat_source
            if (
                self._carrier_live is not None
                or self.crew_profile
                or self.busy
                or self._repeat_active
                or self.reply is not None
                or self._pending_prefix is not None
                or source is None
                or source.scope != expected_context
                or self.listening_only(expected_context)
                or not self.started_at <= received_at <= self.store.clock()
            ):
                raise ProviderError("voice-repeat-unavailable")
            try:
                with self.store.read_db(timeout=CONTROL_WRITE_TIMEOUT) as db:
                    account = self._active_session(db, preferences=True)
                    literal = source.exact_text(db, self.account_id, self.id) if account is not None else None
                    communication = (
                        validate_communication(json.loads(account[0]).get("communication", {}))
                        if literal is not None and account is not None
                        else None
                    )
            except (sqlite3.Error, ProviderError, OSError, ValueError):
                literal = communication = None
            if literal is None or communication is None:
                self._repeat_source = None
                raise ProviderError("voice-repeat-unavailable")
            generation = self.interrupt(preserve_repeat=True)
            self.event_id, self.request_id = source.event_id, request_id
            self._repeat_source = source
            self._repeat_active = True
            self.reply_uses_journal = False
            self.reply_private_reference = None
            try:
                value = {
                    "type": "reply",
                    "generation": generation,
                    "request": request_id,
                    "action_id": None,
                    "action_state": None,
                    "replayed": True,
                    "apply_pronunciations": source.apply_pronunciations,
                    "company": self.company_snapshot(),
                    "voice": communication["voice"],
                    "timing": {
                        "reasoning_and_proposal_ms": 0.0,
                        "model_ms": 0.0,
                        "proposal_ms": 0.0,
                        "tool_ms": None,
                        "tool_state": "not-dispatched",
                        "planning_path": "local-repeat",
                        "suppress_work_progress": True,
                    },
                }
                self._bind_reply(literal, value)
                if not self.current(generation):
                    raise ProviderError("voice-repeat-unavailable")
            except (sqlite3.Error, ProviderError, OSError, ValueError):
                self.interrupt()
                raise ProviderError("voice-repeat-unavailable") from None
            return value | {"text": literal}

    def claim_repeat_media(self, generation, start, end):
        """Duplicate or backwards neural ranges cannot trigger a second replay."""
        with self.lock:
            if not self._repeat_active:
                return generation == self.generation and self.reply is not None
            if (
                self.reply is None
                or not self.current(generation)
                or not 0 <= self._repeat_media_end <= start < end <= len(self.reply)
            ):
                return False
            self._repeat_media_end = end
            return True

    def _finish_interrupt(self, event_id, *, timeout):
        prefix = self._pending_prefix
        if event_id is None and prefix is None:
            return True
        try:
            with self.store.db(timeout=timeout) as db:
                db.execute("BEGIN IMMEDIATE")
                recovered = self._recover_prefix(db, prefix) if prefix else None
                interrupted = event_id if event_id is not None else prefix.event_id if prefix else None
                if interrupted is not None:
                    self._retire_turn(db, interrupted)
        except sqlite3.OperationalError as error:
            if not _sqlite_busy(error):
                raise
            return False
        if prefix is not None:
            self.history_persisted = bool(recovered)
            self._pending_prefix = None
        return True

    @staticmethod
    def _retire_turn(db, event_id):
        db.execute(
            "UPDATE local_voice_turns SET state='interrupted',reply=NULL WHERE event_id=? "
            "AND state IN ('generating','ready')",
            (event_id,),
        )

    def retry_stopped_playback(self):
        if self._pending_prefix is None:
            return
        with self.lock:
            prefix = self._pending_prefix
            if prefix is not None and prefix.event_id != self.event_id and not self.closed:
                self.interruption_persisted = self._finish_interrupt(None, timeout=0)

    def context_generation(self, db=None):
        with nullcontext(db) if db is not None else self.store.db() as db:
            row = db.execute(
                "SELECT generation FROM company_state WHERE account_id=?", (self.account_id,)
            ).fetchone()
            return row[0] if row else 0

    def bind_reply_wait_origin(self, generation, request, scope, spoken):
        self._reply_wait.clear()
        self._reply_wait_origin = (generation, request, scope) if self.reply_wait_enabled and spoken else None

    def begin_reply_wait(self):
        origin = self._reply_wait_origin
        if (
            not self.reply_wait_enabled
            or not self.owner_offline
            or self.crew_profile
            or not self.busy
            or origin is None
            or origin[:2] != (self.generation, self.request_id)
        ):
            return None
        generation, request, scope = origin
        return generation if self._reply_wait.start(generation, request, scope, time.monotonic()) else None

    def finish_reply_wait(self, generation):
        self._reply_wait.finish(generation)

    def reply_wait_voice(self, generation, scope, *, idle):
        """Optional local status policy proof without blocking the control thread."""
        from .presence import current_db

        if (
            not self.reply_wait_protocol
            or not self.owner_offline
            or self.crew_profile
            or self.closed
            or generation != self.generation
            or (idle and (self.busy or self.reply is not None))
            or (not idle and not self.busy)
        ):
            return None
        try:
            with self.store.read_db(timeout=0, snapshot=False) as db:
                row = self._active_session(db, preferences=True)
                state = db.execute(
                    "SELECT generation,enabled,muted FROM company_state WHERE account_id=?",
                    (self.account_id,),
                ).fetchone()
                if (
                    row is None
                    or (state and (state["enabled"] or state["muted"]))
                    or (state["generation"] if state else 0) != scope
                    or (
                        not idle and (not self.event_id or not current_db(db, self.account_id, self.event_id))
                    )
                ):
                    return None
                prefs = json.loads(row[0])
                if not permits_optional_voice(prefs, self.store.clock()):
                    return None
                voice = validate_communication(prefs.get("communication", {}))["voice"]
                if voice.get("accent") or (
                    voice.get("language_explicit")
                    and (voice.get("language") or "").split("-", 1)[0].casefold() != "en"
                ):
                    return None
                return voice if generation == self.generation else None
        except (sqlite3.Error, ValueError, TypeError, ProviderError):
            return None

    def offer_reply_wait(self, voice_id):
        origin = self._reply_wait_origin
        if not self.reply_wait_enabled or origin is None or origin[:2] != (self.generation, self.request_id):
            return None
        generation, request, scope = origin
        if not self._reply_wait.due(generation, request, scope, time.monotonic()):
            return None
        if self.reply_wait_voice(generation, scope, idle=False) is None:
            return None
        return self._reply_wait.offer(
            generation, request, scope, time.monotonic(), permitted=True, voice_id=voice_id
        )

    def company_snapshot(self):
        value = company_view(self.store, self.account_id)
        if self.owner_offline:
            # The rehearsal's saved link/check-in settings are untouched;
            # the deliberately disconnected runtime must not display online.
            value = value | {"offline": True, "checkins": "off"}
            if value.get("active"):
                value["link"] = "offline"
        return value

    def listening_only(self, context):
        return self.listening_context is not None and self.listening_context == context

    def _check_crew_priority(self, db, expected_priority):
        if self.crew_profile and (
            local_crew_mute_pending(self.store, db, self.account_id)
            or (
                expected_priority is not _PRIORITY_UNBOUND
                and acknowledged_request(db, self.account_id) != expected_priority
            )
        ):
            raise ProviderError("voice-priority-mute-pending")

    def begin(
        self,
        text,
        *,
        expected_context=None,
        received_at=_RECEIVE_NOW,
        intake_context=None,
        expected_priority=_PRIORITY_UNBOUND,
        browser_request=None,
    ):
        if type(text) is not str or not 1 <= len(text.strip()) <= 2000 or "\x00" in text:
            raise ValueError("local-voice-text-bounds")
        if browser_request is not None and (
            type(browser_request) is not str or not re.fullmatch(r"[a-f0-9]{24}", browser_request)
        ):
            raise ValueError("local-voice-request-id")
        return self._begin(
            text.strip(), expected_context, received_at, intake_context, expected_priority, browser_request
        )

    def begin_transcript_readback(self, *, expected_context, received_at):
        return self._begin(None, expected_context, received_at, None, _PRIORITY_UNBOUND)

    def _begin(
        self, text, expected_context, received_at, intake_context, expected_priority, browser_request=None
    ):
        if expected_context is not None and (type(expected_context) is not int or expected_context < 0):
            raise ValueError("local-voice-context-generation")
        if received_at is _RECEIVE_NOW:
            received_at = self.store.clock()

        def valid_intake():
            now = self.store.clock()
            return (
                type(received_at) in (int, float)
                and math.isfinite(received_at)
                and type(now) in (int, float)
                and math.isfinite(now)
                and self.started_at <= received_at <= now
            )

        if not valid_intake():
            raise ProviderError("voice-intake-time-unavailable")
        command = (
            (
                (parse_studio_listen_control(text) if self._carrier_live is None else None)
                or control_name(control_text(text, channel="voice"))
            )
            if text is not None
            else None
        )
        context_selection = command is not None and _COMPANY_ON.fullmatch(command) is not None
        if text is not None and intake_context is None:
            intake_context = self.store.intake_context(self.account_id)
        with self.lock:
            if not self._valid():
                raise ProviderError("voice-session-expired")
            if self.busy:
                raise ProviderError("voice-generation-still-stopping")
            if expected_context is None:
                expected_context = self.context_generation()
            previous_question, previous_event, previous_request = (
                self._tasks_draft_question,
                self.event_id,
                self.request_id,
            )
            lead_intent = self._lead_send_intent
            old_generation = self.generation
            generation = self.interrupt()
            if lead_intent and text==lead_intent["text"] and browser_request is not None and lead_intent["generation"]==old_generation:
                self._lead_send_intent=lead_intent
            self.event_id = "local-voice:" + self.id + ":" + str(generation)
            self.request_id = browser_request
            status_intake = None
            pending_prefix = self._pending_prefix
            try:
                with self.store.db(timeout=CONTROL_WRITE_TIMEOUT) as db:
                    db.execute("BEGIN IMMEDIATE")
                    if not self.current(generation):
                        raise ProviderError("voice-session-expired")
                    if self.context_generation(db) != expected_context:
                        raise ProviderError("voice-context-changed")
                    self._check_crew_priority(db, expected_priority)
                    if not valid_intake():
                        raise ProviderError("voice-intake-time-unavailable")
                    if self.listening_only(expected_context) and not (
                        command in _LISTEN_CONTROLS | _LISTEN_EXIT or context_selection
                    ):
                        self.event_id = None
                        return generation, None, self.token
                    if pending_prefix is not None:
                        prefix_saved = self._recover_prefix(db, pending_prefix)
                        self._retire_turn(db, pending_prefix.event_id)
                    db.execute(
                        "INSERT INTO local_voice_turns(event_id,session_id,account_id,generation,state,created) "
                        "VALUES(?,?,?,?,'generating',?)",
                        (self.event_id, self.id, self.account_id, generation, self.store.clock()),
                    )
                    if text is not None:
                        db.execute(
                            "INSERT INTO messages(account_id,event_id,role,content,created,intake_timezone,prior_message_id) "
                            "VALUES(?,?,'user',?,?,?,?)",
                            (self.account_id, self.event_id, text, received_at, *intake_context),
                        )
                    from .studio_presentation import admit as admit_presentation

                    company = db.execute(
                        "SELECT enabled,muted FROM company_state WHERE account_id=?", (self.account_id,)
                    ).fetchone()
                    mode = admit_presentation(
                        text,
                        studio=self.studio_presentation_enabled and browser_request is not None,
                        crew=bool(self.crew_profile),
                        carrier=self._carrier_live is not None,
                        company_active=bool(company and company["enabled"]),
                        muted=bool(company and company["muted"]),
                        priority_pending=bool(self.crew_profile and expected_priority),
                        listening_only=self.listening_only(expected_context),
                    )
                    if mode is not None:
                        self._studio_presentation_turn = (self.event_id, generation, expected_context, mode)
                    if self.owner_offline:
                        from .offline_owner import bind_turn as bind_offline_turn

                        bind_offline_turn(self.store, db, self.account_id, self.event_id, text or "")
                    elif text is None or command in _LISTEN_CONTROLS or mode is not None:
                        bind_turn(self.store, db, self.account_id, self.event_id, text or "", channel="voice")
                    else:
                        from .studio_calendar_entry import recognizes as calendar_form
                        from .studio_calendar_offer import recognizes as calendar_offer_form
                        from .studio_gmail_reply import recognizes as gmail_reply_form
                        from .studio_combined_day_plan import recognizes as day_plan_request
                        from .studio_calendar_reschedule import recognizes as selected_reschedule
                        from .studio_calendar_cancel import recognizes as selected_cancel, recognizes_recheck as cancel_check
                        from .studio_mail_drafts import recognizes as draft_review_request
                        from .studio_briefing_now import recognizes as briefing_now_request
                        from .studio_lead_send import recognizes as lead_send_request
                        from .studio_reminder_replace import recognizes as reminder_replacement_request
                        from .studio_task_calendar import recognizes as selected_task_calendar
                        from .studio_task_reminder import recognizes as selected_task_reminder
                        from .studio_calendar_task import recognizes as selected_calendar_task
                        from .studio_calendar_reminder import recognizes as selected_reminder
                        from .gmail_calendar_event import recognizes as gmail_calendar_request, answer_lane as gmail_calendar_answer, answer_candidate as gmail_calendar_details
                        from .gmail_followup_reminder import recognizes as gmail_reminder_request, answer_lane as gmail_reminder_answer, answer_candidate as gmail_reminder_time
                        from .calendar_offer_conversation import (
                            recognizes as natural_offer,
                            answer_lane,
                            answer_recognizes,
                            requires_clarification as natural_offer_clarification,
                        )
                        from .draft_time_revision import intake_lane as draft_time_intake_lane
                        from .work_status import recheck_task_id

                        followup = None
                        if previous_question is not None and browser_request is not None:
                            from .studio_tasks_draft import resolve_at_intake

                            followup = resolve_at_intake(
                                self,
                                db,
                                previous_question,
                                previous_event,
                                previous_request,
                                browser_request,
                                text,
                                expected_context,
                            )
                        from .studio_tasks_draft import date_answer_lane

                        direct_calendar = (
                            recheck_task_id(text)
                            if self.local_review_enabled
                            and browser_request is not None
                            and self._carrier_live is None
                            and not self.crew_profile
                            and not (company and (company["enabled"] or company["muted"]))
                            else None
                        )
                        if direct_calendar is not None:
                            bind_turn(self.store, db, self.account_id, self.event_id, text, channel="voice")
                            status_intake = {
                                "recheck_target": direct_calendar,
                                "studio_calendar_recheck": direct_calendar,
                            }
                        elif (
                            calendar_form(text)
                            or calendar_offer_form(text)
                            or gmail_reply_form(text)
                            or day_plan_request(text)
                            or selected_reschedule(text)
                            or selected_cancel(text)
                            or cancel_check(text)
                            or draft_review_request(text)
                            or briefing_now_request(text)
                            or lead_send_request(text)
                            or reminder_replacement_request(text)
                            or selected_task_calendar(text)
                            or selected_task_reminder(text)
                            or selected_calendar_task(text)
                            or selected_reminder(text)
                            or gmail_calendar_request(text)
                            or (self.local_review_enabled and self._carrier_live is None and gmail_calendar_details(text) and gmail_calendar_answer(db, self.account_id, self.event_id, current_normal=False))
                            or gmail_reminder_request(text)
                            or (self.local_review_enabled and self._carrier_live is None and gmail_reminder_time(text) and gmail_reminder_answer(db, self.account_id, self.event_id, current_normal=False))
                            or natural_offer(text)
                            or natural_offer_clarification(text)
                            or (
                                answer_recognizes(text)
                                and answer_lane(
                                    db,
                                    self.account_id,
                                    self.event_id,
                                    self.store.clock(),
                                    require_fresh=False,
                                )
                            )
                        ):
                            # Form title is inert owner data; never parse its contents as a correction.
                            bind_turn(self.store, db, self.account_id, self.event_id, text, channel="voice")
                        elif (
                            self.local_review_enabled
                            and browser_request is not None
                            and draft_time_intake_lane(self, db, self.event_id, text)
                        ):
                            # Exact no-send wording edit of a fully displayed prior draft;
                            # do not bind/cancel unrelated approved work.
                            bind_turn(self.store, db, self.account_id, self.event_id, text, channel="voice")
                        elif (
                            followup is not None
                            or self.local_review_enabled
                            and self._carrier_live is None
                            and not self.crew_profile
                            and date_answer_lane(self, db, previous_question, text)
                        ):
                            # The exact direct date answer belongs to the
                            # inert draft question, not an unrelated action.
                            bind_turn(self.store, db, self.account_id, self.event_id, text, channel="voice")
                            self._tasks_draft_lane_generation = generation
                            if followup is not None:
                                self._tasks_draft_answer = (previous_question, browser_request)
                        else:
                            from .revisions import prepare as prepare_revision

                            prepare_revision(
                                self.store, db, self.account_id, self.event_id, text, channel="voice"
                            )
                            account = {"id": self.account_id, "epoch": self.epoch}
                            status_intake = (
                                capture_spoken_status(
                                    self.store,
                                    db,
                                    account,
                                    self.event_id,
                                    text,
                                    home_status_focus=self._home_status_focus,
                                )
                                or {}
                            ) | contacts.capture_voice_answer(
                                db, self.account_id, self.event_id, text, self.store.clock()
                            )
                    if command == "resume company":
                        self._check_crew_priority(db, expected_priority)
            except Exception as error:
                self._studio_presentation_turn = None
                self._tasks_draft_answer = None
                self._tasks_draft_lane_generation = None
                self._tasks_draft_question = None
                self.event_id = self.request_id = None
                self.reply = None
                self.reply_aliases = ()
                self.token.cancel()
                if isinstance(error, sqlite3.OperationalError) and _sqlite_busy(error):
                    raise ProviderError("voice-journal-busy", retryable=True) from None
                raise
            self._home_status_focus = None
            if pending_prefix is not None:
                self.history_persisted = prefix_saved
                self._pending_prefix = None
            if command in _LISTEN_START:
                self.listening_context = expected_context
            elif (
                command in _LISTEN_RESUME | _LISTEN_EXIT
                or context_selection
                or not self.listening_only(expected_context)
            ):
                self.listening_context = None
            self.generation_cleanup = "saved"
            if status_intake:
                self.status_intake = (self.event_id, status_intake)
            self.busy = True
            return generation, self.event_id, self.token

    def generate(
        self,
        text,
        generation,
        event_id,
        token,
        *,
        defer_status_playback=False,
        analysis_delivery=None,
        background_recheck=False,
        site_input=False,
    ):
        if event_id is None:
            if not self.current(generation):
                raise ProviderError("voice-turn-interrupted")
            return {"type": "listening-only", "generation": generation}
        started = time.perf_counter()
        timings: dict[str, Any] = {}
        try:
            account = self.store.account(self.account_id)
            command = (
                (
                    (parse_studio_listen_control(text) if self._carrier_live is None else None)
                    or control_name(control_text(text, channel="voice"))
                )
                if text is not None
                else None
            )
            presentation = self._studio_presentation_turn
            site = None
            if site_input and self.local_review_enabled and not self.owner_offline and not self.crew_profile:
                site = self.site_chat.handle(text, generation, self.context_generation())
            else:
                self.site_chat.clear()
            if site is not None:
                reply, action_id = site[0], None
                timings.update(suppress_work_progress=True, planning_path="studio-site-project")
            elif presentation is not None and presentation[:2] == (event_id, generation):
                from .studio_presentation import acknowledgment

                reply, action_id = acknowledgment(presentation[3]), None
                timings.update(
                    model_ms=0.0,
                    proposal_ms=0.0,
                    tool_ms=None,
                    tool_state="not-dispatched",
                    suppress_work_progress=True,
                    planning_path="studio-local-presentation-control",
                )
            elif command in _LISTEN_CONTROLS:
                reply = render_event(
                    "listen_only_started" if command in _LISTEN_START else "listen_only_resumed",
                    preferences=account["preferences"],
                    channel="voice",
                )
                action_id = None
                timings.update(model_ms=0.0, proposal_ms=0.0, tool_ms=None, suppress_work_progress=True)
            elif text is None:
                reply = render_event(
                    "transcript_readback", preferences=account["preferences"], channel="voice"
                )
                action_id = None
                timings.update(model_ms=0.0, proposal_ms=0.0, tool_ms=None)
            else:
                intake = self.status_intake
                reply, action_id = respond(
                    self.pilot,
                    self.account_id,
                    text.strip(),
                    event_id,
                    account,
                    lambda: self.current(generation),
                    cancellation=token,
                    fast=True,
                    timings=timings,
                    pronunciation_playback=True,
                    carrier_provider="bandwidth" if self._carrier_live is not None else None,
                    status_intake=intake[1] if intake and intake[0] == event_id else None,
                    background_recheck=background_recheck,
                    **({"local_review": True} if self.local_review_enabled else {}),
                    **(
                        {"local_session": self}
                        if self.local_reminders_enabled or self.owner_offline or self.local_review_enabled
                        else {}
                    ),
                )
            with self.lock:
                if not self.current(generation):
                    raise ProviderError("voice-turn-interrupted")
                try:
                    with self.store.db(timeout=CONTROL_WRITE_TIMEOUT) as db:
                        db.execute("BEGIN IMMEDIATE")
                        if not self.current(generation):
                            raise ProviderError("voice-turn-interrupted")
                        db.execute(
                            "UPDATE local_voice_turns SET state='ready',reply=NULL,action_id=? WHERE event_id=?",
                            (timings.get("work_recheck", {}).get("target", action_id), event_id),
                        )
                        if question := timings.pop("mail_recipient_question", None):
                            contacts.record_voice_question(
                                db, account, event_id, question, reply, self.store.clock()
                            )
                except sqlite3.OperationalError as error:
                    if not _sqlite_busy(error):
                        raise
                    raise ProviderError("voice-journal-busy", retryable=True) from None
                self.reply_private_reference = None
                if timings.get("local_checklist_status") is True:
                    self.reply_private_reference = _CHECKLIST_HISTORY_MARKER
                elif timings.get("local_reminder_series_status") is True:
                    from .studio_reminders import SERIES_HISTORY_REFERENCE

                    self.reply_private_reference = SERIES_HISTORY_REFERENCE
                self.reply_uses_journal = (
                    "work_status" in timings
                    or "local_reminder_status" in timings
                    or self.reply_private_reference is not None
                )
                repeat_eligible = timings.pop("_repeat_eligible", False) is True
                communication = validate_communication(
                    self.store.account(self.account_id)["preferences"].get("communication", {})
                )
                value = {
                    "type": "reply",
                    "generation": generation,
                    "action_id": action_id,
                    "action_state": "proposed" if action_id else None,
                    "apply_pronunciations": timings.pop("apply_pronunciations", False),
                    "company": self.company_snapshot(),
                    "voice": communication["voice"],
                    "timing": {
                        "reasoning_and_proposal_ms": (time.perf_counter() - started) * 1000,
                        **timings,
                    },
                }
                if (
                    presentation is not None
                    and presentation == self._studio_presentation_turn
                    and presentation[:2] == (event_id, generation)
                    and action_id is None
                    and value["company"].get("scope") == presentation[2]
                    and value["company"].get("active") is False
                    and value["company"].get("muted", False) is False
                ):
                    from .studio_presentation import presentation_frame

                    value["studio_presentation"] = presentation_frame(presentation[3], presentation[2])
                if site and site[1]:
                    value["site_preview"] = site[1]
                question = self._tasks_draft_question
                if question is not None and action_id is None:
                    from .studio_tasks_draft import DATE_QUESTION

                    if (
                        reply == DATE_QUESTION
                        and question.event_id == event_id
                        and question.request_id == self.request_id
                        and question.generation == generation
                        and question.scope == self.context_generation()
                    ):
                        # Presentation hint only. The following intake independently
                        # verifies the durable full question and all owner pins.
                        value["tasks_create_date_question"] = {
                            "scope": question.scope,
                            "generation": generation,
                        }
                preview, self._tasks_draft_preview = self._tasks_draft_preview, None
                if preview is not None and action_id is None:
                    from .studio_tasks_draft import preview_current

                    task_draft = preview_current(self, event_id, generation, preview)
                    if task_draft is not None:
                        value["tasks_create_draft"] = task_draft
                status = timings.get("work_status", {})
                target = status.get("status_target", status.get("home_draft_id", status.get("task_id")))
                if defer_status_playback and target is not None:
                    self.playback_offer = (target, value)
                    return {"type": "playback-pending", "generation": generation}
                if analysis_delivery is not None and not self.reply_uses_journal:
                    value.update(analysis_delivery(communication))
                self._bind_reply(reply, value)
                company = value["company"]
                if (
                    repeat_eligible
                    and self._carrier_live is None
                    and not self.crew_profile
                    and action_id is None
                    and not self.reply_uses_journal
                    and not company["active"]
                    and not company.get("muted")
                ):
                    self._repeat_candidate = RepeatSource.capture(
                        event_id, generation, company["scope"], reply, value["apply_pronunciations"]
                    )
                self._remember_home_status(event_id, status)
                return value | {"text": reply}
        except Exception:
            self._studio_presentation_turn = None
            self._tasks_draft_preview = None
            self._tasks_draft_question = None
            self._tasks_draft_answer = None
            self.reply = None
            self.reply_aliases = ()
            try:
                with self.store.db(timeout=CONTROL_WRITE_TIMEOUT) as db:
                    db.execute(
                        "UPDATE local_voice_turns SET state=?,reply=NULL WHERE event_id=? AND state='generating'",
                        ("failed" if self.current(generation) else "interrupted", event_id),
                    )
            except Exception as cleanup_error:
                self.generation_cleanup = (
                    "pending"
                    if isinstance(cleanup_error, sqlite3.OperationalError) and _sqlite_busy(cleanup_error)
                    else "failed"
                )
            else:
                self.generation_cleanup = "saved"
            raise
        finally:
            with self.lock:
                self.busy = False

    def _read_status(self, generation, event_id, target, *, timeout):
        if self.owner_offline:
            return None
        from .work_status import refresh

        with self.store.read_db(timeout=timeout) as db:
            if generation != self.generation or event_id != self.event_id or not self._valid(db):
                return None
            account = dict(db.execute("SELECT * FROM accounts WHERE id=?", (self.account_id,)).fetchone())
            account["preferences"] = json.loads(account["preferences"])
            reply, evidence = refresh(self.store, db, account, event_id, target, channel="voice")
            return reply, evidence, account["preferences"]

    def status_at_submission(self, generation, event_id, target):
        """Read saved evidence and the pending disconnect marker without waiting on writers."""
        return self._read_status(generation, event_id, target, timeout=0)

    def _remember_home_status(self, event_id, evidence):
        if (
            self._carrier_live is None
            and evidence.get("home_draft_id")
            and evidence.get("task_id")
            and (evidence.get("state") == "uncertain" or evidence.get("resolution") == "outcome-unconfirmed")
        ):
            self._home_status_focus = _HomeStatusFocus(
                event_id, evidence["home_draft_id"], evidence["task_id"]
            )

    def _bind_reply(self, reply, value):
        """Snapshot literal pronunciation spans with the exact published reply."""
        # The carrier cannot acknowledge playback and owns its transient audio.
        self.reply = reply if self._carrier_live is None else None
        self.reply_aliases = ()
        self._calendar_offer_candidate = None
        timing = value.get("timing", {})
        relevant = (
            timing.get("work_status", {}).get("resolution") == "saved-open-times"
            or "calendar_offer_question" in timing
        )
        if (
            relevant
            and self._carrier_live is None
            and self.local_review_enabled
            and not self.owner_offline
            and not self.crew_profile
            and self.event_id is not None
        ):
            from .calendar_offer_conversation import capture_reply

            try:
                with self.store.read_db(timeout=CONTROL_WRITE_TIMEOUT) as db:
                    self._calendar_offer_candidate = capture_reply(
                        db,
                        self.account_id,
                        self.id,
                        self.event_id,
                        self.generation,
                        reply,
                        timing,
                        self.store.clock(),
                    )
            except sqlite3.OperationalError as error:
                if not _sqlite_busy(error):
                    raise
        timing.pop("calendar_offer_question", None)
        if not self.browser_pronunciations or self._carrier_live is not None:
            return
        conflict = False
        from .quick_replies import TIP_VERSION, tip_speech_aliases

        if timing.get("reply_route") == TIP_VERSION + ":tip" and (
            value["voice"].get("language") or "en"
        ).split("-")[0].lower() == "en":
            self.reply_aliases = tip_speech_aliases(reply)
            value["apply_pronunciations"] = bool(self.reply_aliases)
        elif value["apply_pronunciations"]:
            try:
                self.reply_aliases = aliases_for(reply, value["voice"]["pronunciations"])
            except PronunciationConflict:
                # Do not silently choose an ambiguous guide or send its text.
                conflict = True
        value["pronunciation_aliases"] = [
            {"start": alias.start, "end": alias.end, "guide": alias.guide} for alias in self.reply_aliases
        ]
        value["pronunciation_conflict"] = conflict

    def prepare_playback(self, generation, request_id, *, include_binding=False, monitor_browser=False):
        """Release a status once, using the latest saved state of its selected task."""
        with self.lock:
            offer = self.playback_offer
            event_id = self.event_id
            if (
                offer is None
                or event_id is None
                or generation != self.generation
                or request_id != self.request_id
            ):
                return None
        started = time.perf_counter()
        self.pilot.sync_google_disconnect(self.account_id)
        self.pilot.sync_canvas_connection(self.account_id)
        try:
            snapshot = self._read_status(generation, event_id, offer[0], timeout=CONTROL_WRITE_TIMEOUT)
        except sqlite3.OperationalError as error:
            if not _sqlite_busy(error):
                raise
            raise ProviderError("voice-journal-busy", retryable=True) from None
        if snapshot is None:
            return None
        reply, evidence, preferences = snapshot
        with self.lock:
            if self.playback_offer is not offer or not self.current(generation):
                return None
            self.playback_offer = None
            self._remember_home_status(event_id, evidence)
            communication = validate_communication(preferences.get("communication", {}))
            value = offer[1] | {
                "text": reply,
                "request": request_id,
                "voice": communication["voice"],
                "timing": offer[1]["timing"]
                | {
                    "work_status": evidence,
                    "playback_refresh_ms": (time.perf_counter() - started) * 1000,
                },
            }
            if include_binding:
                value["status_target"] = offer[0]
            self._bind_reply(reply, value)
            if monitor_browser:
                self.browser_status = _BrowserStatus(
                    generation, request_id, event_id, offer[0], reply, evidence
                )
            return value

    def withdraw_changed_browser_status(self):
        with self.lock:
            published = self.browser_status
        if published is None:
            return None
        try:
            latest = self.status_at_submission(published.generation, published.event_id, published.target)
        except ProviderError:
            latest = None
        except sqlite3.OperationalError as error:
            if not _sqlite_busy(error):
                raise
            return None  # The next bounded poll can observe the committed state.
        if latest is not None:
            text, evidence, _ = latest
            original = {key: value for key, value in published.evidence.items() if key != "as_of"}
            current = {key: value for key, value in evidence.items() if key != "as_of"}
            if text == published.text and current == original:
                return None
        with self.lock:
            if self.browser_status is not published:
                return None
            return {
                "type": "status-withdrawn",
                "generation": published.generation,
                "request": published.request,
                "next_generation": self.interrupt(),
            }

    def work_progress(
        self, work, *, follow_earlier=False, include_result=False, read_timeout=0, current_delivery=None
    ):
        from .work_status import foreground_progress

        earlier = (self._carrier_live is not None or follow_earlier) and work.generation != self.generation
        with self.store.read_db(timeout=read_timeout) as db:
            if current_delivery is not None:
                from .presence import current_db

                # Media requires the currently visible browser delivery as
                # well as the originating work's scoped proof. Read both in
                # one snapshot rather than opening extra databases per PCM.
                event_id = self.event_id
                if (
                    current_delivery != (self.generation, self.request_id)
                    or event_id is None
                    or not current_db(db, self.account_id, event_id)
                    or voice_capture_policy(self.store, self.account_id, db=db)[1]
                ):
                    return False, None
            if self.owner_offline:
                from .offline_owner import review_task_current

                row = db.execute(
                    "SELECT id,account_id,epoch,kind,args FROM tasks WHERE id=? AND account_id=? "
                    "AND json_extract(args,'$.name')='reminder.create' AND json_extract(args,'$.local_review.session_id')=?",
                    (work.action_id, self.account_id, self.id),
                ).fetchone()
                if row is None or not review_task_current(
                    self.pilot, db, dict(row) | {"args": json.loads(row["args"])}
                ):
                    return False, None
            active = self._active_session(db, preferences=True)
            if (
                active is None
                or not db.execute(
                    "SELECT 1 FROM local_voice_turns WHERE session_id=? AND account_id=? "
                    "AND event_id=? AND action_id=? AND generation=? "
                    "AND (state IN ('ready','played') OR (? AND state='interrupted'))",
                    (self.id, self.account_id, work.event_id, work.action_id, work.generation, earlier),
                ).fetchone()
            ):
                return False, None
            account = {"id": self.account_id, "epoch": self.epoch, "preferences": json.loads(active[0])}
            if include_result:
                account["timezone"] = db.execute(
                    "SELECT timezone FROM accounts WHERE id=?", (self.account_id,)
                ).fetchone()[0]
            try:
                return foreground_progress(
                    self.store,
                    db,
                    account,
                    work.event_id,
                    work.action_id,
                    earlier=earlier,
                    include_result=include_result,
                    recheck_id=work.recheck_id,
                )
            except ProviderError:
                return False, None

    def _save_reply_text(self, db, event_id, content, journal_reply):
        if content:
            db.execute(
                "INSERT INTO messages(account_id,event_id,role,content,created,journal_reply) "
                "VALUES(?,?,'assistant',?,?,?) ON CONFLICT(account_id,event_id,role) "
                "DO UPDATE SET content=excluded.content,journal_reply=excluded.journal_reply",
                (self.account_id, event_id, content, self.store.clock(), journal_reply),
            )

    def _save_prefix(self, db, prefix):
        # Keep the original prefix and its actual length in RAM for ACK
        # and crash recovery; do not copy temporary local status text into the journal.
        content = (
            prefix.redacted_reference if prefix.redacted_reference and prefix.content else prefix.content
        )
        self._save_reply_text(
            db, prefix.event_id, content, prefix.journal_reply or prefix.redacted_reference is not None
        )

    def _record_calendar_offer_display(self, db, generation):
        candidate = self._calendar_offer_candidate
        if candidate is not None and self.event_id is not None and self.reply is not None:
            from .calendar_offer_conversation import record_display

            record_display(
                db,
                self.account_id,
                self.id,
                self.event_id,
                generation,
                self.reply,
                candidate,
                self.store.clock(),
            )

    def acknowledge_displayed(self, generation, request, characters):
        """Save exact action-free browser text, never an audible or approval receipt."""
        from .presence import current_db

        if type(generation) is not int or type(characters) is not int:
            return False
        with self.lock:
            if (
                self._carrier_live is not None
                or self.closed
                or generation != self.generation
                or request != self.request_id
                or not self.event_id
                or not self.reply
                or characters != len(self.reply)
                or self._pending_prefix is not None
                or self.playback_offer is not None
            ):
                return False
            if self._repeat_active:
                if self._repeat_heard or not self.current(generation):
                    return False
                self._finish_repeat()
                return True
            try:
                with self.store.db(timeout=CONTROL_WRITE_TIMEOUT) as db:
                    db.execute("BEGIN IMMEDIATE")
                    if not self._valid(db) or not current_db(db, self.account_id, self.event_id):
                        return False
                    _, muted, _ = voice_capture_policy(self.store, self.account_id, db=db)
                    if muted or (
                        self.crew_profile and local_crew_mute_pending(self.store, db, self.account_id)
                    ):
                        return False
                    row = db.execute(
                        "SELECT v.state,v.heard,v.action_id FROM local_voice_turns v JOIN messages m "
                        "ON m.account_id=v.account_id AND m.event_id=v.event_id AND m.role='user' "
                        "WHERE v.event_id=? AND v.session_id=? AND v.account_id=? AND v.generation=?",
                        (self.event_id, self.id, self.account_id, generation),
                    ).fetchone()
                    if row is None or row["state"] != "ready" or row["heard"] or row["action_id"] is not None:
                        return False
                    content = self.reply_private_reference or self.reply
                    self._save_reply_text(db, self.event_id, content, self.reply_uses_journal)
                    db.execute(
                        "UPDATE local_voice_turns SET state='displayed',reply=NULL WHERE event_id=?",
                        (self.event_id,),
                    )
                    self._record_calendar_offer_display(db, generation)
                    from .studio_conversation_lanes import mark_studio_dialogue

                    mark_studio_dialogue(db, self, self._repeat_candidate)
            except sqlite3.OperationalError as error:
                if not _sqlite_busy(error):
                    raise
                # No text replay buffer at disconnect or after retirement.
                self.history_persisted = False
                return False
            self.history_persisted = True
            self._calendar_offer_candidate = None
            self._remember_complete_reply()
            self.reply = None
            self.reply_aliases = ()
            self.browser_status = None
            return True

    def _recover_prefix(self, db, prefix):
        from .presence import current_db

        original = db.execute(
            "SELECT v.heard FROM local_voice_turns v JOIN local_voice_sessions s ON s.id=v.session_id "
            "JOIN accounts a ON a.id=s.account_id JOIN messages m ON m.account_id=v.account_id "
            "AND m.event_id=v.event_id AND m.role='user' WHERE v.account_id=? AND v.session_id=? "
            "AND v.event_id=? AND v.state IN ('ready','interrupted') AND a.enabled=1 AND a.epoch=s.epoch "
            "AND (a.provisioned=1 OR a.sms_provider='local') AND s.expires>?",
            (self.account_id, self.id, prefix.event_id, self.store.clock()),
        ).fetchone()
        if (
            original is None
            or not current_db(db, self.account_id, prefix.event_id)
            or not self._reply_context_current(db)
            or (self.crew_profile and local_crew_mute_pending(self.store, db, self.account_id))
        ):
            return False
        heard = len(prefix.content)
        if original["heard"] < heard:
            self._save_prefix(db, prefix)
        db.execute(
            "UPDATE local_voice_turns SET heard=MAX(heard,?),state='interrupted',reply=NULL WHERE event_id=?",
            (heard, prefix.event_id),
        )
        return True

    def acknowledge(self, generation, heard, *, complete=False):
        if type(generation) is not int or type(heard) is not int or type(complete) is not bool:
            raise ValueError("local-voice-playback-ack")
        with self.lock:
            if self._carrier_live is not None:
                return False  # This carrier supplies no playback acknowledgments.
            if self.closed or generation != self.generation or not self.event_id or self.reply is None:
                return False
            pending = self._pending_prefix
            if (
                not 0 <= heard <= len(self.reply)
                or (complete and heard != len(self.reply))
                or any(alias.start < heard < alias.end for alias in self.reply_aliases)
                or (
                    pending is not None and pending.event_id == self.event_id and heard < len(pending.content)
                )
            ):
                raise ValueError("local-voice-playback-ack")
            if self._repeat_active:
                if not self.current(generation):
                    return False
                if heard < self._repeat_heard:
                    raise ValueError("local-voice-playback-ack")
                self._repeat_heard = heard
                if complete:
                    self._finish_repeat()
                return True
            prefix = _PlayedPrefix(
                self.event_id, self.reply[:heard], self.reply_uses_journal, self.reply_private_reference
            )
            try:
                with self.store.db(timeout=CONTROL_WRITE_TIMEOUT) as db:
                    db.execute("BEGIN IMMEDIATE")
                    # A browser playback report can arrive just before the socket closes.
                    if not self.current(generation, require_transport=False):
                        return False
                    row = db.execute(
                        "SELECT * FROM local_voice_turns WHERE event_id=?", (self.event_id,)
                    ).fetchone()
                    if row["state"] != "ready" or self.reply is None:
                        return False
                    if row["heard"] > heard:
                        raise ValueError("local-voice-playback-ack")
                    self._save_prefix(db, prefix)
                    db.execute(
                        "UPDATE local_voice_turns SET heard=?,state=?,reply=NULL WHERE event_id=?",
                        (heard, "played" if complete else "ready", self.event_id),
                    )
                    if complete:
                        self._record_calendar_offer_display(db, generation)
                        contacts.mark_voice_question_played(
                            db, self.account_id, self.event_id, self.store.clock()
                        )
                        from .studio_conversation_lanes import mark_studio_dialogue

                        mark_studio_dialogue(db, self, self._repeat_candidate)
            except sqlite3.OperationalError as error:
                if not _sqlite_busy(error):
                    raise
                if prefix.content:
                    self._pending_prefix = prefix
                self.history_persisted = False
                return False
            if pending is not None and pending.event_id == self.event_id:
                self._pending_prefix = None
            self.history_persisted = True
            if complete:
                self._calendar_offer_candidate = None
                self._remember_complete_reply()
                focus = self._home_status_focus
                if focus is not None and focus.event_id == self.event_id:
                    focus.played_at = self.store.clock()
                self.reply = None
                self.reply_aliases = ()
                self.browser_status = None
            return True

    def close(self):
        with self.lock:
            self._studio_presentation_turn = None
            self._tasks_draft_preview = None
            self._tasks_draft_question = None
            self._tasks_draft_answer = None
            self._tasks_draft_lane_generation = None
            self._tasks_draft_retired_generation = None
            self._reply_wait.clear()
            self._reply_wait_origin = None
            # The live fence and private RAM cleanup cannot depend on a writer lock.
            self.closed = True
            self._repeat_candidate = self._repeat_source = None
            self._repeat_active = False
            self._repeat_heard = self._repeat_media_end = 0
            self._repeat_requests.clear()
            self.listening_context = None
            self.reply = None
            self.reply_aliases = ()
            self.reply_private_reference = None
            self.playback_offer = None
            self.browser_status = None
            self._calendar_offer_candidate = None
            self._home_status_focus = None
            self.event_id = self.request_id = None
            self.generation += 1
            self.close_persisted = False
            self.token.cancel()
            prefix, self._pending_prefix = self._pending_prefix, None
            try:
                with self.store.db(timeout=CONTROL_WRITE_TIMEOUT) as db:
                    db.execute("BEGIN IMMEDIATE")
                    recovered = self._recover_prefix(db, prefix) if prefix else None
                    db.execute(
                        "UPDATE local_voice_turns SET state='interrupted',reply=NULL WHERE session_id=? "
                        "AND state IN ('generating','ready')",
                        (self.id,),
                    )
                    db.execute("UPDATE local_voice_sessions SET expires=0 WHERE id=?", (self.id,))
            except sqlite3.OperationalError as error:
                if not _sqlite_busy(error):
                    raise
                return False
            if prefix is not None:
                self.history_persisted = bool(recovered)
            self.close_persisted = True
            return True

    def select_voice(self, voice_id, language):
        return self._select_voice_fields({"voice_id": voice_id, "language": language})

    def select_stock_voice(self, voice_id):
        return self._select_voice_fields({"stock_voice_id": voice_id})

    def _select_voice_fields(self, fields):
        try:
            with self.lock, self.store.db(timeout=CONTROL_WRITE_TIMEOUT) as db:
                db.execute("BEGIN IMMEDIATE")
                if not self._valid(db):
                    raise ProviderError("voice-session-expired")
                if "stock_voice_id" in fields:
                    _, muted, review_required = voice_capture_policy(self.store, self.account_id, db=db)
                    if muted or review_required:
                        raise ProviderError("voice-preferences-unavailable")
                # Read and write under one session fence and transaction.
                from .profiles import update_preferences

                preferences = json.loads(
                    db.execute("SELECT preferences FROM accounts WHERE id=?", (self.account_id,)).fetchone()[
                        0
                    ]
                )
                if "voice_id" in fields and "language" in fields:
                    # The system voice picker supplies its installed locale
                    # as metadata, not authority to overwrite an independently
                    # chosen speaking language or regional preference.
                    validate_communication({"voice": fields})
                    saved_voice = validate_communication(preferences.get("communication", {}))["voice"]
                    fields = (
                        {"voice_id": fields["voice_id"]}
                        if saved_voice["language_explicit"]
                        else fields | {"language_explicit": False}
                    )
                prefs = update_preferences(
                    preferences,
                    {"communication": {"voice": fields}},
                )
                db.execute(
                    "UPDATE accounts SET preferences=? WHERE id=?", (json.dumps(prefs), self.account_id)
                )
                db.execute(
                    "INSERT INTO activity(account_id,event,detail,created) VALUES(?,'preferences-updated',?,?)",
                    (
                        self.account_id,
                        json.dumps({"source": "local-voice-session", "fields": ["communication.voice"]}),
                        self.store.clock(),
                    ),
                )
                return validate_communication(prefs["communication"])["voice"]
        except sqlite3.OperationalError as error:
            if not _sqlite_busy(error):
                raise
            raise ProviderError("voice-preferences-busy", retryable=True) from None


class OfflineRecognizer:
    """Streaming local Vosk. No downloader, remote recognizer or recording."""

    def __init__(self, model, *, include_word_confidence=False):
        from vosk import KaldiRecognizer

        self.decoder = KaldiRecognizer(model, 16000)
        if include_word_confidence:
            self.decoder.SetWords(True)
        self.word_confidences: tuple[float, ...] = ()
        self._timing = {"asr_feed_ms": 0.0, "asr_feed_calls": 0, "asr_flush_ms": 0.0}

    def _final_text(self, value):
        text = value.get("text", "")
        entries = value.get("result")
        if (
            isinstance(text, str)
            and isinstance(entries, list)
            and len(entries) <= 2000
            and all(
                isinstance(entry, dict)
                and isinstance(entry.get("word"), str)
                and type(entry.get("conf")) in (int, float)
                and 0 <= entry["conf"] <= 1
                for entry in entries
            )
            and [entry["word"] for entry in entries] == text.split()
        ):
            self.word_confidences = tuple(float(entry["conf"]) for entry in entries)
        return text

    def feed(self, pcm):
        if type(pcm) is not bytes or not 2 <= len(pcm) <= 6400 or len(pcm) % 2:
            raise ValueError("local-voice-pcm-frame")
        began = time.perf_counter()
        self.word_confidences = ()
        final = self.decoder.AcceptWaveform(pcm)
        value = json.loads(self.decoder.Result() if final else self.decoder.PartialResult())
        self._timing["asr_feed_ms"] += (time.perf_counter() - began) * 1000
        self._timing["asr_feed_calls"] += 1
        return bool(final), self._final_text(value) if final else value.get("partial", "")

    def flush(self):
        began = time.perf_counter()
        self.word_confidences = ()
        text = self._final_text(json.loads(self.decoder.FinalResult()))
        self.decoder.Reset()
        self._timing["asr_flush_ms"] += (time.perf_counter() - began) * 1000
        return text

    def timing(self):
        """Capture-local decoder work, without audio, text or an acoustic claim."""
        return dict(self._timing)

    def reset(self):
        self.word_confidences = ()
        self.decoder.Reset()
        self._timing = {"asr_feed_ms": 0.0, "asr_feed_calls": 0, "asr_flush_ms": 0.0}

    @classmethod
    def worker(cls, model, **kwargs):
        # KaldiRecognizer construction can also contend with local inference.
        # The browser control session need not wait for that native constructor.
        return RecognitionWorker(decoder_factory=lambda: cls(model), **kwargs)

    def prepare_controlled(self, cancelled, deadline):
        return self.prepare(cancelled=cancelled, deadline=deadline)

    def prepare(self, *, cancelled=None, deadline=None):
        """Initialize with bounded synthetic silence, never user audio or history.

        Historical standalone callers retain their five-second wall limit;
        the worker supplies its own total startup wall bound and cancellation.
        Native recognition additionally has a separate active-thread CPU budget.
        """
        controlled = deadline is not None
        if not controlled:
            deadline = time.monotonic() + 5
        cpu_began = time.thread_time()

        def check():
            if cancelled is not None and cancelled():
                raise RecognitionError("capture-recognition-prepare-cancelled")
            if time.monotonic() >= deadline:
                if controlled:
                    raise RecognitionError("capture-recognition-prepare-deadline")
                raise ValueError("local-voice-recognition-prepare")
            if time.thread_time() - cpu_began >= PREPARATION_CPU_SECONDS:
                raise RecognitionError("capture-recognition-prepare-cpu-budget")

        try:
            for _ in range(10):
                check()
                self.feed(bytes(3200))
            # Recheck immediately before and after the native flush.
            if controlled:
                check()
            self.flush()
            check()
        finally:
            # Preparation output and timing must never become a user's capture.
            self.reset()


class BrowserVoiceLab:
    """One private browser admission and one reasoning worker at a time."""

    def __init__(
        self,
        pilot,
        account_id,
        *,
        port=8796,
        lifetime=900,
        model=None,
        clock=time.monotonic,
        analysis_fixture=None,
        activity_factory=None,
        speech_renderer=None,
        local_reviews=False,
        transcript_shadow_decoder=None,
        nws_public_user_agent="VANCE-Pilot/1.0",
        crossref_public_user_agent="VANCE-Pilot/1.0",
        openlibrary_public_user_agent="VANCE-Pilot/1.0",
        learn_public_sdk_root=None,
        wikipedia_public_user_agent=None,
        checkin_schedule_admission=None,
        local_essentials=False,
    ):
        if type(local_essentials) is not bool or (local_essentials and (
            not getattr(pilot, "owner_offline", False) or pilot.reasoner is not None
            or model is not None or speech_renderer is not None or activity_factory is not None
            or analysis_fixture is not None or transcript_shadow_decoder is not None or not local_reviews
        )):
            raise ValueError("local-essentials-mode-invalid")
        self.local_essentials = local_essentials
        self.pilot, self.account_id, self.port, self.lifetime = pilot, account_id, port, lifetime
        if checkin_schedule_admission is not None:
            from .studio_checkin_schedule import RouteAdmission

            if type(checkin_schedule_admission) is not RouteAdmission:
                raise ValueError("checkin-schedule-admission-invalid")
        self.checkin_schedule_admission = checkin_schedule_admission
        self.model, self.clock = model, clock
        self.origin = f"http://127.0.0.1:{port}"
        self.token = secrets.token_urlsafe(32)
        self.expires = clock() + lifetime
        self.slot = threading.Lock()
        self._launch_claimed = False
        self.session: LocalVoiceSession | None = None
        self.worker = None
        self.recognition = None
        self.recognition_stats = None
        self.connection = None
        self.idle = threading.Event()
        self.idle.set()
        self.cleanup_stats = {}
        if analysis_fixture is not None and analysis_fixture not in FIXTURES:
            raise ValueError("invalid-analysis-fixture")
        self.analysis_fixture = analysis_fixture
        self.analysis = None
        self.capture_stats = None
        self.last_capture_failure = None
        self.activity_factory = activity_factory
        self.activity = None
        self.activity_stats = None
        self.endpoint_stats = None
        self.speech_renderer = speech_renderer
        if transcript_shadow_decoder is not None and (
            model is None or not callable(transcript_shadow_decoder)
        ):
            raise ValueError("invalid-transcript-shadow-decoder")
        self.transcript_shadow_decoder = transcript_shadow_decoder
        # A separately configured owner connector is required; do not turn the
        # ordinary private/no-provider voice harness into a provider worker.
        self.external_reviews = bool(
            local_reviews
            and (
                pilot.connector is not None
                or getattr(pilot, "has_external_read_service", False)
                or getattr(pilot, "tasks_create_manager", None) is not None
                or getattr(pilot, "todo_create_manager", None) is not None
            )
        )
        self.local_reminders = bool(
            local_reviews
            and getattr(pilot, "local_reminders_enabled", False) is True
            and pilot.store.account(account_id)["sms_provider"] != "local"
        )
        self.local_reviews = self.external_reviews or self.local_reminders
        # Credential-free public reads are opt-in per exact public-place
        # review, not another connected-account grant. No network on startup.
        self.nws_public_user_agent = None
        self.nws_public_rate_gate = None
        if (
            local_reviews
            and not getattr(pilot, "owner_offline", False)
            and pilot.store.account(account_id)["sms_provider"] != "local"
            and nws_public_user_agent is not None
        ):
            from .nws_public_provider import NwsRateGate, validate_user_agent

            self.nws_public_user_agent = validate_user_agent(nws_public_user_agent)
            self.nws_public_rate_gate = NwsRateGate()
        self.crossref_public_user_agent = None
        self.crossref_public_rate_gate = None
        if (
            local_reviews
            and not getattr(pilot, "owner_offline", False)
            and pilot.store.account(account_id)["sms_provider"] != "local"
            and crossref_public_user_agent is not None
        ):
            from .crossref_public_provider import validate_user_agent as validate_doi_agent
            from .studio_crossref_public import PROCESS_RATE_GATE

            self.crossref_public_user_agent = validate_doi_agent(crossref_public_user_agent)
            self.crossref_public_rate_gate = PROCESS_RATE_GATE
        self.openlibrary_public_user_agent = None
        self.openlibrary_public_rate_gate = None
        if (
            local_reviews
            and not getattr(pilot, "owner_offline", False)
            and pilot.store.account(account_id)["sms_provider"] != "local"
            and openlibrary_public_user_agent is not None
        ):
            from .openlibrary_public_provider import validate_user_agent as validate_isbn_agent
            from .studio_openlibrary_public import PROCESS_RATE_GATE

            self.openlibrary_public_user_agent = validate_isbn_agent(openlibrary_public_user_agent)
            self.openlibrary_public_rate_gate = PROCESS_RATE_GATE
        self.learn_public_sdk_root = None
        self.learn_public_rate_gate = None
        if (
            local_reviews
            and not getattr(pilot, "owner_offline", False)
            and pilot.store.account(account_id)["sms_provider"] != "local"
            and learn_public_sdk_root is not None
        ):
            from .learn_public_provider import sdk_available
            from .studio_learn_public import PROCESS_RATE_GATE as LEARN_RATE_GATE

            if sdk_available(learn_public_sdk_root):
                self.learn_public_sdk_root = Path(learn_public_sdk_root).resolve()
                self.learn_public_rate_gate = LEARN_RATE_GATE
        self.wikipedia_public_user_agent = None
        self.wikipedia_public_rate_gate = None
        if (
            local_reviews
            and not getattr(pilot, "owner_offline", False)
            and pilot.store.account(account_id)["sms_provider"] != "local"
            and wikipedia_public_user_agent is not None
        ):
            from .wikipedia_public_provider import validate_user_agent as validate_article_agent
            from .studio_wikipedia_public import PROCESS_RATE_GATE as ARTICLE_RATE_GATE

            # A missing or malformed public operator contact gates only this
            # optional source. It is never guessed from private owner data.
            try:
                self.wikipedia_public_user_agent = validate_article_agent(wikipedia_public_user_agent)
                self.wikipedia_public_rate_gate = ARTICLE_RATE_GATE
            except ProviderError:
                pass
        if self.local_reminders:
            from . import studio_reminders

            studio_reminders.initialize(pilot.store)
        self.local_review_worker = None
        self.speech_key = secrets.token_urlsafe(32) if speech_renderer is not None else None
        self.speech_slot = threading.Lock()
        self.speech_media_lock = threading.Lock()
        self.speech_media = None
        self.work_speech_grant: WorkSpeechGrant | None = None

    def _replace_work_speech_grant(self, grant):
        with self.speech_media_lock:
            previous, self.work_speech_grant = self.work_speech_grant, grant
        if previous is not None:
            previous.retire()

    def _claim_work_speech(self, token, generation, start, end):
        with self.speech_media_lock:
            grant = self.work_speech_grant
        if grant is None:
            return None, None
        message = grant.claim(token, generation, start, end)
        if message is None:
            return None, None
        with self.speech_media_lock:
            if self.work_speech_grant is not grant:
                grant.retire()
                return None, None
        return grant, message

    def _work_speech_current(self, grant):
        with self.speech_media_lock:
            owned = self.work_speech_grant is grant
        return owned and grant.current()

    def stock_voice_snapshot(self, voice_settings):
        renderer = self.speech_renderer
        if not isinstance(renderer, PocketSpeech) or not renderer.stock_voices:
            return None
        return {
            "voices": [{"id": voice, "label": STOCK_VOICES[voice].label} for voice in renderer.stock_voices],
            "active": renderer.stock_voice,
            "saved": voice_settings["stock_voice_id"],
        }

    def _stock_preview_request(self, connection, request):
        """Fixed reference only; never turns into a conversation or a play ACK."""
        key = request.headers.get("X-Vance-Speech-Key", "")
        renderer, session = self.speech_renderer, self.session
        if (
            not isinstance(renderer, PocketSpeech)
            or session is None
            or self.speech_key is None
            or not isinstance(key, str)
            or not key.isascii()
            or not secrets.compare_digest(key, self.speech_key)
        ):
            return connection.respond(HTTPStatus.FORBIDDEN, "Unavailable")
        voice_id = urlsplit(request.path).query.removeprefix("voice=")
        if request.path != f"/stock-preview?voice={voice_id}" or voice_id not in renderer.stock_voices:
            return connection.respond(HTTPStatus.BAD_REQUEST, "Unknown stock voice")
        with session.lock:
            generation = session.generation
            with session.store.read_db() as db:
                context, muted, review = voice_capture_policy(session.store, session.account_id, db=db)
            if muted or review or not session.current(generation) or session.busy:
                return connection.respond(HTTPStatus.CONFLICT, "Session changed")

        def current():
            return (
                self.session is session
                and self.clock() < self.expires
                and session.current(generation)
                and session.analysis_preferences(expected_context=context) is not None
            )

        if not self.speech_slot.acquire(blocking=False):
            return connection.respond(HTTPStatus.CONFLICT, "Speech busy")
        try:
            try:
                audio = renderer.preview(voice_id, current=current)
            except LocalSpeechError:
                return connection.respond(HTTPStatus.SERVICE_UNAVAILABLE, "Preview unavailable")
            if not current():
                return connection.respond(HTTPStatus.CONFLICT, "Session changed")
            response = connection.respond(HTTPStatus.OK, "")
            response.body = audio
            del response.headers["Content-Type"]
            del response.headers["Content-Length"]
            response.headers["Content-Type"] = "audio/wav"
            response.headers["Content-Length"] = str(len(audio))
            response.headers["Cache-Control"] = "no-store"
            response.headers["X-Content-Type-Options"] = "nosniff"
            return response
        finally:
            self.speech_slot.release()

    def _reply_wait_clip_request(self, connection, request):
        """Prepare only the fixed idle status phrase for the selected local stock voice."""
        renderer, session = self.speech_renderer, self.session
        key = request.headers.get("X-Vance-Speech-Key", "")
        if (
            not isinstance(renderer, PocketSpeech)
            or session is None
            or not session.reply_wait_protocol
            or not self.speech_key
            or not isinstance(key, str)
            or not key.isascii()
            or not secrets.compare_digest(key, self.speech_key)
        ):
            return connection.respond(HTTPStatus.FORBIDDEN, "Unavailable")
        voice_id = renderer.stock_voice
        if voice_id not in renderer.stock_voices or request.path != f"/reply-wait-clip?voice={voice_id}":
            return connection.respond(HTTPStatus.BAD_REQUEST, "Unknown voice")
        generation = session.generation
        try:
            with session.store.read_db(timeout=0, snapshot=False) as db:
                scope = session.context_generation(db)
        except sqlite3.Error:
            return connection.respond(HTTPStatus.CONFLICT, "Session changed")

        def current():
            return (
                self.session is session
                and self.clock() < self.expires
                and renderer.stock_voice == voice_id
                and session.reply_wait_voice(generation, scope, idle=True) is not None
            )

        if not current() or not self.speech_slot.acquire(blocking=False):
            return connection.respond(HTTPStatus.CONFLICT, "Speech busy or unavailable")
        try:
            try:
                audio = renderer.render(REPLY_WAIT_TEXT, current=current)
            except LocalSpeechError:
                return connection.respond(HTTPStatus.SERVICE_UNAVAILABLE, "Speech unavailable")
            if not valid_wait_wav(audio) or not current():
                return connection.respond(HTTPStatus.CONFLICT, "Speech unavailable")
            response = connection.respond(HTTPStatus.OK, "")
            response.body = audio
            del response.headers["Content-Type"]
            del response.headers["Content-Length"]
            response.headers["Content-Type"] = "audio/wav"
            response.headers["Content-Length"] = str(len(audio))
            response.headers["Cache-Control"] = "no-store"
            response.headers["X-Content-Type-Options"] = "nosniff"
            return response
        finally:
            self.speech_slot.release()

    def _stream_speech(self, connection):
        """Media-only socket, authorized against the current exact reply.

        A browser socket can only nominate a bounded range of the already
        selected text. It has no route into conversation, tools or approvals.
        """
        from websockets.exceptions import ConnectionClosed
        from websockets.protocol import State

        stream = getattr(self.speech_renderer, "stream", None)
        acquired = False
        work_grant = None

        def error(reason):
            connection.send(json.dumps({"type": "speech-error", "reason": reason}))

        try:
            try:
                raw = connection.recv(timeout=3)
                if type(raw) is not str or len(raw) > 1024:
                    raise ValueError
                auth = json.loads(raw)
                if (
                    type(auth) is not dict
                    or set(auth)
                    not in (
                        {"type", "protocol", "key", "generation", "start", "end"},
                        {"type", "protocol", "key", "generation", "start", "end", "work_grant"},
                    )
                    or (
                        "work_grant" in auth
                        and (
                            type(auth["work_grant"]) is not str
                            or not re.fullmatch(r"[a-f0-9]{32}", auth["work_grant"])
                        )
                    )
                    or auth["type"] != "render"
                    or auth["protocol"] != SPEECH_STREAM_PROTOCOL
                    or type(auth["key"]) is not str
                    or not auth["key"].isascii()
                    or self.speech_key is None
                    or not secrets.compare_digest(auth["key"], self.speech_key)
                    or not callable(stream)
                    or any(type(auth[name]) is not int for name in ("generation", "start", "end"))
                    or not 0 <= auth["generation"] < 1_000_000_000
                    or not 0 <= auth["start"] < auth["end"]
                    or auth["end"] - auth["start"] > MAX_TEXT
                ):
                    raise ValueError
            except (ValueError, TimeoutError):
                connection.close(1008, "Unauthorized media request")
                return
            session = self.session
            generation, start, end = auth["generation"], auth["start"], auth["end"]
            if session is None:
                error("stale")
                return
            token = auth.get("work_grant")
            reply, aliases, rendered = None, (), None
            if token is None:
                with session.lock:
                    reply = session.reply
                    if not session.current(generation) or reply is None or end > len(reply):
                        error("stale")
                        return
                    aliases = session.reply_aliases
                    try:
                        rendered = render_range(reply, aliases, start, end) if aliases else reply[start:end]
                    except ValueError:
                        error("invalid-range")
                        return

            def current():
                assert session is not None
                with self.speech_media_lock:
                    owned = self.speech_media is connection
                if not (
                    owned
                    and connection.state is State.OPEN
                    and self.clock() < self.expires
                    and self.session is session
                ):
                    return False
                if work_grant is not None:
                    return self._work_speech_current(work_grant)
                with session.lock:
                    return (
                        session.reply == reply
                        and session.reply_aliases == aliases
                        and session.current(generation)
                    )

            acquired = self.speech_slot.acquire(blocking=False)
            if not acquired:
                error("busy")
                return
            if token is not None:
                work_grant, rendered = self._claim_work_speech(token, generation, start, end)
                if work_grant is None:
                    error("stale")
                    return
            elif not session.claim_repeat_media(generation, start, end):
                error("stale")
                return
            with self.speech_media_lock:
                self.speech_media = connection
            if not current():
                error("stale")
                return
            connection.send(
                json.dumps(
                    {
                        "type": "speech-start",
                        "protocol": SPEECH_STREAM_PROTOCOL,
                        "generation": generation,
                        "start": start,
                        "end": end,
                        "sample_rate": SPEECH_SAMPLE_RATE,
                        "format": "pcm16le",
                    }
                )
            )
            count, samples = 0, 0
            from contextlib import closing

            try:
                with closing(stream(rendered, current=current)) as chunks:
                    for chunk in chunks:
                        if not current():
                            error("stale")
                            return
                        if (
                            type(chunk) is not bytes
                            or not 0 < len(chunk) <= PCM_FRAME_BYTES
                            or len(chunk) % 2
                        ):
                            raise LocalSpeechError("invalid-local-pcm-frame")
                        samples += len(chunk) // 2
                        if samples > SPEECH_SAMPLE_RATE * MAX_SPEECH_SECONDS:
                            raise LocalSpeechError("local-pcm-limit")
                        connection.send(struct.pack("!I", count) + chunk)
                        count += 1
                if not current():
                    error("stale")
                elif not samples:
                    error("unavailable")
                else:
                    connection.send(json.dumps({"type": "speech-end", "frames": count, "samples": samples}))
                    # Synthesis is done, but seconds of valid PCM may still
                    # be queued for playback. Release the renderer while
                    # retaining the current-scope fence until the browser
                    # closes the media-only connection on drain or stop.
                    self.speech_slot.release()
                    acquired = False
                    deadline = time.monotonic() + MAX_SPEECH_SECONDS + 5
                    while connection.state is State.OPEN:
                        if not current() or time.monotonic() >= deadline:
                            error("stale")
                            break
                        try:
                            connection.recv(timeout=0.1)
                        except TimeoutError:
                            continue
                        # No second inbound message exists in this protocol.
                        connection.close(1008, "Unexpected media command")
                        break
            except LocalSpeechError:
                error("unavailable" if current() else "stale")
        except ConnectionClosed:
            pass
        finally:
            if work_grant is not None:
                work_grant.retire()
            with self.speech_media_lock:
                if self.speech_media is connection:
                    self.speech_media = None
            if acquired:
                self.speech_slot.release()

    def _speech_request(self, connection, request):
        # Offset-only primary speech, or a one-use exact work-media grant. No
        # text, shared session token, account identity, or provider credentials.
        key = request.headers.get("X-Vance-Speech-Key", "")
        session = self.session
        if (
            self.speech_renderer is None
            or self.speech_key is None
            or not isinstance(key, str)
            or not key.isascii()
            or not secrets.compare_digest(key, self.speech_key)
            or session is None
            or request.headers.get("Sec-Fetch-Site", "same-origin") != "same-origin"
        ):
            return connection.respond(HTTPStatus.FORBIDDEN, "Unavailable")
        try:
            query = parse_qs(urlsplit(request.path).query, strict_parsing=True, max_num_fields=4)
            if set(query) not in (
                {"generation", "start", "end"},
                {"generation", "start", "end", "work_grant"},
            ):
                raise ValueError
            token = None
            if "work_grant" in query:
                item = query["work_grant"]
                if len(item) != 1 or not re.fullmatch(r"[a-f0-9]{32}", item[0]):
                    raise ValueError
                token = item[0]
            values = []
            for name in ("generation", "start", "end"):
                item = query[name]
                if len(item) != 1 or not item[0].isascii() or not item[0].isdecimal() or len(item[0]) > 9:
                    raise ValueError
                values.append(int(item[0]))
            generation, start, end = values
            if not 0 <= start < end or end - start > MAX_TEXT:
                raise ValueError
        except ValueError:
            return connection.respond(HTTPStatus.BAD_REQUEST, "Invalid range")
        work_grant = None
        reply, aliases, rendered = None, (), None
        if token is None:
            with session.lock:
                reply = session.reply
                if not session.current(generation) or reply is None or end > len(reply):
                    return connection.respond(HTTPStatus.CONFLICT, "Reply changed")
                aliases = session.reply_aliases
                try:
                    rendered = render_range(reply, aliases, start, end) if aliases else reply[start:end]
                except ValueError:
                    return connection.respond(HTTPStatus.BAD_REQUEST, "Invalid pronunciation range")

        def current():
            assert session is not None
            if self.clock() >= self.expires or self.session is not session:
                return False
            if work_grant is not None:
                return self._work_speech_current(work_grant)
            with session.lock:
                return (
                    session.reply == reply
                    and session.reply_aliases == aliases
                    and session.current(generation)
                )

        if not self.speech_slot.acquire(blocking=False):
            return connection.respond(HTTPStatus.CONFLICT, "Speech busy")
        try:
            if token is not None:
                work_grant, rendered = self._claim_work_speech(token, generation, start, end)
                if work_grant is None:
                    return connection.respond(HTTPStatus.CONFLICT, "Work changed")
            elif not session.claim_repeat_media(generation, start, end):
                return connection.respond(HTTPStatus.CONFLICT, "Reply changed")
            try:
                audio = self.speech_renderer.render(rendered, current=current)
            except LocalSpeechError:
                if not current():
                    return connection.respond(HTTPStatus.CONFLICT, "Reply changed")
                return connection.respond(HTTPStatus.SERVICE_UNAVAILABLE, "Speech unavailable")
            if not current():
                return connection.respond(HTTPStatus.CONFLICT, "Reply changed")
            response = connection.respond(HTTPStatus.OK, "")
            response.body = audio
            del response.headers["Content-Type"]
            del response.headers["Content-Length"]
            response.headers["Content-Type"] = "audio/wav"
            response.headers["Content-Length"] = str(len(audio))
            response.headers["Cache-Control"] = "no-store"
            response.headers["X-Content-Type-Options"] = "nosniff"
            return response
        finally:
            if work_grant is not None:
                work_grant.retire()
            self.speech_slot.release()

    def request(self, connection, request):
        host = request.headers.get("Host")
        if host != f"127.0.0.1:{self.port}" or self.clock() >= self.expires:
            return connection.respond(HTTPStatus.FORBIDDEN, "Unavailable")
        if request.headers.get("Upgrade", "").lower() == "websocket":
            paths = {"/session"}
            if callable(getattr(self.speech_renderer, "stream", None)):
                paths.add("/speech-stream")
            if request.path not in paths or request.headers.get("Origin") != self.origin:
                return connection.respond(HTTPStatus.FORBIDDEN, "Unavailable")
            return None
        if request.path.startswith("/site-preview/"):
            session = self.session
            body = session.site_chat.preview(request.path) if session else None
            if body is None:
                return connection.respond(HTTPStatus.NOT_FOUND, "This private preview is unavailable.")
            response = connection.respond(HTTPStatus.OK, body)
            del response.headers["Content-Type"]
            response.headers["Content-Type"] = "text/html; charset=utf-8"
            response.headers["Cache-Control"] = "no-store"
            response.headers["Referrer-Policy"] = "no-referrer"
            response.headers["Content-Security-Policy"] = "sandbox allow-scripts allow-downloads; frame-ancestors 'none'"
            return response
        if urlsplit(request.path).path == "/speech":
            return self._speech_request(connection, request)
        if urlsplit(request.path).path == "/stock-preview":
            return self._stock_preview_request(connection, request)
        if urlsplit(request.path).path == "/reply-wait-clip":
            return self._reply_wait_clip_request(connection, request)
        assets = {
            "/": ("index.html", "text/html; charset=utf-8"),
            "/voice.js": ("voice.js", "text/javascript; charset=utf-8"),
            "/capture.js": ("capture.js", "text/javascript; charset=utf-8"),
            "/studio.css": ("studio.css", "text/css; charset=utf-8"),
            "/human-recovery.css": ("human-recovery.css", "text/css; charset=utf-8"),
            "/human-recovery-panel.js": ("human-recovery-panel.js", "text/javascript; charset=utf-8"),
            "/studio.js": ("studio.js", "text/javascript; charset=utf-8"),
            "/lead-followup-panel.js": ("lead-followup-panel.js", "text/javascript; charset=utf-8"),
            "/lead-outcome-panel.js": ("lead-outcome-panel.js", "text/javascript; charset=utf-8"),
            "/reminder-entry-panel.js": ("reminder-entry-panel.js", "text/javascript; charset=utf-8"),
            "/calendar-entry.js": ("calendar-entry.js", "text/javascript; charset=utf-8"),
            "/calendar-cancel-panel.js": ("calendar-cancel-panel.js", "text/javascript; charset=utf-8"),
            "/calendar-offer-panel.js": ("calendar-offer-panel.js", "text/javascript; charset=utf-8"),
            "/gmail-reply-panel.js": ("gmail-reply-panel.js", "text/javascript; charset=utf-8"),
            "/speech-boundary-refinements.js": (
                "speech-boundary-refinements.js",
                "text/javascript; charset=utf-8",
            ),
            "/speech-tail-grouping.js": ("speech-tail-grouping.js", "text/javascript; charset=utf-8"),
            "/recent-dialogue-panel.js": ("recent-dialogue-panel.js", "text/javascript; charset=utf-8"),
            "/conversation-focus-panel.js": ("conversation-focus-panel.js", "text/javascript; charset=utf-8"),
            "/conversation-lanes-panel.js": ("conversation-lanes-panel.js", "text/javascript; charset=utf-8"),
            "/conversation-lane-badge.js": ("conversation-lane-badge.js", "text/javascript; charset=utf-8"),
            "/reference-shelf-panel.js": ("reference-shelf-panel.js", "text/javascript; charset=utf-8"),
            "/mail-drafts-panel.js": ("mail-drafts-panel.js", "text/javascript; charset=utf-8"),
            "/local-checklist-panel.js": ("local-checklist-panel.js", "text/javascript; charset=utf-8"),
            "/reminder-series-panel.js": ("reminder-series-panel.js", "text/javascript; charset=utf-8"),
            "/saved-briefing-panel.js": ("saved-briefing-panel.js", "text/javascript; charset=utf-8"),
            "/tasks-create-entry-panel.js": ("tasks-create-entry-panel.js", "text/javascript; charset=utf-8"),
            "/conversation-activity-panel.js": (
                "conversation-activity-panel.js",
                "text/javascript; charset=utf-8",
            ),
            "/nws-public-forecast-panel.js": (
                "nws-public-forecast-panel.js",
                "text/javascript; charset=utf-8",
            ),
            "/crossref-public-doi-panel.js": (
                "crossref-public-doi-panel.js",
                "text/javascript; charset=utf-8",
            ),
            "/learn-public-docs-panel.js": ("learn-public-docs-panel.js", "text/javascript; charset=utf-8"),
            "/openlibrary-public-isbn-panel.js": (
                "openlibrary-public-isbn-panel.js",
                "text/javascript; charset=utf-8",
            ),
            "/wikipedia-public-article-panel.js": (
                "wikipedia-public-article-panel.js",
                "text/javascript; charset=utf-8",
            ),
            "/airtable-transient.js": ("airtable-transient.js", "text/javascript; charset=utf-8"),
            "/action-review-deadline.js": ("action-review-deadline.js", "text/javascript; charset=utf-8"),
            "/studio-listen-panel.js": ("studio-listen-panel.js", "text/javascript; charset=utf-8"),
            "/studio-finish-wait.js": ("studio-finish-wait.js", "text/javascript; charset=utf-8"),
            "/tasks-completion-panel.js": ("tasks-completion-panel.js", "text/javascript; charset=utf-8"),
            "/tasks-date-correction-panel.js": (
                "tasks-date-correction-panel.js",
                "text/javascript; charset=utf-8",
            ),
            "/public-research-intent.js": (
                "public-research-intent.js",
                "text/javascript; charset=utf-8",
            ),
            "/company-game-panel.js": ("company_game_panel.js", "text/javascript; charset=utf-8"),
            "/company-letter-panel.js": ("company_letter_panel.js", "text/javascript; charset=utf-8"),
            "/company-quiet-panel.js": ("company_quiet_panel.js", "text/javascript; charset=utf-8"),
            "/company-routine-panel.js": ("company-routine-panel.js", "text/javascript; charset=utf-8"),
            "/offline-library-panel.js": ("offline-library-panel.js", "text/javascript; charset=utf-8"),
            "/company-forget-panel.js": ("company-forget-panel.js", "text/javascript; charset=utf-8"),
            "/home-discard-panel.js": ("home-discard-panel.js", "text/javascript; charset=utf-8"),
            "/home-discard.css": ("home-discard.css", "text/css; charset=utf-8"),
            "/home-reconnect-panel.js": ("home-reconnect-panel.js", "text/javascript; charset=utf-8"),
            "/home-reconnect.css": ("home-reconnect.css", "text/css; charset=utf-8"),
            "/company-forget.css": ("company-forget.css", "text/css; charset=utf-8"),
            "/offline-library.css": ("offline-library.css", "text/css; charset=utf-8"),
            "/company-routine.css": ("company-routine.css", "text/css; charset=utf-8"),
            "/session-timer-panel.js": ("session-timer-panel.js", "text/javascript; charset=utf-8"),
            "/session-timer.css": ("session-timer.css", "text/css; charset=utf-8"),
            "/literal-reader-panel.js": ("literal-reader-panel.js", "text/javascript; charset=utf-8"),
            "/literal-reader.css": ("literal-reader.css", "text/css; charset=utf-8"),
            "/company-reflection-panel.js": ("company-reflection-panel.js", "text/javascript; charset=utf-8"),
            "/company-reflection.css": ("company-reflection.css", "text/css; charset=utf-8"),
            "/offline-handoff-panel.js": ("offline_handoff_panel.js", "text/javascript; charset=utf-8"),
            "/private-context-export.js": ("private_context_export.js", "text/javascript; charset=utf-8"),
            "/checkin-schedule-panel.js": ("checkin_schedule_panel.js", "text/javascript; charset=utf-8"),
            "/setup-voice-audition.js": ("setup_voice_audition.js", "text/javascript; charset=utf-8"),
            "/stock-voice-comparison.js": ("stock_voice_comparison.js", "text/javascript; charset=utf-8"),
            "/channel-wording-panel.js": ("channel_wording_panel.js", "text/javascript; charset=utf-8"),
            "/quiet-hours-panel.js": ("quiet_hours_panel.js", "text/javascript; charset=utf-8"),
            "/quick-action-launcher.js": ("quick_action_launcher.js", "text/javascript; charset=utf-8"),
            "/workspace-overview.js": ("workspace_overview.js", "text/javascript; charset=utf-8"),
            "/speech-stream.js": ("speech-stream.js", "text/javascript; charset=utf-8"),
            "/buffered-stock-gain.js": ("buffered-stock-gain.js", "text/javascript; charset=utf-8"),
            "/speech-worklet.js": ("speech-worklet.js", "text/javascript; charset=utf-8"),
            "/assets/assistant-workspace.jpg": ("assets/assistant-workspace.jpg", "image/jpeg"),
            "/assets/sound-study.jpg": ("assets/sound-study.jpg", "image/jpeg"),
            "/assets/rhythm-study.jpg": ("assets/rhythm-study.jpg", "image/jpeg"),
            "/assets/ibm-plex-sans-latin.woff2": ("assets/ibm-plex-sans-latin.woff2", "font/woff2"),
        }
        if request.path not in assets:
            return connection.respond(HTTPStatus.NOT_FOUND, "Not found")
        name, kind = assets[request.path]
        body = files("imperium.pilot").joinpath("voice_lab", name).read_bytes()
        response = connection.respond(HTTPStatus.OK, "")
        response.body = body
        del response.headers["Content-Type"]
        del response.headers["Content-Length"]
        response.headers["Content-Type"] = kind
        response.headers["Content-Length"] = str(len(body))
        response.headers["Cache-Control"] = "no-store"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Permissions-Policy"] = "microphone=(self), camera=()"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; media-src 'self' blob:; "
            f"connect-src 'self' ws://127.0.0.1:{self.port}; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
        )
        return response

    def handle(self, connection):
        if connection.request.path == "/speech-stream":
            self._stream_speech(connection)
            return
        from websockets.exceptions import ConnectionClosed
        from websockets.protocol import State

        session, acquired = None, False
        profile_lock = None
        owner_studio_role = None
        draft_scope = None
        owns_session = False
        google_offer = None
        google_job = None
        google_collecting = None
        google_restart = False
        send_lock = threading.Lock()
        work_lock = threading.Lock()
        pending_text = None
        last_context_scope = None
        worker_busy = False
        local_work_busy = False
        active_transient = None
        transient_displayed = None
        tasks_recovery_offer = None
        tasks_recovery_claim = None
        reschedule_broker = None
        reschedule_selected = None
        reschedule_claim = None
        completion_broker = None
        completion_selected = None
        completion_claim = None
        lead_review = None
        lead_lifecycle_review = None
        lead_followup_review = None
        lead_outcome_review = None
        dialogue_erase_review = None
        conversation_focus_review = None
        conversation_lanes_review = None
        reference_shelf_review = None
        local_checklist_review = None
        reminder_series_review = None
        reference_extract_claim = None
        reference_extract_lock = threading.Lock()
        public_forecast: PublicForecastPanel | None = None
        public_doi: PublicDoiPanel | None = None
        public_isbn: PublicIsbnPanel | None = None
        public_learn: PublicLearnPanel | None = None
        public_article: PublicArticlePanel | None = None
        word_game = None
        handoff_requests = set()
        routine_requests = set()
        reflection_requests = set()
        library_requests = set()
        library_selected = None
        private_forget_review = None
        private_forget_requests = set()
        home_discard_review = None
        home_discard_requests = set()
        home_reconnect_requests = set()
        checkin_schedule_review = None
        next_word_game_poll = 0.0
        next_lead_poll = 0.0
        next_transient_poll = 0.0
        handler_done = False
        recognizer: Any = None
        analysis: Any = None
        reviewed_capture: _TranscriptReview | None = None
        shadow: CaptureShadowCoordinator | None = None
        shadow_scope: CaptureReviewScope | None = None
        shadow_finished_at: float | None = None
        media: Any = None
        captures: set[str] = set()
        listening, auto = False, False
        fragments: list[str] = []
        capture_scores = AlignedFinalScores()
        watch: InterruptionGate | None = None
        watch_generation = None
        confirmed_capture = None
        echo_reply: tuple[int, str] | None = None
        work_echo: tuple[int, str] | None = None
        presentation: tuple[int, str] | None = None
        activity = None
        activity_failure_sent = None
        endpoint = EndpointPolicy(clock=self.clock)
        reply_work: tuple[int, str | None, float] | None = None
        progress_generation = None
        foreground_work = None
        finishing_capture = None
        capture_finish_intake = None
        capture_context = None
        recognition_state = None
        played_fields = {"type", "generation", "heard", "complete"}
        interrupt_fields = {"type", "generation", "heard"}
        priority_id = saved_priority = cleared_priority = retired_priority = None
        priority_watch = None
        stop_priority_watch = threading.Event()

        def retire_dialogue_erase():
            nonlocal dialogue_erase_review
            dialogue_erase_review = None

        def retire_conversation_focus():
            nonlocal conversation_focus_review
            conversation_focus_review = None

        def retire_conversation_lanes():
            nonlocal conversation_lanes_review
            conversation_lanes_review = None

        def retire_reference_shelf():
            nonlocal reference_shelf_review
            reference_shelf_review = None

        def retire_local_checklist():
            nonlocal local_checklist_review
            local_checklist_review = None

        def retire_reminder_series():
            nonlocal reminder_series_review
            reminder_series_review = None

        def retire_reference_extract():
            nonlocal reference_extract_claim
            with reference_extract_lock:
                old, reference_extract_claim = reference_extract_claim, None
            if old is not None:
                with suppress(Exception):
                    old[0].cancel()

        def retire_transient():
            nonlocal active_transient, transient_displayed
            slot, active_transient = active_transient, None
            transient_displayed = None
            if slot is not None:
                slot.close()
            if public_forecast is not None:
                public_forecast.retire()
            if public_doi is not None:
                public_doi.retire()
            if public_article is not None:
                public_article.retire()
            if public_isbn is not None:
                public_isbn.retire()
            if public_learn is not None:
                public_learn.retire()

        def retire_lead_review():
            nonlocal lead_review
            old, lead_review = lead_review, None
            if old is not None:
                old[1].retire()

        def retire_lead_lifecycle():
            nonlocal lead_lifecycle_review
            old, lead_lifecycle_review = lead_lifecycle_review, None
            if old is not None:
                old[1].retire()

        def retire_lead_outcome():
            nonlocal lead_outcome_review
            old,lead_outcome_review=lead_outcome_review,None
            if old is not None:
                old[1].retire()

        def retire_lead_followup():
            retire_lead_outcome()
            nonlocal lead_followup_review
            old, lead_followup_review = lead_followup_review, None
            if old is not None:
                old[1].retire()

        def poll_transient():
            nonlocal next_transient_poll
            slot = transient_displayed
            now = time.monotonic()
            if slot is None or now < next_transient_poll:
                return
            next_transient_poll = now + 0.5
            # Only generic audit + exact binding remain after consume. This
            # local recheck never re-fetches provider metadata.
            if slot.presentation_current():
                return
            if active_transient is slot:
                binding = slot.binding
                retire_transient()
                send(
                    {
                        "type": "studio-transient-retired",
                        "scope": binding.scope,
                        "generation": binding.generation,
                        "action_id": binding.action_id,
                        "digest": binding.action_digest,
                    }
                )

        def retire_word_game():
            if word_game is not None:
                frame = word_game.retire()
                if frame is not None:
                    send(frame)

        def current_word_game():
            # Called with the normal work/session lock ordering. No journal
            # mutation or normal turn creation; all game literals stay in RAM.
            assert session is not None
            generation = session.generation
            scope = last_context_scope if type(last_context_scope) is int else 0
            eligible, profile = False, "friend"
            try:
                with session.store.read_db(timeout=0) as db:
                    active = session._active_session(db, preferences=True)
                    scope, muted, review_required = voice_capture_policy(
                        session.store, session.account_id, db=db
                    )
                    state = db.execute(
                        "SELECT enabled FROM company_state WHERE account_id=? AND generation=?",
                        (session.account_id, scope),
                    ).fetchone()
                    eligible = bool(
                        word_game is not None
                        and session.studio_word_game_enabled
                        and session.owner_offline
                        and not session.crew_profile
                        and active is not None
                        and state is not None
                        and state["enabled"] == 1
                        and not muted
                        and not review_required
                        and priority_id == cleared_priority
                        and pending_text is None
                        and not worker_busy
                        and not local_work_busy
                        and not session.busy
                        and not listening
                        and finishing_capture is None
                        and reviewed_capture is None
                        and session.reply is None
                        and session.playback_offer is None
                        and session._pending_prefix is None
                        and not session.listening_only(scope)
                    )
                    if eligible:
                        profile = effective_profile(json.loads(active[0]), channel="voice")
            except (sqlite3.Error, ProviderError, OSError, ValueError, TypeError):
                eligible = False
            return company_game_session.HostContext(scope, generation, eligible), profile

        def poll_word_game():
            nonlocal next_word_game_poll
            if word_game is None or not word_game.engaged() or time.monotonic() < next_word_game_poll:
                return
            next_word_game_poll = time.monotonic() + 0.25
            assert session is not None
            with work_lock, session.lock:
                current, _ = current_word_game()
                frame = word_game.sync(current)
                if frame is not None:
                    send(frame)

        def handle_word_game(value):
            if word_game is None:
                return
            assert session is not None
            with work_lock, session.lock:
                current, profile = current_word_game()
                frames = word_game.handle(value, current, profile=profile)
                # Re-read current protected auth/scope/idle before emitting
                # any literal or committing visible progress. Lost local
                # authority retires the entire RAM game, never journals it.
                latest, _ = current_word_game()
                if latest != current or not latest.eligible:
                    retired = word_game.sync(latest)
                    frames = [frame for frame in frames if frame["type"] == company_game_session.RETIRED]
                    if retired is not None:
                        frames.append(retired)
                for frame in frames:
                    send(frame)

        def retire_shadow(scope=None):
            nonlocal shadow_scope, shadow_finished_at
            if scope is not None and shadow_scope != scope:
                return
            if shadow is not None:
                shadow.retire(scope)
            shadow_scope = None
            shadow_finished_at = None

        def shadow_current(scope):
            if (
                session is None
                or shadow_scope != scope
                or reviewed_capture is None
                or reviewed_capture.capture != scope.capture
                or reviewed_capture.binding != scope.binding
                or reviewed_capture.context != scope.context_generation
                or scope.binding.session != session.id
                or scope.epoch != session.epoch
                or scope.generation != session.generation
                or priority_id != cleared_priority
            ):
                return False
            try:
                context, muted, shared = voice_capture_policy(session.store, session.account_id)
                return (
                    context == scope.context_generation
                    and not (muted or shared)
                    and not session.listening_only(context)
                    and session.current(scope.generation)
                )
            except (sqlite3.Error, ProviderError):
                return False

        def poll_shadow():
            if shadow is None or shadow_scope is None or reviewed_capture is None:
                return
            scope, primary = shadow_scope, reviewed_capture.text
            result = shadow.poll(scope, primary, current=shadow_current)
            if result is not None and shadow_current(scope):
                # Only the host thread speaks to the authenticated browser.
                # The primary review and transcript stay unchanged.
                send(
                    {
                        "type": "transcript-shadow",
                        "capture": scope.capture,
                        "generation": scope.generation,
                        "primary": primary,
                        "alternate": result.alternate,
                        "comparison": result.comparison,
                        "elapsed_ms": result.elapsed_ms,
                    }
                )

        def recognition_closed():
            with work_lock:
                if handler_done and not worker_busy and not local_work_busy:
                    self.idle.set()

        def send(value):
            with send_lock:
                if priority_id != cleared_priority and value["type"] not in {
                    "ready",
                    "context-changed",
                    "recognition-state",
                    "crew-keepalive",
                }:
                    return
                connection.send(json.dumps(value, ensure_ascii=False))

        def current_public_forecast(scope, generation):
            if (
                session is None
                or session.owner_offline
                or session.crew_profile
                or not session.local_review_enabled
                or handler_done
                or connection.state is not State.OPEN
                or priority_id != cleared_priority
                or pending_text is not None
                or worker_busy
                or local_work_busy
                or listening
                or finishing_capture is not None
                or session.busy
                or session.listening_context is not None
                or generation != session.generation
                or scope != last_context_scope
            ):
                return False
            try:
                with session.lock, session.store.read_db(timeout=0.05) as db:
                    if session._active_session(db) is None:
                        return False
                    state = db.execute(
                        "SELECT generation,enabled,muted FROM company_state WHERE account_id=?",
                        (session.account_id,),
                    ).fetchone()
                    if (state["generation"] if state else 0) != scope or (
                        state and (state["enabled"] or state["muted"])
                    ):
                        return False
                    return (
                        db.execute(
                            "SELECT 1 FROM tasks a JOIN local_voice_turns t ON t.action_id=a.id AND t.account_id=a.account_id "
                            "WHERE t.session_id=? AND a.account_id=? AND a.epoch=? AND t.generation=? "
                            "AND a.state IN('proposed','queued','running') AND a.expires>? LIMIT 1",
                            (
                                session.id,
                                session.account_id,
                                session.epoch,
                                generation,
                                session.store.clock(),
                            ),
                        ).fetchone()
                        is None
                    )
            except (sqlite3.Error, ProviderError, ValueError):
                return False

        def publish_public_forecast(panel: PublicForecastPanel, review, frame, audit):
            # The asynchronous worker never holds the work lock during HTTP.
            # Publish the generic audit before releasing the transient facts.
            with work_lock:
                if panel is not public_forecast or not panel.current(review) or session is None:
                    return
                if audit is not None:
                    try:
                        from datetime import datetime
                        from .transient_read import audit_receipt_matches

                        if not audit_receipt_matches(audit, "nws-public", "nws.forecast.get"):
                            return
                        expiry = datetime.fromisoformat(
                            frame["view"]["fresh_until"].replace("Z", "+00:00")
                        ).timestamp()
                        remaining = min(frame["display_ms"], int((expiry - time.time()) * 1000))
                        if remaining < 1:
                            frame.update(status="unavailable", view=None, display_ms=0)
                        else:
                            frame["display_ms"] = remaining
                            with session.lock, session.store.db() as db:
                                if (
                                    session._active_session(db) is None
                                    or session.generation != review.generation
                                ):
                                    return
                                db.execute(
                                    "INSERT INTO activity(account_id,event,detail,created) VALUES(?,'public-forecast-verified',?,?)",
                                    (
                                        session.account_id,
                                        json.dumps(audit, ensure_ascii=True),
                                        session.store.clock(),
                                    ),
                                )
                    except (sqlite3.Error, ProviderError, ValueError, TypeError, KeyError, OverflowError):
                        frame.update(status="unavailable", view=None, display_ms=0)
                if panel.current(review):
                    try:
                        send(frame)
                    except ConnectionClosed:
                        pass

        def publish_public_doi(panel: PublicDoiPanel, review, frame, audit):
            # Same narrow normal-owner gate as the public forecast, but an
            # independent source and rate gate. Never persist the DOI/result.
            with work_lock:
                if panel is not public_doi or not panel.current(review) or session is None:
                    return
                if audit is not None:
                    try:
                        from datetime import datetime
                        from .transient_read import audit_receipt_matches

                        if not audit_receipt_matches(audit, "crossref-public", "crossref.doi.get"):
                            return
                        expiry = datetime.fromisoformat(frame["view"]["display_until"]).timestamp()
                        remaining = min(frame["display_ms"], int((expiry - time.time()) * 1000))
                        if remaining < 1:
                            frame.update(status="unavailable", view=None, display_ms=0)
                        else:
                            frame["display_ms"] = remaining
                            with session.lock, session.store.db() as db:
                                if (
                                    session._active_session(db) is None
                                    or session.generation != review.generation
                                ):
                                    return
                                db.execute(
                                    "INSERT INTO activity(account_id,event,detail,created) VALUES(?,'public-doi-verified',?,?)",
                                    (
                                        session.account_id,
                                        json.dumps(audit, ensure_ascii=True),
                                        session.store.clock(),
                                    ),
                                )
                    except (sqlite3.Error, ProviderError, ValueError, TypeError, KeyError, OverflowError):
                        frame.update(status="unavailable", view=None, display_ms=0)
                if panel.current(review):
                    try:
                        send(frame)
                    except ConnectionClosed:
                        pass

        def publish_public_article(panel: PublicArticlePanel, review, frame, audit):
            # Same narrow normal-owner gate as the public forecast, but an
            # independent source and rate gate. Never persist the article title/intro.
            with work_lock:
                if panel is not public_article or not panel.current(review) or session is None:
                    return
                if audit is not None:
                    try:
                        from datetime import datetime
                        from .transient_read import audit_receipt_matches

                        if not audit_receipt_matches(audit, "wikipedia-public", "wikipedia.article.get"):
                            return
                        expiry = datetime.fromisoformat(frame["view"]["display_until"]).timestamp()
                        remaining = min(frame["display_ms"], int((expiry - time.time()) * 1000))
                        if remaining < 1:
                            frame.update(status="unavailable", view=None, display_ms=0)
                        else:
                            frame["display_ms"] = remaining
                            with session.lock, session.store.db() as db:
                                db.execute("BEGIN IMMEDIATE")
                                company = db.execute(
                                    "SELECT generation,enabled,muted FROM company_state WHERE account_id=?",
                                    (session.account_id,),
                                ).fetchone()
                                if (
                                    session._active_session(db) is None
                                    or session.generation != review.generation
                                    or (company["generation"] if company else 0) != review.scope
                                    or (company and (company["enabled"] or company["muted"]))
                                ):
                                    return
                                db.execute(
                                    "INSERT INTO activity(account_id,event,detail,created) VALUES(?,'public-article-verified',?,?)",
                                    (
                                        session.account_id,
                                        json.dumps(audit, ensure_ascii=True),
                                        session.store.clock(),
                                    ),
                                )
                    except (sqlite3.Error, ProviderError, ValueError, TypeError, KeyError, OverflowError):
                        frame.update(status="unavailable", view=None, display_ms=0)
                if panel.current(review):
                    try:
                        send(frame)
                    except ConnectionClosed:
                        pass

        def publish_public_isbn(panel: PublicIsbnPanel, review, frame, audit):
            # Same narrow normal-owner gate as the public forecast, but an
            # independent source and rate gate. Never persist the ISBN or bibliographic metadata.
            with work_lock:
                if panel is not public_isbn or not panel.current(review) or session is None:
                    return
                if audit is not None:
                    try:
                        from datetime import datetime
                        from .transient_read import audit_receipt_matches

                        if not audit_receipt_matches(audit, "openlibrary-public", "openlibrary.isbn.get"):
                            return
                        expiry = datetime.fromisoformat(frame["view"]["display_until"]).timestamp()
                        remaining = min(frame["display_ms"], int((expiry - time.time()) * 1000))
                        if remaining < 1:
                            frame.update(status="unavailable", view=None, display_ms=0)
                        else:
                            frame["display_ms"] = remaining
                            with session.lock, session.store.db() as db:
                                db.execute("BEGIN IMMEDIATE")
                                company = db.execute(
                                    "SELECT generation,enabled,muted FROM company_state WHERE account_id=?",
                                    (session.account_id,),
                                ).fetchone()
                                if (
                                    session._active_session(db) is None
                                    or session.generation != review.generation
                                    or (company["generation"] if company else 0) != review.scope
                                    or (company and (company["enabled"] or company["muted"]))
                                ):
                                    return
                                db.execute(
                                    "INSERT INTO activity(account_id,event,detail,created) VALUES(?,'public-isbn-verified',?,?)",
                                    (
                                        session.account_id,
                                        json.dumps(audit, ensure_ascii=True),
                                        session.store.clock(),
                                    ),
                                )
                    except (sqlite3.Error, ProviderError, ValueError, TypeError, KeyError, OverflowError):
                        frame.update(status="unavailable", view=None, display_ms=0)
                if panel.current(review):
                    try:
                        send(frame)
                    except ConnectionClosed:
                        pass

        def publish_public_learn(panel: PublicLearnPanel, review, frame, audit):
            # Same narrow normal-owner gate as the public forecast, but an
            # independent source and rate gate. Never persist the public question or source metadata.
            with work_lock:
                if panel is not public_learn or not panel.current(review) or session is None:
                    return
                if audit is not None:
                    try:
                        from datetime import datetime
                        from .transient_read import audit_receipt_matches

                        if not audit_receipt_matches(
                            audit, "microsoft-learn-public", "microsoft.learn.docs.search"
                        ):
                            return
                        expiry = datetime.fromisoformat(frame["view"]["display_until"]).timestamp()
                        remaining = min(frame["display_ms"], int((expiry - time.time()) * 1000))
                        if remaining < 1:
                            frame.update(status="unavailable", view=None, display_ms=0)
                        else:
                            frame["display_ms"] = remaining
                            with session.lock, session.store.db() as db:
                                db.execute("BEGIN IMMEDIATE")
                                company = db.execute(
                                    "SELECT generation,enabled,muted FROM company_state WHERE account_id=?",
                                    (session.account_id,),
                                ).fetchone()
                                if (
                                    session._active_session(db) is None
                                    or session.generation != review.generation
                                    or (company["generation"] if company else 0) != review.scope
                                    or (company and (company["enabled"] or company["muted"]))
                                ):
                                    return
                                db.execute(
                                    "INSERT INTO activity(account_id,event,detail,created) VALUES(?,'public-learn-verified',?,?)",
                                    (
                                        session.account_id,
                                        json.dumps(audit, ensure_ascii=True),
                                        session.store.clock(),
                                    ),
                                )
                    except (sqlite3.Error, ProviderError, ValueError, TypeError, KeyError, OverflowError):
                        frame.update(status="unavailable", view=None, display_ms=0)
                if panel.current(review):
                    try:
                        send(frame)
                    except ConnectionClosed:
                        pass

        def save_playback_before_close(voice_session: LocalVoiceSession, message):
            if not isinstance(message, str):
                return
            value = json.loads(message)
            if type(value) is not dict:
                return
            kind = value.get("type")
            if (kind == "played" and set(value) == played_fields) or (
                kind == "interrupt" and set(value) == interrupt_fields
            ):
                generation = value["generation"]
                if presentation != (generation, "text"):
                    voice_session.acknowledge(
                        generation, value["heard"], complete=value.get("complete", False)
                    )

        def company_availability(company):
            snapshot = {"scope": company["scope"], "link": None, "conversation": None}
            if company["active"] and not company.get("muted"):
                reasoner = _conversation_reasoner(self.pilot, company)
                snapshot["link"] = company["link"]
                snapshot["conversation"] = (
                    "unavailable"
                    if reasoner is None or not available(reasoner)
                    else "unverified"
                    if getattr(reasoner, "readiness", None) is None
                    else "ready"
                )
            return snapshot

        def publish_context_changed(voice_session: LocalVoiceSession, **extra):
            nonlocal last_context_scope
            retire_dialogue_erase()
            retire_conversation_focus()
            retire_conversation_lanes()
            retire_reference_shelf()
            retire_local_checklist()
            retire_reminder_series()
            retire_reference_extract()
            retire_transient()
            retire_word_game()
            retire_shadow()
            current_company = voice_session.company_snapshot()
            last_context_scope = current_company.get("scope")
            send(
                {
                    "type": "context-changed",
                    "generation": voice_session.generation,
                    "company": current_company,
                    **extra,
                }
            )

        def observe_priority(path):
            nonlocal priority_id
            with send_lock:
                request = read_request(path)
                if request is not None and request != priority_id:
                    priority_id = request
                    connection.send(json.dumps({"type": "priority-stop", "control": request}))

        def watch_priority(path, heartbeat):
            # This thread has no journal access and can stop browser media
            # while the handler or an operator is waiting on a write.
            try:
                next_heartbeat = self.clock() + CREW_HEARTBEAT_SECONDS
                while not stop_priority_watch.is_set():
                    observe_priority(path)
                    now = self.clock()
                    if now >= self.expires:
                        return
                    if heartbeat and now >= next_heartbeat:
                        send({"type": "crew-keepalive"})
                        next_heartbeat = now + CREW_HEARTBEAT_SECONDS
                    stop_priority_watch.wait(CREW_PRIORITY_POLL_SECONDS)
            except Exception:
                # A broken private signal or socket cannot re-enable media.
                with suppress(Exception):
                    connection.close(1011, "Crew control unavailable")

        def publish_end_decision(check_id, decision):
            self.endpoint_stats = endpoint.snapshot()
            if decision is not None:
                send({"type": "end-decision", "capture": media.capture, "check": check_id, **decision})

        def poll_activity():
            nonlocal activity_failure_sent
            if activity is None or media is None or not listening or activity.binding != media.binding:
                return
            for observation in activity.drain():
                send(
                    {
                        "type": "speech-activity",
                        "capture": media.capture,
                        "phase": observation.phase,
                        "source_start_sample": observation.start_sample,
                        "source_end_sample": observation.end_sample,
                        "mode": "shadow",
                    }
                )
            self.activity_stats = activity.snapshot()
            if activity.status not in {"shadow", "closed"} and activity_failure_sent != media.capture:
                activity_failure_sent = media.capture
                send({"type": "speech-activity-unavailable", "capture": media.capture})

        def poll_progress():
            nonlocal progress_generation
            if (
                session is not None
                and reply_work is not None
                and session.busy
                and reply_work[0] == session.generation
                and self.clock() - reply_work[2] >= 2
                and progress_generation != session.generation
            ):
                progress_generation = session.generation
                send(
                    {
                        "type": "progress",
                        "generation": session.generation,
                        "request": reply_work[1],
                        "stage": "reply",
                        "message": "I'm still working on your reply.",
                    }
                )

            if (
                session is not None
                and reply_work is not None
                and pending_text is None
                and watch is None
                and media is None
                and not listening
                and finishing_capture is None
                and isinstance(self.speech_renderer, PocketSpeech)
            ):
                offer = session.offer_reply_wait(self.speech_renderer.stock_voice)
                if offer is not None:
                    send(offer)

        def work_is_current(work, delivery):
            assert session is not None
            return (
                foreground_work is work
                and pending_text is None
                and delivery == work.browser_delivery == (session.generation, session.request_id)
            )

        def observe_work(work, *, read_timeout=0, current_delivery=None):
            assert session is not None
            try:
                return session.work_progress(
                    work,
                    follow_earlier=True,
                    include_result=work_results,
                    read_timeout=read_timeout,
                    current_delivery=current_delivery,
                )
            except sqlite3.OperationalError as error:
                if not _sqlite_busy(error):
                    raise
                return None

        def poll_work_progress():
            nonlocal foreground_work
            now = self.clock()
            with work_lock:
                work = foreground_work
                if work is None or now < work.next_poll:
                    return
                delivery = work.browser_delivery
                if delivery is None or not work_is_current(work, delivery):
                    return
                work.next_poll = now + WORK_POLL_SECONDS
            observed = observe_work(work)
            with work_lock:
                if not work_is_current(work, delivery):
                    return
                if observed is None and work.result_offer is not None:
                    return  # Retain the visible snapshot until a journal read succeeds.
                watching, progress = observed or (True, None)
                if work.result_offer is not None or isinstance(progress, ForegroundWorkResult):
                    if work.result_offer == progress:
                        return
                    if work.result_offer is not None:
                        foreground_work = None
                        progress = None  # Withdraw rather than speak a changed receipt.
                    else:
                        work.result_offer = progress
                        work.visible = False
                    send(
                        {
                            "type": "work-result",
                            "action_id": work.action_id,
                            "generation": delivery[0],
                            "request": delivery[1],
                            "message": progress.message if progress is not None else None,
                            "as_of": progress.retrieved_at if progress is not None else None,
                        }
                    )
                    return
                if not watching:
                    foreground_work = None
                message = as_of = None
                if progress is None:
                    work.lease = None
                    if not work.visible:
                        return
                    work.visible = False
                else:
                    lease, message, as_of = progress
                    if lease != work.lease:
                        work.lease, work.observed_at = lease, now
                    if work.announced or now - work.observed_at < WORK_PROGRESS_SECONDS:
                        return
                    work.announced = work.visible = True
                send(
                    {
                        "type": "work-progress",
                        "action_id": work.action_id,
                        "generation": delivery[0],
                        "request": delivery[1],
                        "message": message,
                        "as_of": as_of,
                    }
                )

        def prepare_work_playback(value, *, result=False):
            nonlocal work_echo
            with work_lock:
                work = foreground_work
                delivery = work.browser_delivery if work is not None else None
                if (
                    work is None
                    or delivery is None
                    or not work_is_current(work, delivery)
                    or (not result and (not work.visible or work.speech_checked))
                    or (result and (work.result_offer is None or work.result_checked))
                    or type(value["generation"]) is not int
                    or (value["generation"], value["request"], value["action_id"])
                    != (*delivery, work.action_id)
                ):
                    return
                if result:
                    work.result_checked = True
                else:
                    work.speech_checked = True
                lease = work.lease
                offer = work.result_offer
            observed = observe_work(work)
            if observed is None:
                return
            _, progress = observed
            with work_lock:
                if progress is None or not work_is_current(work, delivery):
                    return
                if result:
                    if offer is None or progress != offer or work.result_offer is not offer:
                        return
                    message, as_of = offer.message, offer.retrieved_at
                else:
                    if (
                        not isinstance(progress, tuple)
                        or lease != progress[0]
                        or work.result_offer is not None
                    ):
                        return
                    _, message, as_of = progress
                work_echo = (delivery[0], message)
                kind = "work-result-playback" if result else "work-playback"
                grant = None
                if work_media_enabled and 0 < len(message) <= MAX_TEXT:

                    def current_work():
                        # Recheck before and after the read without holding the
                        # work lock across journal I/O in the speech worker.
                        if not work_is_current(work, delivery):
                            return False
                        # Media is off the foreground control thread. Give a
                        # brief SQLite writer collision one bounded retry;
                        # never reuse the preceding proof or stream while it
                        # is uncertain. Ordinary work polling remains no-wait.
                        latest = observe_work(
                            work, read_timeout=CONTROL_WRITE_TIMEOUT / 2, current_delivery=delivery
                        )
                        if latest is None and work_is_current(work, delivery):
                            latest = observe_work(
                                work, read_timeout=CONTROL_WRITE_TIMEOUT / 2, current_delivery=delivery
                            )
                        if latest is None or not work_is_current(work, delivery):
                            return False
                        _, proof = latest
                        if result:
                            return work.result_offer is offer and proof == offer
                        return (
                            work.visible
                            and work.result_offer is None
                            and isinstance(proof, tuple)
                            and proof[0] == lease
                            and proof[1] == message
                        )

                    try:
                        grant = WorkSpeechGrant(
                            generation=delivery[0],
                            request=delivery[1],
                            action_id=work.action_id,
                            result=result,
                            message=message,
                            current=current_work,
                            clock=self.clock,
                        )
                    except ValueError:
                        pass  # Unrenderable work stays on the existing text/installed-voice path.
                    self._replace_work_speech_grant(grant)
                elif work_media_enabled:
                    self._replace_work_speech_grant(None)
                send(
                    value
                    | {"type": kind, "message": message, "as_of": as_of}
                    | ({"work_speech_grant": grant.token} if grant is not None else {})
                )

        def with_listening_state(message, generation):
            from .studio_listen_state import current as listening_state

            if session is not None and (state := listening_state(session, generation)) is not None:
                message["studio_listening"] = state
            return message

        def publish_reply(reply, generation, request_id):
            nonlocal echo_reply, foreground_work
            assert session is not None
            with work_lock:
                if reply is None or pending_text is not None or not session.current(generation):
                    return
                reply["request"] = request_id
                echo_reply = (
                    (generation, spoken_reference(reply["text"], session.reply_aliases))
                    if reply["type"] == "reply"
                    else None
                )
                if work_updates and echo_reply is not None and not session.crew_profile:
                    timing, company = reply["timing"], reply["company"]
                    scope = company["scope"]
                    status = timing.get("work_status", {})
                    recheck = timing.get("work_recheck", {})
                    watch_target = recheck.get("target", reply["action_id"])
                    private_recheck = bool(recheck.get("home_draft_id"))
                    same_private_watch = bool(
                        foreground_work
                        and foreground_work.private_recheck
                        and scope == foreground_work.company_scope
                    )
                    if (
                        timing.get("suppress_work_progress")
                        or company.get("muted")
                        or (company["active"] and not (private_recheck or same_private_watch))
                    ):
                        foreground_work = None
                    elif watch_target:
                        foreground_work = _WorkProgress(
                            generation,
                            request_id,
                            session.event_id,
                            watch_target,
                            recheck_id=recheck.get("job"),
                            company_scope=scope,
                            private_recheck=private_recheck,
                        )
                    elif foreground_work is not None and scope != foreground_work.company_scope:
                        foreground_work = None
                    elif (
                        work_results
                        and foreground_work is not None
                        and status.get("task_id") == foreground_work.action_id
                        and status.get("state") == "verified"
                    ):
                        foreground_work = None
                    # Keep the original action binding. Only its presentation moves to the new turn.
                    if (
                        foreground_work is not None
                        and (not foreground_work.announced or work_results)
                        and foreground_work.result_offer is None
                        and "work_status" not in timing
                    ):
                        if foreground_work.browser_delivery != (generation, request_id):
                            foreground_work.visible = False
                        foreground_work.browser_delivery = (generation, request_id)
                        reply["work_action_id"] = foreground_work.action_id
                        session.disqualify_repeat(generation)
                send(with_listening_state(reply, generation))

        def feed_frames(frames, communication):
            if session is None:
                return
            for frame in frames:
                admitted = recognizer.offer(media.capture, frame)
                if shadow is not None and shadow_scope is not None:
                    if not admitted or not shadow.offer(shadow_scope, frame):
                        retire_shadow()
                if activity is not None and media is not None and activity.binding == media.binding:
                    activity.offer(frame)
                    poll_activity()
                if watch is None:
                    analysis.offer(frame.pcm, captured_at=frame.captured_at, communication=communication)
                    if self.analysis_fixture and analysis.binding is not None:
                        send(
                            {
                                "type": "cadence",
                                "capture": analysis.binding.turn,
                                **analysis.delivery(analysis.binding, communication),
                            }
                        )

        def decoded(source_end_sample, final, text, word_confidences=()):
            nonlocal watch, confirmed_capture, auto, fragments
            if session is None:
                return False
            if watch is not None:
                if watch_generation != session.generation:
                    capture = media.capture
                    abandon()
                    send({"type": "watch-ended", "capture": capture})
                    return False
                reference = ""
                if (
                    echo_reply
                    and echo_reply[0] == watch_generation
                    and presentation != (watch_generation, "text")
                ):
                    reference = echo_reply[1][:2000]
                try:
                    work_reference = work_echo[1] if work_echo and work_echo[0] == watch_generation else ""
                    decision = watch.offer(text, final=final, reply=reference, work_update=work_reference)
                except ValueError as error:
                    raise CaptureError("capture-transcript-bounds") from error
                if decision is None:
                    if source_end_sample >= 16000 * 12:
                        capture = media.capture
                        abandon()
                        send({"type": "watch-ended", "capture": capture})
                        return False
                    return final
                watch = None
                confirmed_capture = media.capture
                auto = auto and not decision["review_required"]
                if final and text:
                    fragments.append(text)
                    capture_scores.append(text, word_confidences)
                endpoint.observe(text, source_end_sample)
                send(
                    {
                        "type": "speech-confirmed",
                        "capture": media.capture,
                        "generation": watch_generation,
                        "review_required": decision["review_required"],
                        "source_samples": source_end_sample,
                    }
                )
                return False
            if final and text:
                fragments.append(text)
                if len(fragments) > 64 or sum(map(len, fragments)) > 2000:
                    raise CaptureError("capture-transcript-bounds")
            if final:
                capture_scores.append(text, word_confidences)
            combined = " ".join(fragments + ([] if final else [text]))[:2000]
            endpoint.observe(combined, source_end_sample)
            if text:
                send({"type": "transcript", "capture": media.capture, "text": combined, "final": False})
            return False

        def poll_recognition():
            nonlocal listening, reviewed_capture, finishing_capture, capture_finish_intake
            nonlocal recognition_state
            if recognizer is None or session is None:
                return
            readiness = recognizer.readiness()
            if readiness["state"] != recognition_state:
                recognition_state = readiness["state"]
                send({"type": "recognition-state", **readiness, "capture_protocol": PROTOCOL})
            if recognizer.done.is_set() and media and listening:
                audio_error(CaptureError("capture-recognition-unavailable"))
            if media and capture_context != session.context_generation():
                abandon()
                publish_context_changed(session)
            for _ in range(8):
                results = recognizer.drain()
                if not results:
                    break
                for result in results:
                    reset_segment = False
                    try:
                        if (
                            not recognizer.current(result)
                            or not media
                            or not listening
                            or result.capture != media.capture
                        ):
                            continue
                        if result.error:
                            audio_error(CaptureError(result.error))
                            continue
                        if result.kind == "feed":
                            reset_segment = decoded(
                                result.source_end_sample, result.final, result.text, result.word_confidences
                            )
                        elif result.kind == "flush" and finishing_capture == media.capture:
                            if watch is not None:
                                capture = media.capture
                                abandon()
                                send({"type": "watch-ended", "capture": capture})
                                continue
                            self.capture_stats = media.snapshot()
                            self.endpoint_stats = endpoint.snapshot()
                            listening = False
                            text = " ".join(fragments + [result.text]).strip()
                            if len(text) > 2000 or "\x00" in text:
                                audio_error(CaptureError("capture-transcript-bounds"))
                                continue
                            capture_scores.append(result.text, result.word_confidences)
                            submit_auto = auto and not capture_scores.review_required(
                                text,
                                automatic=auto,
                                confirmed_interruption=confirmed_capture == media.capture,
                            )
                            capture_scores.clear()
                            if text and not submit_auto:
                                reviewed_capture = _TranscriptReview(
                                    media.capture, text, media.binding, capture_context
                                )
                            send(
                                {
                                    "type": "transcript",
                                    "capture": media.capture,
                                    "text": text,
                                    "final": True,
                                    "review_required": not submit_auto,
                                    "timing": result.timing,
                                }
                            )
                            if shadow is not None and shadow_scope is not None:
                                if text and not submit_auto and shadow_finished_at is not None:
                                    shadow.finish(shadow_scope, text, completed_at=shadow_finished_at)
                                else:
                                    retire_shadow()
                            intake, capture_finish_intake = capture_finish_intake, None
                            finishing_capture = None
                            if text and submit_auto:
                                send({"type": "mic-stop"})
                                turn(text, analysis.binding, media.capture, intake=intake)
                    except (CaptureError, RecognitionError) as error:
                        audio_error(error)
                    finally:
                        recognizer.acknowledge(result, reset_segment=reset_segment)
            self.recognition_stats = recognizer.snapshot()

        def abandon():
            nonlocal media, listening, reviewed_capture, fragments, watch, confirmed_capture, endpoint
            nonlocal finishing_capture, capture_finish_intake, capture_context
            retire_shadow()
            if media:
                media.stop()
                self.capture_stats = media.snapshot()
            media = None
            listening = False
            reviewed_capture = None
            finishing_capture = capture_finish_intake = capture_context = None
            fragments = []
            capture_scores.clear()
            if activity is not None:
                activity.close()
                self.activity_stats = activity.snapshot()
            watch = None
            confirmed_capture = None
            self.endpoint_stats = endpoint.snapshot()
            endpoint = EndpointPolicy(clock=self.clock)
            analysis.invalidate()
            if recognizer:
                self.recognition_stats = recognizer.snapshot()
                recognizer.cancel()

        def audio_error(error):
            capture = media.capture if media else None
            self.last_capture_failure = {
                "code": str(error),
                "ingress": media.snapshot() if media else None,
                "recognition": recognizer.snapshot() if recognizer else None,
            }
            abandon()
            send(
                {
                    "type": "capture-error",
                    "capture": capture,
                    "code": str(error),
                    "message": "I couldn't verify that audio. Please start the microphone again or type your message.",
                }
            )

        def turn(text, capture=None, request_id=None, *, intake=None, expected_context=None, site_input=False):
            nonlocal pending_text, worker_busy
            if not session:
                return
            if type(text) is not str or not 1 <= len(text.strip()) <= 2000 or "\x00" in text:
                raise ValueError("local-voice-text-bounds")
            received_at, expected_context, intake_context = (
                intake
                if intake is not None
                else (
                    self.pilot.store.clock(),
                    session.context_generation() if expected_context is None else expected_context,
                    self.pilot.store.intake_context(session.account_id),
                )
            )
            with work_lock:
                if analysis and capture is None:
                    analysis.invalidate()
                pending_text = (
                    text,
                    capture,
                    request_id,
                    expected_context,
                    received_at,
                    intake_context,
                    cleared_priority if session.crew_profile else _PRIORITY_UNBOUND,
                    site_input,
                )
                if worker_busy:
                    session.interrupt()
                    send(
                        {
                            "type": "waiting",
                            "request": request_id,
                            "message": "Stopping the previous reply before your correction.",
                        }
                    )
                    return
                worker_busy = True

            def generate():
                nonlocal pending_text, worker_busy, echo_reply, reply_work, foreground_work
                try:
                    while session._valid():
                        with work_lock:
                            pending, pending_text = pending_text, None
                            if pending is None:
                                worker_busy = False
                                return
                            (
                                current_text,
                                capture,
                                request_id,
                                expected_context,
                                received_at,
                                intake_context,
                                expected_priority,
                                site_input,
                            ) = pending
                            if studio and repeat_requested(current_text):
                                # This exact presentation control is not a
                                # reasoning intake and creates no new journal
                                # user or assistant turn. Clear only transient
                                # progress/analysis presentation, not work.
                                reply_work = foreground_work = echo_reply = None
                                if analysis is not None and capture == analysis.binding:
                                    analysis.invalidate()
                                try:
                                    repeat_value = session.repeat(
                                        request_id,
                                        expected_context=expected_context,
                                        received_at=received_at,
                                    )
                                except ProviderError:
                                    send(
                                        {
                                            "type": "error",
                                            "request": request_id,
                                            "code": "voice-repeat-unavailable",
                                            "message": "I don't have a completed conversation reply to repeat here.",
                                        }
                                    )
                                    continue
                                generation = repeat_value["generation"]
                                send(
                                    {
                                        "type": "turn",
                                        "generation": generation,
                                        "request": request_id,
                                        "text": current_text,
                                        "replayed": True,
                                    }
                                )
                                # Match the normal publication fence while
                                # holding the same work lock; never attach an
                                # action or foreground receipt to repetition.
                                if pending_text is None and session.current(generation):
                                    echo_reply = (
                                        generation,
                                        spoken_reference(repeat_value["text"], session.reply_aliases),
                                    )
                                    send(repeat_value)
                                else:
                                    session.interrupt()
                                    send(
                                        {
                                            "type": "error",
                                            "request": request_id,
                                            "code": "voice-repeat-unavailable",
                                            "message": "That reply is no longer available to repeat.",
                                        }
                                    )
                                continue
                            # Starting the journal and publishing its generation are
                            # atomic with respect to a stop or replacement request.
                            try:
                                generation, event_id, token = session.begin(
                                    current_text,
                                    expected_context=expected_context,
                                    received_at=received_at,
                                    intake_context=intake_context,
                                    expected_priority=expected_priority,
                                    browser_request=request_id,
                                )
                            except ProviderError as error:
                                changed = error.code == "voice-context-changed"
                                message = {
                                    "voice-context-changed": "The conversation context changed. Please send that message again.",
                                    "voice-intake-time-unavailable": "I couldn't verify this message's timing. Start a new private session and send it again.",
                                    "voice-priority-mute-pending": "Human communication still has priority. Wait for the mute confirmation before continuing.",
                                }.get(
                                    error.code,
                                    "I couldn't save that message, so I haven't started it. You can try again.",
                                )
                                send(
                                    {
                                        "type": "error",
                                        "request": request_id,
                                        "code": error.code,
                                        "message": message,
                                        **(
                                            {
                                                "context_changed": True,
                                                "live_generation": session.generation,
                                                "company": session.company_snapshot(),
                                            }
                                            if changed
                                            else {}
                                        ),
                                    }
                                )
                                continue
                            if event_id is None:
                                reply_work = foreground_work = echo_reply = None
                                if analysis is not None and capture == analysis.binding:
                                    analysis.invalidate()
                                send(
                                    with_listening_state(
                                        {
                                            "type": "listening-only",
                                            "generation": generation,
                                            "request": request_id,
                                        },
                                        generation,
                                    )
                                )
                                continue
                            session.request_id = request_id
                            session.bind_reply_wait_origin(
                                generation, request_id, expected_context, capture is not None
                            )
                            reply_work = (generation, request_id, self.clock())
                            send(
                                {
                                    "type": "turn",
                                    "generation": generation,
                                    "request": request_id,
                                    "text": current_text,
                                }
                            )
                        try:

                            def analysis_delivery(communication):
                                return {
                                    "delivery": analysis.delivery(capture, communication),
                                    "analysis": analysis.snapshot(),
                                }

                            adapt = (
                                analysis_delivery if analysis is not None and capture is not None else None
                            )
                            reply = session.generate(
                                current_text,
                                generation,
                                event_id,
                                token,
                                defer_status_playback=True,
                                analysis_delivery=adapt,
                                # The owner Studio launcher deliberately owns no
                                # general dispatch worker. Its explicit read-only
                                # check runs under the current cancellable turn;
                                # otherwise the queued check could never execute.
                                background_recheck=work_results and not studio,
                                site_input=site_input,
                            )
                            if reply["type"] == "playback-pending" and not status_playback:
                                reply = session.prepare_playback(generation, request_id)
                        except ProviderError as error:
                            if session.current(generation):
                                send(
                                    {
                                        "type": "error",
                                        "generation": generation,
                                        "message": "I couldn't verify a reply.",
                                        "request": request_id,
                                        "code": error.code,
                                    }
                                )
                        except Exception:
                            if session.current(generation):
                                send(
                                    {
                                        "type": "error",
                                        "generation": generation,
                                        "message": "The local reply failed.",
                                        "request": request_id,
                                    }
                                )
                        else:
                            publish_reply(reply, generation, request_id)
                            if analysis and capture == analysis.binding:
                                analysis.invalidate()
                except ConnectionClosed:
                    # The handler owns session cleanup after the socket closes.
                    pass
                finally:
                    with work_lock:
                        if self.worker is threading.current_thread():
                            worker_busy = False
                        if (
                            handler_done
                            and not worker_busy
                            and not local_work_busy
                            and (recognizer is None or recognizer.done.is_set())
                        ):
                            self.idle.set()

            self.worker = threading.Thread(target=generate, daemon=True, name="vance-local-reasoning")
            self.worker.start()

        try:
            auth = json.loads(connection.recv(timeout=5))
            if (
                type(auth) is not dict
                or "token" not in auth
                or set(auth)
                - {
                    "token",
                    "playback_protocol",
                    "work_progress_protocol",
                    "work_result_protocol",
                    "work_speech_media_protocol",
                    "company_status_protocol",
                    "crew_heartbeat_protocol",
                    "studio_protocol",
                    "transcript_shadow_protocol",
                    "pronunciation_protocol",
                    "copy_protocol",
                    "reply_wait_audio_protocol",
                }
                or auth.get("playback_protocol", PLAYBACK_PROTOCOL) != PLAYBACK_PROTOCOL
                or auth.get("work_progress_protocol", WORK_PROGRESS_PROTOCOL) != WORK_PROGRESS_PROTOCOL
                or auth.get("work_result_protocol", WORK_RESULT_PROTOCOL) != WORK_RESULT_PROTOCOL
                or ("work_result_protocol" in auth and "work_progress_protocol" not in auth)
                or auth.get("work_speech_media_protocol", WORK_SPEECH_MEDIA_PROTOCOL)
                != WORK_SPEECH_MEDIA_PROTOCOL
                or ("work_speech_media_protocol" in auth and "work_progress_protocol" not in auth)
                or auth.get("company_status_protocol", COMPANY_STATUS_PROTOCOL) != COMPANY_STATUS_PROTOCOL
                or auth.get("crew_heartbeat_protocol", CREW_HEARTBEAT_PROTOCOL) != CREW_HEARTBEAT_PROTOCOL
                or auth.get("studio_protocol", STUDIO_PROTOCOL) != STUDIO_PROTOCOL
                or auth.get("transcript_shadow_protocol", TRANSCRIPT_SHADOW_PROTOCOL)
                != TRANSCRIPT_SHADOW_PROTOCOL
                or auth.get("pronunciation_protocol", PRONUNCIATION_PROTOCOL) != PRONUNCIATION_PROTOCOL
                or auth.get("copy_protocol", COPY_PROTOCOL) != COPY_PROTOCOL
                or ("copy_protocol" in auth and "studio_protocol" not in auth)
                or auth.get("reply_wait_audio_protocol", REPLY_WAIT_PROTOCOL) != REPLY_WAIT_PROTOCOL
                or ("reply_wait_audio_protocol" in auth and "studio_protocol" not in auth)
                or type(auth["token"]) is not str
                or not secrets.compare_digest(auth["token"], self.token)
                or self.clock() >= self.expires
            ):
                connection.close(1008, "Unauthorized")
                return
            status_playback = "playback_protocol" in auth
            work_updates = "work_progress_protocol" in auth
            work_results = "work_result_protocol" in auth
            work_media_enabled = "work_speech_media_protocol" in auth and self.speech_renderer is not None
            company_status = "company_status_protocol" in auth
            studio = "studio_protocol" in auth
            copy_protocol = "copy_protocol" in auth
            acquired = self.slot.acquire(blocking=False)
            if (
                not acquired
                or (self.worker and self.worker.is_alive())
                or (self.recognition and self.recognition.thread.is_alive())
            ):
                connection.close(1013, "Session occupied")
                return
            # Consume under the slot lock. A handshake waiting on an old
            # link cannot start a second session after the first one ends.
            if self._launch_claimed or self.clock() >= self.expires:
                connection.close(1008, "Unauthorized")
                return
            if self.pilot.store.account(self.account_id)["sms_provider"] == "local":
                from .presence import recover_home_link
                from .supervision import RuntimeLock

                profile_lock = RuntimeLock(Path(self.pilot.store.path).parent / "crew-voice.lock")
                if not profile_lock.acquire():
                    connection.close(1013, "Crew profile occupied")
                    return
                recover_home_link(self.pilot.store, local_account=self.account_id)
            elif studio:
                from .studio_owner_role import OwnerStudioRole

                owner_studio_role = OwnerStudioRole(self.pilot.store, self.account_id)
                profile_lock = owner_studio_role
                if not owner_studio_role.claim():
                    connection.close(1013, "Owner Studio occupied")
                    return
            self._launch_claimed = True
            session = LocalVoiceSession(
                self.pilot,
                self.account_id,
                lifetime=self.lifetime,
                browser_live=lambda: connection.state is State.OPEN,
                studio_origin=studio,
                owner_studio_role=owner_studio_role,
            )
            session.local_review_enabled = bool(studio and self.local_reviews and not session.crew_profile)
            session.studio_presentation_enabled = bool(studio and not session.crew_profile)
            if (
                session.local_review_enabled
                and not session.owner_offline
                and self.nws_public_user_agent is not None
            ):
                public_forecast = PublicForecastPanel(
                    session.id,
                    self.nws_public_user_agent,
                    self.nws_public_rate_gate,
                    current_public_forecast,
                    publish_public_forecast,
                )
            if (
                session.local_review_enabled
                and not session.owner_offline
                and self.crossref_public_user_agent is not None
            ):
                public_doi = PublicDoiPanel(
                    session.id,
                    self.crossref_public_user_agent,
                    self.crossref_public_rate_gate,
                    current_public_forecast,
                    publish_public_doi,
                )
            if (
                session.local_review_enabled
                and not session.owner_offline
                and self.openlibrary_public_user_agent is not None
            ):
                public_isbn = PublicIsbnPanel(
                    session.id,
                    self.openlibrary_public_user_agent,
                    self.openlibrary_public_rate_gate,
                    current_public_forecast,
                    publish_public_isbn,
                )
            if (
                session.local_review_enabled
                and not session.owner_offline
                and self.learn_public_sdk_root is not None
            ):
                public_learn = PublicLearnPanel(
                    session.id,
                    self.learn_public_sdk_root,
                    self.learn_public_rate_gate,
                    current_public_forecast,
                    publish_public_learn,
                )
            if (
                session.local_review_enabled
                and not session.owner_offline
                and self.wikipedia_public_user_agent is not None
            ):
                public_article = PublicArticlePanel(
                    session.id,
                    self.wikipedia_public_user_agent,
                    self.wikipedia_public_rate_gate,
                    current_public_forecast,
                    publish_public_article,
                )
            session.studio_word_game_enabled = bool(
                studio and session.owner_offline and not session.crew_profile
            )
            if session.studio_word_game_enabled:
                word_game = company_game_session.PanelSession(session.id)
            session.browser_pronunciations = "pronunciation_protocol" in auth
            session.reply_wait_protocol = bool(
                studio
                and "reply_wait_audio_protocol" in auth
                and session.owner_offline
                and not session.crew_profile
                and isinstance(self.speech_renderer, PocketSpeech)
                and self.speech_renderer.stock_voices
            )
            session.local_reminders_enabled = bool(
                studio and self.local_reminders and not session.crew_profile
            )
            external_execution = bool(session.local_review_enabled and self.external_reviews)
            session.external_reviews_enabled = external_execution
            from . import (
                studio_connections,
                studio_conversation_activity,
                studio_recent_dialogue,
                studio_dialogue_erase,
                studio_conversation_focus,
                studio_conversation_lanes,
                studio_reference_shelf,
                studio_local_checklist,
                studio_reminder_series,
                reference_extract,
                studio_briefing_controls,
                studio_saved_briefing,
                studio_lead_intake,
                studio_lead_followup,
                studio_lead_lifecycle,
                studio_lead_queue,
                studio_memory,
                studio_read_targets,
                studio_reminders,
            )

            next_reminder_poll = self.clock()
            last_reminder_projection = None
            next_series_poll = self.clock()
            last_series_projection = None
            memory_scope = None
            connection_review = None
            briefing_review = None

            def poll_reminders(force=False):
                nonlocal \
                    next_reminder_poll, \
                    last_reminder_projection, \
                    next_series_poll, \
                    last_series_projection
                if not session.local_reminders_enabled or (not force and self.clock() < next_reminder_poll):
                    return
                next_reminder_poll = self.clock() + 1
                studio_reminders.tick(session)
                projection = studio_reminders.projection(session) or {"scope": None, "notifications": None}
                if (
                    type(projection["scope"]) is int
                    and projection["scope"] != last_context_scope
                    and session.event_id is None
                    and pending_text is None
                ):
                    # An idle session has no active turn from which to infer
                    # the scope change; retire its old private presentation.
                    publish_context_changed(session)
                if force or projection != last_reminder_projection:
                    last_reminder_projection = projection
                    send({"type": "studio-reminders", **projection})
                # Separate bounded local visual occurrence journal; never a
                # carrier schedule or provider worker. Capture the actual
                # session generation with the scoped projection.
                if force or self.clock() >= next_series_poll:
                    next_series_poll = self.clock() + 2
                    if session.lock.acquire(timeout=0.05):
                        try:
                            studio_reminder_series.tick(session)
                            series = studio_reminder_series.projection(session)
                            if series is None:
                                series = {
                                    "version": studio_reminder_series.VERSION,
                                    "scope": last_context_scope,
                                    "notices": None,
                                }
                            if (
                                type(series["scope"]) is int
                                and series["scope"] != last_context_scope
                                and session.event_id is None
                                and pending_text is None
                            ):
                                publish_context_changed(session)
                            frame = {
                                "type": "studio-reminder-series-notices",
                                **series,
                                "generation": session.generation,
                            }
                            if force or frame != last_series_projection:
                                last_series_projection = frame
                                send(frame)
                        finally:
                            session.lock.release()

            owns_session = True
            activity = self.activity
            self.cleanup_stats = {}
            self.last_capture_failure = None
            self.idle.clear()
            self.session = session
            self.connection = connection
            analysis = CaptureAnalysis(
                session,
                session.analysis_preferences,
                fixture=self.analysis_fixture,
                clock=self.clock,
            )
            self.analysis = analysis
            if self.model is not None:
                # Native construction and synthetic preparation share one worker
                # budget. Explicit injected fixture decoders retain their
                # established eager construction and optional prepare method.
                create_worker = getattr(OfflineRecognizer, "worker", None)
                worker_options = {"clock": lambda: self.clock(), "on_closed": recognition_closed}
                recognizer = (
                    create_worker(self.model, **worker_options)
                    if callable(create_worker)
                    else RecognitionWorker(OfflineRecognizer(self.model), **worker_options)
                )
                self.recognition = recognizer
            if self.transcript_shadow_decoder is not None and "transcript_shadow_protocol" in auth:
                shadow = CaptureShadowCoordinator(
                    FinalRecognitionReviewer(self.transcript_shadow_decoder, clock=self.clock),
                    clock=self.clock,
                )
            readiness = (
                recognizer.readiness()
                if recognizer
                else {"state": "unavailable", "elapsed_ms": None, "reason": "not-configured"}
            )
            recognition_state = readiness["state"]
            if session.crew_profile:
                signal_path = request_path(session.store.path)
                with session.store.db() as db:
                    saved_priority = acknowledged_request(db, self.account_id)
                priority_id = read_request(signal_path) or saved_priority
                cleared_priority = retired_priority = saved_priority
            company = session.company_snapshot()
            last_context_scope = company.get("scope")
            availability = company_availability(company) if company_status else None
            heartbeat = session.crew_profile and "crew_heartbeat_protocol" in auth
            next_availability_poll = self.clock() + 1
            next_status_poll = self.clock()
            next_playback_recovery = self.clock()
            idle_poll = 0.05 if session.crew_profile else (0.1 if self.activity_factory or shadow else 1)
            from .studio_tasks_create import grant_current as tasks_create_grant_current

            studio_ready = studio_snapshot(session, external_execution=external_execution) if studio else None
            voice_settings = validate_communication(
                self.pilot.store.account(self.account_id)["preferences"].get("communication", {})
            )["voice"]
            if isinstance(self.speech_renderer, PocketSpeech):
                saved_stock = voice_settings["stock_voice_id"]
                if saved_stock in self.speech_renderer.stock_voices:
                    self.speech_renderer.select_stock_voice(saved_stock)
                elif "pocket-george" in self.speech_renderer.stock_voices:
                    self.speech_renderer.select_stock_voice("pocket-george")
            stock_snapshot = self.stock_voice_snapshot(voice_settings)
            send(
                {
                    "type": "ready",
                    **({"local_essentials": True} if self.local_essentials else {}),
                    "asr": readiness["state"] == "ready",
                    "recognition": readiness,
                    "capture_protocol": PROTOCOL,
                    **({"transcript_shadow_protocol": TRANSCRIPT_SHADOW_PROTOCOL} if shadow else {}),
                    "interruption_protocol": INTERRUPTION_VERSION,
                    "endpoint_protocol": ENDPOINT_VERSION,
                    "playback_protocol": PLAYBACK_PROTOCOL,
                    "work_progress_protocol": WORK_PROGRESS_PROTOCOL,
                    "work_speech": work_updates,
                    "work_results": work_results,
                    **(
                        {"work_speech_media_protocol": WORK_SPEECH_MEDIA_PROTOCOL}
                        if work_media_enabled
                        else {}
                    ),
                    "presentation_protocol": PRESENTATION_PROTOCOL,
                    "display_protocol": DISPLAY_PROTOCOL,
                    **(
                        {"reply_wait_audio_protocol": REPLY_WAIT_PROTOCOL}
                        if session.reply_wait_protocol
                        else {}
                    ),
                    **(
                        {"copy_protocol": COPY_PROTOCOL} if copy_protocol and not session.crew_profile else {}
                    ),
                    **(
                        {"pronunciation_protocol": PRONUNCIATION_PROTOCOL}
                        if session.browser_pronunciations
                        else {}
                    ),
                    "activity": {
                        "protocol": ACTIVITY_VERSION,
                        "mode": "shadow" if self.activity_factory else "off",
                    },
                    "analysis": analysis.snapshot(),
                    "company": company,
                    "priority_control": session.crew_profile,
                    **({"crew_heartbeat_protocol": CREW_HEARTBEAT_PROTOCOL} if heartbeat else {}),
                    **({"company_availability": availability} if company_status else {}),
                    **({"priority_pending": priority_id} if priority_id != saved_priority else {}),
                    **({"local_speech_key": self.speech_key} if self.speech_renderer is not None else {}),
                    **({"stock_voice": stock_snapshot} if stock_snapshot else {}),
                    **(
                        {"local_speech_stream": SPEECH_STREAM_PROTOCOL}
                        if callable(getattr(self.speech_renderer, "stream", None))
                        else {}
                    ),
                    **(
                        {
                            "studio": studio_ready,
                            "studio_todo_create": bool(
                                studio_ready and studio_ready.get("todo_create_available")
                            ),
                            "studio_tasks_create": bool(
                                session.local_review_enabled
                                and not session.crew_profile
                                and not getattr(session, "owner_offline", False)
                                and getattr(self.pilot, "tasks_create_manager", None) is not None
                                and tasks_create_grant_current(self.pilot, self.account_id) is not None
                            ),
                            "local_review": session.local_review_enabled,
                            "local_reminders": session.local_reminders_enabled,
                            "studio_memory": True,
                            "studio_conversation_activity": not session.crew_profile,
                            "studio_recent_dialogue": not session.crew_profile,
                            "studio_dialogue_erasure": not session.crew_profile,
                            "studio_conversation_focus": not session.crew_profile,
                            "studio_conversation_lanes": not session.crew_profile,
                            "studio_reference_shelf": not session.crew_profile,
                            "studio_local_checklist": not session.crew_profile,
                            "studio_reminder_series": session.local_reminders_enabled,
                            "studio_reference_extract": bool(
                                not session.crew_profile
                                and isinstance(self.pilot.reasoner, ChatReasoner)
                                and self.pilot.reasoner.owns_session
                                and reference_extract.local_endpoint(self.pilot.reasoner.endpoint)
                            ),
                            "studio_nws_public_forecast": public_forecast is not None,
                            "studio_crossref_public_doi": public_doi is not None,
                            "studio_openlibrary_public_isbn": public_isbn is not None,
                            "studio_learn_public_docs": public_learn is not None,
                            "studio_wikipedia_public_article": public_article is not None,
                            "studio_public_research_intent": not session.crew_profile,
                            "studio_word_game": session.studio_word_game_enabled,
                            "studio_memory_edit": not session.crew_profile,
                            "studio_read_connection_controls": not session.crew_profile
                            and not getattr(session, "owner_offline", False),
                        }
                        if studio
                        else {}
                    ),
                    "external_execution": bool(studio_ready and studio_ready["external_execution"]),
                    "voice": voice_settings,
                    "expires_in": max(0, self.expires - self.clock()),
                }
            )
            poll_reminders(force=True)
            if session.crew_profile:
                priority_watch = threading.Thread(
                    target=watch_priority,
                    args=(signal_path, heartbeat),
                    daemon=True,
                    name="vance-crew-priority",
                )
                priority_watch.start()
            def google_current():
                return (
                    session.local_review_enabled and not session.owner_offline
                    and not session.crew_profile and session._valid()
                    and not session.company_snapshot().get("active")
                    and not session.company_snapshot().get("muted")
                    and not worker_busy and not local_work_busy and pending_text is None
                    and not listening and finishing_capture is None and not session.busy
                )

            while self.clock() < self.expires:
                from .presence import current as company_current

                timeout = min(idle_poll, BROWSER_STATUS_POLL_SECONDS) if session.browser_status else idle_poll
                if word_game is not None and word_game.engaged() or google_job is not None:
                    timeout = min(timeout, 0.25)
                if endpoint.pending is not None or (recognizer and recognizer.pending()):
                    timeout = 0.02
                try:
                    message = connection.recv(timeout=timeout)
                except TimeoutError:
                    message = None
                if connection.state is not State.OPEN:
                    # Drain only playback evidence sent before the close. A queued
                    # control or work request needs a live transport at admission.
                    save_playback_before_close(session, message)
                    continue
                if google_job is not None:
                    job, done, result = google_job
                    command = json.loads(message) if isinstance(message, str) else None
                    if command == {"type": "google-connect-cancel"}:
                        google_job = None
                        send({"type": "google-connect-result", "ok": False, "message": "Connection cancelled. No new grant was saved."})
                        continue
                    if isinstance(command, dict) and command.get("type") == "leave":
                        break
                    priority_mute = isinstance(command, dict) and (
                        command.get("type") == "priority-mute"
                        or (command.get("type") == "text" and command.get("text") == "Priority mute")
                    )
                    if priority_mute:
                        google_job = None
                        send({"type": "google-connect-result", "ok": False, "message": "Google connection paused for human communication. No new grant was saved."})
                    elif done.is_set():
                        google_job = None
                        if result.get("ok") and google_current():
                            try:
                                job.publish()
                            except Exception:
                                send({"type": "google-connect-result", "ok": False, "message": "Google connection could not be saved. Reopen Studio if the session has ended."})
                            else:
                                google_restart = True
                                break
                        else:
                            from .studio_google_connect import consent_error_message

                            send({"type": "google-connect-result", "ok": False, "message": consent_error_message(result.get("error") if not result.get("ok") else "connection-changed")})
                    else:
                        continue
                    if not priority_mute:
                        message = None
                # Read consent with the normal session check after the receive wait.
                active = session._active_session(preferences=self.analysis_fixture is not None)
                if active is None:
                    break
                if lead_review is not None and time.monotonic() >= next_lead_poll:
                    next_lead_poll = time.monotonic() + 0.5
                    if lead_review[1].preview() is None:
                        prior = lead_review
                        retire_lead_review()
                        send(
                            {
                                "type": "studio-lead-intake-retired",
                                "request": prior[0],
                                "scope": prior[2],
                                "generation": prior[3],
                            }
                        )
                if lead_lifecycle_review is not None and time.monotonic() >= next_lead_poll:
                    next_lead_poll = time.monotonic() + 0.5
                    if lead_lifecycle_review[1].view() is None:
                        prior = lead_lifecycle_review
                        retire_lead_lifecycle()
                        send(
                            {
                                "type": "studio-lead-lifecycle-retired",
                                "request": prior[0],
                                "scope": prior[2],
                                "generation": prior[3],
                            }
                        )
                if lead_outcome_review is not None and time.monotonic() >= next_lead_poll:
                    next_lead_poll=time.monotonic()+0.5
                    if lead_outcome_review[1].view() is None:
                        prior=lead_outcome_review
                        retire_lead_outcome()
                        send({"type":"studio-lead-outcome-retired","request":prior[0],"scope":prior[2],"generation":prior[3]})
                if lead_followup_review is not None and time.monotonic() >= next_lead_poll:
                    next_lead_poll = time.monotonic() + 0.5
                    if lead_followup_review[1].view() is None:
                        prior = lead_followup_review
                        retire_lead_followup()
                        send(
                            {
                                "type": "studio-lead-followup-retired",
                                "request": prior[0],
                                "scope": prior[2],
                                "generation": prior[3],
                            }
                        )
                communication = (
                    validate_communication(json.loads(active[0]).get("communication", {}))
                    if self.analysis_fixture is not None and message is not None
                    else None
                )
                request = priority_id
                if request != saved_priority:
                    if request != retired_priority:
                        with work_lock:
                            session.interrupt()
                            pending_text = None
                            foreground_work = None
                        abandon()
                        echo_reply = None
                        draft_scope = None
                        retired_priority = request
                    try:
                        persisted, _ = settle_local_crew_mute(session.store, self.account_id, timeout=0)
                    except sqlite3.OperationalError as error:
                        if not _sqlite_busy(error):
                            raise
                    else:
                        if request == persisted:
                            publish_context_changed(session, control=persisted)
                            saved_priority = persisted
                if draft_scope is not None and draft_scope != session.context_generation():
                    draft_scope = None
                    send(
                        {
                            "type": "home-drafts-reset",
                            "company": session.company_snapshot(),
                        }
                    )
                if memory_scope is not None:
                    current_memory_scope = studio_memory.visible_scope(session)
                    if memory_scope != current_memory_scope:
                        memory_scope = None
                        if (
                            current_memory_scope is not None
                            and session.event_id is None
                            and pending_text is None
                            and last_context_scope != current_memory_scope
                        ):
                            publish_context_changed(session)
                        else:
                            send({"type": "studio-memory-reset", "scope": current_memory_scope})
                # Snapshot only published starts; begin/publish share this lock.
                with work_lock:
                    pending, active_event = pending_text, session.event_id
                    active_generation, active_repeat = session.generation, session._repeat_active
                stale_pending = pending is not None and pending[3] != session.context_generation()
                stale_active = active_event is not None and (
                    not company_current(self.pilot.store, self.account_id, active_event)
                    or (active_repeat and not session.current(active_generation))
                )
                # Store reads stay outside the control lock. A worker may consume
                # pending/start a different turn while those reads are in flight.
                with work_lock:
                    changed = (stale_pending and pending_text is pending) or (
                        stale_active
                        and session.event_id == active_event
                        and session.generation == active_generation
                    )
                    if changed:
                        session.interrupt()
                        pending_text = None
                        foreground_work = None
                if changed:
                    # An authenticated text/control context change also fences this browser.
                    abandon()
                    echo_reply = None
                    publish_context_changed(session)
                if session.browser_status and self.clock() >= next_status_poll:
                    next_status_poll = self.clock() + BROWSER_STATUS_POLL_SECONDS
                    withdrawn = session.withdraw_changed_browser_status()
                    if withdrawn is not None:
                        abandon()
                        echo_reply = None
                        send(withdrawn)
                poll_progress()
                if work_updates:
                    poll_work_progress()
                poll_recognition()
                if listening and watch is None and finishing_capture is None:
                    outcome = endpoint.poll()
                    if outcome is not None:
                        publish_end_decision(*outcome)
                if (
                    company_status
                    and priority_id == cleared_priority
                    and self.clock() >= next_availability_poll
                ):
                    next_availability_poll = self.clock() + 1
                    snapshot = company_availability(session.company_snapshot())
                    if snapshot != availability:
                        availability = snapshot
                        send({"type": "company-availability", **snapshot})
                poll_reminders()
                if public_article is not None:
                    public_article.poll()
                if (
                    dialogue_erase_review is not None
                    and session.store.clock() >= dialogue_erase_review[1].expires
                ):
                    retire_dialogue_erase()
                if (
                    conversation_focus_review is not None
                    and session.store.clock() >= conversation_focus_review[1].expires
                ):
                    retire_conversation_focus()
                if (
                    conversation_lanes_review is not None
                    and session.store.clock() >= conversation_lanes_review[1].expires
                ):
                    retire_conversation_lanes()
                if (
                    reference_shelf_review is not None
                    and session.store.clock() >= reference_shelf_review[1].expires
                ):
                    retire_reference_shelf()
                if (
                    local_checklist_review is not None
                    and session.store.clock() >= local_checklist_review[1].expires
                ):
                    retire_local_checklist()
                if (
                    reminder_series_review is not None
                    and session.store.clock() >= reminder_series_review[1].expires
                ):
                    retire_reminder_series()
                if reference_extract_claim is not None and time.monotonic() >= reference_extract_claim[1]:
                    retire_reference_extract()
                poll_transient()
                poll_word_game()
                if message is None:
                    now = self.clock()
                    if now >= next_playback_recovery:
                        session.retry_stopped_playback()
                        next_playback_recovery = now + PLAYBACK_RECOVERY_SECONDS
                    poll_activity()
                    poll_shadow()
                    continue
                if priority_id != cleared_priority:
                    # The browser sends this only after applying the matching
                    # journal notice. Drain earlier buffered inputs in order.
                    if isinstance(message, str) and saved_priority == priority_id:
                        if json.loads(message) == {"type": "priority-received", "control": saved_priority}:
                            cleared_priority = saved_priority
                    continue
                if isinstance(message, bytes):
                    if not recognizer:
                        raise ValueError("local-voice-microphone-not-started")
                    if not listening:
                        # A final ASR result can overtake the browser's next
                        # capture packet. Late packets cannot enter a new turn.
                        continue
                    try:
                        feed_frames(media.offer(message), communication)
                    except (CaptureError, RecognitionError) as error:
                        audio_error(error)
                    # ASR segment boundaries are not conversational end-of-turn.
                    # The browser patience/manual finish command owns that decision.
                    continue
                value = json.loads(message)
                if type(value) is not dict:
                    raise ValueError("local-voice-command")
                kind = value.get("type")
                if kind == "google-connect-confirm":
                    offer, google_offer = google_offer, None
                    if (
                        offer is None or set(value) != {"type", "offer"} or value["offer"] != offer[0]
                        or (google_collecting is not None and not google_collecting.is_set())
                        or self.clock() >= offer[1] or session.context_generation() != offer[2]
                        or session.generation != offer[3] or not google_current()
                    ):
                        send({"type": "google-connect-result", "ok": False, "message": "That request expired. Ask me to connect Google again."})
                        continue
                    try:
                        job = self.pilot.google_chat_consent()
                    except Exception:
                        send({"type": "google-connect-result", "ok": False, "message": "Google sign-in isn't available in this workspace."})
                        continue
                    done, result = threading.Event(), {}
                    def collect_google(job=job, done=done, result=result):
                        try:
                            job.collect()
                            result["ok"] = True
                        except ProviderError as error:
                            result["ok"] = False
                            result["error"] = error.code
                        except Exception:
                            result["ok"] = False
                        finally:
                            done.set()
                    google_collecting = done
                    google_job = (job, done, result)
                    send({"type": "google-connect-started"})
                    threading.Thread(target=collect_google, daemon=True, name="vance-google-consent").start()
                    continue
                if kind in {"text", "interrupt", "cancel-reply", "mic-start", "priority-mute", "leave"}:
                    google_offer = None
                if kind not in ("studio-home-discard", "studio-state"):
                    home_discard_review = None
                if kind not in ("studio-company-fact-forget", "studio-state"):
                    private_forget_review = None
                if kind not in ("studio-offline-library", "studio-state"):
                    library_selected = None
                if kind not in ("studio-checkin-schedule", "studio-state"):
                    checkin_schedule_review = None
                # This review is a one-use local destructive offer. Any other
                # substantive command retires it even if that command is denied.
                if kind not in (
                    "studio-dialogue-erase-preview",
                    "studio-dialogue-erase-confirm",
                    "studio-dialogue-erase-cancel",
                    "studio-state",
                    "studio-recent-dialogue",
                    "studio-conversation-activity",
                ):
                    retire_dialogue_erase()
                if kind not in (
                    "studio-conversation-focus-preview",
                    "studio-conversation-focus-confirm",
                    "studio-conversation-focus-cancel",
                    "studio-state",
                    "studio-recent-dialogue",
                    "studio-conversation-activity",
                ):
                    retire_conversation_focus()
                if kind not in (
                    "studio-conversation-lanes-read",
                    "studio-conversation-lanes-preview",
                    "studio-conversation-lanes-confirm",
                    "studio-conversation-lanes-cancel",
                    "studio-state",
                ):
                    retire_conversation_lanes()
                if kind not in (
                    "studio-reference-shelf-browse",
                    "studio-reference-shelf-get",
                    "studio-reference-shelf-preview",
                    "studio-reference-shelf-confirm",
                    "studio-reference-shelf-cancel",
                    "studio-state",
                ):
                    retire_reference_shelf()
                if kind not in (
                    "studio-local-checklist-browse",
                    "studio-local-checklist-preview",
                    "studio-local-checklist-confirm",
                    "studio-local-checklist-cancel",
                    "studio-state",
                ):
                    retire_local_checklist()
                if kind not in (
                    "studio-reminder-series-browse",
                    "studio-reminder-series-preview",
                    "studio-reminder-series-confirm",
                    "studio-reminder-series-cancel",
                    "studio-reminder-series-ack",
                    "studio-state",
                ):
                    retire_reminder_series()
                if kind != "studio-state":
                    # Any new substantive input, including another shelf
                    # request, Stop or close, cancels a pending extraction.
                    retire_reference_extract()
                if kind == "studio-public-research-prepare" and studio:
                    from . import studio_public_research_intent

                    # Explicit owner composer request. This is local metadata,
                    # not a conversation turn and cannot start provider work.
                    request_id, scope, intent_generation, text = (
                        value.get("request"),
                        value.get("scope"),
                        value.get("generation"),
                        value.get("text"),
                    )
                    if (
                        set(value) != {"type", "request", "scope", "generation", "text"}
                        or type(request_id) is not str
                        or not CAPTURE_ID.fullmatch(request_id)
                        or type(scope) is not int
                        or not 0 <= scope <= 2**53 - 1
                        or type(intent_generation) is not int
                        or not 0 <= intent_generation <= 2**53 - 1
                        or type(text) is not str
                    ):
                        continue
                    try:
                        bounded = len(text.encode("utf-8")) <= studio_public_research_intent.MAX_TEXT_BYTES
                    except UnicodeError:
                        bounded = False
                    if not bounded:
                        continue
                    with work_lock:
                        admitted = current_public_forecast(scope, intent_generation) and session.reply is None
                        if admitted:
                            retire_transient()
                        suggestion = studio_public_research_intent.prepare(
                            text,
                            available={
                                "crossref-doi": bool(admitted and public_doi is not None),
                                "openlibrary-isbn": bool(admitted and public_isbn is not None),
                                "learn-docs": bool(admitted and public_learn is not None),
                                "wikipedia-article": bool(admitted and public_article is not None),
                                "nws-forecast": bool(admitted and public_forecast is not None),
                            },
                        )
                        send(
                            {
                                "type": "studio-public-research-prepared",
                                "request": request_id,
                                "scope": scope,
                                "generation": intent_generation,
                                "suggestion": suggestion,
                            }
                        )
                    continue
                if public_article is not None and kind not in {
                    "studio-state",
                    "wikipedia-public-article-preview",
                    "wikipedia-public-article-confirm",
                    "wikipedia-public-article-retire",
                }:
                    with work_lock:
                        public_article.retire()
                if public_isbn is not None and kind not in {
                    "studio-state",
                    "openlibrary-public-isbn-preview",
                    "openlibrary-public-isbn-confirm",
                    "openlibrary-public-isbn-retire",
                }:
                    with work_lock:
                        public_isbn.retire()
                if public_learn is not None and kind not in {
                    "studio-state",
                    "learn-public-docs-preview",
                    "learn-public-docs-confirm",
                    "learn-public-docs-retire",
                }:
                    with work_lock:
                        public_learn.retire()
                if type(kind) is str and kind.startswith("nws-public-forecast-"):
                    if public_forecast is not None:
                        from .studio_nws_public import PREVIEW, CONFIRM, RETIRE

                        with work_lock:
                            response = None
                            if kind == PREVIEW:
                                if public_doi is not None:
                                    public_doi.retire()
                                response = public_forecast.preview(value)
                            elif kind == CONFIRM:
                                response = public_forecast.confirm(value)
                            elif kind == RETIRE:
                                public_forecast.retire(value)
                            if response is not None:
                                send(response)
                    continue
                if type(kind) is str and kind.startswith("crossref-public-doi-"):
                    if public_doi is not None:
                        from .studio_crossref_public import PREVIEW, CONFIRM, RETIRE

                        with work_lock:
                            response = None
                            if kind == PREVIEW:
                                if public_forecast is not None:
                                    public_forecast.retire()
                                response = public_doi.preview(value)
                            elif kind == CONFIRM:
                                response = public_doi.confirm(value)
                            elif kind == RETIRE:
                                public_doi.retire(value)
                            if response is not None:
                                send(response)
                    continue
                if type(kind) is str and kind.startswith("wikipedia-public-article-"):
                    if public_article is not None:
                        from .studio_wikipedia_public import PREVIEW, CONFIRM, RETIRE

                        with work_lock:
                            response = None
                            if kind == PREVIEW:
                                if public_forecast is not None:
                                    public_forecast.retire()
                                if public_doi is not None:
                                    public_doi.retire()
                                response = public_article.preview(value)
                            elif kind == CONFIRM:
                                response = public_article.confirm(value)
                            elif kind == RETIRE:
                                public_article.retire(value)
                            if response is not None:
                                send(response)
                    continue
                if type(kind) is str and kind.startswith("openlibrary-public-isbn-"):
                    if public_isbn is not None:
                        from .studio_openlibrary_public import PREVIEW, CONFIRM, RETIRE

                        with work_lock:
                            response = None
                            if kind == PREVIEW:
                                if public_forecast is not None:
                                    public_forecast.retire()
                                if public_doi is not None:
                                    public_doi.retire()
                                if public_article is not None:
                                    public_article.retire()
                                response = public_isbn.preview(value)
                            elif kind == CONFIRM:
                                response = public_isbn.confirm(value)
                            elif kind == RETIRE:
                                public_isbn.retire(value)
                            if response is not None:
                                send(response)
                    continue
                if type(kind) is str and kind.startswith("learn-public-docs-"):
                    if public_learn is not None:
                        from .studio_learn_public import PREVIEW, CONFIRM, RETIRE

                        with work_lock:
                            response = None
                            if kind == PREVIEW:
                                if public_forecast is not None:
                                    public_forecast.retire()
                                if public_doi is not None:
                                    public_doi.retire()
                                if public_article is not None:
                                    public_article.retire()
                                if public_isbn is not None:
                                    public_isbn.retire()
                                response = public_learn.preview(value)
                            elif kind == CONFIRM:
                                response = public_learn.confirm(value)
                            elif kind == RETIRE:
                                public_learn.retire(value)
                            if response is not None:
                                send(response)
                    continue
                if public_forecast is not None and kind in {
                    "local-review-prepare",
                    "local-review-approve",
                    "studio-read-connection-confirm",
                }:
                    public_forecast.retire()
                if public_doi is not None and kind in {
                    "local-review-prepare",
                    "local-review-approve",
                    "studio-read-connection-confirm",
                }:
                    public_doi.retire()
                if kind in {
                    "text",
                    "interrupt",
                    "mic-start",
                    "cancel-reply",
                    "priority-mute",
                    "home-drafts",
                    "studio-read-connection-confirm",
                    "studio-memory-mutate",
                    "local-review-cancel",
                }:
                    retire_transient()
                    retire_word_game()
                    retire_lead_review()
                    retire_lead_lifecycle()
                    retire_lead_followup()
                if kind in {
                    company_game_session.TURN,
                    company_game_session.DISPLAYED,
                    company_game_session.RETIRE,
                }:
                    handle_word_game(value)
                    continue
                if (
                    kind == "transcript-review-dismiss"
                    and shadow is not None
                    and set(value) == {"type", "capture", "generation"}
                ):
                    if (
                        shadow_scope is not None
                        and value["capture"] == shadow_scope.capture
                        and type(value["generation"]) is int
                        and value["generation"] == shadow_scope.generation
                    ):
                        retire_shadow(shadow_scope)
                elif kind == "studio-transient-retire" and studio and set(value) == {"type"}:
                    retire_transient()
                elif kind == "studio-lead-intake-retire" and studio and set(value) == {"type"}:
                    retire_lead_review()
                elif kind == "studio-lead-lifecycle-retire" and studio and set(value) == {"type"}:
                    retire_lead_lifecycle()
                elif kind=="studio-lead-outcome-retire" and studio and set(value)=={"type"}:
                    retire_lead_outcome()
                elif kind in {"studio-lead-outcome-preview","studio-lead-outcome-confirm"} and studio and session.local_review_enabled:
                    from . import studio_lead_outcome as outcome
                    request_id,scope,generation=value.get("request"),value.get("scope"),value.get("generation")
                    preview=kind.endswith("-preview")
                    extras={"workflow_id","lead_label","updated_at","task_label"} if preview else {"preview_request","digest"}
                    exact,lead_outcome_review=lead_outcome_review,None
                    valid=(set(value)=={"type","request","scope","generation"}|extras and type(request_id) is str and CAPTURE_ID.fullmatch(request_id) and type(scope) is int and scope>=0 and type(generation) is int and generation>=0 and (preview or (type(value.get("preview_request")) is str and CAPTURE_ID.fullmatch(value["preview_request"]) and value["preview_request"]!=request_id and type(value.get("digest")) is str and re.fullmatch(r"[a-f0-9]{64}",value["digest"]))))
                    with work_lock,session.lock:
                        idle=pending_text is None and not worker_busy and not local_work_busy and not listening and finishing_capture is None and not session.busy
                        base={"request":request_id,"scope":scope,"generation":generation}
                        if preview:
                            retire_lead_review()
                            retire_lead_lifecycle()
                            retire_lead_followup()
                            slot=outcome.prepare(session,scope,generation,value["workflow_id"],value["lead_label"],value["updated_at"],value["task_label"]) if valid and idle else None
                            view=slot.view() if slot else None
                            if view is not None:
                                lead_outcome_review=(request_id,slot,scope,generation)
                            response={"type":kind,**base,"view":view}
                        else:
                            status=exact[1].confirm(session,scope,generation,value["digest"]) if valid and idle and exact and exact[0]==value["preview_request"] else "unavailable"
                            response={"type":"studio-lead-outcome-result",**base,"status":status}
                        if exact:
                            exact[1].retire()
                    if valid:
                        send(response)
                elif kind == "studio-lead-followup-propose" and studio and session.local_review_enabled:
                    from .studio_lead_send import issue
                    request_id,scope,generation=value.get("request"),value.get("scope"),value.get("generation")
                    exact,lead_followup_review=lead_followup_review,None
                    valid=(set(value)=={"type","request","scope","generation","review_request","digest"} and type(request_id) is str and CAPTURE_ID.fullmatch(request_id) and request_id not in captures and len(captures)<256 and type(scope) is int and scope>=0 and type(generation) is int and generation>=0 and type(value.get("review_request")) is str and CAPTURE_ID.fullmatch(value["review_request"]) and value["review_request"]!=request_id and type(value.get("digest")) is str and re.fullmatch(r"[a-f0-9]{64}",value["digest"]))
                    with work_lock,session.lock:
                        intent=None
                        if valid and exact and exact[0]==value["review_request"] and pending_text is None and not worker_busy and not local_work_busy and not listening and finishing_capture is None and not session.busy:
                            intent=issue(exact[1],session,scope,generation,value["digest"])
                        if exact:
                            exact[1].retire()
                        if valid:
                            captures.add(request_id)
                        if intent:
                            session._lead_send_intent=intent
                    if intent:
                        turn(intent["text"],request_id=request_id,expected_context=scope)
                    else:
                        send({"type":"error","request":request_id,"code":"lead-review-unavailable","message":"The exact lead draft or Gmail connection changed. Nothing was sent."})
                elif kind == "studio-lead-followup-retire" and studio and set(value) == {"type"}:
                    retire_lead_followup()
                elif (
                    kind
                    in {
                        "studio-lead-followup-inspect",
                        "studio-lead-followup-review",
                        "studio-lead-followup-release",
                    }
                    and studio
                ):
                    request_id, scope, generation = (
                        value.get("request"),
                        value.get("scope"),
                        value.get("generation"),
                    )
                    common = {"type", "request", "scope", "generation"}
                    expected = {
                        "studio-lead-followup-inspect": {"workflow_id", "lead_label", "updated_at"},
                        "studio-lead-followup-review": {"inspect_request", "digest", "subject", "body"},
                        "studio-lead-followup-release": {"review_request", "digest"},
                    }[kind]
                    previous = (
                        "inspect_request"
                        if kind.endswith("-review")
                        else "review_request"
                        if kind.endswith("-release")
                        else None
                    )
                    if (
                        set(value) != common | expected
                        or type(request_id) is not str
                        or not re.fullmatch(r"[a-f0-9]{24}", request_id)
                        or type(scope) is not int
                        or scope < 0
                        or type(generation) is not int
                        or generation < 0
                        or (
                            previous is not None
                            and (
                                type(value[previous]) is not str
                                or not re.fullmatch(r"[a-f0-9]{24}", value[previous])
                                or value[previous] == request_id
                                or type(value["digest"]) is not str
                                or not re.fullmatch(r"[a-f0-9]{64}", value["digest"])
                            )
                        )
                    ):
                        retire_lead_followup()
                        continue
                    base = {"request": request_id, "scope": scope, "generation": generation}
                    with work_lock, session.lock:
                        idle = (
                            pending_text is None
                            and not listening
                            and finishing_capture is None
                            and not local_work_busy
                        )
                        if previous is None:
                            retire_lead_review()
                            retire_lead_lifecycle()
                            retire_lead_followup()
                            slot = (
                                studio_lead_followup.prepare(
                                    session,
                                    scope,
                                    generation,
                                    value["workflow_id"],
                                    value["lead_label"],
                                    value["updated_at"],
                                )
                                if idle
                                else None
                            )
                            view = slot.view() if slot is not None else None
                            if view is not None:
                                lead_followup_review = (request_id, slot, scope, generation)
                            response = {"type": kind, **base, "view": view}
                        else:
                            exact, lead_followup_review = lead_followup_review, None
                            slot = (
                                exact[1]
                                if exact is not None and exact[0] == value[previous] and idle
                                else None
                            )
                            if exact is not None and slot is None:
                                exact[1].retire()
                            if kind.endswith("-review"):
                                view = (
                                    slot.compose(
                                        session,
                                        scope,
                                        generation,
                                        value["digest"],
                                        value["subject"],
                                        value["body"],
                                    )
                                    if slot is not None
                                    else None
                                )
                                if view is not None:
                                    lead_followup_review = (request_id, slot, scope, generation)
                                response = {"type": kind, **base, "view": view}
                            else:
                                result = (
                                    slot.release(session, scope, generation, value["digest"])
                                    if slot is not None
                                    else {"status": "changed"}
                                )
                                response = {"type": "studio-lead-followup-result", **base, "result": result}
                        send(response)
                elif (
                    kind
                    in {
                        "studio-lead-lifecycle-inspect",
                        "studio-lead-lifecycle-review",
                        "studio-lead-lifecycle-confirm",
                    }
                    and studio
                ):
                    request_id, scope, generation = (
                        value.get("request"),
                        value.get("scope"),
                        value.get("generation"),
                    )
                    common = {"type", "request", "scope", "generation"}
                    expected = {
                        "studio-lead-lifecycle-inspect": {"workflow_id", "lead_label", "updated_at"},
                        "studio-lead-lifecycle-review": {"inspect_request", "digest", "operation", "fields"},
                        "studio-lead-lifecycle-confirm": {"review_request", "digest"},
                    }[kind]
                    previous = (
                        "inspect_request"
                        if kind.endswith("-review")
                        else "review_request"
                        if kind.endswith("-confirm")
                        else None
                    )
                    if (
                        set(value) != common | expected
                        or type(request_id) is not str
                        or not re.fullmatch(r"[a-f0-9]{24}", request_id)
                        or type(scope) is not int
                        or scope < 0
                        or type(generation) is not int
                        or generation < 0
                        or (
                            previous is not None
                            and (
                                type(value[previous]) is not str
                                or not re.fullmatch(r"[a-f0-9]{24}", value[previous])
                                or value[previous] == request_id
                                or type(value["digest"]) is not str
                                or not re.fullmatch(r"[a-f0-9]{64}", value["digest"])
                            )
                        )
                    ):
                        retire_lead_lifecycle()
                        continue
                    base = {"request": request_id, "scope": scope, "generation": generation}
                    with work_lock, session.lock:
                        idle = (
                            pending_text is None
                            and not listening
                            and finishing_capture is None
                            and not local_work_busy
                        )
                        if previous is None:
                            retire_lead_review()
                            retire_lead_lifecycle()
                            retire_lead_followup()
                            slot = (
                                studio_lead_lifecycle.prepare(
                                    session,
                                    scope,
                                    generation,
                                    value["workflow_id"],
                                    value["lead_label"],
                                    value["updated_at"],
                                )
                                if idle
                                else None
                            )
                            view = slot.view() if slot is not None else None
                            if view is not None:
                                lead_lifecycle_review = (request_id, slot, scope, generation)
                            response = {"type": kind, **base, "view": view}
                        else:
                            exact, lead_lifecycle_review = lead_lifecycle_review, None
                            slot = (
                                exact[1]
                                if exact is not None and exact[0] == value[previous] and idle
                                else None
                            )
                            if exact is not None and slot is None:
                                exact[1].retire()
                            if kind.endswith("-review"):
                                view = (
                                    slot.review(
                                        session,
                                        scope,
                                        generation,
                                        value["digest"],
                                        value["operation"],
                                        value["fields"],
                                    )
                                    if slot is not None
                                    else None
                                )
                                if view is not None:
                                    lead_lifecycle_review = (request_id, slot, scope, generation)
                                response = {"type": kind, **base, "view": view}
                            else:
                                result = (
                                    slot.confirm(session, scope, generation, value["digest"])
                                    if slot is not None
                                    else {"status": "changed"}
                                )
                                response = {"type": "studio-lead-lifecycle-result", **base, "result": result}
                        send(response)
                elif kind in {"studio-lead-intake-preview", "studio-lead-intake-confirm"} and studio:
                    request_id, scope, generation = (
                        value.get("request"),
                        value.get("scope"),
                        value.get("generation"),
                    )
                    previewing = kind == "studio-lead-intake-preview"
                    expected = {"type", "request", "scope", "generation"} | (
                        {"workflow_id", "revision", "fields"} if previewing else {"preview_request", "digest"}
                    )
                    if (
                        set(value) != expected
                        or type(request_id) is not str
                        or not re.fullmatch(r"[a-f0-9]{24}", request_id)
                        or type(scope) is not int
                        or scope < 0
                        or type(generation) is not int
                        or generation < 0
                        or (
                            not previewing
                            and (
                                type(value["preview_request"]) is not str
                                or not re.fullmatch(r"[a-f0-9]{24}", value["preview_request"])
                                or value["preview_request"] == request_id
                                or type(value["digest"]) is not str
                                or not re.fullmatch(r"[a-f0-9]{64}", value["digest"])
                            )
                        )
                    ):
                        retire_lead_review()
                        continue
                    base = {"request": request_id, "scope": scope, "generation": generation}
                    with work_lock, session.lock:
                        idle = (
                            pending_text is None
                            and not listening
                            and finishing_capture is None
                            and not local_work_busy
                        )
                        if previewing:
                            retire_lead_lifecycle()
                            retire_lead_review()
                            retire_lead_followup()
                            slot = (
                                studio_lead_intake.prepare(
                                    session,
                                    scope,
                                    generation,
                                    value["workflow_id"],
                                    value["revision"],
                                    value["fields"],
                                )
                                if idle
                                else None
                            )
                            preview = slot.preview() if slot is not None else None
                            if preview is not None:
                                lead_review = (request_id, slot, scope, generation)
                            response = {"type": kind, **base, "preview": preview}
                        else:
                            exact, lead_review = lead_review, None
                            result = {"status": "changed"}
                            if exact is not None:
                                if idle and exact[0] == value["preview_request"]:
                                    result = exact[1].confirm(session, scope, generation, value["digest"])
                                else:
                                    exact[1].retire()
                            response = {"type": "studio-lead-intake-result", **base, "result": result}
                        send(response)
                elif kind == "studio-state" and studio and set(value) == {"type"}:
                    send(
                        {
                            "type": "studio-state",
                            "studio": studio_snapshot(session, external_execution=external_execution),
                        }
                    )
                    # A manual refresh may also settle missed/expired local
                    # reminders; there is no external worker or contact.
                    poll_reminders(force=True)
                elif kind == "studio-checkin-schedule" and studio and not session.crew_profile:
                    request_id, scope, checkin_generation = value.get("request"), value.get("scope"), value.get("generation")
                    operation = value.get("operation")
                    fields = {"preview": {"cadence", "time", "timezone", "weekday"}, "confirm": {"token", "confirmed"}, "cancel": {"token"}}
                    if (
                        type(operation) is not str or operation not in fields
                        or set(value) != {"type", "request", "scope", "generation", "operation"} | fields[operation]
                        or type(request_id) is not str or not CAPTURE_ID.fullmatch(request_id)
                        or type(scope) is not int or scope < 0 or type(checkin_generation) is not int or checkin_generation < 0
                    ):
                        checkin_schedule_review = None
                        continue
                    from .studio_checkin_schedule import preview as checkin_preview, confirm as checkin_confirm

                    result = {"status": "unavailable"}
                    saved_checkin = False
                    with work_lock, session.lock:
                        checkin_idle = pending_text is None and not worker_busy and not listening and finishing_capture is None and not local_work_busy
                        if operation == "preview":
                            checkin_schedule_review = None
                            if checkin_idle:
                                checkin_schedule_review, result = checkin_preview(session, scope, checkin_generation, value["cadence"], value["time"], value["timezone"], value["weekday"], self.checkin_schedule_admission)
                        elif operation == "cancel":
                            if checkin_schedule_review is not None and checkin_schedule_review.token == value["token"] and checkin_schedule_review.scope == scope and checkin_schedule_review.generation == checkin_generation:
                                checkin_schedule_review = None
                                result = {"status": "cancelled"}
                        else:
                            review, checkin_schedule_review = checkin_schedule_review, None
                            if checkin_idle:
                                result = checkin_confirm(session, review, scope, checkin_generation, value["token"], value["confirmed"], request_id, self.checkin_schedule_admission)
                            saved_checkin = result["status"] == "saved"
                            if saved_checkin:
                                foreground_work = None
                                session.interrupt()
                    send({"type": "studio-checkin-schedule-result", "request": request_id, "scope": scope, "generation": checkin_generation, "result": result})
                    if saved_checkin:
                        abandon()
                        echo_reply = None
                        publish_context_changed(session)
                elif kind == "studio-private-context-export" and studio and not session.crew_profile:
                    request_id, scope, export_generation = value.get("request"), value.get("scope"), value.get("generation")
                    if (
                        type(request_id) is not str or not CAPTURE_ID.fullmatch(request_id)
                        or type(scope) is not int or scope < 0
                        or type(export_generation) is not int or export_generation < 0
                    ):
                        continue
                    from .studio_private_export import execute as private_export

                    result = {"status": "unavailable"}
                    with work_lock, session.lock:
                        if pending_text is None and not worker_busy and not listening and finishing_capture is None and not local_work_busy:
                            result = private_export(session, value)
                    send({"type": "studio-private-context-export-result", "request": request_id, "scope": scope, "generation": export_generation, "result": result})
                elif kind == "studio-offline-library" and studio and not session.crew_profile:
                    request_id, scope, library_generation = value.get("request"), value.get("scope"), value.get("generation")
                    selected_library, library_selected = library_selected, None
                    if (
                        type(request_id) is not str or not CAPTURE_ID.fullmatch(request_id)
                        or type(scope) is not int or scope < 0
                        or type(library_generation) is not int or library_generation < 0
                    ):
                        continue
                    from .studio_offline_library import execute as offline_library, selection as library_selection

                    result = {"status": "unavailable"}
                    with work_lock, session.lock:
                        if request_id not in library_requests and len(library_requests) < 256:
                            library_requests.add(request_id)
                            if pending_text is None and not worker_busy and not listening and finishing_capture is None and not local_work_busy:
                                result = offline_library(session, value, selected_library)
                                if value.get("operation") == "inspect":
                                    library_selected = library_selection(session, value, result)
                    send({"type": "studio-offline-library-result", "request": request_id, "scope": scope, "generation": library_generation, "result": result})
                elif kind == "studio-company-reflection" and studio:
                    request_id, scope, reflection_generation = value.get("request"), value.get("scope"), value.get("generation")
                    if type(request_id) is not str or not CAPTURE_ID.fullmatch(request_id) or type(scope) is not int or scope<0 or type(reflection_generation) is not int or reflection_generation<0:
                        continue
                    from .studio_company_reflection import execute as company_reflection

                    result={"status":"unavailable"}
                    with work_lock, session.lock:
                        if request_id not in reflection_requests and len(reflection_requests)<256:
                            reflection_requests.add(request_id)
                            if pending_text is None and not worker_busy and not listening and finishing_capture is None and not local_work_busy:
                                priority=cleared_priority if session.crew_profile else None
                                result=company_reflection(session,value,priority)
                    send({"type":"studio-company-reflection-result","request":request_id,"scope":scope,"generation":reflection_generation,"result":result})
                elif kind == "studio-company-routine" and studio and not session.crew_profile:
                    request_id, scope, routine_generation = value.get("request"), value.get("scope"), value.get("generation")
                    if (
                        type(request_id) is not str or not CAPTURE_ID.fullmatch(request_id)
                        or type(scope) is not int or scope < 0
                        or type(routine_generation) is not int or routine_generation < 0
                    ):
                        continue
                    from .studio_company_routine import execute as company_routine

                    result = {"status": "unavailable"}
                    with work_lock, session.lock:
                        if request_id not in routine_requests and len(routine_requests) < 256:
                            routine_requests.add(request_id)
                            if pending_text is None and not worker_busy and not listening and finishing_capture is None and not local_work_busy:
                                result = company_routine(session, value)
                    send({"type": "studio-company-routine-result", "request": request_id, "scope": scope, "generation": routine_generation, "result": result})
                elif kind == "studio-offline-handoff" and studio and not session.crew_profile:
                    request_id, scope, handoff_generation = (
                        value.get("request"), value.get("scope"), value.get("generation")
                    )
                    if (
                        type(request_id) is not str or not CAPTURE_ID.fullmatch(request_id)
                        or type(scope) is not int or scope < 0
                        or type(handoff_generation) is not int or handoff_generation < 0
                    ):
                        continue
                    from .studio_offline_handoff import execute as offline_handoff

                    result = {"status": "unavailable"}
                    with work_lock, session.lock:
                        if request_id not in handoff_requests and len(handoff_requests) < 256:
                            handoff_requests.add(request_id)
                            if pending_text is None and not worker_busy and not listening and finishing_capture is None and not local_work_busy:
                                result = offline_handoff(session, value)
                    send({"type": "studio-offline-handoff-result", "request": request_id, "scope": scope,
                          "generation": handoff_generation, "result": result})
                elif kind == "studio-quiet-hours" and studio and not session.crew_profile:
                    request_id, scope, quiet_generation = value.get("request"), value.get("scope"), value.get("generation")
                    if (
                        set(value) != {"type", "request", "scope", "generation", "operation", "mode", "start", "end", "expected"}
                        or type(request_id) is not str or not CAPTURE_ID.fullmatch(request_id)
                        or type(scope) is not int or scope < 0
                        or type(quiet_generation) is not int or quiet_generation < 0
                    ):
                        continue
                    from .studio_quiet_hours import change as quiet_change

                    result = {"status": "unavailable"}
                    with work_lock, session.lock:
                        if pending_text is None and not worker_busy and not listening and finishing_capture is None and not local_work_busy:
                            result = quiet_change(session, scope, quiet_generation, value["operation"], value["mode"], value["start"], value["end"], value["expected"])
                    send({"type": "studio-quiet-hours-result", "request": request_id, "scope": scope, "generation": quiet_generation, "result": result})
                elif kind == "studio-wording-channel-change" and studio and not session.crew_profile:
                    request_id, scope, setting_generation = (
                        value.get("request"),
                        value.get("scope"),
                        value.get("generation"),
                    )
                    if (
                        set(value)
                        != {"type", "request", "scope", "generation", "channel", "profile", "expected"}
                        or type(request_id) is not str
                        or not CAPTURE_ID.fullmatch(request_id)
                        or type(scope) is not int
                        or scope < 0
                        or type(setting_generation) is not int
                        or setting_generation < 0
                    ):
                        continue
                    from .studio_channel_wording import change as channel_wording_change

                    with work_lock, session.lock:
                        result = {"status": "unavailable"}
                        if (
                            pending_text is None
                            and not worker_busy
                            and not listening
                            and finishing_capture is None
                            and not local_work_busy
                        ):
                            result = channel_wording_change(
                                session,
                                scope,
                                setting_generation,
                                value["channel"],
                                value["profile"],
                                value["expected"],
                            )
                    send(
                        {
                            "type": "studio-wording-channel-result",
                            "request": request_id,
                            "scope": scope,
                            "generation": setting_generation,
                            "result": result,
                        }
                    )
                elif kind == "studio-saved-briefing" and studio:
                    request_id, scope, generation = (
                        value.get("request"),
                        value.get("scope"),
                        value.get("generation"),
                    )
                    if (
                        set(value) != {"type", "request", "scope", "generation"}
                        or type(request_id) is not str
                        or not re.fullmatch(r"[a-f0-9]{24}", request_id)
                        or type(scope) is not int
                        or scope < 0
                        or type(generation) is not int
                        or generation < 0
                    ):
                        continue
                    with work_lock, session.lock:
                        idle = (
                            pending_text is None
                            and not listening
                            and finishing_capture is None
                            and not local_work_busy
                        )
                        view = studio_saved_briefing.project(session, scope, generation) if idle else None
                        send(
                            {
                                "type": kind,
                                "request": request_id,
                                "scope": scope,
                                "generation": generation,
                                "view": view,
                            }
                        )
                elif kind == "studio-briefing-cancel" and studio and set(value) == {"type"}:
                    briefing_review = None
                elif (
                    kind in {"studio-briefing-list", "studio-briefing-preview", "studio-briefing-confirm", "studio-briefing-time-preview", "studio-briefing-time-confirm"}
                    and studio
                ):
                    request_id, scope, generation = (
                        value.get("request"),
                        value.get("scope"),
                        value.get("generation"),
                    )
                    expected = {"type", "request", "scope", "generation"}
                    if kind != "studio-briefing-list":
                        expected.add("schedule_id")
                    if kind in {"studio-briefing-confirm","studio-briefing-time-confirm"}:
                        expected |= {"digest", "preview_request"}
                    if kind == "studio-briefing-time-preview":
                        expected.add("new_time")
                    if (
                        set(value) != expected
                        or type(request_id) is not str
                        or not re.fullmatch(r"[a-f0-9]{24}", request_id)
                        or type(scope) is not int
                        or scope < 0
                        or type(generation) is not int
                        or generation < 0
                        or (
                            kind != "studio-briefing-list"
                            and (
                                type(value["schedule_id"]) is not str
                                or not re.fullmatch(r"[a-f0-9]{32}", value["schedule_id"])
                            )
                        )
                        or (
                            kind in {"studio-briefing-confirm","studio-briefing-time-confirm"}
                            and (
                                type(value["digest"]) is not str
                                or not re.fullmatch(r"[a-f0-9]{64}", value["digest"])
                                or type(value["preview_request"]) is not str
                                or not re.fullmatch(r"[a-f0-9]{24}", value["preview_request"])
                            )
                        )
                    ):
                        continue
                    with work_lock:
                        idle = pending_text is None and not listening and finishing_capture is None
                        base = {"request": request_id, "scope": scope, "generation": generation}
                        if kind == "studio-briefing-list":
                            briefing_review = None
                            page = (
                                studio_briefing_controls.project(session, scope, generation) if idle else None
                            )
                            response = {"type": kind, **base, "page": page}
                        elif kind == "studio-briefing-time-preview":
                            from .studio_briefing_time import prepare as prepare_time
                            proof = prepare_time(session,scope,generation,value["schedule_id"],value["new_time"]) if idle and not local_work_busy and not worker_busy else None
                            briefing_review = {"request":request_id,"proof":proof,"operation":"time"} if proof is not None else None
                            response = {"type":kind,**base,"schedule_id":value["schedule_id"],"proof":proof}
                        elif kind == "studio-briefing-time-confirm":
                            from .studio_briefing_time import confirm as confirm_time
                            exact,briefing_review=briefing_review,None
                            status = confirm_time(session,scope,generation,value["schedule_id"],value["digest"],exact["proof"]) if idle and not local_work_busy and not worker_busy and exact and exact.get("operation")=="time" and exact["request"]==value["preview_request"] and request_id!=value["preview_request"] else "unavailable"
                            page=studio_briefing_controls.project(session,scope,generation) if idle else None
                            response={"type":"studio-briefing-time-result",**base,"schedule_id":value["schedule_id"],"status":status,"page":page}
                        elif kind == "studio-briefing-preview":
                            proof = (
                                studio_briefing_controls.prepare(
                                    session, scope, generation, value["schedule_id"]
                                )
                                if idle
                                else None
                            )
                            briefing_review = (
                                {"request": request_id, "proof": proof, "operation":"stop"} if proof is not None else None
                            )
                            response = {
                                "type": kind,
                                **base,
                                "schedule_id": value["schedule_id"],
                                "proof": proof,
                            }
                        else:
                            exact, briefing_review = briefing_review, None
                            status = (
                                studio_briefing_controls.confirm(
                                    session,
                                    scope,
                                    generation,
                                    value["schedule_id"],
                                    value["digest"],
                                    exact["proof"],
                                )
                                if idle
                                and exact is not None
                                and exact.get("operation")=="stop"
                                and exact["request"] == value["preview_request"]
                                and request_id != value["preview_request"]
                                else "unavailable"
                            )
                            page = (
                                studio_briefing_controls.project(session, scope, generation) if idle else None
                            )
                            response = {
                                "type": "studio-briefing-result",
                                **base,
                                "schedule_id": value["schedule_id"],
                                "status": status,
                                "page": page,
                            }
                    send(response)
                elif (
                    kind
                    in (
                        "studio-dialogue-erase-preview",
                        "studio-dialogue-erase-confirm",
                        "studio-dialogue-erase-cancel",
                    )
                    and studio
                    and not session.crew_profile
                ):
                    prior, dialogue_erase_review = dialogue_erase_review, None
                    request_id, scope, erase_generation = (
                        value.get("request"),
                        value.get("scope"),
                        value.get("generation"),
                    )
                    fields = {"type", "request", "scope", "generation"}
                    confirming = kind == "studio-dialogue-erase-confirm"
                    if confirming:
                        fields |= {"token", "digest", "confirmed"}
                    if (
                        set(value) != fields
                        or type(request_id) is not str
                        or not CAPTURE_ID.fullmatch(request_id)
                        or type(scope) is not int
                        or scope < 0
                        or type(erase_generation) is not int
                        or erase_generation < 0
                    ):
                        continue
                    if kind == "studio-dialogue-erase-cancel":
                        # Explicit cancellation consumes the slot; no deletion
                        # or new request is ever performed by this message.
                        continue
                    base = {"request": request_id, "scope": scope, "generation": erase_generation}
                    with work_lock:
                        idle = (
                            pending_text is None
                            and not worker_busy
                            and not listening
                            and finishing_capture is None
                            and not local_work_busy
                        )
                        if confirming:
                            result = {"status": "unavailable"}
                            if idle and prior is not None and request_id != prior[0]:
                                result = studio_dialogue_erase.confirm(
                                    session,
                                    prior[1],
                                    scope=scope,
                                    generation=erase_generation,
                                    token=value["token"],
                                    digest=value["digest"],
                                    confirmed=value["confirmed"],
                                )
                            if result["status"] == "deleted":
                                # The durable tombstone fences late restoration.
                                # Drop the handler's echo/presentation and exact
                                # finished turn pointers as well; no new turn.
                                with session.lock:
                                    if (
                                        session.event_id == prior[1].event_id
                                        and session.generation == erase_generation
                                    ):
                                        session.event_id = None
                                        session.request_id = None
                                    echo_reply = None
                                    presentation = None
                            response = {"type": "studio-dialogue-erase-result", **base, "result": result}
                        else:
                            selected = (
                                studio_dialogue_erase.preview(session, scope, erase_generation)
                                if idle
                                else None
                            )
                            if selected is not None:
                                dialogue_erase_review = (request_id, selected[0])
                            response = {
                                "type": kind,
                                **base,
                                "review": selected[1] if selected is not None else None,
                            }
                    send(response)
                elif (
                    kind
                    in {
                        "studio-conversation-focus-preview",
                        "studio-conversation-focus-confirm",
                        "studio-conversation-focus-cancel",
                    }
                    and studio
                    and not session.crew_profile
                ):
                    prior, conversation_focus_review = conversation_focus_review, None
                    request_id, scope, focus_generation = (
                        value.get("request"),
                        value.get("scope"),
                        value.get("generation"),
                    )
                    fields = {"type", "request", "scope", "generation"}
                    confirming = kind == "studio-conversation-focus-confirm"
                    if confirming:
                        fields |= {"token", "confirmed"}
                    if (
                        set(value) != fields
                        or type(request_id) is not str
                        or not CAPTURE_ID.fullmatch(request_id)
                        or type(scope) is not int
                        or scope < 0
                        or type(focus_generation) is not int
                        or focus_generation < 0
                    ):
                        continue
                    if kind == "studio-conversation-focus-cancel":
                        continue
                    base = {"request": request_id, "scope": scope, "generation": focus_generation}
                    with work_lock:
                        idle = (
                            pending_text is None
                            and not worker_busy
                            and not listening
                            and finishing_capture is None
                            and not local_work_busy
                        )
                        if confirming:
                            result = {"status": "unavailable"}
                            if idle and prior is not None and request_id != prior[0]:
                                result = studio_conversation_focus.confirm(
                                    session,
                                    prior[1],
                                    scope=scope,
                                    generation=focus_generation,
                                    token=value["token"],
                                    confirmed=value["confirmed"],
                                )
                            if result["status"] == "started":
                                # No turn/cancellation/permission change. Retire
                                # only preceding conversational RAM, not work.
                                with session.lock:
                                    session.event_id = session.request_id = None
                                    session._studio_presentation_turn = None
                                    session._tasks_draft_preview = None
                                    session._tasks_draft_question = None
                                    session._tasks_draft_answer = None
                                    session._tasks_draft_lane_generation = None
                                    session._tasks_draft_retired_generation = None
                                    session._home_status_focus = None
                                    session._reply_wait.clear()
                                    session._reply_wait_origin = None
                                    session.status_intake = None
                                    session.browser_status = None
                                    session.reply_aliases = ()
                                    echo_reply = presentation = work_echo = None
                            response = {"type": "studio-conversation-focus-result", **base, "result": result}
                        else:
                            selected = (
                                studio_conversation_focus.preview(session, scope, focus_generation)
                                if idle
                                else None
                            )
                            if selected is not None:
                                conversation_focus_review = (request_id, selected[0])
                            response = {"type": kind, **base, "review": selected[1] if selected else None}
                    send(response)
                elif (
                    kind
                    in {
                        "studio-conversation-lanes-read",
                        "studio-conversation-lanes-preview",
                        "studio-conversation-lanes-confirm",
                        "studio-conversation-lanes-cancel",
                    }
                    and studio
                    and not session.crew_profile
                ):
                    prior, conversation_lanes_review = conversation_lanes_review, None
                    request_id, scope, lane_generation = (
                        value.get("request"),
                        value.get("scope"),
                        value.get("generation"),
                    )
                    fields = {"type", "request", "scope", "generation"}
                    confirming = kind == "studio-conversation-lanes-confirm"
                    if confirming:
                        fields |= {"token", "confirmed"}
                    if kind == "studio-conversation-lanes-preview":
                        fields |= {"lane"}
                    if (
                        set(value) != fields
                        or type(request_id) is not str
                        or not CAPTURE_ID.fullmatch(request_id)
                        or type(scope) is not int
                        or scope < 0
                        or type(lane_generation) is not int
                        or lane_generation < 0
                    ):
                        continue
                    if kind == "studio-conversation-lanes-cancel":
                        continue
                    base = {"request": request_id, "scope": scope, "generation": lane_generation}
                    with work_lock:
                        idle = (
                            pending_text is None
                            and not worker_busy
                            and not listening
                            and finishing_capture is None
                            and not local_work_busy
                        )
                        if confirming:
                            result = {"status": "unavailable"}
                            if idle and prior is not None and request_id != prior[0]:
                                result = studio_conversation_lanes.confirm(
                                    session,
                                    prior[1],
                                    scope=scope,
                                    generation=lane_generation,
                                    token=value["token"],
                                    confirmed=value["confirmed"],
                                )
                            if result["status"] == "switched":
                                # No turn/cancellation/permission change. Retire
                                # only preceding conversational RAM, not work.
                                with session.lock:
                                    session.event_id = session.request_id = None
                                    session._studio_presentation_turn = None
                                    session._tasks_draft_preview = None
                                    session._tasks_draft_question = None
                                    session._tasks_draft_answer = None
                                    session._tasks_draft_lane_generation = None
                                    session._tasks_draft_retired_generation = None
                                    session._home_status_focus = None
                                    session._reply_wait.clear()
                                    session._reply_wait_origin = None
                                    session.status_intake = None
                                    session.browser_status = None
                                    session.reply_aliases = ()
                                    echo_reply = presentation = work_echo = None
                            response = {"type": "studio-conversation-lanes-result", **base, "result": result}
                        elif kind == "studio-conversation-lanes-read":
                            response = {
                                "type": kind,
                                **base,
                                "view": studio_conversation_lanes.read(session, scope, lane_generation)
                                if idle
                                else None,
                            }
                        else:
                            selected = (
                                studio_conversation_lanes.preview(
                                    session, scope, lane_generation, value["lane"]
                                )
                                if idle
                                else None
                            )
                            if selected is not None:
                                conversation_lanes_review = (request_id, selected[0])
                            response = {"type": kind, **base, "review": selected[1] if selected else None}
                    send(response)
                elif kind == "studio-reference-shelf-ask" and studio and not session.crew_profile:
                    request_id, scope, selected_generation, note_id, digest, question = (
                        value.get("request"),
                        value.get("scope"),
                        value.get("generation"),
                        value.get("id"),
                        value.get("digest"),
                        value.get("question"),
                    )
                    if (
                        set(value) != {"type", "request", "scope", "generation", "id", "digest", "question"}
                        or type(request_id) is not str
                        or not CAPTURE_ID.fullmatch(request_id)
                        or type(scope) is not int
                        or scope < 0
                        or type(selected_generation) is not int
                        or selected_generation < 0
                        or type(note_id) is not str
                        or not re.fullmatch(r"[a-f0-9]{32}", note_id)
                        or type(digest) is not str
                        or not re.fullmatch(r"[a-f0-9]{64}", digest)
                        or type(question) is not str
                    ):
                        continue
                    response_fields = {
                        "type": "studio-reference-shelf-extract",
                        "request": request_id,
                        "scope": scope,
                        "generation": selected_generation,
                    }
                    unavailable = {"status": "unavailable"}
                    with work_lock:
                        ready_reasoner = self.pilot.reasoner
                        idle = (
                            pending_text is None
                            and not worker_busy
                            and not listening
                            and finishing_capture is None
                            and not local_work_busy
                            and isinstance(ready_reasoner, ChatReasoner)
                            and ready_reasoner.owns_session
                            and reference_extract.local_endpoint(ready_reasoner.endpoint)
                            and available(ready_reasoner)
                        )
                        selected = (
                            studio_reference_shelf.get(session, scope, selected_generation, note_id, digest)
                            if idle
                            else None
                        )
                        if selected is None or not reference_extract.valid_inputs(
                            selected["note"]["text"], question
                        ):
                            claim = None
                        else:
                            claim = (Cancellation(), time.monotonic() + 55)
                            with reference_extract_lock:
                                reference_extract_claim = claim
                            local_work_busy = True
                    if claim is None:
                        send(response_fields | {"result": unavailable})
                        continue

                    def run_reference_extract(
                        source=selected["note"]["text"],
                        ask=question,
                        owner=self.account_id,
                        selected_id=note_id,
                        expected=digest,
                        selected_scope=scope,
                        generation=selected_generation,
                        selected_claim=claim,
                        model=ready_reasoner,
                        fields=response_fields,
                        usage_id="reference-extract:" + request_id,
                    ):
                        nonlocal local_work_busy, reference_extract_claim
                        cancellation, deadline = selected_claim

                        def current_extract():
                            return (
                                reference_extract_claim is selected_claim
                                and not cancellation.event.is_set()
                                and not handler_done
                                and priority_id == cleared_priority
                                and connection.state is State.OPEN
                                and time.monotonic() < deadline
                                and session.generation == generation
                                and session._valid()
                                and session.context_generation() == selected_scope
                                and self.pilot.reasoner is model
                            )

                        def exact_source():
                            if not current_extract():
                                return False
                            found = studio_reference_shelf.get(
                                session, selected_scope, generation, selected_id, expected
                            )
                            return found is not None and found["note"]["text"] == source

                        def publish_extract(result):
                            if not exact_source():
                                return
                            # Serialize final wire publication with the local
                            # cancellation claim, without holding a DB/session
                            # lock or blocking playback/priority control.
                            with reference_extract_lock:
                                if (
                                    reference_extract_claim is selected_claim
                                    and not cancellation.event.is_set()
                                    and not handler_done
                                    and priority_id == cleared_priority
                                    and connection.state is State.OPEN
                                    and time.monotonic() < deadline
                                    and session.generation == generation
                                    and self.pilot.reasoner is model
                                ):
                                    send(fields | {"result": result})

                        result = {"status": "unavailable"}
                        try:
                            if not exact_source():
                                return
                            if self.pilot.store.reserve_reasoning(
                                owner, usage_id, self.pilot.daily_model_calls
                            ):
                                if not exact_source():
                                    return
                                account = self.pilot.store.account(owner)
                                started = time.monotonic()
                                plan, usage = model.respond(
                                    history=[{"role": "user", "content": ask}],
                                    memories=[],
                                    capabilities={},
                                    now=utc(self.pilot.store.clock()),
                                    timezone=account["timezone"],
                                    channel="voice",
                                    conversation_mode="reference-extract",
                                    reference_source=source,
                                    cancellation=cancellation,
                                )
                                self.pilot.store.record_usage(
                                    {"account_id": owner, "id": usage_id},
                                    "reasoning-tokens",
                                    units=usage.get("total_tokens"),
                                    unit="token",
                                    latency_ms=(time.monotonic() - started) * 1000,
                                    outcome="completed",
                                )
                                if (
                                    type(plan) is not dict
                                    or set(plan) != {"reply", "action", "reference_quote"}
                                    or plan["action"] is not None
                                ):
                                    raise ValueError("reference-extract-invalid")
                                quote = reference_extract.validate_quote(source, plan["reference_quote"])
                                result = (
                                    {"status": "not-found"}
                                    if quote is None
                                    else {
                                        "status": "found",
                                        "id": selected_id,
                                        "digest": expected,
                                        "quote": quote,
                                    }
                                )
                            publish_extract(result)
                        except Exception:
                            # Nothing from model/notes/errors enters routine journal or logs.
                            with suppress(
                                ConnectionClosed, sqlite3.Error, ProviderError, OSError, ValueError
                            ):
                                publish_extract({"status": "unavailable"})
                        finally:
                            with work_lock:
                                with reference_extract_lock:
                                    if reference_extract_claim is selected_claim:
                                        reference_extract_claim = None
                                local_work_busy = False
                                if (
                                    handler_done
                                    and not worker_busy
                                    and (recognizer is None or recognizer.done.is_set())
                                ):
                                    self.idle.set()

                    self.local_review_worker = threading.Thread(
                        target=run_reference_extract, name="vance-local-reference-extract", daemon=False
                    )
                    try:
                        self.local_review_worker.start()
                    except RuntimeError:
                        with work_lock:
                            retire_reference_extract()
                            local_work_busy = False
                        send(response_fields | {"result": unavailable})
                    continue
                elif (
                    kind
                    in {
                        "studio-reminder-series-browse",
                        "studio-reminder-series-preview",
                        "studio-reminder-series-confirm",
                        "studio-reminder-series-cancel",
                        "studio-reminder-series-ack",
                    }
                    and studio
                    and session.local_reminders_enabled
                    and not session.crew_profile
                ):
                    prior, reminder_series_review = reminder_series_review, None
                    request_id, scope, selected_generation = (
                        value.get("request"),
                        value.get("scope"),
                        value.get("generation"),
                    )
                    fields = {"type", "request", "scope", "generation"}
                    extra = {
                        "studio-reminder-series-browse": set(),
                        "studio-reminder-series-preview": {"operation", "fields"},
                        "studio-reminder-series-confirm": {"token", "confirmed"},
                        "studio-reminder-series-cancel": set(),
                        "studio-reminder-series-ack": {"series_id", "occurrence_id", "digest"},
                    }[kind]
                    if (
                        set(value) != fields | extra
                        or type(request_id) is not str
                        or not CAPTURE_ID.fullmatch(request_id)
                        or type(scope) is not int
                        or scope < 0
                        or type(selected_generation) is not int
                        or selected_generation < 0
                    ):
                        continue
                    if kind == "studio-reminder-series-cancel":
                        continue
                    base = {"request": request_id, "scope": scope, "generation": selected_generation}
                    with work_lock, session.lock:
                        idle = (
                            pending_text is None
                            and not worker_busy
                            and not listening
                            and finishing_capture is None
                            and not local_work_busy
                        )
                        if kind == "studio-reminder-series-browse":
                            view = (
                                studio_reminder_series.browse(session, scope, selected_generation)
                                if idle
                                else None
                            )
                            response = {"type": kind, **base, "view": view}
                        elif kind == "studio-reminder-series-preview":
                            selected = (
                                studio_reminder_series.preview(
                                    session, scope, selected_generation, value["operation"], value["fields"]
                                )
                                if idle
                                else None
                            )
                            if selected is not None:
                                reminder_series_review = (request_id, selected[0])
                            response = {"type": kind, **base, "review": selected[1] if selected else None}
                        elif kind == "studio-reminder-series-ack":
                            target = {k: value[k] for k in ("series_id", "occurrence_id", "digest")}
                            result = (
                                studio_reminder_series.acknowledge(
                                    session, scope, selected_generation, **target
                                )
                                if idle
                                else "unavailable"
                            )
                            response = {
                                "type": "studio-reminder-series-ack-result",
                                **base,
                                **target,
                                "status": result,
                            }
                        else:
                            result = {"status": "unavailable"}
                            if idle and prior is not None and request_id != prior[0]:
                                result = studio_reminder_series.confirm(
                                    session,
                                    prior[1],
                                    scope=scope,
                                    generation=selected_generation,
                                    token=value["token"],
                                    confirmed=value["confirmed"],
                                )
                            response = {"type": "studio-reminder-series-result", **base, "result": result}
                        send(response)
                    if kind in {"studio-reminder-series-confirm", "studio-reminder-series-ack"}:
                        poll_reminders(force=True)
                elif kind in {"studio-mail-drafts-browse","studio-mail-drafts-save","studio-mail-drafts-edit","studio-mail-drafts-delete"} and studio and session.local_review_enabled:
                    from . import studio_mail_drafts as drafts
                    from . import local_review
                    extras={"studio-mail-drafts-browse":set(),"studio-mail-drafts-save":{"action_id","digest"},"studio-mail-drafts-edit":{"id","digest","payload"},"studio-mail-drafts-delete":{"id","digest"}}[kind]
                    request_id,scope,selected_generation=value.get("request"),value.get("scope"),value.get("generation")
                    if set(value)!={"type","request","scope","generation"}|extras or type(request_id) is not str or not CAPTURE_ID.fullmatch(request_id) or type(scope) is not int or scope<0 or type(selected_generation) is not int or selected_generation<0:
                        continue
                    result=None
                    with work_lock,session.lock:
                        idle=not (pending_text is not None or worker_busy or listening or finishing_capture is not None or local_work_busy or session.busy)
                        if idle:
                            if kind=="studio-mail-drafts-browse":
                                result=drafts.browse(session,scope,selected_generation)
                            elif kind=="studio-mail-drafts-save":
                                result=drafts.save(session,scope,selected_generation,value["action_id"],value["digest"])
                            else:
                                result=drafts.change(session,scope,selected_generation,value["id"],value["digest"],value.get("payload"),delete=kind=="studio-mail-drafts-delete")
                    send({"type":kind,"request":request_id,"scope":scope,"generation":selected_generation,"result":result})
                    if kind=="studio-mail-drafts-save" and result is not None:
                        activity=local_review.status(session,value["action_id"])
                        send({"type":"local-review-result","action_id":value["action_id"],"status":"cancelled","activity":activity})
                elif (
                    kind
                    in {
                        "studio-local-checklist-browse",
                        "studio-local-checklist-calendar-draft",
                        "studio-local-checklist-preview",
                        "studio-local-checklist-confirm",
                        "studio-local-checklist-cancel",
                    }
                    and studio
                    and not session.crew_profile
                ):
                    # Exact owner-local data, never an action or model turn.
                    # A new request consumes any outstanding offer.
                    prior, local_checklist_review = local_checklist_review, None
                    request_id, scope, selected_generation = (
                        value.get("request"),
                        value.get("scope"),
                        value.get("generation"),
                    )
                    fields = {"type", "request", "scope", "generation"}
                    extra = {
                        "studio-local-checklist-browse": set(),
                        "studio-local-checklist-calendar-draft": {"id", "digest"},
                        "studio-local-checklist-preview": {"operation", "fields"},
                        "studio-local-checklist-confirm": {"token", "confirmed"},
                        "studio-local-checklist-cancel": set(),
                    }[kind]
                    if (
                        set(value) != fields | extra
                        or type(request_id) is not str
                        or not CAPTURE_ID.fullmatch(request_id)
                        or type(scope) is not int
                        or scope < 0
                        or type(selected_generation) is not int
                        or selected_generation < 0
                    ):
                        continue
                    if kind == "studio-local-checklist-cancel":
                        continue
                    base = {"request": request_id, "scope": scope, "generation": selected_generation}
                    with work_lock, session.lock:
                        idle = (
                            pending_text is None
                            and not worker_busy
                            and not listening
                            and finishing_capture is None
                            and not local_work_busy
                        )
                        if kind == "studio-local-checklist-browse":
                            view = (
                                studio_local_checklist.browse(session, scope, selected_generation)
                                if idle
                                else None
                            )
                            response = {"type": kind, **base, "view": view}
                        elif kind == "studio-local-checklist-calendar-draft":
                            from .studio_calendar_entry import checklist_draft

                            view = (
                                checklist_draft(
                                    session, scope, selected_generation, value["id"], value["digest"]
                                )
                                if idle and external_execution
                                else None
                            )
                            response = {"type": kind, **base, "view": view}
                        elif kind == "studio-local-checklist-preview":
                            selected = (
                                studio_local_checklist.preview(
                                    session, scope, selected_generation, value["operation"], value["fields"]
                                )
                                if idle
                                else None
                            )
                            if selected is not None:
                                local_checklist_review = (request_id, selected[0])
                            response = {"type": kind, **base, "review": selected[1] if selected else None}
                        else:
                            result = {"status": "unavailable"}
                            if idle and prior is not None and request_id != prior[0]:
                                result = studio_local_checklist.confirm(
                                    session,
                                    prior[1],
                                    scope=scope,
                                    generation=selected_generation,
                                    token=value["token"],
                                    confirmed=value["confirmed"],
                                )
                            response = {"type": "studio-local-checklist-result", **base, "result": result}
                        send(response)
                elif (
                    kind
                    in {
                        "studio-reference-shelf-browse",
                        "studio-reference-shelf-get",
                        "studio-reference-shelf-preview",
                        "studio-reference-shelf-confirm",
                        "studio-reference-shelf-cancel",
                    }
                    and studio
                    and not session.crew_profile
                ):
                    # A new operation consumes any earlier offer. Reference
                    # content never becomes a transcript, message or model input.
                    prior, reference_shelf_review = reference_shelf_review, None
                    request_id, scope, shelf_generation = (
                        value.get("request"),
                        value.get("scope"),
                        value.get("generation"),
                    )
                    fields = {"type", "request", "scope", "generation"}
                    extra = {
                        "studio-reference-shelf-browse": {"query"},
                        "studio-reference-shelf-get": {"id", "digest"},
                        "studio-reference-shelf-preview": {"operation", "fields"},
                        "studio-reference-shelf-confirm": {"token", "confirmed"},
                        "studio-reference-shelf-cancel": set(),
                    }[kind]
                    if (
                        set(value) != fields | extra
                        or type(request_id) is not str
                        or not CAPTURE_ID.fullmatch(request_id)
                        or type(scope) is not int
                        or scope < 0
                        or type(shelf_generation) is not int
                        or shelf_generation < 0
                    ):
                        continue
                    if kind == "studio-reference-shelf-cancel":
                        continue
                    base = {"request": request_id, "scope": scope, "generation": shelf_generation}
                    with work_lock:
                        idle = (
                            pending_text is None
                            and not worker_busy
                            and not listening
                            and finishing_capture is None
                            and not local_work_busy
                        )
                        if kind == "studio-reference-shelf-browse":
                            view = (
                                studio_reference_shelf.browse(
                                    session, scope, shelf_generation, value["query"]
                                )
                                if idle
                                else None
                            )
                            response = {"type": kind, **base, "view": view}
                        elif kind == "studio-reference-shelf-get":
                            view = (
                                studio_reference_shelf.get(
                                    session, scope, shelf_generation, value["id"], value["digest"]
                                )
                                if idle
                                else None
                            )
                            response = {"type": kind, **base, "view": view}
                        elif kind == "studio-reference-shelf-preview":
                            selected = (
                                studio_reference_shelf.preview(
                                    session, scope, shelf_generation, value["operation"], value["fields"]
                                )
                                if idle
                                else None
                            )
                            if selected is not None:
                                reference_shelf_review = (request_id, selected[0])
                            response = {"type": kind, **base, "review": selected[1] if selected else None}
                        else:
                            result = {"status": "unavailable"}
                            if idle and prior is not None and request_id != prior[0]:
                                result = studio_reference_shelf.confirm(
                                    session,
                                    prior[1],
                                    scope=scope,
                                    generation=shelf_generation,
                                    token=value["token"],
                                    confirmed=value["confirmed"],
                                )
                            response = {"type": "studio-reference-shelf-result", **base, "result": result}
                    send(response)
                elif (
                    kind in {"studio-conversation-activity", "studio-recent-dialogue"}
                    and studio
                    and not session.crew_profile
                ):
                    request_id, scope, generation = (
                        value.get("request"),
                        value.get("scope"),
                        value.get("generation"),
                    )
                    if (
                        set(value) != {"type", "request", "scope", "generation"}
                        or type(request_id) is not str
                        or not re.fullmatch(r"[a-f0-9]{24}", request_id)
                        or type(scope) is not int
                        or scope < 0
                        or type(generation) is not int
                        or generation < 0
                    ):
                        continue
                    with work_lock:
                        page = (
                            (
                                studio_recent_dialogue
                                if kind == "studio-recent-dialogue"
                                else studio_conversation_activity
                            ).read(session, scope, generation)
                            if pending_text is None
                            and not listening
                            and finishing_capture is None
                            and not local_work_busy
                            else None
                        )
                    send(
                        {
                            "type": kind,
                            "request": request_id,
                            "scope": scope,
                            "generation": generation,
                            ("view" if kind == "studio-recent-dialogue" else "page"): page,
                        }
                    )
                elif kind == "studio-lead-queue" and studio:
                    retire_lead_review()
                    retire_lead_lifecycle()
                    retire_lead_followup()
                    request_id, scope, generation = (
                        value.get("request"),
                        value.get("scope"),
                        value.get("generation"),
                    )
                    if (
                        set(value) != {"type", "request", "scope", "generation"}
                        or type(request_id) is not str
                        or not re.fullmatch(r"[a-f0-9]{24}", request_id)
                        or type(scope) is not int
                        or scope < 0
                        or type(generation) is not int
                        or generation < 0
                    ):
                        continue
                    with work_lock:
                        page = (
                            studio_lead_queue.project(session, scope, generation)
                            if pending_text is None and not listening and finishing_capture is None
                            else None
                        )
                    send(
                        {
                            "type": kind,
                            "request": request_id,
                            "scope": scope,
                            "generation": generation,
                            "page": page,
                        }
                    )
                elif kind == "studio-read-targets" and studio:
                    request_id, scope, namespace, generation = (
                        value.get("request"),
                        value.get("scope"),
                        value.get("namespace"),
                        value.get("generation"),
                    )
                    if (
                        set(value) != {"type", "request", "scope", "namespace", "generation"}
                        or not isinstance(request_id, str)
                        or not re.fullmatch(r"[a-f0-9]{24}", request_id)
                        or type(scope) is not int
                        or scope < 0
                        or type(generation) is not int
                        or generation < 0
                        or type(namespace) is not str
                        or namespace not in studio_read_targets.SUPPORTED
                    ):
                        continue
                    with work_lock:
                        page = (
                            studio_read_targets.project(session, namespace, scope, generation)
                            if pending_text is None and not listening and finishing_capture is None
                            else None
                        )
                    send(
                        {
                            "type": kind,
                            "request": request_id,
                            "scope": scope,
                            "namespace": namespace,
                            "generation": generation,
                            "page": page,
                        }
                    )
                elif (
                    kind == "studio-read-connection-preview"
                    and studio
                    and not session.crew_profile
                    and not getattr(session, "owner_offline", False)
                ):
                    request_id, scope, namespace = (
                        value.get("request"),
                        value.get("scope"),
                        value.get("namespace"),
                    )
                    if (
                        set(value) != {"type", "request", "scope", "namespace"}
                        or not isinstance(request_id, str)
                        or not re.fullmatch(r"[a-f0-9]{24}", request_id)
                        or type(scope) is not int
                        or scope < 0
                    ):
                        continue
                    connection_review = studio_connections.prepare(session, namespace, scope)
                    send(
                        {
                            "type": "studio-read-connection-review",
                            "scope": scope,
                            "namespace": namespace
                            if isinstance(namespace, str) and len(namespace) <= 64
                            else None,
                            "request": request_id,
                            "proof": connection_review,
                        }
                    )
                elif kind == "studio-read-connection-cancel" and studio and set(value) == {"type"}:
                    connection_review = None
                elif (
                    kind == "studio-read-connection-confirm"
                    and studio
                    and not session.crew_profile
                    and not getattr(session, "owner_offline", False)
                ):
                    request_id, scope, namespace, digest = (
                        value.get("request"),
                        value.get("scope"),
                        value.get("namespace"),
                        value.get("digest"),
                    )
                    if (
                        set(value) != {"type", "request", "scope", "namespace", "digest"}
                        or not isinstance(request_id, str)
                        or not re.fullmatch(r"[a-f0-9]{24}", request_id)
                        or type(scope) is not int
                        or scope < 0
                        or not isinstance(namespace, str)
                        or len(namespace) > 64
                        or not isinstance(digest, str)
                        or not re.fullmatch(r"[a-f0-9]{64}", digest)
                    ):
                        continue
                    exact = connection_review
                    connection_review = None
                    result = "unavailable"
                    with work_lock:
                        if (
                            exact
                            and exact["scope"] == scope
                            and exact["namespace"] == namespace
                            and exact["digest"] == digest
                            and pending_text is None
                            and not listening
                            and finishing_capture is None
                        ):
                            result = studio_connections.confirm(session, namespace, scope, digest)
                    send(
                        {
                            "type": "studio-read-connection-result",
                            "scope": scope,
                            "namespace": namespace,
                            "request": request_id,
                            "status": result,
                        }
                    )
                elif kind == "studio-memory-list" and studio:
                    scope, offset, request_id = value.get("scope"), value.get("offset"), value.get("request")
                    if (
                        set(value) != {"type", "scope", "offset", "request"}
                        or type(scope) is not int
                        or scope < 0
                        or type(offset) is not int
                        or not 0 <= offset <= studio_memory.MAX_OFFSET
                        or not isinstance(request_id, str)
                        or not re.fullmatch(r"[a-f0-9]{24}", request_id)
                    ):
                        continue
                    page = studio_memory.read(session, scope, offset)
                    memory_scope = scope if page is not None else None
                    send(
                        {"type": kind, "scope": scope, "offset": offset, "request": request_id, "page": page}
                    )
                elif kind == "studio-company-fact-forget" and studio and not session.crew_profile:
                    prior_forget, private_forget_review = private_forget_review, None
                    request_id, scope, forget_generation, operation = value.get("request"), value.get("scope"), value.get("generation"), value.get("operation")
                    extras = {"preview": {"name", "digest"}, "confirm": {"token", "confirmed"}, "cancel": set()}
                    if (
                        type(operation) is not str or operation not in extras
                        or set(value) != {"type", "operation", "request", "scope", "generation"} | extras[operation]
                        or type(request_id) is not str or not CAPTURE_ID.fullmatch(request_id)
                        or type(scope) is not int or scope < 0 or type(forget_generation) is not int or forget_generation < 0
                    ):
                        continue
                    from .studio_company_forget import preview as preview_private_forget, confirm as confirm_private_forget

                    result = {"status": "unavailable"}
                    forgotten_private = False
                    with work_lock, session.lock:
                        if request_id not in private_forget_requests and len(private_forget_requests) < 256:
                            private_forget_requests.add(request_id)
                            if operation == "cancel":
                                result = {"status": "cancelled"}
                            elif pending_text is None and not worker_busy and not listening and finishing_capture is None and not local_work_busy:
                                if operation == "preview":
                                    private_forget_review, result = preview_private_forget(session, scope, forget_generation, value["name"], value["digest"])
                                else:
                                    result = confirm_private_forget(session, prior_forget, scope, forget_generation, value["token"], value["confirmed"])
                                    forgotten_private = result["status"] == "forgotten"
                    send({"type": "studio-company-fact-forget-result", "request": request_id, "scope": scope, "generation": forget_generation, "result": result})
                    if forgotten_private:
                        memory_scope = None
                        foreground_work = None
                        session.interrupt()
                        abandon()
                        echo_reply = None
                        publish_context_changed(session)
                elif kind == "studio-memory-mutate" and studio and not session.crew_profile:
                    request_id, scope = value.get("request"), value.get("scope")
                    if (
                        set(value)
                        != {
                            "type",
                            "scope",
                            "operation",
                            "name",
                            "content",
                            "digest",
                            "request",
                            "confirm_clear",
                        }
                        or not isinstance(request_id, str)
                        or not re.fullmatch(r"[a-f0-9]{24}", request_id)
                        or type(scope) is not int
                        or scope < 0
                    ):
                        continue
                    with work_lock:
                        memory_result: dict[str, Any] = {"status": "unavailable"}
                        if (
                            memory_scope == scope
                            and pending_text is None
                            and not listening
                            and finishing_capture is None
                        ):
                            memory_result = studio_memory.mutate(
                                session,
                                scope=scope,
                                operation=value["operation"],
                                name=value["name"],
                                content=value["content"],
                                expected_digest=value["digest"],
                                request=request_id,
                                confirm_clear=value["confirm_clear"],
                            )
                        changed_memory = memory_result["status"] in {"saved", "forgotten"}
                        if changed_memory:
                            memory_scope = None
                            foreground_work = None
                            if memory_result["status"] == "saved":
                                # Retire only conversational media. External work
                                # retains its actual dispatch/receipt state.
                                session.interrupt()
                    send(
                        {
                            "type": "studio-memory-result",
                            "scope": scope,
                            "request": request_id,
                            "status": memory_result["status"],
                            "new_scope": memory_result.get("scope"),
                        }
                    )
                    if changed_memory and memory_result["status"] == "saved":
                        abandon()
                        echo_reply = None
                        publish_context_changed(session)
                elif kind == "studio-reminder-list" and studio and session.local_reminders_enabled:
                    scope, offset = value.get("scope"), value.get("offset")
                    if (
                        set(value) != {"type", "scope", "offset"}
                        or type(scope) is not int
                        or scope < 0
                        or type(offset) is not int
                        or not 0 <= offset <= 10000
                    ):
                        continue
                    studio_reminders.tick(session)
                    send(
                        {
                            "type": kind,
                            "scope": scope,
                            "offset": offset,
                            "reminders": studio_reminders.read(session, scope, offset=offset),
                        }
                    )
                elif kind == "studio-tasks-draft-followup-retire" and studio and session.local_review_enabled:
                    retired_generation = value.get("generation")
                    if (
                        set(value) == {"type", "generation"}
                        and type(retired_generation) is int
                        and retired_generation >= 0
                    ):
                        with session.lock:
                            if retired_generation == session.generation:
                                session._tasks_draft_question = None
                                session._tasks_draft_answer = None
                                session._tasks_draft_preview = None
                                session._tasks_draft_retired_generation = retired_generation
                elif (
                    kind in {"studio-tasks-create-lists", "studio-todo-create-lists"}
                    and studio
                    and session.local_review_enabled
                ):
                    from . import studio_tasks_create, studio_todo_create

                    create_module = (
                        studio_todo_create if kind == "studio-todo-create-lists" else studio_tasks_create
                    )

                    request_id, scope, generation = (
                        value.get("request"),
                        value.get("scope"),
                        value.get("generation"),
                    )
                    if (
                        set(value) != {"type", "request", "scope", "generation"}
                        or type(request_id) is not str
                        or not re.fullmatch(r"[a-f0-9]{24}", request_id)
                        or type(scope) is not int
                        or scope < 0
                        or type(generation) is not int
                        or generation < 0
                    ):
                        continue
                    with work_lock, session.lock:
                        idle = (
                            pending_text is None
                            and not listening
                            and finishing_capture is None
                            and not local_work_busy
                        )
                        view = create_module.lists(session, scope, generation) if idle else None
                        send(
                            {
                                "type": kind,
                                "request": request_id,
                                "scope": scope,
                                "generation": generation,
                                "view": view,
                            }
                        )
                elif kind == "studio-calendar-entry-check" and studio and external_execution:
                    from . import studio_calendar_entry

                    request_id, scope, generation = (
                        value.get("request"),
                        value.get("scope"),
                        value.get("generation"),
                    )
                    if (
                        set(value)
                        != {
                            "type",
                            "request",
                            "scope",
                            "generation",
                            "start_date",
                            "start_clock",
                            "start_choice",
                            "end_date",
                            "end_clock",
                            "end_choice",
                        }
                        or type(request_id) is not str
                        or not re.fullmatch(r"[a-f0-9]{24}", request_id)
                        or type(scope) is not int
                        or scope < 0
                        or type(generation) is not int
                        or generation < 0
                    ):
                        continue
                    with work_lock, session.lock:
                        idle = (
                            pending_text is None
                            and not listening
                            and finishing_capture is None
                            and not local_work_busy
                        )
                        view = (
                            studio_calendar_entry.check(
                                session,
                                scope,
                                generation,
                                value["start_date"],
                                value["start_clock"],
                                value["start_choice"],
                                value["end_date"],
                                value["end_clock"],
                                value["end_choice"],
                            )
                            if idle
                            else None
                        )
                        send(
                            {
                                "type": kind,
                                "request": request_id,
                                "scope": scope,
                                "generation": generation,
                                "view": view,
                            }
                        )
                elif kind == "studio-reminder-time-check" and studio and session.local_reminders_enabled:
                    from . import studio_reminder_entry

                    request_id, scope, generation = (
                        value.get("request"),
                        value.get("scope"),
                        value.get("generation"),
                    )
                    if (
                        set(value) != {"type", "request", "scope", "generation", "date", "clock", "choice"}
                        or type(request_id) is not str
                        or not re.fullmatch(r"[a-f0-9]{24}", request_id)
                        or type(scope) is not int
                        or scope < 0
                        or type(generation) is not int
                        or generation < 0
                    ):
                        continue
                    with work_lock, session.lock:
                        idle = (
                            pending_text is None
                            and not listening
                            and finishing_capture is None
                            and not local_work_busy
                        )
                        view = (
                            studio_reminder_entry.check(
                                session, scope, generation, value["date"], value["clock"], value["choice"]
                            )
                            if idle
                            else None
                        )
                        send(
                            {
                                "type": kind,
                                "request": request_id,
                                "scope": scope,
                                "generation": generation,
                                "view": view,
                            }
                        )
                elif kind == "studio-reminder-snooze" and studio and session.local_reminders_enabled:
                    from . import studio_reminder_snooze

                    scope, action_id, digest = value.get("scope"), value.get("action_id"), value.get("digest")
                    revision, minutes = value.get("revision"), value.get("minutes")
                    if (
                        set(value) != {"type", "scope", "action_id", "digest", "revision", "minutes"}
                        or type(scope) is not int
                        or scope < 0
                        or not isinstance(action_id, str)
                        or not re.fullmatch(r"[a-f0-9]{32}", action_id)
                        or not isinstance(digest, str)
                        or not re.fullmatch(r"[a-f0-9]{64}", digest)
                        or type(revision) is not int
                        or not 0 <= revision < 2**31 - 1
                        or type(minutes) is not int
                        or minutes not in studio_reminder_snooze.MINUTES
                    ):
                        continue
                    result = studio_reminder_snooze.snooze(
                        session, scope, action_id, digest, revision, minutes
                    )
                    send(
                        {
                            "type": "studio-reminder-result",
                            "scope": scope,
                            "action_id": action_id,
                            "digest": digest,
                            "operation": "snooze",
                            "status": result,
                            "revision": revision,
                            "minutes": minutes,
                        }
                    )
                    poll_reminders(force=True)
                elif (
                    kind in {"studio-reminder-ack", "studio-reminder-cancel"}
                    and studio
                    and session.local_reminders_enabled
                ):
                    scope, action_id, digest = value.get("scope"), value.get("action_id"), value.get("digest")
                    if (
                        set(value) != {"type", "scope", "action_id", "digest"}
                        or type(scope) is not int
                        or scope < 0
                        or not isinstance(action_id, str)
                        or not re.fullmatch(r"[a-f0-9]{32}", action_id)
                        or not isinstance(digest, str)
                        or not re.fullmatch(r"[a-f0-9]{64}", digest)
                    ):
                        continue
                    operation = "ack" if kind == "studio-reminder-ack" else "cancel"
                    settle = studio_reminders.acknowledge if operation == "ack" else studio_reminders.cancel
                    result = settle(session, scope, action_id, digest)
                    send(
                        {
                            "type": "studio-reminder-result",
                            "scope": scope,
                            "action_id": action_id,
                            "digest": digest,
                            "operation": operation,
                            "status": result,
                        }
                    )
                    poll_reminders(force=True)
                elif kind == "studio-action-detail" and studio and session.local_review_enabled:
                    from . import studio_activity

                    action_id, scope, detail_request = (
                        value.get("action_id"),
                        value.get("scope"),
                        value.get("request"),
                    )
                    legacy_detail = set(value) == {"type", "action_id", "scope"}
                    current_detail = (
                        set(value) == {"type", "action_id", "scope", "request"}
                        and type(detail_request) is str
                        and bool(re.fullmatch(r"[a-f0-9]{24}", detail_request))
                    )
                    if (
                        not (legacy_detail or current_detail)
                        or type(action_id) is not str
                        or not re.fullmatch(r"[a-f0-9]{32}", action_id)
                        or type(scope) is not int
                        or scope < 0
                    ):
                        continue
                    detail = None
                    tasks_recovery_offer = None
                    reschedule_selected = None
                    completion_selected = None
                    from . import studio_tasks_reschedule as correction, studio_tasks_completion as completion

                    if completion_broker is None and completion.service(self.pilot) is not None:
                        completion_broker = completion.Broker(session)
                    if completion_broker is not None:
                        completion_broker.clear()
                        if completion_claim is not None and completion_claim[1] == "preview":
                            completion_claim = None

                    if reschedule_broker is None and correction.service(self.pilot) is not None:
                        reschedule_broker = correction.Broker(session)
                    if reschedule_broker is not None:
                        reschedule_broker.clear()
                        if reschedule_claim is not None and reschedule_claim[1] == "preview":
                            reschedule_claim = None
                    try:
                        if scope == session.context_generation():
                            studio_activity.recover(self.pilot, self.account_id, action_id=action_id)
                            detail = (
                                correction.detail(session, action_id, scope)
                                if reschedule_broker is not None
                                else None
                            )
                            if detail is None:
                                detail = studio_activity.detail(session, action_id, scope)
                            if completion_broker is not None:
                                completion_detail = completion.detail(session, action_id, scope)
                                if completion_detail is not None:
                                    if detail and completion_detail.get("operation") == "tasks.task.create":
                                        if "tasks_completion" in completion_detail:
                                            detail["tasks_completion"] = completion_detail["tasks_completion"]
                                    else:
                                        detail = completion_detail
                            if (
                                current_detail
                                and detail
                                and detail.get("operation") == "calendar.availability"
                                and detail.get("state") == "verified"
                                and external_execution
                            ):
                                from .studio_calendar_offer import offer_preview

                                with work_lock, session.lock:
                                    generation = session.generation
                                    idle = not (
                                        pending_text is not None
                                        or listening
                                        or finishing_capture is not None
                                        or local_work_busy
                                        or worker_busy
                                        or session.busy
                                    )
                                    if idle:
                                        offer = offer_preview(session, scope, generation, action_id)
                                        if offer is not None:
                                            detail["calendar_offer"] = offer | {"generation": generation}
                            if (
                                current_detail
                                and detail
                                and detail.get("operation") == "gmail.read"
                                and detail.get("state") == "verified"
                                and external_execution
                            ):
                                from .studio_gmail_reply import reply_preview

                                with work_lock, session.lock:
                                    generation = session.generation
                                    if not (
                                        pending_text is not None
                                        or listening
                                        or finishing_capture is not None
                                        or local_work_busy
                                        or worker_busy
                                        or session.busy
                                    ):
                                        reply = reply_preview(session, scope, generation, action_id)
                                        if reply is not None:
                                            detail["gmail_reply_source"] = reply | {"generation": generation}
                            if (
                                current_detail
                                and detail
                                and detail.get("operation") == "calendar.list"
                                and detail.get("state") == "verified"
                                and external_execution
                            ):
                                from .studio_calendar_reschedule import preview

                                with work_lock, session.lock:
                                    generation = session.generation
                                    if not (
                                        pending_text is not None
                                        or listening
                                        or finishing_capture is not None
                                        or local_work_busy
                                        or worker_busy
                                        or session.busy
                                    ):
                                        view = preview(session, scope, generation, action_id)
                                        if view is not None:
                                            detail["calendar_reschedule"] = view | {"generation": generation}
                                        from .studio_calendar_reminder import preview as reminder_preview

                                        reminder_view = reminder_preview(session, scope, generation, action_id)
                                        if reminder_view is not None:
                                            detail["calendar_reminder"] = reminder_view | {"generation": generation}
                                        from .studio_calendar_task import preview as task_preview
                                        task_view = task_preview(session,scope,generation,action_id)
                                        if task_view is not None:
                                            detail["calendar_task"] = task_view | {"generation":generation}
                                        from .studio_calendar_cancel import preview as cancel_preview

                                        cancel_view=cancel_preview(session,scope,generation,action_id)
                                        if cancel_view is not None:
                                            detail["calendar_cancel"]=cancel_view | {"generation":generation}
                            if current_detail and detail and detail.get("operation") == "tasks.tasks.list" and detail.get("state") == "verified" and external_execution:
                                from .studio_task_calendar import preview as schedule_task_preview
                                from .studio_task_reminder import preview as task_reminder_preview
                                with work_lock,session.lock:
                                    generation=session.generation
                                    if not (pending_text is not None or listening or finishing_capture is not None or local_work_busy or worker_busy or session.busy):
                                        view=schedule_task_preview(session,scope,generation,action_id)
                                        if view is not None:
                                            detail["task_calendar"]=view|{"generation":generation}
                                        reminder_view=task_reminder_preview(session,scope,generation,action_id)
                                        if reminder_view is not None:
                                            detail["task_reminder"]=reminder_view|{"generation":generation}
                            if current_detail and detail and reschedule_broker is not None:
                                with work_lock, session.lock:
                                    correction_idle = not (
                                        pending_text is not None
                                        or listening
                                        or finishing_capture is not None
                                        or local_work_busy
                                        or worker_busy
                                        or session.busy
                                    )
                                    generation = session.generation
                                    if (
                                        correction_idle
                                        and detail.get("tasks_date_correction", {}).get("mode") == "correct"
                                    ):
                                        detail["tasks_date_correction"] = {
                                            "mode": "correct",
                                            "generation": generation,
                                        }
                                        reschedule_selected = (
                                            action_id,
                                            detail["digest"],
                                            scope,
                                            generation,
                                            "correct",
                                        )
                                    elif (
                                        correction_idle
                                        and detail.get("operation") == "tasks.task.reschedule"
                                        and detail.get("state") == "uncertain"
                                    ):
                                        token = reschedule_broker.recovery_offer(
                                            action_id,
                                            detail["digest"],
                                            scope,
                                            generation,
                                            lambda: connection.state is State.OPEN and not handler_done,
                                        )
                                        if token is not None:
                                            detail["tasks_date_correction"] = {
                                                "mode": "reconcile",
                                                "generation": generation,
                                                "token": token,
                                            }
                                            reschedule_selected = (
                                                action_id,
                                                detail["digest"],
                                                scope,
                                                generation,
                                                "reconcile",
                                            )
                                    else:
                                        detail.pop("tasks_date_correction", None)
                            if current_detail and detail and completion_broker is not None:
                                with work_lock, session.lock:
                                    completion_idle = not (
                                        pending_text is not None
                                        or listening
                                        or finishing_capture is not None
                                        or local_work_busy
                                        or worker_busy
                                        or session.busy
                                    )
                                    generation = session.generation
                                    if (
                                        completion_idle
                                        and detail.get("tasks_completion", {}).get("mode") == "complete"
                                    ):
                                        detail["tasks_completion"] = {
                                            "mode": "complete",
                                            "generation": generation,
                                        }
                                        completion_selected = (
                                            action_id,
                                            detail["digest"],
                                            scope,
                                            generation,
                                            "complete",
                                        )
                                    elif (
                                        completion_idle
                                        and detail.get("operation") == "tasks.task.complete"
                                        and detail.get("state") == "uncertain"
                                    ):
                                        token = completion_broker.recovery_offer(
                                            action_id,
                                            detail["digest"],
                                            scope,
                                            generation,
                                            lambda: connection.state is State.OPEN and not handler_done,
                                        )
                                        if token is not None:
                                            detail["tasks_completion"] = {
                                                "mode": "reconcile",
                                                "generation": generation,
                                                "token": token,
                                            }
                                            completion_selected = (
                                                action_id,
                                                detail["digest"],
                                                scope,
                                                generation,
                                                "reconcile",
                                            )
                                    else:
                                        detail.pop("tasks_completion", None)
                            if (
                                current_detail
                                and detail
                                and detail.get("operation")
                                in {"tasks.task.create", "microsoft.todo.task.create"}
                                and detail.get("state") == "uncertain"
                            ):
                                from . import tasks_create_recovery, todo_create_recovery

                                recovery_module = (
                                    todo_create_recovery
                                    if detail["operation"] == "microsoft.todo.task.create"
                                    else tasks_create_recovery
                                )

                                with work_lock, session.lock:
                                    generation = session.generation
                                    idle = not (
                                        pending_text is not None
                                        or listening
                                        or finishing_capture is not None
                                        or local_work_busy
                                        or worker_busy
                                        or session.busy
                                    )
                                    if idle and recovery_module.eligible(
                                        session, self.pilot.store.task(action_id), scope, generation
                                    ):
                                        token = secrets.token_hex(16)
                                        tasks_recovery_offer = (
                                            action_id,
                                            detail["digest"],
                                            scope,
                                            generation,
                                            token,
                                            time.monotonic() + 60,
                                            detail["operation"],
                                        )
                                        detail["tasks_create_recovery"] = {
                                            "token": token,
                                            "generation": generation,
                                        }
                    except (sqlite3.Error, ProviderError, OSError):
                        pass
                    send(
                        {
                            "type": "studio-action-detail",
                            "action_id": action_id,
                            "scope": scope,
                            "detail": detail,
                            **({"request": detail_request} if current_detail else {}),
                        }
                    )
                elif (
                    kind
                    in {
                        "studio-tasks-date-correction-preview",
                        "studio-tasks-date-correction-confirm",
                        "studio-tasks-date-correction-cancel",
                        "studio-tasks-date-correction-reconcile",
                    }
                    and studio
                    and session.local_review_enabled
                ):
                    from . import studio_tasks_reschedule as correction

                    operation = kind.removeprefix("studio-tasks-date-correction-")
                    base = {"type", "request", "scope", "generation", "action_id", "digest"}
                    extra = {
                        "preview": {"new_due_date"},
                        "confirm": {"token", "review_digest", "new_due_date", "confirmed"},
                        "cancel": {"token", "review_digest"},
                        "reconcile": {"token"},
                    }[operation]
                    request, scope, generation, action_id, digest = (
                        value.get(key) for key in ("request", "scope", "generation", "action_id", "digest")
                    )
                    token, review_digest, due = (
                        value.get(key) for key in ("token", "review_digest", "new_due_date")
                    )
                    if (
                        set(value) != base | extra
                        or type(request) is not str
                        or not re.fullmatch(r"[a-f0-9]{24}", request)
                        or type(action_id) is not str
                        or not re.fullmatch(r"[a-f0-9]{32}", action_id)
                        or type(digest) is not str
                        or not re.fullmatch(r"[a-f0-9]{64}", digest)
                        or type(scope) is not int
                        or scope < 0
                        or type(generation) is not int
                        or generation < 0
                        or (
                            operation in {"preview", "confirm"}
                            and (type(due) is not str or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", due))
                        )
                        or (
                            operation in {"confirm", "reconcile"}
                            and (type(token) is not str or not re.fullmatch(r"[a-f0-9]{32}", token))
                        )
                        or (
                            operation == "confirm"
                            and (
                                value.get("confirmed") is not True
                                or type(review_digest) is not str
                                or not re.fullmatch(r"[a-f0-9]{64}", review_digest)
                            )
                        )
                        or (
                            operation == "cancel"
                            and not (
                                (token is None and review_digest is None)
                                or (
                                    type(token) is str
                                    and re.fullmatch(r"[a-f0-9]{32}", token)
                                    and type(review_digest) is str
                                    and re.fullmatch(r"[a-f0-9]{64}", review_digest)
                                )
                            )
                        )
                    ):
                        continue
                    expected = (
                        action_id,
                        digest,
                        scope,
                        generation,
                        "reconcile" if operation == "reconcile" else "correct",
                    )
                    if operation == "cancel":
                        with work_lock:
                            if reschedule_selected == expected and reschedule_broker is not None:
                                reschedule_broker.cancel(
                                    action_id, digest, token, review_digest, scope, generation
                                )
                                if reschedule_claim is not None and reschedule_claim[1] == "preview":
                                    reschedule_claim = None
                        continue
                    fields = {
                        "type": "studio-tasks-date-correction-preview-result"
                        if operation == "preview"
                        else "studio-tasks-date-correction-result",
                        "request": request,
                        "scope": scope,
                        "generation": generation,
                        "action_id": action_id,
                        "digest": digest,
                    }
                    with work_lock, session.lock:
                        valid = bool(
                            reschedule_broker is not None
                            and correction.service(self.pilot) is not None
                            and reschedule_selected == expected
                            and scope == session.context_generation()
                            and generation == session.generation
                        )
                        idle = not (
                            pending_text is not None
                            or listening
                            or finishing_capture is not None
                            or local_work_busy
                            or worker_busy
                            or session.busy
                        )
                        if valid and idle:
                            claim = (object(), operation)
                            reschedule_claim = claim
                            local_work_busy = True
                    if not valid or not idle:
                        send(
                            fields
                            | {"status": "unavailable"}
                            | ({"review": None} if operation == "preview" else {})
                        )
                        continue

                    def run_correction(
                        selected_operation=operation,
                        selected_scope=scope,
                        selected_generation=generation,
                        selected_action=action_id,
                        selected_digest=digest,
                        selected_due=due,
                        selected_token=token,
                        selected_review_digest=review_digest,
                        response=fields,
                        selected_claim=claim,
                        selected_key=expected,
                    ):
                        nonlocal local_work_busy, reschedule_claim, reschedule_selected
                        deadline = time.monotonic() + 45

                        def work_current():
                            return (
                                reschedule_claim is selected_claim
                                and not handler_done
                                and connection.state is State.OPEN
                                and time.monotonic() < deadline
                                and session.context_generation() == selected_scope
                                and session._valid()
                            )

                        def current():
                            return (
                                work_current()
                                and session.generation == selected_generation
                                and (selected_operation != "preview" or reschedule_selected == selected_key)
                            )

                        try:
                            if selected_operation == "preview":
                                review = reschedule_broker.preview(
                                    selected_action,
                                    selected_digest,
                                    selected_due,
                                    selected_scope,
                                    selected_generation,
                                    current,
                                )
                                result = (
                                    {"status": "review", "review": review}
                                    if review
                                    else {"status": "unavailable", "review": None}
                                )
                            elif selected_operation == "confirm":
                                status, correction_id = reschedule_broker.confirm(
                                    selected_action,
                                    selected_digest,
                                    selected_token,
                                    selected_review_digest,
                                    selected_due,
                                    selected_scope,
                                    selected_generation,
                                    True,
                                    current,
                                    work_authorized=work_current,
                                )
                                result = {
                                    "status": status,
                                    **({"correction_id": correction_id} if correction_id else {}),
                                }
                            else:
                                status, correction_id = reschedule_broker.reconcile(
                                    selected_action,
                                    selected_digest,
                                    selected_token,
                                    selected_scope,
                                    selected_generation,
                                    current,
                                    work_authorized=work_current,
                                )
                                result = {
                                    "status": status,
                                    **({"correction_id": correction_id} if correction_id else {}),
                                }
                            if current():
                                send(response | result)
                        except Exception:
                            with suppress(ConnectionClosed, sqlite3.Error, ProviderError, OSError):
                                if current():
                                    send(
                                        response
                                        | {"status": "unavailable"}
                                        | ({"review": None} if selected_operation == "preview" else {})
                                    )
                        finally:
                            with work_lock:
                                if reschedule_claim is selected_claim:
                                    reschedule_claim = None
                                    if selected_operation != "preview":
                                        reschedule_selected = None
                                local_work_busy = False
                                if (
                                    handler_done
                                    and not worker_busy
                                    and (recognizer is None or recognizer.done.is_set())
                                ):
                                    self.idle.set()

                    self.local_review_worker = threading.Thread(
                        target=run_correction, name="vance-studio-tasks-date-correction", daemon=False
                    )
                    self.local_review_worker.start()
                elif (
                    kind
                    in {
                        "studio-tasks-completion-preview",
                        "studio-tasks-completion-confirm",
                        "studio-tasks-completion-cancel",
                        "studio-tasks-completion-reconcile",
                    }
                    and studio
                    and session.local_review_enabled
                ):
                    from . import studio_tasks_completion as completion

                    operation = kind.removeprefix("studio-tasks-completion-")
                    base = {"type", "request", "scope", "generation", "action_id", "digest"}
                    extra = {
                        "preview": set(),
                        "confirm": {"token", "review_digest", "confirmed"},
                        "cancel": {"token", "review_digest"},
                        "reconcile": {"token"},
                    }[operation]
                    request, scope, generation, action_id, digest = (
                        value.get(key) for key in ("request", "scope", "generation", "action_id", "digest")
                    )
                    token, review_digest = (value.get(key) for key in ("token", "review_digest"))
                    if (
                        set(value) != base | extra
                        or type(request) is not str
                        or not re.fullmatch(r"[a-f0-9]{24}", request)
                        or type(action_id) is not str
                        or not re.fullmatch(r"[a-f0-9]{32}", action_id)
                        or type(digest) is not str
                        or not re.fullmatch(r"[a-f0-9]{64}", digest)
                        or type(scope) is not int
                        or scope < 0
                        or type(generation) is not int
                        or generation < 0
                        or (
                            operation in {"confirm", "reconcile"}
                            and (type(token) is not str or not re.fullmatch(r"[a-f0-9]{32}", token))
                        )
                        or (
                            operation == "confirm"
                            and (
                                value.get("confirmed") is not True
                                or type(review_digest) is not str
                                or not re.fullmatch(r"[a-f0-9]{64}", review_digest)
                            )
                        )
                        or (
                            operation == "cancel"
                            and not (
                                (token is None and review_digest is None)
                                or (
                                    type(token) is str
                                    and re.fullmatch(r"[a-f0-9]{32}", token)
                                    and type(review_digest) is str
                                    and re.fullmatch(r"[a-f0-9]{64}", review_digest)
                                )
                            )
                        )
                    ):
                        continue
                    expected = (
                        action_id,
                        digest,
                        scope,
                        generation,
                        "reconcile" if operation == "reconcile" else "complete",
                    )
                    if operation == "cancel":
                        with work_lock:
                            if completion_selected == expected and completion_broker is not None:
                                completion_broker.cancel(
                                    action_id, digest, token, review_digest, scope, generation
                                )
                                if completion_claim is not None and completion_claim[1] == "preview":
                                    completion_claim = None
                        continue
                    fields = {
                        "type": "studio-tasks-completion-preview-result"
                        if operation == "preview"
                        else "studio-tasks-completion-result",
                        "request": request,
                        "scope": scope,
                        "generation": generation,
                        "action_id": action_id,
                        "digest": digest,
                    }
                    with work_lock, session.lock:
                        valid = bool(
                            completion_broker is not None
                            and completion.service(self.pilot) is not None
                            and completion_selected == expected
                            and scope == session.context_generation()
                            and generation == session.generation
                        )
                        idle = not (
                            pending_text is not None
                            or listening
                            or finishing_capture is not None
                            or local_work_busy
                            or worker_busy
                            or session.busy
                        )
                        if valid and idle:
                            claim = (object(), operation)
                            completion_claim = claim
                            local_work_busy = True
                    if not valid or not idle:
                        send(
                            fields
                            | {"status": "unavailable"}
                            | ({"review": None} if operation == "preview" else {})
                        )
                        continue

                    def run_completion(
                        selected_operation=operation,
                        selected_scope=scope,
                        selected_generation=generation,
                        selected_action=action_id,
                        selected_digest=digest,
                        selected_token=token,
                        selected_review_digest=review_digest,
                        response=fields,
                        selected_claim=claim,
                        selected_key=expected,
                    ):
                        nonlocal local_work_busy, completion_claim, completion_selected
                        deadline = time.monotonic() + 45

                        def work_current():
                            return (
                                completion_claim is selected_claim
                                and not handler_done
                                and connection.state is State.OPEN
                                and time.monotonic() < deadline
                                and session.context_generation() == selected_scope
                                and session._valid()
                            )

                        def current():
                            return (
                                work_current()
                                and session.generation == selected_generation
                                and (selected_operation != "preview" or completion_selected == selected_key)
                            )

                        try:
                            if selected_operation == "preview":
                                status, review = completion_broker.preview(
                                    selected_action,
                                    selected_digest,
                                    selected_scope,
                                    selected_generation,
                                    current,
                                )
                                result = {"status": status, "review": review}
                            elif selected_operation == "confirm":
                                status, completion_id = completion_broker.confirm(
                                    selected_action,
                                    selected_digest,
                                    selected_token,
                                    selected_review_digest,
                                    selected_scope,
                                    selected_generation,
                                    True,
                                    current,
                                    work_authorized=work_current,
                                )
                                result = {
                                    "status": status,
                                    **({"completion_id": completion_id} if completion_id else {}),
                                }
                            else:
                                status, completion_id = completion_broker.reconcile(
                                    selected_action,
                                    selected_digest,
                                    selected_token,
                                    selected_scope,
                                    selected_generation,
                                    current,
                                    work_authorized=work_current,
                                )
                                result = {
                                    "status": status,
                                    **({"completion_id": completion_id} if completion_id else {}),
                                }
                            if current():
                                send(response | result)
                        except Exception:
                            with suppress(ConnectionClosed, sqlite3.Error, ProviderError, OSError):
                                if current():
                                    send(
                                        response
                                        | {"status": "unavailable"}
                                        | ({"review": None} if selected_operation == "preview" else {})
                                    )
                        finally:
                            with work_lock:
                                if completion_claim is selected_claim:
                                    completion_claim = None
                                    if selected_operation != "preview":
                                        completion_selected = None
                                local_work_busy = False
                                if (
                                    handler_done
                                    and not worker_busy
                                    and (recognizer is None or recognizer.done.is_set())
                                ):
                                    self.idle.set()

                    self.local_review_worker = threading.Thread(
                        target=run_completion, name="vance-studio-tasks-completion", daemon=False
                    )
                    self.local_review_worker.start()
                elif (
                    kind in {"studio-tasks-create-reconcile", "studio-tasks-create-reconcile-retire"}
                    and studio
                    and session.local_review_enabled
                ):
                    from . import tasks_create_recovery, todo_create_recovery

                    action_id, digest, scope, generation, token = (
                        value.get(k) for k in ("action_id", "digest", "scope", "generation", "token")
                    )
                    if (
                        set(value) != {"type", "action_id", "digest", "scope", "generation", "token"}
                        or type(action_id) is not str
                        or not re.fullmatch(r"[a-f0-9]{32}", action_id)
                        or type(digest) is not str
                        or not re.fullmatch(r"[a-f0-9]{64}", digest)
                        or type(token) is not str
                        or not re.fullmatch(r"[a-f0-9]{32}", token)
                        or type(scope) is not int
                        or scope < 0
                        or type(generation) is not int
                        or generation < 0
                    ):
                        continue
                    recovery_identity = (action_id, digest, scope, generation, token)
                    if kind == "studio-tasks-create-reconcile-retire":
                        with work_lock:
                            if tasks_recovery_offer and tasks_recovery_offer[:5] == recovery_identity:
                                tasks_recovery_offer = None
                            if tasks_recovery_claim and tasks_recovery_claim[1:] == recovery_identity:
                                tasks_recovery_claim = None
                        continue
                    offer = tasks_recovery_offer
                    tasks_recovery_offer = None  # Every well-formed attempt retires the prior one-use offer.
                    fields = {
                        "type": "studio-tasks-create-reconcile-result",
                        "action_id": action_id,
                        "digest": digest,
                        "scope": scope,
                        "generation": generation,
                        "token": token,
                    }
                    with work_lock, session.lock:
                        idle = not (
                            pending_text is not None
                            or listening
                            or finishing_capture is not None
                            or local_work_busy
                            or worker_busy
                            or session.busy
                        )
                        valid = bool(
                            offer
                            and offer[:5] == (action_id, digest, scope, generation, token)
                            and time.monotonic() < offer[5]
                            and generation == session.generation
                            and scope == session.context_generation()
                        )
                        if valid and idle:
                            tasks_recovery_claim = (object(), *recovery_identity)
                            claim = tasks_recovery_claim
                            local_work_busy = True
                    if not valid or not idle:
                        send(fields | {"status": "busy" if valid else "unavailable"})
                        continue

                    recovery_module = (
                        todo_create_recovery
                        if offer[6] == "microsoft.todo.task.create"
                        else tasks_create_recovery
                    )

                    def run_tasks_recovery(
                        selected_module=recovery_module,
                        action=action_id,
                        expected=digest,
                        selected_scope=scope,
                        selected_generation=generation,
                        response_fields=fields,
                        selected_claim=claim,
                    ):
                        nonlocal local_work_busy, tasks_recovery_claim
                        deadline = time.monotonic() + 45

                        def current_recovery():
                            return (
                                tasks_recovery_claim is selected_claim
                                and not handler_done
                                and connection.state is State.OPEN
                                and time.monotonic() < deadline
                                and session.generation == selected_generation
                                and session.context_generation() == selected_scope
                                and session._valid()
                            )

                        try:
                            status = selected_module.reconcile(
                                session,
                                action,
                                expected,
                                selected_scope,
                                selected_generation,
                                authorized=current_recovery,
                            )
                            if current_recovery():
                                safe_status = (
                                    status
                                    if status
                                    in {"verified", "uncertain", "unavailable", "busy", "already-verified"}
                                    else "unavailable"
                                )
                                send(response_fields | {"status": safe_status})
                        except Exception:
                            # This worker uses a protected provider ID. Never
                            # emit exception text or partial provider payload.
                            with suppress(ConnectionClosed, sqlite3.Error, ProviderError, OSError):
                                if current_recovery():
                                    send(response_fields | {"status": "unavailable"})
                        finally:
                            with work_lock:
                                if tasks_recovery_claim is selected_claim:
                                    tasks_recovery_claim = None
                                local_work_busy = False
                                if (
                                    handler_done
                                    and not worker_busy
                                    and (recognizer is None or recognizer.done.is_set())
                                ):
                                    self.idle.set()

                    self.local_review_worker = threading.Thread(
                        target=run_tasks_recovery, name="vance-local-task-reconciliation", daemon=False
                    )
                    self.local_review_worker.start()
                elif (
                    kind == "gmail-read-displayed"
                    and set(value)
                    == {
                        "type",
                        "action_id",
                        "digest",
                        "source_digest",
                        "receipt_digest",
                        "generation",
                        "scope",
                    }
                    and session.local_review_enabled
                    and studio
                    and external_execution
                ):
                    from .gmail_reply_conversation import acknowledge_display

                    acknowledge_display(
                        session,
                        action_id=value["action_id"],
                        digest=value["digest"],
                        source_digest=value["source_digest"],
                        receipt_digest=value["receipt_digest"],
                        generation=value["generation"],
                        scope=value["scope"],
                    )
                elif (
                    kind
                    in {
                        "local-review-prepare",
                        "local-review-approve",
                        "local-review-cancel",
                        "local-review-status",
                    }
                    and session.local_review_enabled
                ):
                    from . import local_review

                    action_id = value.get("action_id")
                    digest = value.get("digest")
                    if not isinstance(action_id, str) or not re.fullmatch(r"[a-f0-9]{32}", action_id):
                        continue
                    if kind == "local-review-prepare" and set(value) == {"type", "action_id"}:
                        review = local_review.prepare(session, action_id)
                        send(
                            {
                                "type": "local-review",
                                "action_id": action_id,
                                "review": review,
                                "generation": session.generation,
                            }
                        )
                        continue
                    if (
                        kind == "local-review-prepare"
                        or set(value) != {"type", "action_id", "digest"}
                        or not isinstance(digest, str)
                        or not re.fullmatch(r"[a-f0-9]{64}", digest)
                    ):
                        continue

                    def result_message(status, *, action=action_id, expected_digest=digest):
                        activity = local_review.status(session, action)
                        if activity is not None and activity.get("digest") != expected_digest:
                            activity = None
                        return {
                            "type": "local-review-result",
                            "action_id": action,
                            "status": status,
                            "activity": activity,
                        }

                    if kind == "local-review-status":
                        # Journal metadata only; no new provider request.
                        activity = local_review.status(session, action_id)
                        send(
                            {
                                "type": "local-review-result",
                                "action_id": action_id,
                                "status": activity["state"]
                                if activity and activity.get("digest") == digest
                                else "unavailable",
                                "activity": activity
                                if activity and activity.get("digest") == digest
                                else None,
                            }
                        )
                    elif kind == "local-review-cancel":
                        cancelled = local_review.cancel(session, action_id, digest)
                        send(result_message("cancelled" if cancelled else "unavailable"))
                    else:
                        with work_lock:
                            busy = local_work_busy
                        if busy:
                            send(result_message("busy"))
                            continue
                        approval = local_review.approve(session, action_id, digest)
                        if approval != "approved":
                            send(result_message(approval))
                            continue
                        from .read_providers import BY_OPERATION
                        from .transient_read import capture

                        retire_transient()
                        task = self.pilot.store.task(action_id)
                        spec = BY_OPERATION.get(task["args"].get("name")) if task else None
                        ephemeral = None
                        if spec is not None and getattr(spec, "metadata_retention", None) == "transient-only":
                            ephemeral = capture(session, action_id, spec.namespace, spec.provider)
                            if ephemeral is None:
                                # A local transient result cannot fall back to
                                # durable work. Retire only the still-exact
                                # waiting review; never mutate a lost scope.
                                with session.lock:
                                    with session.store.read_db() as db:
                                        current = local_review._row(session, db, action_id, require_turn=True)
                                    exact_waiting = bool(
                                        current is not None
                                        and current["state"] == "waiting"
                                        and current["action_digest"] == digest
                                    )
                                    if exact_waiting:
                                        local_review.cancel(session, action_id, digest)
                                    activity = (
                                        local_review.status(session, action_id) if exact_waiting else None
                                    )
                                send(
                                    {
                                        "type": "local-review-result",
                                        "action_id": action_id,
                                        "status": "temporary-view-unavailable",
                                        "activity": activity,
                                    }
                                )
                                continue
                        active_transient = ephemeral
                        # Local approval is durable before any provider call.
                        # Only the exact locally-approved action is claimed.
                        with work_lock:
                            local_work_busy = True

                        def execute_local_review(action=action_id, result=result_message, slot=ephemeral):
                            nonlocal local_work_busy, active_transient, transient_displayed
                            try:
                                if slot is None:
                                    local_review.run_approved(self.pilot, self.account_id, action)
                                else:
                                    local_review.run_approved(
                                        self.pilot, self.account_id, action, transient=slot
                                    )
                                if connection.state is State.OPEN and session._valid():
                                    outcome = local_review.status(session, action)
                                    send(
                                        {
                                            "type": "local-review-result",
                                            "action_id": action,
                                            "status": outcome["state"] if outcome else "unavailable",
                                            "activity": outcome,
                                        }
                                    )
                                    if slot is not None:
                                        # Send once to the same active local browser.
                                        # Generic status is distinct and cannot recover this view.
                                        with session.lock:
                                            frame = slot.consume()
                                            if (
                                                frame is not None
                                                and active_transient is slot
                                                and connection.state is State.OPEN
                                                and slot.presentation_current()
                                            ):
                                                send(frame)
                                                if active_transient is slot:
                                                    transient_displayed = slot
                                            frame = None
                            except ConnectionClosed:
                                pass
                            except Exception:
                                with suppress(ConnectionClosed):
                                    if session._valid():
                                        send(result("worker-error", action=action))
                            finally:
                                if slot is not None and transient_displayed is not slot:
                                    slot.close()
                                    if active_transient is slot:
                                        active_transient = None
                                with work_lock:
                                    local_work_busy = False
                                    if (
                                        handler_done
                                        and not worker_busy
                                        and (recognizer is None or recognizer.done.is_set())
                                    ):
                                        self.idle.set()

                        self.local_review_worker = threading.Thread(
                            target=execute_local_review, name="vance-local-approved-work", daemon=False
                        )
                        try:
                            send(result_message("approved"))
                        finally:
                            self.local_review_worker.start()
                elif kind == "priority-mute" and session.crew_profile and set(value) == {"type", "request"}:
                    request_id = value["request"]
                    if type(request_id) is not str or not CAPTURE_ID.fullmatch(request_id):
                        raise ValueError("local-voice-request-id")
                    if request_id in captures:
                        continue
                    if len(captures) >= 256:
                        raise ValueError("local-voice-request-limit")
                    if not session._valid():
                        break
                    captures.add(request_id)
                    try:
                        publish_request(signal_path)
                    except OSError:
                        send(
                            {
                                "type": "error",
                                "request": request_id,
                                "code": "crew-priority-signal-unavailable",
                            }
                        )
                    else:
                        observe_priority(signal_path)
                elif kind == "studio-home-reconnect" and studio:
                    request_id, scope, reconnect_generation = value.get("request"), value.get("scope"), value.get("generation")
                    if set(value)!={"type","request","scope","generation","id","version"} or type(request_id) is not str or not CAPTURE_ID.fullmatch(request_id) or type(scope) is not int or scope<0 or type(reconnect_generation) is not int or reconnect_generation<0:
                        continue
                    from .studio_home_reconnect import inspect as reconnect_inspect

                    result={"status":"unavailable"}
                    with work_lock, session.lock:
                        if request_id not in home_reconnect_requests and len(home_reconnect_requests)<256:
                            home_reconnect_requests.add(request_id)
                            if pending_text is None and not worker_busy and not listening and finishing_capture is None and not local_work_busy:
                                priority=cleared_priority if session.crew_profile else None
                                result=reconnect_inspect(session,scope,reconnect_generation,value["id"],value["version"],priority)
                    send({"type":"studio-home-reconnect-result","request":request_id,"scope":scope,"generation":reconnect_generation,"result":result})
                elif kind == "studio-home-discard" and studio:
                    prior_discard, home_discard_review = home_discard_review, None
                    request_id, scope, discard_generation, operation = value.get("request"), value.get("scope"), value.get("generation"), value.get("operation")
                    fields = {"preview": {"id", "version"}, "confirm": {"token", "confirmed"}, "cancel": set()}
                    if type(operation) is not str or operation not in fields or set(value)!={"type","operation","request","scope","generation"}|fields[operation] or type(request_id) is not str or not CAPTURE_ID.fullmatch(request_id) or type(scope) is not int or scope<0 or type(discard_generation) is not int or discard_generation<0:
                        continue
                    from .studio_home_discard import preview as discard_preview, confirm as discard_confirm

                    result = {"status":"unavailable"}
                    with work_lock, session.lock:
                        if request_id not in home_discard_requests and len(home_discard_requests)<256:
                            home_discard_requests.add(request_id)
                            priority = cleared_priority if session.crew_profile else None
                            if operation=="cancel":
                                result={"status":"cancelled"}
                            elif pending_text is None and not worker_busy and not listening and finishing_capture is None and not local_work_busy:
                                if operation=="preview":
                                    home_discard_review,result=discard_preview(session,scope,discard_generation,value["id"],value["version"],priority)
                                else:
                                    result=discard_confirm(session,prior_discard,scope,discard_generation,value["token"],value["confirmed"],priority)
                    send({"type":"studio-home-discard-result","request":request_id,"scope":scope,"generation":discard_generation,"result":result})
                elif kind == "home-drafts":
                    from .presence import browser_home_drafts

                    request = value.get("request")
                    if type(request) is not str or not CAPTURE_ID.fullmatch(request):
                        continue
                    if session.owner_offline:
                        send(
                            {
                                "type": "home-drafts-error",
                                "request": request,
                                "code": "home-draft-unavailable",
                            }
                        )
                        continue
                    try:
                        data = browser_home_drafts(self.pilot.store, self.account_id, value, session._valid)
                        with session.store.read_db(timeout=0.5) as db:
                            if value["scope"] != session.context_generation(db) or not session._valid(db):
                                raise ValueError("home-context-changed")
                            if session.crew_profile and local_crew_mute_pending(
                                session.store, db, self.account_id
                            ):
                                raise ValueError("home-priority-mute-pending")
                            if studio and "draft" in data:
                                from .studio_home_discard import discardable
                                from .store import identity as home_version_identity

                                context = db.execute("SELECT context FROM company_state WHERE account_id=?",(session.account_id,)).fetchone()
                                selected = discardable(db,session.account_id,context[0],session.epoch,data["draft"]["id"]) if context else None
                                data["draft"]["discardable"] = bool(selected and data["draft"]["version"]==home_version_identity("home-draft-edit",selected["id"],selected["edit_revision"]))
                    except (ValueError, sqlite3.OperationalError) as exc:
                        code = str(exc) if isinstance(exc, ValueError) else "home-drafts-busy"
                        if code == "home-priority-mute-pending":
                            # The priority observer stops the browser independently of the journal.
                            continue
                        if code == "home-context-changed":
                            draft_scope = None
                            send(
                                {
                                    "type": "home-drafts-reset",
                                    "company": session.company_snapshot(),
                                }
                            )
                        else:
                            send(
                                {
                                    "type": "home-drafts-error",
                                    "request": request,
                                    "code": (
                                        code
                                        if code
                                        in {
                                            "home-draft-changed",
                                            "home-draft-unavailable",
                                            "home-drafts-busy",
                                        }
                                        else "home-invalid-draft"
                                    ),
                                }
                            )
                    else:
                        draft_scope = value["scope"]
                        send({"type": "home-drafts", "request": request, "scope": draft_scope, **data})
                elif (
                    kind == "reply-wait-setting"
                    and session.reply_wait_protocol
                    and set(value) == {"type", "enabled"}
                ):
                    if type(value["enabled"]) is bool and (not value["enabled"] or not session.busy):
                        session.reply_wait_enabled = value["enabled"]
                        if not value["enabled"]:
                            session._reply_wait.clear()
                            session._reply_wait_origin = None
                elif kind == "studio-human-resume" and set(value) == {"type", "request", "scope", "generation"}:
                    request_id = value["request"]
                    if type(request_id) is not str or not CAPTURE_ID.fullmatch(request_id):
                        raise ValueError("local-voice-request-id")
                    if request_id in captures:
                        continue
                    if len(captures) >= 256:
                        raise ValueError("local-voice-request-limit")
                    captures.add(request_id)
                    from .studio_human_recovery import current as human_resume_current

                    with work_lock, session.lock:
                        admitted_resume = bool(studio and pending_text is None and not worker_busy and not local_work_busy and not listening and finishing_capture is None and human_resume_current(session, value["scope"], value["generation"]))
                    if not admitted_resume:
                        send({"type": "error", "request": request_id, "message": "Local resume is no longer current. Wait for a fresh saved mute before trying again."})
                        continue
                    retire_shadow()
                    reviewed_capture = None
                    turn("Resume company", request_id=request_id, expected_context=value["scope"])
                elif kind == "text" and set(value) in (
                    {"type", "text"},
                    {"type", "text", "request"},
                    {"type", "text", "request", "review"},
                ):
                    request_id = value.get("request")
                    if request_id is not None:
                        if type(request_id) is not str or not CAPTURE_ID.fullmatch(request_id):
                            raise ValueError("local-voice-request-id")
                        if request_id in captures:
                            continue
                        if len(captures) >= 256:
                            raise ValueError("local-voice-request-limit")
                        captures.add(request_id)
                    if "review" in value and (
                        not reviewed_capture or value["review"] != reviewed_capture.capture
                    ):
                        send(
                            {
                                "type": "error",
                                "request": request_id,
                                "code": "voice-transcript-stale",
                                "message": "That transcript is no longer current. Please record it again or type a new message.",
                            }
                        )
                        continue
                    exact_review = reviewed_capture is not None and value["text"] == reviewed_capture.text
                    capture = reviewed_capture.binding if exact_review and reviewed_capture else None
                    expected_context = (
                        reviewed_capture.context
                        if reviewed_capture and ("review" in value or exact_review)
                        else None
                    )
                    retire_shadow()
                    reviewed_capture = None
                    if media:
                        media.stop()
                        self.capture_stats = media.snapshot()
                        if recognizer:
                            recognizer.cancel()
                        media = None
                    finishing_capture = capture_finish_intake = None
                    listening = False
                    from .studio_google_connect import requested as google_requested
                    from .studio_gmail_inbox import (
                        recognizes as inbox_requested,
                        needs_connection as inbox_needs_connection,
                    )

                    if studio and "review" not in value and capture is None:
                        # A typed, explicit inbox check can lead to the same
                        # secure consent offer, never automatically to OAuth or
                        # to a provider read. Unverifiable grants stay unknown.
                        inbox_setup = (
                            inbox_requested(value["text"]) and google_current() and inbox_needs_connection(session)
                        )
                        if google_requested(value["text"]) or inbox_setup:
                            google_setup_available = (
                                callable(getattr(self.pilot, "google_chat_consent", None))
                                and google_current()
                                and (google_collecting is None or google_collecting.is_set())
                            )
                            if google_setup_available:
                                google_offer = (
                                    secrets.token_hex(16), self.clock() + 120,
                                    session.context_generation(), session.generation,
                                )
                            frame = {
                                "type": "google-connect-offer", "request": request_id,
                                "offer": google_offer[0] if google_offer else None,
                            }
                            if inbox_setup:
                                frame["purpose"] = "gmail-unread"
                            send(frame)
                            continue
                    turn(value["text"], capture, request_id, expected_context=expected_context,
                         site_input=studio and capture is None and "review" not in value)
                elif kind == "interrupt" and set(value) in (
                    interrupt_fields,
                    interrupt_fields | {"capture"},
                    interrupt_fields | {"next_turn"},
                ):
                    with work_lock:
                        if value["generation"] == session.generation:
                            if "next_turn" in value and value["next_turn"] is not True:
                                continue
                            keep_capture = (
                                value.get("capture") is not None
                                and media is not None
                                and value["capture"] == confirmed_capture == media.capture
                            )
                            if "capture" in value and not keep_capture:
                                continue
                            if presentation != (session.generation, "text"):
                                session.acknowledge(value["generation"], value["heard"])
                            pending_text = None
                            new_generation = session.interrupt(preserve_repeat=value.get("next_turn") is True)
                            if not keep_capture:
                                if not value.get("next_turn"):
                                    foreground_work = None
                                abandon()
                            send(
                                with_listening_state(
                                    {
                                        "type": "interrupted",
                                        "generation": new_generation,
                                        "external_work_cancelled": False,
                                        "context_saved": session.history_persisted,
                                        "journal_saved": session.interruption_persisted,
                                    },
                                    new_generation,
                                )
                            )
                elif (
                    work_updates
                    and (kind == "prepare-work-playback" or work_results and kind == "prepare-work-result")
                    and set(value) == {"type", "generation", "request", "action_id"}
                ):
                    prepare_work_playback(value, result=kind == "prepare-work-result")
                elif (
                    status_playback
                    and kind == "prepare-playback"
                    and set(value) == {"type", "generation", "request"}
                    and type(value["generation"]) is int
                    and (
                        value["request"] is None
                        or type(value["request"]) is str
                        and CAPTURE_ID.fullmatch(value["request"])
                    )
                ):
                    generation, request_id = value["generation"], value["request"]
                    try:
                        reply = session.prepare_playback(generation, request_id, monitor_browser=True)
                    except ProviderError:
                        if session.current(generation):
                            send(
                                {
                                    "type": "error",
                                    "generation": generation,
                                    "request": request_id,
                                    "message": "That status is no longer available.",
                                }
                            )
                        continue
                    publish_reply(reply, generation, request_id)
                elif (
                    kind == "reply-presentation"
                    and set(value) == {"type", "generation", "request", "mode"}
                    and type(value["generation"]) is int
                    and value["mode"] in ("speech", "text")
                ):
                    generation = value["generation"]
                    if (
                        not echo_reply
                        or generation != session.generation
                        or generation != echo_reply[0]
                        or value["request"] != session.request_id
                        or (presentation and presentation[0] == generation)
                    ):
                        continue
                    presentation = (generation, value["mode"])
                    if value["mode"] == "text":
                        with session.lock:
                            if session.browser_status and session.browser_status.generation == generation:
                                session.browser_status = None
                    if value["mode"] == "text" and watch is not None and watch_generation == generation:
                        watch.contaminated = False
                elif kind == "reply-displayed" and set(value) == {
                    "type",
                    "generation",
                    "request",
                    "characters",
                }:
                    generation = value["generation"]
                    if (
                        type(generation) is not int
                        or presentation != (generation, "text")
                        or echo_reply is None
                        or echo_reply[0] != generation
                        or generation != session.generation
                        or value["request"] != session.request_id
                    ):
                        continue
                    accepted = session.acknowledge_displayed(
                        generation, value["request"], value["characters"]
                    )
                    if accepted and copy_protocol:
                        scope = session.copy_source_scope(generation, value["request"])
                        if scope is not None:
                            send(
                                {
                                    "type": "reply-copy-available",
                                    "generation": generation,
                                    "request": value["request"],
                                    "scope": scope,
                                }
                            )
                    if not session.history_persisted:
                        send(
                            {
                                "type": "history-unavailable",
                                "generation": generation,
                                "message": "I couldn't save that displayed reply to context.",
                            }
                        )
                elif kind == "played" and set(value) == played_fields:
                    playback_generation = value["generation"]
                    if presentation == (playback_generation, "text"):
                        continue
                    accepted = session.acknowledge(
                        playback_generation, value["heard"], complete=value["complete"]
                    )
                    if accepted and value["complete"] and copy_protocol:
                        request = session.request_id
                        scope = session.copy_source_scope(playback_generation, request)
                        if scope is not None:
                            send(
                                {
                                    "type": "reply-copy-available",
                                    "generation": playback_generation,
                                    "request": request,
                                    "scope": scope,
                                }
                            )
                    if (
                        playback_generation == session.generation
                        and echo_reply
                        and echo_reply[0] == playback_generation
                    ):
                        presentation = (playback_generation, "speech")
                    if not session.history_persisted:
                        send(
                            {
                                "type": "history-unavailable",
                                "generation": value["generation"],
                                "message": "I couldn't save the played portion of that reply to context.",
                            }
                        )
                elif (
                    kind == "reply-copy-prepare"
                    and copy_protocol
                    and set(value)
                    == {
                        "type",
                        "generation",
                        "request",
                        "scope",
                        "nonce",
                    }
                ):
                    generation, request, scope, nonce = (
                        value["generation"],
                        value["request"],
                        value["scope"],
                        value["nonce"],
                    )
                    if (
                        type(generation) is int
                        and type(scope) is int
                        and scope >= 0
                        and type(request) is str
                        and CAPTURE_ID.fullmatch(request)
                        and type(nonce) is str
                        and CAPTURE_ID.fullmatch(nonce)
                    ):
                        send(
                            {
                                "type": "reply-copy-ready",
                                "generation": generation,
                                "request": request,
                                "scope": scope,
                                "nonce": nonce,
                                "available": session.copy_source_scope(generation, request) == scope,
                            }
                        )
                elif kind == "stock-voice-select" and set(value) == {"type", "voice_id"}:
                    renderer = self.speech_renderer
                    voice_id = value["voice_id"]
                    if (
                        not isinstance(renderer, PocketSpeech)
                        or not isinstance(voice_id, str)
                        or voice_id not in renderer.stock_voices
                        or session.busy
                        or not self.speech_slot.acquire(blocking=False)
                    ):
                        send(
                            {
                                "type": "stock-voice-error",
                                "message": "That voice is unavailable or speech is busy.",
                            }
                        )
                        continue
                    try:
                        voice = session.select_stock_voice(voice_id)
                        renderer.select_stock_voice(voice_id)
                        send(
                            {
                                "type": "stock-voice-selected",
                                "voice": voice,
                                "stock_voice": self.stock_voice_snapshot(voice),
                            }
                        )
                    except (ProviderError, LocalSpeechError):
                        send(
                            {
                                "type": "stock-voice-error",
                                "message": "I couldn't save the voice change. Try again when the session is ready.",
                            }
                        )
                    finally:
                        self.speech_slot.release()
                elif kind == "voice-select" and set(value) == {"type", "voice_id", "language"}:
                    try:
                        voice = session.select_voice(value["voice_id"], value["language"])
                    except ProviderError as error:
                        if error.code != "voice-preferences-busy":
                            raise
                        send(
                            {
                                "type": "voice-selection-error",
                                "code": error.code,
                                "message": "I couldn't save the voice change. You can try again.",
                            }
                        )
                        continue
                    send(
                        {
                            "type": "voice-selected",
                            "voice": voice,
                        }
                    )
                elif (
                    kind == "mic-start"
                    and set(value)
                    in (
                        {"type", "auto", "capture", "format"},
                        {"type", "auto", "capture", "format", "watch", "generation"},
                    )
                    and type(value["auto"]) is bool
                ):
                    if not recognizer:
                        raise ValueError("local-voice-asr-unavailable")
                    capture = value["capture"]
                    if type(capture) is not str or not CAPTURE_ID.fullmatch(capture):
                        raise ValueError("local-voice-capture-id")
                    if capture in captures:
                        continue  # Duplicate start cannot reset current recognition.
                    if len(captures) >= 256:
                        raise ValueError("local-voice-capture-limit")
                    if "watch" in value:
                        if value["watch"] is not True or type(value["generation"]) is not int:
                            raise ValueError("local-voice-watch-fields")
                        if value["generation"] != session.generation:
                            send({"type": "watch-ended", "capture": capture})
                            continue
                    else:
                        with work_lock:
                            if foreground_work is not None:
                                foreground_work.browser_delivery = None
                    abandon()
                    capture_context, muted, review_required = voice_capture_policy(
                        self.pilot.store, self.account_id
                    )
                    if muted:
                        send(
                            {
                                "type": "capture-error",
                                "capture": capture,
                                "code": "capture-priority-muted",
                                "message": "Human communication has priority. Type Resume company to use the microphone.",
                            }
                        )
                        continue
                    if "watch" in value:
                        watch = InterruptionGate()
                        watch_generation = session.generation
                    captures.add(capture)
                    # A room transcript can contain people who did not opt in.
                    binding = analysis.start(
                        communication,
                        allow_analysis=not review_required and not session.listening_only(capture_context),
                        context=capture_context,
                    )
                    try:
                        media = CaptureStream(capture, binding, value["format"], clock=self.clock)
                        recognizer.start(capture, binding, ordered_host=watch is not None)
                    except (CaptureError, RecognitionError) as error:
                        audio_error(error)
                        continue
                    if self.analysis_fixture:
                        send({"type": "capture", "capture": binding.turn, "analysis": analysis.snapshot()})
                    listening, auto = True, value["auto"] and not review_required
                    # Dry-crew/shared, watch, listen-only and automatic
                    # submission never retain alternate-review PCM.
                    if (
                        shadow is not None
                        and not auto
                        and watch is None
                        and not review_required
                        and not session.listening_only(capture_context)
                    ):
                        candidate = CaptureReviewScope(
                            binding, capture, session.generation, capture_context, session.epoch
                        )
                        if shadow.begin(candidate):
                            shadow_scope = candidate
                    if self.activity_factory:
                        if activity is None or activity.done.is_set():
                            activity = SpeechActivity(
                                media.binding,
                                self.activity_factory,
                                current=lambda binding: (
                                    media is not None
                                    and listening
                                    and not session.closed
                                    and media.binding == binding
                                ),
                                clock=self.clock,
                            )
                            self.activity = activity
                        else:
                            send({"type": "speech-activity-unavailable", "capture": capture})
                elif kind == "mic-cancel" and set(value) == {"type", "capture"}:
                    if media and value["capture"] == media.capture:
                        abandon()
                elif kind == "cancel-reply" and set(value) in (
                    {"type", "request"},
                    {"type", "request", "next_turn"},
                ):
                    if "next_turn" in value and value["next_turn"] is not True:
                        continue
                    request_id = value["request"]
                    if media and media.capture == request_id:
                        abandon()
                    with work_lock:
                        if pending_text and pending_text[2] == request_id:
                            pending_text = None
                            if not value.get("next_turn"):
                                foreground_work = None
                        if session.request_id and session.request_id == request_id:
                            if not value.get("next_turn"):
                                foreground_work = None
                            new_generation = session.interrupt(preserve_repeat=value.get("next_turn") is True)
                            send(
                                with_listening_state(
                                    {
                                        "type": "interrupted",
                                        "generation": new_generation,
                                        "external_work_cancelled": False,
                                        "context_saved": session.history_persisted,
                                        "journal_saved": session.interruption_persisted,
                                    },
                                    new_generation,
                                )
                            )
                elif kind == "mic-end-check" and set(value) == {
                    "type",
                    "capture",
                    "check",
                    "cursor",
                    "silence_ms",
                    "patience_ms",
                    "explicit",
                    "extra_ms",
                }:
                    if (
                        media
                        and listening
                        and watch is None
                        and finishing_capture is None
                        and value["capture"] == media.capture
                    ):
                        try:
                            decision = endpoint.check(
                                value["check"],
                                value["cursor"],
                                value["silence_ms"],
                                value["patience_ms"],
                                value["explicit"],
                                value["extra_ms"],
                                received_cursor=media.output_samples,
                            )
                        except ValueError:
                            audio_error(CaptureError("capture-endpoint-invalid"))
                            continue
                        publish_end_decision(value["check"], decision)
                elif kind == "mic-finish" and set(value) == {"type", "capture"}:
                    if recognizer and listening and media and value["capture"] == media.capture:
                        if finishing_capture == media.capture:
                            continue
                        try:
                            capture_finish_intake = (
                                self.pilot.store.clock(),
                                capture_context,
                                self.pilot.store.intake_context(session.account_id),
                            )
                            feed_frames(media.finish(value["capture"]), communication)
                            if shadow_scope is not None:
                                shadow_finished_at = self.clock()
                            endpoint.cancel_pending()
                            finishing_capture = media.capture
                            recognizer.finish(media.capture)
                        except (CaptureError, RecognitionError) as error:
                            audio_error(error)
                else:
                    raise ValueError("local-voice-command")
        except ConnectionClosed:
            pass
        except Exception:
            # No token, transcript, audio or provider scores in default logs.
            try:
                connection.close(1008, "Session ended")
            except Exception:
                pass
        finally:
            retire_dialogue_erase()
            retire_conversation_focus()
            retire_conversation_lanes()
            retire_reference_shelf()
            retire_local_checklist()
            retire_reminder_series()
            retire_reference_extract()
            retire_transient()
            retire_lead_review()
            retire_lead_lifecycle()
            retire_lead_followup()
            if word_game is not None:
                word_game.close()
            stop_priority_watch.set()
            if priority_watch is not None:
                priority_watch.join(0.1)

            def cleanup(name, callback):
                try:
                    result = callback()
                    self.cleanup_stats[name] = "pending" if result is False else "closed"
                except Exception:
                    # One failed cleanup cannot retain the other private resources.
                    self.cleanup_stats[name] = "failed"

            if public_forecast is not None:
                cleanup("public_forecast", public_forecast.close)
            if public_doi is not None:
                cleanup("public_doi", public_doi.close)
            if public_article is not None:
                cleanup("public_article", public_article.close)
            if public_isbn is not None:
                cleanup("public_isbn", public_isbn.close)
            if public_learn is not None:
                cleanup("public_learn", public_learn.close)

            if session:
                if owns_session:
                    self._replace_work_speech_grant(None)
                cleanup("session", session.close)
                self.cleanup_stats["session_persisted"] = session.close_persisted
                self.cleanup_stats["generation_journal"] = session.generation_cleanup
            if shadow is not None:
                cleanup("transcript_shadow", shadow.close)
            if media:
                cleanup("media", media.stop)
                cleanup("capture_stats", lambda: setattr(self, "capture_stats", media.snapshot()))
            if analysis:
                cleanup("analysis", analysis.close)
            if activity is not None:
                cleanup("activity", lambda: activity.close(timeout=0.1))
                cleanup("activity_stats", lambda: setattr(self, "activity_stats", activity.snapshot()))
            if recognizer is not None:
                cleanup("recognition", recognizer.close)
                cleanup(
                    "recognition_stats", lambda: setattr(self, "recognition_stats", recognizer.snapshot())
                )
            if profile_lock is not None:
                cleanup("profile_lock", profile_lock.close)
            if self.connection is connection:
                self.connection = None
            if acquired and google_restart:
                # A published Google grant retires the account epoch. Never rebind
                # the old session; mint a one-use replacement after normal cleanup.
                self.token = secrets.token_urlsafe(32)
                self._launch_claimed = False
                self.session = None
                self.worker = self.recognition = None
                self.idle.clear()
                self.slot.release()
                try:
                    send({"type": "google-connect-result", "ok": True, "restart": self.token})
                except ConnectionClosed:
                    self.idle.set()
                return
            if acquired:
                self.slot.release()
            if acquired and owns_session:
                with work_lock:
                    handler_done = True
                    if (
                        not worker_busy
                        and not local_work_busy
                        and (recognizer is None or recognizer.done.is_set())
                    ):
                        self.idle.set()


def _studio_reasoner(
    reasoning,
    key,
    readiness,
    *,
    owner_local_review,
    owner_offline,
    crew_timezone,
    _research_offline_repair=False,
    _research_offline_geography=False,
):
    from .literal_composition import admitted_studio_recipe, admitted_topic_prefix_recipe

    admitted_owner = owner_local_review and admitted_studio_recipe(reasoning, key=key)
    if type(_research_offline_repair) is not bool or (
        _research_offline_repair and not (admitted_owner and owner_offline and not crew_timezone)
    ):
        raise ValueError("offline-repair-research-requires-admitted-offline-owner")
    if (
        type(_research_offline_geography) is not bool
        or (_research_offline_geography and _research_offline_repair)
        or (_research_offline_geography and not (admitted_owner and owner_offline and not crew_timezone))
    ):
        raise ValueError("offline-geography-research-requires-admitted-offline-owner")
    return ChatReasoner(
        reasoning["endpoint"],
        reasoning["model"],
        api_key=key,
        timeout=reasoning.get("timeout_seconds", 60),
        max_tokens=reasoning.get("max_tokens", 384),
        system_message_mode=reasoning.get("system_message_mode", "separate"),
        local_thinking=reasoning.get("local_thinking"),
        readiness=readiness,
        _compact_local_clock=True,
        _literal_topic_body=admitted_owner,
        _literal_topic_prefix_cache=bool(
            admitted_owner
            and not owner_offline
            and not crew_timezone
            and admitted_topic_prefix_recipe(reasoning, key=key)
        ),
        _literal_fact_body=bool(
            admitted_owner
            and not owner_offline
            and not crew_timezone
            and admitted_topic_prefix_recipe(reasoning, key=key)
        ),
        _same_turn_repair_rewrite=bool(admitted_owner and not owner_offline and not crew_timezone),
        _same_turn_repair_offline=_research_offline_repair,
        _offline_geography=_research_offline_geography,
    )


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", required=True)
    parser.add_argument("--account", required=True)
    parser.add_argument(
        "--crew-timezone", help="Initialize or open a local crew profile in this private state directory"
    )
    parser.add_argument("--port", type=int, default=8796)
    parser.add_argument("--minutes", type=int, default=15)
    parser.add_argument(
        "--no-model", action="store_true", help="Run local controls without an inference endpoint"
    )
    parser.add_argument(
        "--model-readiness-state", type=Path, help="Separate trusted model supervisor state directory"
    )
    parser.add_argument("--local-essentials", action="store_true", help="Explicit no-model/ASR private owner Offline essentials")
    parser.add_argument("--asr-model", type=Path)
    parser.add_argument(
        "--final-review-model",
        type=Path,
        help="Explicit pinned local English Whisper alternate for manual private transcript review only",
    )
    parser.add_argument(
        "--activity-model",
        type=Path,
        help="Pinned local speech-timing graph; shadow only, no playback control",
    )
    parser.add_argument(
        "--analysis-fixture",
        choices=FIXTURES,
        help="Synthetic local cues only; also requires voice analysis on",
    )
    parser.add_argument(
        "--local-speech-port", type=int, help="Optional already configured loopback Pocket TTS renderer"
    )
    parser.add_argument("--stock-voice-root", type=Path, help="Host-owned local public stock asset directory")
    parser.add_argument("--stock-george", type=Path, help="Pinned default public stock embedding")
    parser.add_argument(
        "--owner-local-review",
        action="store_true",
        help="Explicitly enable exact local review for a configured owner with protected provider authorization; no carrier worker",
    )
    parser.add_argument(
        "--owner-offline",
        action="store_true",
        help="Explicit credential-free owner session with only local conversation and reminders",
    )
    parser.add_argument("--stop-file", type=Path)
    parser.add_argument(
        "--url-file", type=Path, required=True, help="New private file; contains an ephemeral session token"
    )
    args = parser.parse_args(argv)
    if args.local_essentials and (
        not args.no_model or not args.owner_offline or not args.owner_local_review or args.crew_timezone
        or args.asr_model is not None or args.final_review_model is not None
        or args.local_speech_port is not None or args.activity_model is not None
        or args.analysis_fixture is not None or args.stock_voice_root is not None
        or args.stock_george is not None
    ):
        parser.error("Local Essentials requires exact no-model/no-microphone owner Offline mode")
    if args.owner_offline and (not args.owner_local_review or args.crew_timezone):
        parser.error("Owner offline mode requires explicit owner-local-review and an existing owner")
    if not 1024 <= args.port <= 65535 or not 1 <= args.minutes <= 30:
        parser.error(
            "Use a port above 1023 and a duration of 1ÃƒÆ’Ã‚Â¢ÃƒÂ¢Ã¢â‚¬Å¡Ã‚Â¬ÃƒÂ¢Ã¢â€šÂ¬Ã…â€œ30 minutes"
        )
    if args.local_speech_port is not None and not 1024 <= args.local_speech_port <= 65535:
        parser.error("Local speech port must be above 1023")
    if (args.stock_voice_root is None) != (args.stock_george is None) or (
        args.stock_voice_root is not None and args.local_speech_port is None
    ):
        parser.error("Stock voice assets require the configured local speech renderer and both asset paths")
    if args.no_model and args.model_readiness_state is not None:
        parser.error("Model readiness state requires an inference endpoint")
    if args.final_review_model is not None and args.asr_model is None:
        parser.error("Alternate transcript review requires the primary local ASR model")
    from .config import read_config
    from .google import CAPABILITIES
    from websockets.sync.server import serve

    config = read_config(args.config)
    reasoning = config.get("reasoning", {})
    import os

    reasoner = None
    if not args.no_model:
        parts = urlsplit(reasoning.get("endpoint", ""))
        if parts.scheme != "http" or parts.hostname not in {"127.0.0.1", "localhost", "::1"}:
            parser.error("An already configured local reasoning endpoint is required unless using --no-model")
        key = os.environ.get(reasoning.get("api_key_env", "VANCE_LOCAL_MODEL_KEY"))
        readiness = None
        if args.model_readiness_state is not None:
            readiness = model_readiness_guard({"state_directory": args.model_readiness_state}, key)
            if readiness is None:
                parser.error("Managed model readiness requires the supervisor instance")
        reasoner = _studio_reasoner(
            reasoning,
            key,
            readiness,
            owner_local_review=args.owner_local_review,
            owner_offline=args.owner_offline,
            crew_timezone=args.crew_timezone,
        )
    store = Store(Path(config["state_directory"]) / "pilot.sqlite3")
    if args.crew_timezone:
        store.register_local(args.account, args.crew_timezone)
    account = store.account(args.account)
    local_crew = account["sms_provider"] == "local"
    if not account["enabled"] or (not account["provisioned"] and not local_crew):
        parser.error("The account must be enabled with an owner route or a local crew profile")
    daily_calls = 0 if args.no_model else int(reasoning.get("daily_call_limit", 0))
    if args.owner_local_review:
        from .studio_owner import build_owner_pilot
        from . import studio_activity

        try:
            pilot = build_owner_pilot(
                config,
                store,
                reasoner,
                args.account,
                daily_model_calls=daily_calls,
                allow_local_only=True,
                offline=args.owner_offline,
                config_path=args.config,
            )
        except (ValueError, ProviderError, OSError):
            parser.error(
                "Explicit owner review requires an enabled/provisioned owner and valid local configuration"
            )
        # Journal recovery only: it never submits, retries, or contacts a provider.
        if not args.owner_offline:
            with suppress(sqlite3.Error, ProviderError, OSError):
                studio_activity.recover(pilot, args.account)
    else:
        # Never config.build(): no provider credentials, external executor, or carrier worker by default.
        pilot = Pilot(
            store,
            reasoner=reasoner,
            sms_adapter=None,
            capabilities={} if local_crew else CAPABILITIES,
            daily_model_calls=daily_calls,
        )
    model = None
    if args.asr_model:
        from vosk import Model, SetLogLevel

        SetLogLevel(-1)
        model = Model(str(args.asr_model.resolve()))
    transcript_shadow_decoder = None
    if args.final_review_model is not None:
        from .asr_final_review import LocalAsrReviewError, PinnedWhisperFinal

        try:
            transcript_shadow_decoder = PinnedWhisperFinal(args.final_review_model).transcribe
        except LocalAsrReviewError:
            parser.error("Pinned local alternate recognizer unavailable; omit final review to use Vosk only")
    activity_model = SileroActivity(args.activity_model) if args.activity_model else None
    stock_bank = None
    if args.stock_voice_root is not None and args.stock_george is not None:
        assets = installed_voices(args.stock_voice_root, args.stock_george)
        if "pocket-george" in assets:
            stock_bank = StockVoiceBank(assets)
    lab = BrowserVoiceLab(
        pilot,
        args.account,
        port=args.port,
        lifetime=args.minutes * 60,
        model=model,
        analysis_fixture=args.analysis_fixture,
        activity_factory=activity_model.stream if activity_model else None,
        speech_renderer=PocketSpeech(args.local_speech_port, stock_bank=stock_bank, cache_stock_previews=True)
        if args.local_speech_port
        else None,
        local_reviews=args.owner_local_review,
        transcript_shadow_decoder=transcript_shadow_decoder,
        local_essentials=args.local_essentials,
        wikipedia_public_user_agent=os.environ.get("VANCE_WIKIPEDIA_PUBLIC_USER_AGENT"),
        learn_public_sdk_root=os.environ.get("VANCE_LEARN_PUBLIC_SDK_ROOT"),
    )
    logger = logging.getLogger("vance.voice-lab.silent")
    logger.addHandler(logging.NullHandler())
    logger.propagate = False
    bound = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        if os.name == "nt":
            bound.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        bound.bind(("127.0.0.1", args.port))
        bound.listen(8)
        server = serve(
            lab.handle,
            sock=bound,
            process_request=lab.request,
            logger=logger,
            max_size=16384,
            max_queue=8,
            open_timeout=5,
            close_timeout=1,
        )
    except BaseException:
        bound.close()
        pilot.close()
        raise
    with server, stock_bank if stock_bank is not None else nullcontext():
        with args.url_file.open("x", encoding="utf-8") as output:
            output.write(lab.origin + "/#" + lab.token)
        print(
            (
                "Local VANCE Studio ready. Explicit owner-local reviews enabled; no carrier worker."
                if args.owner_local_review
                else "Local VANCE Studio ready. Open the private URL file. Hume off; external execution disabled."
            ),
            flush=True,
        )

        def stop():
            if lab.session:
                lab.session.close()
            if lab.connection:
                lab.connection.close(1001, "Lab stopped")
            server.shutdown()

        finished = threading.Event()

        def watch():
            while not finished.wait(0.2):
                if args.stop_file and args.stop_file.exists():
                    stop()
                    return
                if lab.session is not None and lab.idle.is_set():
                    server.shutdown()
                    return

        threading.Thread(target=watch, daemon=True, name="vance-lab-stop").start()
        timer = threading.Timer(args.minutes * 60, stop)
        timer.daemon = True
        timer.start()
        try:
            server.serve_forever()
        finally:
            if lab.session:
                lab.session.close()
            finished.set()
            timer.cancel()
            if lab.local_review_worker:
                lab.local_review_worker.join()
            pilot.close()
            args.url_file.unlink(missing_ok=True)
            if lab.worker:
                lab.worker.join(5)
                if lab.worker.is_alive():
                    raise RuntimeError("local-voice-generation-cleanup-unverified")


if __name__ == "__main__":
    main()
