"""Provider-facing entry point for authenticated, scoped incoming voice turns."""

from __future__ import annotations

from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
import stat
from threading import Lock
from typing import Callable


_ID = re.compile(r"[A-Za-z0-9_.:+-]{1,128}")
_MAX_CALL_IDS = 4096
_CALL_WINDOW_SECONDS = 3600


@dataclass(frozen=True)
class VoiceRoute:
    account: str
    caller: str
    profile: str
    business: str | None = None


@dataclass(frozen=True)
class VoiceGrant:
    route: VoiceRoute
    revision: str
    expires_at: datetime


@dataclass(frozen=True)
class VoiceEvent:
    account: str
    caller: str
    call: str
    kind: str
    sequence: int
    call_started: int
    transcript: str = ""


@dataclass(frozen=True)
class _ScopedReply:
    text: str
    current: Callable[[], bool]


class MessagesVoiceHandoff:
    """An exact voice-route handler with a separately authorized Messages task projection."""

    def __init__(self, *, voice_route, messages_route, messages, authorized, fallback):
        self.voice_route = voice_route
        self._messages_route, self._messages = messages_route, messages
        self._authorized, self._fallback = authorized, fallback

    def __call__(self, text, current):
        kind = {
            "resume my messages calendar request": "calendar",
            "resume my messages professor email": "professor",
        }.get(text.strip().casefold().rstrip(".?!"))
        if kind is None:
            return self._fallback(text, current)
        revision = self._authorized(self._messages_route, self.voice_route)
        if type(revision) is not str or not revision or not current():
            return "Messages task handoff is unavailable."
        task = self._messages.voice_task(
            self._messages_route, (self.voice_route.profile, self.voice_route.business), kind)
        if task is None:
            return "Messages task handoff is unavailable."
        summary, source_current = task

        def handoff_current():
            if source_current() is not True:
                return False
            live = self._authorized(self._messages_route, self.voice_route)
            return type(live) is str and live == revision and source_current() is True

        return _ScopedReply(summary, handoff_current)


@dataclass(frozen=True)
class MessagesVoiceReview:
    source: object
    destination: VoiceRoute
    expires_at: datetime
    token: str


