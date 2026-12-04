"""Account-bound Twilio turn-taking calls, with durable dispatch and turn fencing.

This adapter emits real TwiML and calls injected Twilio SDK methods. It does not
provision numbers, choose credentials, open a listener, or claim live acceptance.
The owner supplies bounded SDK transports, current permissions/contact policy,
one-time PIN verification, and the same assistant callback used by SMS.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import re
import secrets
import sqlite3
import threading
import time
from urllib.parse import urlsplit
from xml.etree import ElementTree as ET

from .contracts import Evidence, ProviderError
from .profiles import render_event
from .sqlite_reads import read_connection
from .store import VOICE_HANDOFF_DELIVERED_WITHOUT_ROUTE, VOICE_HANDOFF_STALE_QUESTION_REPLIES

_ACCOUNT = re.compile(r"AC[0-9a-fA-F]{32}")
_CALL = re.compile(r"CA[0-9a-fA-F]{32}")
_PHONE = re.compile(r"\+[1-9][0-9]{7,14}")
_OPERATION = re.compile(r"[a-f0-9]{32}")
_SIGNATURE = re.compile(r"[A-Za-z0-9+/=]{1,128}")
_TERMINAL = {"completed", "busy", "failed", "no-answer", "canceled"}
_STATUSES = _TERMINAL | {"queued", "initiated", "ringing", "in-progress"}
_TRIAL_LINKS = 8  # Leave room below the carrier's ten-hop limit, including call entry.
_TRIAL_FINAL_RESULT_WAIT = 1.5  # Last admitted webhook; no extra carrier redirect.
_PENDING_HANDOFF = {"waiting", "running", "submitted"}
_HANDOFF_UNCERTAIN_REPLY = "I couldn't verify the text handoff. We can stay on the call."


def _xml(root):
    return ET.tostring(root, encoding="unicode", short_empty_elements=True)


def _hangup(message=None):
    root = ET.Element("Response")
    if message:
        ET.SubElement(root, "Say", voice="woman", language="en-US").text = message
    ET.SubElement(root, "Hangup")
    return _xml(root)


def _field(value, name):
    return value.get(name) if isinstance(value, dict) else getattr(value, name, None)


def _valid_reply(reply):
    return type(reply) is str and bool(reply.strip()) and len(reply) <= 3000 and "\x00" not in reply


def voice_journal_path(state_directory, account_id, provider):
    suffix = ".bandwidth.sqlite3" if provider == "bandwidth" else ".sqlite3"
    return Path(state_directory) / "voice" / (account_id + suffix)


class VoiceTurnAdapter(ABC):
    """Durable PIN and turn state shared by owner call transports."""

    call_pattern: re.Pattern[str]

    @staticmethod
    @abstractmethod
    def _hangup(message=None):
        """Render a terminal response, optionally with speech."""

    @abstractmethod
    def _gather(self, call_sid, sequence, text, *, ready_reply=False, handoff_wait=False):
        """Render a prompt and collect speech for the next turn."""

    @abstractmethod
    def _waiting(self, call_sid, sequence, *, pause=1, poll=None, announce=False):
        """Render a repeat check for an outstanding turn."""

    def __init__(
        self,
        database,
        *,
        account_sid,
        owner_number,
        service_number,
        public_base_url,
        account_pattern,
        route_binding=None,
        authorized,
        verify_pin,
        handle_turn,
        reply_authorized=None,
        handoff_state=None,
        refresh_reply=None,
        cache_replies=True,
        clock=time.time,
        turn_timeout=45,
        max_call_seconds=300,
        max_parallel_turns=2,
        trial_mode=False,
    ):
        parsed = urlsplit(public_base_url)
        if (
            not account_pattern.fullmatch(account_sid)
            or not _PHONE.fullmatch(owner_number)
            or not _PHONE.fullmatch(service_number)
            or owner_number == service_number
            or parsed.scheme != "https"
            or not parsed.hostname
            or parsed.username
            or parsed.password
            or parsed.query
            or parsed.fragment
            or parsed.path not in ("", "/")
            or not all(callable(fn) for fn in (authorized, verify_pin, handle_turn, clock))
            or reply_authorized is not None
            and not callable(reply_authorized)
            or handoff_state is not None
            and not callable(handoff_state)
            or refresh_reply is not None
            and not callable(refresh_reply)
            or type(cache_replies) is not bool
            or not cache_replies
            and refresh_reply is None
            or not 1 <= turn_timeout <= 120
            or not 30 <= max_call_seconds <= 3600
            or not 1 <= max_parallel_turns <= 8
            or type(trial_mode) is not bool
        ):
            raise ValueError("invalid voice configuration")
        self.account_sid = account_sid
        self.owner_number, self.service_number = owner_number, service_number
        self.base_url = public_base_url.rstrip("/")
        self.database = Path(database)
        self.database.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.authorized, self.verify_pin, self.handle_turn = authorized, verify_pin, handle_turn
        self.reply_authorized = reply_authorized
        self.handoff_state = handoff_state
        self.refresh_reply = refresh_reply
        self.cache_replies = cache_replies
        self.clock = clock
        self.turn_timeout, self.max_call_seconds = turn_timeout, max_call_seconds
        self.trial_mode = trial_mode
        self._instance = secrets.token_hex(16)
        self._slots = threading.BoundedSemaphore(max_parallel_turns)
        self._closed = threading.Event()
        self._threads_lock = threading.Lock()
        self._threads = set()
        route = [account_sid, owner_number, service_number, self.base_url]
        if route_binding is not None:
            route.append(route_binding)
        binding = hashlib.sha256(json.dumps(route).encode()).hexdigest()
        with self._db() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS voice_binding (id INTEGER PRIMARY KEY, value TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS voice_dispatch (
                    operation TEXT PRIMARY KEY, state TEXT NOT NULL, call_sid TEXT UNIQUE,
                    attempts INTEGER NOT NULL, created REAL NOT NULL, updated REAL NOT NULL);
                CREATE TABLE IF NOT EXISTS voice_calls (
                    call_sid TEXT PRIMARY KEY, direction TEXT NOT NULL, operation TEXT,
                    state TEXT NOT NULL, authenticated INTEGER NOT NULL DEFAULT 0,
                    auth_attempted INTEGER NOT NULL DEFAULT 0, sequence INTEGER NOT NULL DEFAULT 0,
                    epoch INTEGER NOT NULL DEFAULT 0, expires REAL NOT NULL);
                CREATE TABLE IF NOT EXISTS voice_turns (
                    call_sid TEXT NOT NULL, sequence INTEGER NOT NULL, fingerprint TEXT NOT NULL,
                    state TEXT NOT NULL, worker TEXT NOT NULL, epoch INTEGER NOT NULL,
                    deadline REAL NOT NULL, reply TEXT, PRIMARY KEY(call_sid, sequence));
                CREATE TABLE IF NOT EXISTS voice_media_offers (
                    call_sid TEXT PRIMARY KEY, epoch INTEGER NOT NULL);
                CREATE TABLE IF NOT EXISTS voice_trial_links (
                    call_sid TEXT NOT NULL, target TEXT NOT NULL, pause INTEGER NOT NULL,
                    PRIMARY KEY(call_sid,target));
                CREATE TABLE IF NOT EXISTS voice_handoff_waits (
                    call_sid TEXT NOT NULL, sequence INTEGER NOT NULL, outcome TEXT NOT NULL,
                    PRIMARY KEY(call_sid,sequence));
            """)
            db.execute("INSERT OR IGNORE INTO voice_binding VALUES (1, ?)", (binding,))
            if db.execute("SELECT value FROM voice_binding WHERE id=1").fetchone()[0] != binding:
                raise ValueError("voice journal belongs to a different route")
            if not self.cache_replies:
                db.execute("PRAGMA secure_delete=ON")
                db.execute("UPDATE voice_turns SET reply=NULL WHERE reply IS NOT NULL")

    @contextmanager
    def _db(self, *, read_only=False):
        db = sqlite3.connect(self.database, timeout=5)
        db.row_factory = sqlite3.Row
        try:
            db.execute("PRAGMA busy_timeout=5000")
            db.execute("BEGIN" if read_only else "BEGIN IMMEDIATE")
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    def _permit(self, identity, operation):
        if self._closed.is_set():
            return False
        try:
            return self.authorized(identity, operation) is True
        except Exception:
            return False

    def _timestamp(self):
        return datetime.fromtimestamp(self.clock(), timezone.utc).isoformat()

    def _live(self, call):
        return call["state"] == "open" and self.clock() < call["expires"]

    def _reserve_media(self, call_sid):
        """Reserve one stream on a live PIN-authenticated call before its first turn."""
        if (
            type(call_sid) is not str
            or not self.call_pattern.fullmatch(call_sid)
            or not self._permit(call_sid, "voice.turn")
        ):
            raise ProviderError("voice-media-refused")
        with self._db() as db:
            call = db.execute("SELECT * FROM voice_calls WHERE call_sid=?", (call_sid,)).fetchone()
            if (
                not call
                or not self._live(call)
                or not call["authenticated"]
                or call["sequence"] != 0
                or self._trial_call(db, call_sid)
            ):
                raise ProviderError("voice-media-refused")
            epoch = call["epoch"]
            if not db.execute(
                "INSERT OR IGNORE INTO voice_media_offers VALUES (?,?)", (call_sid, epoch)
            ).rowcount:
                raise ProviderError("voice-media-already-offered")

        def authorized():
            if not self._permit(call_sid, "voice.turn"):
                return False
            with read_connection(self.database, timeout=5) as db:
                row = db.execute(
                    "SELECT c.* FROM voice_calls c JOIN voice_media_offers m USING(call_sid) "
                    "WHERE c.call_sid=? AND c.epoch=? AND m.epoch=c.epoch AND c.authenticated=1 AND c.sequence=0",
                    (call_sid, epoch),
                ).fetchone()
                return bool(row and self._live(row))

        return authorized

    def _trial_call(self, db, call_sid):
        return (
            db.execute(
                "SELECT 1 FROM voice_trial_links WHERE call_sid=? AND target='auth'", (call_sid,)
            ).fetchone()
            is not None
        )

    def _link(self, db, call_sid, target):
        row = db.execute(
            "SELECT pause FROM voice_trial_links WHERE call_sid=? AND target=?", (call_sid, target)
        ).fetchone()
        return row[0] if row else None

    def _links_left(self, db, call_sid):
        return (
            _TRIAL_LINKS
            - db.execute("SELECT COUNT(*) FROM voice_trial_links WHERE call_sid=?", (call_sid,)).fetchone()[0]
        )

    def _reserve_link(self, db, call_sid, target, pause=0):
        existing = self._link(db, call_sid, target)
        if existing is not None:
            return existing
        if self._links_left(db, call_sid) <= 0:
            return None
        db.execute("INSERT INTO voice_trial_links VALUES (?,?,?)", (call_sid, target, pause))
        return pause

    def _trial_wait(self, db, call, turn, poll):
        sid, sequence = call["call_sid"], turn["sequence"]
        remaining = self._links_left(db, sid)
        seconds = max(1, math.ceil(min(turn["deadline"], call["expires"]) - self.clock()))
        if poll == 0 and remaining >= 2:
            seconds = min(seconds, 6)
        elif poll == 1 and remaining >= 2:
            seconds = min(seconds, 26)
        pause = self._reserve_link(db, sid, f"result:{sequence}:{poll + 1}", seconds)
        if pause is None:
            db.execute(
                "UPDATE voice_turns SET state='interrupted',reply=NULL WHERE call_sid=? AND sequence=?",
                (sid, sequence),
            )
            return self._hangup("I'm out of time on this call. Check activity before repeating the request.")
        return self._waiting(sid, sequence, pause=min(pause, seconds), poll=poll + 1, announce=poll == 1)

    def _open_call(self, db, call_sid, direction, operation=None):
        opened = db.execute(
            "INSERT OR IGNORE INTO voice_calls(call_sid,direction,operation,state,expires) "
            "VALUES (?,?,?,'open',?)",
            (call_sid, direction, operation, self.clock() + self.max_call_seconds),
        ).rowcount
        if opened and self.trial_mode:
            self._reserve_link(db, call_sid, "auth")
        return db.execute("SELECT * FROM voice_calls WHERE call_sid=?", (call_sid,)).fetchone()

    def _authenticate_call(self, call, digits, *, verify_replay=None, on_authenticated=None):
        sid = call["call_sid"]

        def authenticated():
            if on_authenticated is not None:
                return on_authenticated(sid)
            return self._gather(sid, 1, "How can I help?")

        if not self._live(call) or not self._permit(sid, "voice.authenticate"):
            self.close_call(sid)
            return self._hangup()
        with self._db() as db:
            # Reserve before invoking the one-time verifier. A crash fails closed.
            changed = db.execute(
                "UPDATE voice_calls SET auth_attempted=1 WHERE call_sid=? "
                "AND auth_attempted=0 AND state='open'",
                (sid,),
            ).rowcount
            if not changed:
                current = db.execute("SELECT * FROM voice_calls WHERE call_sid=?", (sid,)).fetchone()
                replay = current["authenticated"] and current["sequence"] == 0
        if not changed:
            if replay and verify_replay is not None:
                replay = verify_replay(sid, digits)
            return authenticated() if replay else self._hangup()
        try:
            passed = bool(re.fullmatch(r"[0-9]{6}", digits)) and self.verify_pin(sid, digits) is True
        except Exception:
            passed = False
        if not passed or not self._permit(sid, "voice.authenticate"):
            self.close_call(sid)
            return self._hangup("I couldn't verify the call code.")
        with self._db() as db:
            changed = db.execute(
                "UPDATE voice_calls SET authenticated=1 WHERE call_sid=? AND state='open' AND expires>?",
                (sid, self.clock()),
            ).rowcount
        return authenticated() if changed else self._hangup()

    def _wait_trial_final_result(self, sid, sequence):
        """Bound the final admitted webhook's local wait without a ninth hop.

        Concurrent duplicate webhooks share the same immutable turn row. They
        must not mark it interrupted merely because the original worker hasn't
        completed its journal transaction within the ordinary 200 ms wait.
        The later renderer still checks authorization, epoch, call expiry,
        sequence, turn deadline and verified receipt. This is read-only waiting.
        """
        end = time.monotonic() + _TRIAL_FINAL_RESULT_WAIT
        while not self._closed.is_set():
            remaining = end - time.monotonic()
            if remaining <= 0:
                return
            try:
                with read_connection(self.database, timeout=min(0.1, remaining)) as db:
                    row = db.execute(
                        "SELECT t.state,t.deadline,c.expires,c.state AS call_state,c.sequence "
                        "FROM voice_turns t JOIN voice_calls c USING(call_sid) "
                        "WHERE t.call_sid=? AND t.sequence=?",
                        (sid, sequence),
                    ).fetchone()
                if (
                    row is None or row["state"] != "running" or row["call_state"] != "open"
                    or row["sequence"] != sequence or self.clock() >= min(row["deadline"], row["expires"])
                ):
                    return
            except sqlite3.OperationalError:
                # A busy local journal is not evidence of completion.
                pass
            self._closed.wait(min(0.025, max(0, end - time.monotonic())))

    def _submit_turn(self, call, sequence, speech, *, note_turn=None, handoff_wait=False):
        sid = call["call_sid"]
        if not self._live(call) or not call["authenticated"] or not self._permit(sid, "voice.turn"):
            self.close_call(sid)
            return self._hangup()
        text = speech.strip()
        if handoff_wait and not text:
            return self._render_result(sid, sequence - 1, None, after_handoff_wait=True)
        with self._db() as db:
            current = db.execute("SELECT * FROM voice_calls WHERE call_sid=?", (sid,)).fetchone()
            if not self._live(current):
                return self._hangup()
            if db.execute("SELECT 1 FROM voice_media_offers WHERE call_sid=?", (sid,)).fetchone():
                return self._hangup()
            trial = self._trial_call(db, sid)
            final_trial_link = trial and self._links_left(db, sid) == 0
            if handoff_wait:
                if self._handoff_wait(db, sid, sequence - 1) in {None, "skipped"}:
                    raise ProviderError("voice-stale-turn")
            elif trial and self._link(db, sid, f"turn:{sequence}") is None:
                raise ProviderError("voice-stale-turn")
            if not text or len(text) > 2000 or sequence > 100:
                if current["sequence"] + 1 != sequence:
                    raise ProviderError("voice-stale-turn")
                self._close_call(db, sid)
                return self._hangup()
            fingerprint = hashlib.sha256(text.encode("utf-8")).hexdigest()
            existing = db.execute(
                "SELECT * FROM voice_turns WHERE call_sid=? AND sequence=?", (sid, sequence)
            ).fetchone()
            if existing:
                if existing["fingerprint"] != fingerprint:
                    raise ProviderError("voice-turn-conflict")
            else:
                if current["sequence"] + 1 != sequence:
                    raise ProviderError("voice-stale-turn")
                if not self._slots.acquire(blocking=False):
                    return self._hangup("I'm busy right now. Please try again later.")
                try:
                    db.execute(
                        "INSERT INTO voice_turns VALUES (?,?,?,'running',?,?,?,NULL)",
                        (
                            sid,
                            sequence,
                            fingerprint,
                            self._instance,
                            current["epoch"],
                            self.clock() + self.turn_timeout,
                        ),
                    )
                    db.execute("UPDATE voice_calls SET sequence=? WHERE call_sid=?", (sequence, sid))
                except BaseException:
                    self._slots.release()
                    raise
        if existing:
            if final_trial_link:
                self._wait_trial_final_result(sid, sequence)
            return self._render_result(sid, sequence, 0) if trial else self._waiting(sid, sequence)
        thread = threading.Thread(target=self._run_turn, args=(sid, sequence, text), daemon=True)
        with self._threads_lock:
            self._threads.add(thread)
        try:
            if note_turn is not None:
                note_turn(sid, sequence)
            thread.start()
        except BaseException:
            with self._threads_lock:
                self._threads.discard(thread)
            self._slots.release()
            with self._db() as db:
                db.execute(
                    "UPDATE voice_turns SET state='failed' WHERE call_sid=? AND sequence=?", (sid, sequence)
                )
            raise
        if trial:
            if final_trial_link:
                self._wait_trial_final_result(sid, sequence)
            else:
                thread.join(timeout=0.2)
            return self._render_result(sid, sequence, 0)
        return self._waiting(sid, sequence)

    def _current(self, sid, sequence):
        if not self._permit(sid, "voice.turn"):
            return False
        with self._db() as db:
            row = db.execute(
                "SELECT t.state,t.worker,t.deadline,t.epoch,c.epoch AS call_epoch,"
                "c.sequence,c.state AS call_state,c.expires,c.authenticated "
                "FROM voice_turns t JOIN voice_calls c USING(call_sid) "
                "WHERE t.call_sid=? AND t.sequence=?",
                (sid, sequence),
            ).fetchone()
        return bool(
            row
            and row["state"] == "running"
            and row["worker"] == self._instance
            and row["call_state"] == "open"
            and row["authenticated"]
            and row["sequence"] == sequence
            and row["epoch"] == row["call_epoch"]
            and self.clock() < min(row["deadline"], row["expires"])
        )

    def _run_turn(self, sid, sequence, text):
        try:

            def current():
                return self._current(sid, sequence)

            if not current():
                return
            # The event identity is stable across HTTP redelivery and process restarts.
            event_id = "voice:" + hashlib.sha256(f"{self.account_sid}:{sid}:{sequence}".encode()).hexdigest()
            reply = self.handle_turn(text, event_id, current)
            if (
                not _valid_reply(reply)
                or not current()
                or not self._permit(sid, "voice.reply")
                or not self._context_current(sid, sequence)
            ):
                raise ProviderError("voice-turn-unavailable")
            with self._db() as db:
                db.execute(
                    "UPDATE voice_turns SET state='ready',reply=? WHERE call_sid=? AND sequence=? "
                    "AND state='running' AND worker=? AND deadline>? AND epoch=(SELECT epoch "
                    "FROM voice_calls WHERE call_sid=? AND state='open' AND sequence=?)",
                    (
                        reply if self.cache_replies else None,
                        sid,
                        sequence,
                        self._instance,
                        self.clock(),
                        sid,
                        sequence,
                    ),
                )
        except Exception:
            with self._db() as db:
                db.execute(
                    "UPDATE voice_turns SET state='failed',reply=NULL WHERE call_sid=? AND sequence=? "
                    "AND state='running' AND worker=?",
                    (sid, sequence, self._instance),
                )
        finally:
            self._slots.release()
            with self._threads_lock:
                self._threads.discard(threading.current_thread())

    @staticmethod
    def _handoff_wait(db, sid, sequence):
        row = db.execute(
            "SELECT outcome FROM voice_handoff_waits WHERE call_sid=? AND sequence=?", (sid, sequence)
        ).fetchone()
        return row[0] if row else None

    def _handoff_decision(self, sid, sequence, state, *, trial, after_wait):
        with self._db() as db:
            prior = self._handoff_wait(db, sid, sequence)
            if after_wait and prior is None:
                raise ProviderError("voice-stale-turn")
            if prior is not None and prior != "listening":
                return "uncertain" if prior == "skipped" else prior
            if state in _PENDING_HANDOFF and not after_wait:
                if prior is None:
                    if trial:
                        next_turn = f"turn:{sequence + 1}"
                        # Leave room for ordinary speech if delivery is still unconfirmed.
                        required = 1 if self._link(db, sid, next_turn) is not None else 2
                        if self._links_left(db, sid) < required:
                            db.execute(
                                "INSERT INTO voice_handoff_waits VALUES (?,?,'skipped')", (sid, sequence)
                            )
                            return "uncertain"
                        self._reserve_link(db, sid, f"handoff:{sequence + 1}")
                    db.execute("INSERT INTO voice_handoff_waits VALUES (?,?,'listening')", (sid, sequence))
                return "listening"
            if prior == "listening" and state != "delivered":
                # After the listening window, late receipts still update the text
                # journal but may no longer take the caller out of voice.
                state = state if state is not None and state not in _PENDING_HANDOFF else "uncertain"
                db.execute(
                    "UPDATE voice_handoff_waits SET outcome=? WHERE call_sid=? AND sequence=?",
                    (state, sid, sequence),
                )
            return state

    def _render_result(self, sid, sequence, poll, *, after_handoff_wait=False):
        if not self._permit(sid, "voice.reply"):
            self.close_call(sid)
            return self._hangup()
        with self._db() as db:
            call = db.execute("SELECT * FROM voice_calls WHERE call_sid=?", (sid,)).fetchone()
            turn = db.execute(
                "SELECT * FROM voice_turns WHERE call_sid=? AND sequence=?", (sid, sequence)
            ).fetchone()
            if not call or not self._live(call) or not call["authenticated"]:
                self._close_call(db, sid)
                return self._hangup()
            if turn is None or call["sequence"] != sequence:
                return self._hangup()
            trial = self._trial_call(db, sid)
            if after_handoff_wait:
                if turn["state"] != "ready" or self._handoff_wait(db, sid, sequence) in {None, "skipped"}:
                    raise ProviderError("voice-stale-turn")
            elif trial:
                if poll is None or (poll and self._link(db, sid, f"result:{sequence}:{poll}") is None):
                    raise ProviderError("voice-stale-poll")
            elif poll is not None:
                raise ProviderError("voice-stale-poll")
            if turn["state"] == "running":
                if (
                    turn["deadline"] <= self.clock()
                    or turn["worker"] != self._instance
                    or turn["epoch"] != call["epoch"]
                ):
                    db.execute(
                        "UPDATE voice_turns SET state='interrupted',reply=NULL "
                        "WHERE call_sid=? AND sequence=?",
                        (sid, sequence),
                    )
                    state = "interrupted"
                else:
                    return self._trial_wait(db, call, turn, poll) if trial else self._waiting(sid, sequence)
            else:
                state = turn["state"]
        if state == "ready" and turn["epoch"] == call["epoch"]:
            if not self._context_current(sid, sequence):
                with self._db() as db:
                    changed = db.execute(
                        "UPDATE voice_turns SET state='interrupted',reply=NULL "
                        "WHERE call_sid=? AND sequence=? AND state IN ('ready','interrupted') AND epoch=("
                        "SELECT epoch FROM voice_calls WHERE call_sid=? AND sequence=? AND state='open' "
                        "AND authenticated=1 AND expires>?)",
                        (sid, sequence, sid, sequence, self.clock()),
                    ).rowcount
                if changed:
                    return self._gather(
                        sid, sequence + 1, "That reply is no longer available. Please ask again."
                    )
                return self._hangup()
            handoff = self.handoff_state(sid, sequence) if self.handoff_state is not None else None
            decision = (
                self._handoff_decision(sid, sequence, handoff, trial=trial, after_wait=after_handoff_wait)
                if handoff is not None or after_handoff_wait
                else None
            )
            reply = turn["reply"]
            if self.refresh_reply is not None and (
                decision is None
                or (not self.cache_replies and decision == "listening" and handoff != "submitted")
            ):
                refreshed = self.refresh_reply(sid, sequence)
                if refreshed is not None:
                    if not _valid_reply(refreshed):
                        raise ProviderError("voice-turn-unavailable")
                    reply = refreshed
            if decision == "listening" and handoff == "submitted":
                reply = "The text is awaiting delivery."
            elif decision == "delivered":
                if self._reply_current(sid, sequence, end_for_handoff=True):
                    return self._hangup("The text was delivered. We can continue there.")
                # A concurrent result can keep the call open while the receipt arrives.
                reply = _HANDOFF_UNCERTAIN_REPLY
            elif decision in VOICE_HANDOFF_STALE_QUESTION_REPLIES:
                reply = render_event(VOICE_HANDOFF_STALE_QUESTION_REPLIES[decision], channel="voice")
            elif decision == VOICE_HANDOFF_DELIVERED_WITHOUT_ROUTE:
                reply = (
                    "The text was delivered. That thread is unavailable right now. We can stay on the call."
                )
            elif decision == "uncertain":
                reply = _HANDOFF_UNCERTAIN_REPLY
            elif decision == "unavailable":
                reply = "The text thread is unavailable right now. We can stay on the call."
            elif decision not in {None, "listening"}:
                reply = "The text handoff couldn't go through. We can stay on the call."
            if not _valid_reply(reply):
                return self._hangup()
            return self._gather(
                sid, sequence + 1, reply, ready_reply=True, handoff_wait=decision == "listening"
            )
        return self._gather(
            sid,
            sequence + 1,
            "That turn did not complete. Check activity before repeating an action. What next?",
        )

    def _reply_current(self, sid, sequence, *, end_for_handoff=False):
        if not self._permit(sid, "voice.reply") or not self._context_current(sid, sequence):
            return False
        with self._db() as db:
            row = db.execute(
                "SELECT t.state,t.epoch,c.epoch AS call_epoch,c.sequence,c.state AS call_state,"
                "c.authenticated,c.expires FROM voice_turns t JOIN voice_calls c USING(call_sid) "
                "WHERE t.call_sid=? AND t.sequence=?",
                (sid, sequence),
            ).fetchone()
            current = bool(
                row
                and row["state"] == "ready"
                and row["epoch"] == row["call_epoch"]
                and row["sequence"] == sequence
                and row["call_state"] == "open"
                and row["authenticated"]
                and self.clock() < row["expires"]
            )
            if current and end_for_handoff:
                if self._handoff_wait(db, sid, sequence) not in {None, "listening"}:
                    return False
                db.execute(
                    "UPDATE voice_turns SET state='handed-off',reply=NULL WHERE call_sid=? AND sequence=?",
                    (sid, sequence),
                )
                self._close_call(db, sid)
            return current

    def _context_current(self, sid, sequence):
        if self.reply_authorized is None:
            return True
        try:
            return self.reply_authorized(sid, sequence) is True
        except Exception:
            return False

    def interrupt(self, call_sid):
        """Invalidate pending replies; this cannot retract provider audio already submitted."""
        with self._db() as db:
            changed = db.execute(
                "UPDATE voice_calls SET epoch=epoch+1 WHERE call_sid=? AND state='open'", (call_sid,)
            ).rowcount
            db.execute(
                "UPDATE voice_turns SET state='cancelled',reply=NULL "
                "WHERE call_sid=? AND state IN ('running','ready')",
                (call_sid,),
            )
        return bool(changed)

    def close_call(self, call_sid):
        with self._db() as db:
            self._close_call(db, call_sid)

    def _close_call(self, db, call_sid):
        db.execute(
            "UPDATE voice_calls SET state='closed',epoch=epoch+1 WHERE call_sid=? AND state='open'",
            (call_sid,),
        )
        db.execute(
            "UPDATE voice_turns SET state='cancelled',reply=NULL "
            "WHERE call_sid=? AND state IN ('running','ready')",
            (call_sid,),
        )

    def close(self):
        """Invalidate local pending work. No claim that provider audio has stopped."""
        self._closed.set()
        with self._db() as db:
            db.execute(
                "UPDATE voice_turns SET state='cancelled',reply=NULL WHERE worker=? "
                "AND state IN ('running','ready')",
                (self._instance,),
            )
        with self._threads_lock:
            threads = tuple(self._threads)
        deadline = time.monotonic() + 2
        for thread in threads:
            if thread is not threading.current_thread():
                thread.join(max(0, deadline - time.monotonic()))


class TwilioVoiceAdapter(VoiceTurnAdapter):
    """One account/owner/service-number binding, suitable for a pilot service.

    ``authorized(identity, operation)`` must return True for current permissions
    and contact policy. Before dialing, identity is the dispatch operation ID;
    thereafter it is CallSid. Operations: voice.outbound, voice.inbound,
    voice.authenticate, voice.turn, voice.reply, voice.audit. The read-only audit
    grant need not require an unexpired conversation session.

    ``verify_pin(call_sid, digits)`` must atomically consume an unexpired,
    account-bound challenge. It must not accept a static global PIN.

    ``handle_turn(text, event_id, current)`` returns reply text. Its shared task
    executor must check current() before any tool effect, not merely the prompt.
    The optional ``handoff_state(call_sid, sequence)`` reads the durable text
    outcome for that exact turn. Reply wording cannot close the call.
    The optional ``refresh_reply(call_sid, sequence)`` returns updated host
    presentation or None to use the cached reply. It does not run tools.
    Threads are bounded; no transcript or PIN is written to this journal.
    """

    _hangup = staticmethod(_hangup)
    call_pattern = _CALL

    def __init__(self, database, *, validate, create, fetch, **options):
        if not all(callable(fn) for fn in (validate, create, fetch)):
            raise ValueError("invalid voice configuration")
        self.validate, self.create, self.fetch = validate, create, fetch
        super().__init__(database, account_pattern=_ACCOUNT, **options)

    def _verify(self, url, params, signature, *, expected_url, direction=None):
        if (
            url != expected_url
            or not isinstance(signature, str)
            or not _SIGNATURE.fullmatch(signature)
            or type(params) is not dict
            or len(params) > 64
            or any(
                type(k) is not str
                or type(v) is not str
                or len(k) > 128
                or len(v) > 4096
                or "\x00" in k
                or "\x00" in v
                for k, v in params.items()
            )
            or params.get("AccountSid") != self.account_sid
            or not _CALL.fullmatch(params.get("CallSid", ""))
        ):
            raise ProviderError("voice-invalid-request")
        try:
            valid = self.validate(expected_url, params, signature) is True
        except Exception:
            valid = False
        if not valid:
            raise ProviderError("voice-invalid-signature")
        direction = direction or params.get("Direction")
        pair = (
            (self.owner_number, self.service_number)
            if direction == "inbound"
            else (self.service_number, self.owner_number)
            if direction == "outbound-api"
            else None
        )
        if (
            pair is None
            or (params.get("From"), params.get("To")) != pair
            or params.get("Direction", direction) != direction
        ):
            raise ProviderError("voice-invalid-route")
        return params["CallSid"]

    def _bound_request(self, url, params, signature, endpoint, *, with_turn=False):
        query = r"call=(CA[0-9a-fA-F]{32})" + (r"&turn=([1-9][0-9]{0,2})" if with_turn else "")
        if endpoint == "/voice/result":
            query += r"(?:&poll=([1-8]))?"
        elif endpoint == "/voice/turn":
            query += r"(?:&handoff=(1))?"
        match = re.fullmatch(re.escape(self.base_url + endpoint + "?") + query, url)
        if match is None:
            raise ProviderError("voice-invalid-route")
        call_sid = match[1]
        with self._db() as db:
            call = db.execute("SELECT * FROM voice_calls WHERE call_sid=?", (call_sid,)).fetchone()
        if call is None:
            raise ProviderError("voice-unknown-call")
        verified = self._verify(url, params, signature, expected_url=url, direction=call["direction"])
        if verified != call_sid:
            raise ProviderError("voice-invalid-route")
        marker = int(match[3]) if match.lastindex == 3 else None
        return call, int(match[2]) if with_turn else None, marker

    def prepare_media(self, call_sid):
        """Reserve one streaming lane after the signed PIN handshake."""
        from .twilio_media import MediaOffer

        return MediaOffer(
            "wss://" + self.base_url.removeprefix("https://") + "/voice/media",
            self.account_sid,
            call_sid,
            authorized=self._reserve_media(call_sid),
            validate=self.validate,
        )

    def _pin_prompt(self, call_sid):
        root = ET.Element("Response")
        gather = ET.SubElement(
            root,
            "Gather",
            input="dtmf",
            numDigits="6",
            timeout="12",
            action=self.base_url + "/voice/auth?call=" + call_sid,
            method="POST",
            actionOnEmptyResult="true",
        )
        ET.SubElement(
            gather, "Say", voice="woman", language="en-US"
        ).text = "I'm Vance, your AI assistant. Enter your current six digit call code."
        ET.SubElement(root, "Hangup")
        return _xml(root)

    def _gather(self, call_sid, sequence, text, *, ready_reply=False, handoff_wait=False):
        reserved = True
        with self._db(read_only=True) as db:
            trial = self._trial_call(db, call_sid)
        if trial:
            with self._db() as db:
                call = db.execute("SELECT * FROM voice_calls WHERE call_sid=?", (call_sid,)).fetchone()
                if not call or not self._live(call) or call["sequence"] != sequence - 1:
                    return _hangup()
                reserved = handoff_wait or self._reserve_link(db, call_sid, f"turn:{sequence}") is not None
        current = (
            self._reply_current(call_sid, sequence - 1)
            if ready_reply
            else self._permit(call_sid, "voice.reply")
        )
        if not current:
            return _hangup()
        if not reserved:
            return _hangup(text)
        root = ET.Element("Response")
        gather = ET.SubElement(
            root,
            "Gather",
            input="speech",
            timeout="10",
            speechTimeout="auto",
            action=f"{self.base_url}/voice/turn?call={call_sid}&turn={sequence}"
            + ("&handoff=1" if handoff_wait else ""),
            method="POST",
            actionOnEmptyResult="true",
            language="en-US",
        )
        ET.SubElement(gather, "Say", voice="woman", language="en-US").text = text
        ET.SubElement(root, "Hangup")
        return _xml(root)

    def _waiting(self, call_sid, sequence, *, pause=1, poll=None, announce=False):
        root = ET.Element("Response")
        if announce:
            ET.SubElement(root, "Say", voice="woman", language="en-US").text = "I'm still working on that."
        ET.SubElement(root, "Pause", length=str(pause))
        query = f"call={call_sid}&turn={sequence}"
        if poll is not None:
            query += f"&poll={poll}"
        ET.SubElement(root, "Redirect", method="POST").text = f"{self.base_url}/voice/result?{query}"
        return _xml(root)

    def inbound(self, url, params, signature):
        operation = None
        if url == self.base_url + "/voice/inbound":
            direction = "inbound"
        else:
            match = re.fullmatch(
                re.escape(self.base_url + "/voice/inbound?operation=") + r"([a-f0-9]{32})", url
            )
            if match is None:
                raise ProviderError("voice-invalid-route")
            operation, direction = match[1], "outbound-api"
        call_sid = self._verify(url, params, signature, expected_url=url, direction=direction)
        if not self._permit(call_sid, "voice.inbound" if operation is None else "voice.outbound"):
            return _hangup()
        with self._db() as db:
            if operation:
                dispatch = db.execute(
                    "SELECT * FROM voice_dispatch WHERE operation=?", (operation,)
                ).fetchone()
                if (
                    dispatch is None
                    or dispatch["state"]
                    not in ({"running", "uncertain", "accepted"} | (_STATUSES - _TERMINAL))
                    or dispatch["call_sid"] not in (None, call_sid)
                ):
                    raise ProviderError("voice-unknown-dispatch")
                db.execute(
                    "UPDATE voice_dispatch SET call_sid=?,state='accepted',updated=? WHERE operation=?",
                    (call_sid, self.clock(), operation),
                )
            call = self._open_call(db, call_sid, direction, operation)
        if (
            not self._live(call)
            or call["direction"] != direction
            or call["operation"] != operation
            or call["auth_attempted"]
        ):
            return _hangup()
        return self._pin_prompt(call_sid)

    def authenticate(self, url, params, signature):
        call, _, _ = self._bound_request(url, params, signature, "/voice/auth")
        return self._authenticate_call(call, params.get("Digits", ""))

    def turn(self, url, params, signature, *, note_turn=None):
        call, sequence, handoff = self._bound_request(url, params, signature, "/voice/turn", with_turn=True)
        speech = params.get("SpeechResult", "")
        return self._submit_turn(
            call, sequence, speech, note_turn=note_turn, handoff_wait=handoff is not None
        )

    def result(self, url, params, signature):
        call, sequence, poll = self._bound_request(url, params, signature, "/voice/result", with_turn=True)
        return self._render_result(call["call_sid"], sequence, poll)

    def _matches_provider_call(self, call):
        return (
            _CALL.fullmatch(_field(call, "sid") or "")
            and _field(call, "account_sid") == self.account_sid
            and _field(call, "from_") == self.service_number
            and _field(call, "to") == self.owner_number
            and _field(call, "direction") == "outbound-api"
        )

    def _evidence(self, operation_id, call_sid, state, **extra):
        return Evidence(
            "twilio",
            "voice.call",
            call_sid,
            self._timestamp(),
            {"operation_id": operation_id, "status": state, "conversation_verified": False, **extra},
        )

    def outbound(self, operation_id):
        """Dial only the configured owner; uncertain dispatches are never redialed."""
        if type(operation_id) is not str or not _OPERATION.fullmatch(operation_id):
            raise ValueError("invalid voice operation")
        if not self._permit(operation_id, "voice.outbound"):
            raise ProviderError("voice-permission-denied")
        with self._db() as db:
            row = db.execute("SELECT * FROM voice_dispatch WHERE operation=?", (operation_id,)).fetchone()
            if row and row["call_sid"]:
                return self._evidence(operation_id, row["call_sid"], row["state"])
            if row and row["state"] in ("running", "uncertain"):
                raise ProviderError("voice-outcome-unknown", uncertain=True)
            if row and (row["state"] != "retryable" or row["attempts"] >= 3):
                raise ProviderError("voice-dispatch-failed")
            if row:
                db.execute(
                    "UPDATE voice_dispatch SET state='running',attempts=attempts+1,updated=? "
                    "WHERE operation=?",
                    (self.clock(), operation_id),
                )
            else:
                db.execute(
                    "INSERT INTO voice_dispatch VALUES (?,'running',NULL,1,?,?)",
                    (operation_id, self.clock(), self.clock()),
                )
        if not self._permit(operation_id, "voice.outbound"):
            self._dispatch_state(operation_id, "cancelled")
            raise ProviderError("voice-permission-denied")
        try:
            call = self.create(
                to=self.owner_number,
                from_=self.service_number,
                url=f"{self.base_url}/voice/inbound?operation={operation_id}",
                method="POST",
                status_callback=f"{self.base_url}/voice/status?operation={operation_id}",
                status_callback_method="POST",
                status_callback_event=["initiated", "ringing", "answered", "completed"],
                timeout=20,
                time_limit=self.max_call_seconds,
            )
        except Exception as error:
            status = getattr(error, "status", None)
            if status == 429:
                self._dispatch_state(operation_id, "retryable")
                raise ProviderError("voice-rate-limited", retryable=True) from None
            if isinstance(status, int) and 400 <= status < 500:
                self._dispatch_state(operation_id, "failed")
                raise ProviderError("voice-provider-refused") from None
            self._dispatch_state(operation_id, "uncertain")
            raise ProviderError("voice-outcome-unknown", uncertain=True) from None
        if not self._matches_provider_call(call):
            self._dispatch_state(operation_id, "uncertain")
            raise ProviderError("voice-outcome-unknown", uncertain=True)
        sid = _field(call, "sid")
        with self._db() as db:
            row = db.execute("SELECT * FROM voice_dispatch WHERE operation=?", (operation_id,)).fetchone()
            if row["call_sid"] not in (None, sid):
                raise ProviderError("voice-receipt-conflict", uncertain=True)
            # A callback may have arrived before the REST response; never downgrade its terminal state.
            state = row["state"] if row["state"] in _TERMINAL else "accepted"
            db.execute(
                "UPDATE voice_dispatch SET state=?,call_sid=?,updated=? WHERE operation=?",
                (state, sid, self.clock(), operation_id),
            )
        return self._evidence(operation_id, sid, state)

    def _dispatch_state(self, operation_id, state):
        with self._db() as db:
            db.execute(
                "UPDATE voice_dispatch SET state=?,updated=? WHERE operation=? AND call_sid IS NULL",
                (state, self.clock(), operation_id),
            )

    def status(self, url, params, signature):
        """Reconcile signed provider state even after revocation; never initiate work."""
        operation = None
        if url == self.base_url + "/voice/status":
            sid = params.get("CallSid", "")
            with self._db() as db:
                call = db.execute("SELECT * FROM voice_calls WHERE call_sid=?", (sid,)).fetchone()
            if call is None or call["direction"] != "inbound":
                raise ProviderError("voice-unknown-call")
            self._verify(url, params, signature, expected_url=url, direction="inbound")
        else:
            match = re.fullmatch(
                re.escape(self.base_url + "/voice/status?operation=") + r"([a-f0-9]{32})", url
            )
            if match is None:
                raise ProviderError("voice-invalid-route")
            operation = match[1]
            sid = self._verify(url, params, signature, expected_url=url, direction="outbound-api")
        state = params.get("CallStatus")
        if state not in _STATUSES:
            raise ProviderError("voice-invalid-status")
        if operation:
            with self._db() as db:
                row = db.execute("SELECT * FROM voice_dispatch WHERE operation=?", (operation,)).fetchone()
                if (
                    row is None
                    or row["call_sid"] not in (None, sid)
                    or (row["call_sid"] is None and row["state"] in ("failed", "cancelled"))
                ):
                    raise ProviderError("voice-unknown-dispatch")
                # First terminal receipt wins; later nonterminal callbacks cannot reopen the call.
                stored = row["state"] if row["state"] in _TERMINAL else state
                db.execute(
                    "UPDATE voice_dispatch SET call_sid=?,state=?,updated=? WHERE operation=?",
                    (sid, stored, self.clock(), operation),
                )
        if state in _TERMINAL:
            self.close_call(sid)
        return self._evidence(operation, sid, state)

    def reconcile(self, operation_id):
        """Fetch an already known CallSid; no guessed lookup or replacement dial."""
        with self._db() as db:
            row = db.execute("SELECT * FROM voice_dispatch WHERE operation=?", (operation_id,)).fetchone()
        if row is None or not row["call_sid"]:
            raise ProviderError("voice-outcome-unknown", uncertain=True)
        if not self._permit(row["call_sid"], "voice.audit"):
            raise ProviderError("voice-permission-denied")
        try:
            call = self.fetch(row["call_sid"])
        except Exception:
            raise ProviderError("voice-status-unavailable", retryable=True) from None
        if not self._matches_provider_call(call) or _field(call, "sid") != row["call_sid"]:
            raise ProviderError("voice-receipt-conflict", uncertain=True)
        state = _field(call, "status")
        if state not in _STATUSES:
            raise ProviderError("voice-invalid-status")
        with self._db() as db:
            db.execute(
                "UPDATE voice_dispatch SET state=?,updated=? WHERE operation=?",
                (state, self.clock(), operation_id),
            )
        if state in _TERMINAL:
            self.close_call(row["call_sid"])
        return self._evidence(
            operation_id,
            row["call_sid"],
            state,
            duration_seconds=_field(call, "duration"),
            provider_price=_field(call, "price"),
            provider_price_unit=_field(call, "price_unit"),
        )