class _MessagesVoiceConsent:
    def __init__(self, database, source, destination, source_revision, provider_revision, clock):
        self._database, self._source, self._destination = database, source, destination
        self._source_revision, self._provider_revision, self._clock = source_revision, provider_revision, clock
        self._scope = hashlib.sha256(json.dumps([
            source.assistant, source.conversation, source.participant, destination.account,
            destination.caller, destination.profile, destination.business,
        ]).encode()).hexdigest()
        self._lock = Lock()
        self._pending = None
        self._closed = False
        self._revocation_unrecorded = False
        with closing(sqlite3.connect(database)) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS messages_voice_consent (
                scope TEXT PRIMARY KEY, binding TEXT NOT NULL, revision TEXT NOT NULL, expires REAL NOT NULL
            )""")

    def _binding(self):
        source = self._source_revision()
        if type(source) is not str or not source:
            return None
        provider = self._provider_revision(self._source, self._destination)
        if type(provider) is not str or not provider:
            return None
        current_source = self._source_revision()
        if type(current_source) is not str or current_source != source:
            return None
        return hashlib.sha256(json.dumps([source, provider]).encode()).hexdigest()

    def _revision(self, db):
        row = db.execute("SELECT revision FROM messages_voice_consent WHERE scope = ?", (self._scope,)).fetchone()
        return row[0] if row is not None else None

    def review(self, expires_at):
        if type(expires_at) is not datetime or expires_at.utcoffset() is None or expires_at <= self._clock():
            return None
        with self._lock:
            binding = self._binding() if not self._closed else None
            if binding is None:
                return None
            review = MessagesVoiceReview(self._source, self._destination, expires_at, secrets.token_hex(16))
            with closing(sqlite3.connect(self._database)) as db:
                self._pending = (review, binding, self._revision(db))
            return review

    def approve(self, review, *, human_confirmed):
        if human_confirmed is not True or type(review) is not MessagesVoiceReview:
            return False
        with self._lock:
            pending = self._pending
            if self._closed or pending is None or pending[0] != review:
                return False
            self._pending = None
            if self._binding() != pending[1] or self._clock() >= review.expires_at:
                return False
            with closing(sqlite3.connect(self._database)) as db, db:
                db.execute("BEGIN IMMEDIATE")
                if self._revision(db) != pending[2]:
                    return False
                db.execute("INSERT OR REPLACE INTO messages_voice_consent VALUES (?, ?, ?, ?)",
                           (self._scope, pending[1], review.token, review.expires_at.timestamp()))
            self._revocation_unrecorded = False
            return True

    def revoke(self, *, human_confirmed):
        if human_confirmed is not True:
            return False
        with self._lock:
            if self._closed:
                return False
            self._pending = None
            self._revocation_unrecorded = True
            try:
                with closing(sqlite3.connect(self._database)) as db, db:
                    db.execute("INSERT OR REPLACE INTO messages_voice_consent VALUES (?, ?, ?, ?)",
                               (self._scope, "", secrets.token_hex(16), 0))
            except sqlite3.Error:
                return False
            self._revocation_unrecorded = False
            return True

    def authorized(self, source, destination):
        if (source, destination) != (self._source, self._destination):
            return None
        with self._lock:
            if self._closed or self._revocation_unrecorded:
                return None
            binding = self._binding()
            if binding is None:
                return None
            with closing(sqlite3.connect(self._database)) as db:
                row = db.execute("SELECT binding, revision, expires FROM messages_voice_consent WHERE scope = ?",
                                 (self._scope,)).fetchone()
            if row is not None and self._clock().timestamp() < row[2] and binding == row[0]:
                return row[1]
        return None

    def status(self):
        with self._lock:
            if self._closed or self._revocation_unrecorded:
                return {"phase": "unavailable"}
            with closing(sqlite3.connect(self._database)) as db:
                row = db.execute("SELECT binding, expires FROM messages_voice_consent WHERE scope = ?",
                                 (self._scope,)).fetchone()
            if row is None or not row[0]:
                return {"phase": "disabled"}
            if self._clock().timestamp() >= row[1]:
                return {"phase": "expired"}
            if self._binding() != row[0]:
                return {"phase": "review-required"}
            return {"phase": "enabled", "expires": int(row[1])}

    def wire_review(self, expires):
        review = self.review(datetime.fromtimestamp(expires, timezone.utc))
        if review is None:
            return None
        return {"token": review.token, "expires": expires,
                "assistant": review.source.assistant, "conversation": review.source.conversation,
                "participant": review.source.participant, "account": review.destination.account,
                "caller": review.destination.caller, "profile": review.destination.profile,
                "business": review.destination.business}

    def approve_token(self, token, *, human_confirmed):
        with self._lock:
            review = self._pending[0] if self._pending is not None else None
            if review is None or review.token != token:
                return False
            if human_confirmed is False:
                self._pending = None
                return True
        return self.approve(review, human_confirmed=human_confirmed)

    def close(self):
        with self._lock:
            self._closed = True
            self._pending = None


@dataclass(frozen=True)
class MessagesVoiceConfig:
    route: VoiceRoute
    verify: Callable
    authorize_call: Callable
    authorize_handoff: Callable
    fallback: Callable
    submit: Callable
    stop_through: Callable
    clock: Callable

    def __post_init__(self):
        if type(self.route) is not VoiceRoute:
            raise ValueError("invalid Messages voice route")
        identifiers = (self.route.account, self.route.caller, self.route.profile)
        if self.route.business is not None:
            identifiers += (self.route.business,)
        if (not all(type(value) is str and _ID.fullmatch(value) for value in identifiers)
                or not all(map(callable, (self.verify, self.authorize_call, self.authorize_handoff,
                                         self.fallback, self.submit, self.stop_through, self.clock)))):
            raise ValueError("invalid Messages voice configuration")

    def open(self, workspace, messages_route, messages, speech):
        if not messages.matches_voice_scope(messages_route, (self.route.profile, self.route.business)):
            raise ValueError("Messages voice scope mismatch")
        database = workspace / "messages-voice.sqlite"
        handler = MessagesVoiceHandoff(
            voice_route=self.route, messages_route=messages_route, messages=messages,
            authorized=lambda source, destination: consent.authorized(source, destination), fallback=self.fallback)
        media = RenderedVoiceDelivery(sessions={self.route: speech}, submit=self.submit,
                                      stop_through=self.stop_through)
        worker = VoiceCalls(database, verify=self.verify, authorized=self.authorize_call,
                            handlers={self.route: handler}, media=media, clock=self.clock)
        consent = _MessagesVoiceConsent(
            database, messages_route, self.route,
            lambda: messages.voice_source_revision(messages_route, (self.route.profile, self.route.business)),
            self.authorize_handoff, self.clock)
        return worker, consent


@dataclass(frozen=True)
class VoiceMedia:
    route: VoiceRoute
    call: str
    call_started: int
    sequence: int


@dataclass
class _Call:
    grant: VoiceGrant
    sequence: int
    expires: int
    busy: bool = False
    media: VoiceMedia | None = None


class VoiceCalls:
    """Dispatch turns only to a handler configured for the exact authorized route.

    The verifier authenticates provider events and their immutable call start time. Authorization is queried for the
    exact account, caller, call ID and start time. It must establish caller identity independently
    of the displayed caller ID. The handler and delivery adapter check their fence
    before authorization-sensitive work and audio release, respectively. The
    journal reserves call IDs across restarts without storing transcripts.
    A verified interrupt on this worker invalidates the in-flight turn's
    fence. A media adapter can additionally stop the exact playback stream
    through a turn sequence, including submissions racing the interrupt.
    The media adapter's stop_through operation must atomically stop older
    playback and refuse late submissions up through the supplied sequence
    for that exact route, call and start. Newer turns remain eligible.
    The adapter returns True on confirmed submission and False on a confirmed
    refusal. An indeterminate submission consumes the turn without retry.
    """

    def __init__(self, database, *, verify, authorized, handlers, clock, deliver=None, media=None):
        self._verify, self._authorized, self._clock = verify, authorized, clock
        self._handlers = dict(handlers)
        self._calls = {}
        if media is not None:
            if deliver is not None or not all(callable(getattr(media, operation, None))
                                              for operation in ("deliver", "stop_through")):
                raise ValueError("invalid voice media adapter")
        elif not callable(deliver):
            raise ValueError("voice delivery is required")
        self._deliver, self._media = deliver, media
        self._database = Path(database)
        parent = self._database.parent
        info = parent.stat()
        if (not self._database.is_absolute() or parent.resolve(strict=True) != parent
                or info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o700):
            raise ValueError("voice-call journal must be private")
        fd = os.open(self._database, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
        try:
            info = os.fstat(fd)
            if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                    or stat.S_IMODE(info.st_mode) != 0o600 or info.st_nlink != 1):
                raise ValueError("voice-call journal must be private")
        finally:
            os.close(fd)
        with closing(sqlite3.connect(self._database)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("""CREATE TABLE IF NOT EXISTS voice_calls (
                call TEXT PRIMARY KEY, caller TEXT NOT NULL, closed INTEGER NOT NULL, expires INTEGER
            )""")
            if "expires" not in {column[1] for column in db.execute("PRAGMA table_info(voice_calls)")}:
                db.execute("ALTER TABLE voice_calls ADD COLUMN expires INTEGER")
            db.execute("CREATE TABLE IF NOT EXISTS voice_cleanup (singleton INTEGER PRIMARY KEY, watermark INTEGER)")
        self._lock = Lock()
        self._closed = False

    def close(self):
        """Retire admission and pending submission authority for this worker."""
        with self._lock:
            self._closed = True
            self._calls.clear()

    @staticmethod
    def _digest(*parts):
        return hashlib.sha256("\0".join(parts).encode("ascii")).hexdigest()

    def _record(self, key, legacy_key, caller, started, now, *, hangup):
        with closing(sqlite3.connect(self._database)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            watermark = db.execute("SELECT watermark FROM voice_cleanup WHERE singleton = 1").fetchone()
            cutoff = max(now, watermark[0]) if watermark is not None else now
            expires = started + _CALL_WINDOW_SECONDS
            if expires <= cutoff:
                return "refused"
            db.execute("DELETE FROM voice_calls WHERE expires <= ?", (cutoff,))
            db.execute("INSERT OR REPLACE INTO voice_cleanup VALUES (1, ?)", (cutoff,))
            if db.execute("SELECT 1 FROM voice_calls WHERE call = ?", (legacy_key,)).fetchone():
                return "refused"
            row = db.execute("SELECT caller FROM voice_calls WHERE call = ?", (key,)).fetchone()
            if row is not None:
                if not hangup or row[0] != caller:
                    return "refused"
                db.execute("UPDATE voice_calls SET closed = 1 WHERE call = ?", (key,))
                return "closed"
            count = db.execute("SELECT COUNT(*) FROM voice_calls").fetchone()[0]
            if count >= _MAX_CALL_IDS:
                return "unavailable"
            db.execute("INSERT INTO voice_calls VALUES (?, ?, ?, ?)", (key, caller, int(hangup), expires))
            return "closed" if hangup else "admitted"

    def _is_open(self, key):
        with closing(sqlite3.connect(self._database)) as db:
            return db.execute("SELECT closed FROM voice_calls WHERE call = ?", (key,)).fetchone() == (0,)

    def _grant(self, account, caller, call, call_started):
        try:
            grant = self._authorized(account, caller, call, call_started)
            if type(grant) is not VoiceGrant or type(grant.route) is not VoiceRoute:
                return None
            route = grant.route
            identities = (route.account, route.caller, route.profile, grant.revision)
            if route.business is not None:
                identities += (route.business,)
            if (all(type(value) is str and _ID.fullmatch(value) for value in identities)
                    and (route.account, route.caller) == (account, caller)
                    and callable(self._handlers.get(route))
                    and type(grant.expires_at) is datetime and grant.expires_at.utcoffset() is not None
                    and self._clock() < grant.expires_at):
                return grant
        except Exception:
            pass
        return None

    def _now(self):
        now = self._clock()
        if type(now) is not datetime or now.utcoffset() is None:
            raise ValueError("voice clock must be timezone-aware")
        return int(now.timestamp())

    def receive(self, ingress):
        try:
            event = self._verify(ingress)
        except Exception:
            return "refused"
        if (type(event) is not VoiceEvent
                or not all(type(value) is str and _ID.fullmatch(value) for value in (
                    event.account, event.caller, event.call))
                or type(event.kind) is not str or event.kind not in ("start", "turn", "interrupt", "hangup")
                or type(event.sequence) is not int or not 0 <= event.sequence <= 2**63 - 1
                or type(event.call_started) is not int
                or not 0 <= event.call_started <= 2**63 - 1 - _CALL_WINDOW_SECONDS
                or type(event.transcript) is not str
                or (event.kind == "turn" and (len(event.transcript) > 8000 or not event.transcript.strip()))
                or (event.kind != "turn" and event.transcript)):
            return "refused"

        try:
            now = self._now()
        except Exception:
            return "unavailable"
        if not event.call_started <= now < event.call_started + _CALL_WINDOW_SECONDS:
            return "refused"
        legacy_key = self._digest(event.account, event.call)
        key = self._digest(event.account, event.call, str(event.call_started))
        caller = self._digest(event.account, event.caller)
        grant = (self._grant(event.account, event.caller, event.call, event.call_started)
                 if event.kind != "hangup" else None)
        try:
            with self._lock:
                if self._closed:
                    return "refused"
                self._calls = {identifier: active for identifier, active in self._calls.items()
                               if active.expires > now}
                call = self._calls.get(key)
                if event.kind == "start":
                    if grant is None:
                        return "refused"
                    status = self._record(key, legacy_key, caller, event.call_started, now, hangup=False)
                    if status == "admitted":
                        self._calls[key] = _Call(grant, event.sequence, event.call_started + _CALL_WINDOW_SECONDS)
                    return status
                if event.kind == "hangup":
                    status = self._record(key, legacy_key, caller, event.call_started, now, hangup=True)
                    if status != "closed":
                        return status
                    self._calls.pop(key, None)
                    media = call.media if call is not None else None
                    if media is None:
                        return "closed"
                else:
                    if call is None or call.grant.route.caller != event.caller or event.sequence <= call.sequence:
                        return "refused"
                    if grant != call.grant or not self._is_open(key):
                        del self._calls[key]
                        return "refused"
                    if event.kind == "interrupt":
                        call.sequence = event.sequence
                        media = call.media
                        if media is None:
                            return "interrupted" if call.busy else "idle"
                    else:
                        if call.busy:
                            return "busy"
                        call.sequence, call.busy = event.sequence, True
        except sqlite3.Error:
            return "unavailable"

        if event.kind in ("interrupt", "hangup"):
            prefix = "closed-" if event.kind == "hangup" else ""
            try:
                stopped = self._media.stop_through(media)
            except Exception:
                return prefix + "stop-unknown"
            if stopped is not True:
                return prefix + "stop-unconfirmed"
            with self._lock:
                if call.media == media:
                    call.media = None
            return "closed" if event.kind == "hangup" else "interrupted"

        def current():
            authorized = self._grant(event.account, event.caller, event.call, event.call_started)
            with self._lock:
                if self._calls.get(key) is not call or not call.busy or call.sequence != event.sequence:
                    return False
                if (authorized != call.grant or self._now() >= event.call_started + _CALL_WINDOW_SECONDS
                        or not self._is_open(key)):
                    del self._calls[key]
                    return False
                return True

        try:
            if not current():
                return "refused"
            handler = self._handlers[call.grant.route]
            if type(handler) is MessagesVoiceHandoff and handler.voice_route != call.grant.route:
                return "refused"
            reply = handler(event.transcript, current)
            if type(reply) is _ScopedReply:
                scoped = reply
                call_current = current

                def current():
                    try:
                        return call_current() and scoped.current() is True and call_current()
                    except Exception:
                        return False

                reply = scoped.text
            if not current():
                return "refused"
            if type(reply) is not str or len(reply) > 8000 or not reply.strip():
                return "unavailable"
            try:
                if self._media is None:
                    outcome = self._deliver(call.grant.route, event.call, event.sequence, reply, current)
                else:
                    media = VoiceMedia(call.grant.route, event.call, event.call_started, event.sequence)
                    with self._lock:
                        if self._calls.get(key) is not call or call.sequence != event.sequence:
                            return "refused"
                        call.media = media
                    outcome = self._media.deliver(media, reply, current)
            except Exception:
                return "outcome-unknown"
            if outcome is True:
                return "handled"
            if outcome is not False:
                return "outcome-unknown"
            return "unavailable" if current() else "refused"
        except Exception:
            return "unavailable"
        finally:
            with self._lock:
                call.busy = False


class RenderedVoiceDelivery:
    """Render a reply locally and pass the clip only to its exact call transport."""

    def __init__(self, *, sessions, submit, stop_through=None):
        self._sessions = dict(sessions)
        self._submit = submit
        self.stop_through = stop_through

    def _render(self, route, reply, current):
        session = self._sessions.get(route)
        if session is None or not current():
            return None
        try:
            clip = session.generate(reply)
        except Exception:
            return None
        return clip if current() else None

    def __call__(self, route, call, sequence, reply, current):
        clip = self._render(route, reply, current)
        return False if clip is None else self._submit(route, call, sequence, clip, current)

    def deliver(self, media, reply, current):
        clip = self._render(media.route, reply, current)
        return False if clip is None else self._submit(media, clip, current)
