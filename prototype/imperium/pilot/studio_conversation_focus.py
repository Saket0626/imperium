"""Independent, explicit normal-owner conversational recall boundary.

No authority changes, content deletion, account/Company generation changes,
or task cancellation. The integration must positively bind each new normal
owner turn and its aliases in their original intake transaction. Historical
unmarked events are legacy only until the first explicit focus boundary.
"""

from dataclasses import dataclass
import hmac
import math
import re
import secrets
import sqlite3

from .contracts import ProviderError
from .studio_conversation_activity import _current
from .studio_dialogue_erase import _no_concurrent_owner_context
from .store import utc


VERSION = "studio-conversation-focus-v1"
REVIEW_SECONDS = 90
MAX_SERIAL = 2**53 - 1
SCHEMA = """
CREATE TABLE IF NOT EXISTS normal_conversation_focus (
 account_id TEXT PRIMARY KEY REFERENCES accounts(id), serial INTEGER NOT NULL,
 epoch INTEGER NOT NULL, updated REAL NOT NULL,
 CHECK(serial>0 AND serial<=9007199254740991)
);
CREATE TABLE IF NOT EXISTS normal_conversation_focus_turns (
 account_id TEXT NOT NULL REFERENCES accounts(id), event_id TEXT NOT NULL,
 serial INTEGER NOT NULL CHECK(serial>=0 AND serial<=9007199254740991),
 PRIMARY KEY(account_id,event_id)
);
CREATE INDEX IF NOT EXISTS normal_focus_turn_serial
 ON normal_conversation_focus_turns(account_id,serial,event_id);
"""
TOKEN = re.compile(r"[a-f0-9]{32}\Z", re.ASCII)
ERRORS = (sqlite3.Error, ProviderError, ValueError, TypeError, KeyError, OSError, OverflowError)


def _serial(value):
    return type(value) is int and 0 <= value <= MAX_SERIAL


def _time(value):
    return type(value) in (int, float) and math.isfinite(value) and 0 <= value <= 253402300799


def current_serial(db, account_id):
    """The marker is independent of provider/account epoch and Company scope."""
    row = db.execute(
        "SELECT serial FROM normal_conversation_focus WHERE account_id=?", (account_id,)
    ).fetchone()
    if row is None:
        return 0
    if not _serial(row[0]) or row[0] == 0:
        raise ValueError("conversation-focus-invalid")
    return row[0]


def bind_new_turn(db, account_id, event_id, *, inserted):
    """Bind only a newly inserted authenticated normal turn; never a replay.

    Caller must use the same write transaction as the exact intake and pass
    the positive rowcount==1 from normal_turns insert, not a client assertion.
    """
    if inserted is not True:
        return False
    if not db.execute(
        "SELECT 1 FROM normal_turns WHERE account_id=? AND event_id=?", (account_id, event_id)
    ).fetchone():
        return False
    serial = current_serial(db, account_id)
    db.execute("INSERT INTO normal_conversation_focus_turns VALUES(?,?,?)", (account_id, event_id, serial))
    return True


def event_serial(db, account_id, event_id):
    """Positive same-focus provenance; unknown old events never join a new focus."""
    if type(event_id) is not str:
        return None
    row = db.execute(
        "SELECT f.serial FROM normal_conversation_focus_turns f JOIN normal_turns n "
        "ON n.account_id=f.account_id AND n.event_id=f.event_id "
        "WHERE f.account_id=? AND f.event_id=?",
        (account_id, event_id),
    ).fetchone()
    return row[0] if row is not None and _serial(row[0]) else None


def bind_alias(db, account_id, source_event, target_event):
    """Late reply/work aliases inherit exact source provenance, never current focus."""
    serial = event_serial(db, account_id, source_event)
    if serial is None:
        return False
    if not db.execute(
        "SELECT 1 FROM normal_turns WHERE account_id=? AND event_id=?", (account_id, target_event)
    ).fetchone():
        return False
    db.execute(
        "INSERT OR IGNORE INTO normal_conversation_focus_turns VALUES(?,?,?)",
        (account_id, target_event, serial),
    )
    if event_serial(db, account_id, target_event) != serial:
        raise ValueError("conversation-focus-alias-conflict")
    return True


def same_focus(db, account_id, current_event, source_event):
    """Use only for implicit contextual inference, NOT exact approved actions.

    Preserve all existing historical behavior before the first reset. After a
    boundary, both the current turn and proposed prior event need exact same
    positive serial, still equal to the current account's active focus.
    Caller must already enforce existing normal/Company/account boundaries.
    """
    serial = current_serial(db, account_id)
    return serial == 0 or (
        event_serial(db, account_id, current_event) == serial
        and event_serial(db, account_id, source_event) == serial
    )


def reasoning_serial(db, account_id, event_id):
    """Return 0 for pre-boundary compatibility, positive serial for exact new
    ordinary input, or None for unbound/stale input (no earlier recall).

    For reasoning-only normal-history SQL, when positive use an EXISTS exact
    focus-turn match for each source row before LIMIT; when None omit all
    historical rows. Current genuine owner input remains supplied separately.
    """
    serial = current_serial(db, account_id)
    return serial if serial == 0 or event_serial(db, account_id, event_id) == serial else None


@dataclass(frozen=True)
class PendingFocus:
    account_id: str
    session_id: str
    epoch: int
    scope: int
    generation: int
    serial: int
    token: str
    created: float
    expires: float


def _eligible(session, scope, generation, db, now):
    if (
        not _serial(scope)
        or not _serial(generation)
        or not _time(now)
        or not _current(session, scope, generation, db)
        or session._transport_live is None
        or session._repeat_active
        or session._repeat_candidate is not None
        or session._pending_prefix is not None
        or session.playback_offer is not None
        or not _no_concurrent_owner_context(db, session, now)
    ):
        return False
    row = db.execute("SELECT mode FROM studio_session_origins WHERE session_id=?", (session.id,)).fetchone()
    return row is not None and row[0] == ("offline" if session.owner_offline else "normal")


def preview(session, scope, generation):
    """Return a short-lived local review; no account, work, or journal changes."""
    try:
        with session.lock, session.store.read_db(timeout=0.05) as db:
            now = session.store.clock()
            if not _eligible(session, scope, generation, db, now) or not _time(now + REVIEW_SECONDS):
                return None
            serial = current_serial(db, session.account_id)
            if serial >= MAX_SERIAL:
                return None
            pending = PendingFocus(
                session.account_id,
                session.id,
                session.epoch,
                scope,
                generation,
                serial,
                secrets.token_hex(16),
                now,
                now + REVIEW_SECONDS,
            )
            return pending, {
                "version": VERSION,
                "token": pending.token,
                "scope": scope,
                "generation": generation,
                "expires_in": REVIEW_SECONDS,
                "previous_dialogue_retained": True,
                "saved_facts_retained": True,
                "work_unchanged": True,
            }
    except ERRORS:
        return None


def confirm(session, pending, *, scope, generation, token, confirmed):
    """Atomically advance recall focus. Caller owns and consumes the RAM slot.

    Existing independent work stays intact. A busy context is a refusal, not
    cancellation. Do not call before every normal reasoning/implicit-reference
    path has been wired to the positive focus provenance contract.
    """
    unavailable = {"status": "unavailable"}
    if (
        type(pending) is not PendingFocus
        or confirmed is not True
        or not _serial(scope)
        or not _serial(generation)
        or not _serial(pending.serial)
        or pending.serial >= MAX_SERIAL
        or type(token) is not str
        or not TOKEN.fullmatch(token)
        or type(pending.token) is not str
        or not TOKEN.fullmatch(pending.token)
        or not hmac.compare_digest(token, pending.token)
        or scope != pending.scope
        or generation != pending.generation
    ):
        return unavailable
    try:
        with session.lock:
            with session.store.db(timeout=0.05) as db:
                db.execute("BEGIN IMMEDIATE")
                now = session.store.clock()
                if (
                    not _time(now)
                    or not _time(pending.created)
                    or not _time(pending.expires)
                    or not 0 < pending.expires - pending.created <= REVIEW_SECONDS
                    or not pending.created <= now < pending.expires
                    or session.account_id != pending.account_id
                    or session.id != pending.session_id
                    or session.epoch != pending.epoch
                    or not _eligible(session, scope, generation, db, now)
                    or current_serial(db, session.account_id) != pending.serial
                ):
                    return unavailable
                owner = session.account_id
                db.execute(
                    "INSERT INTO normal_conversation_focus(account_id,serial,epoch,updated) VALUES(?,?,?,?) "
                    "ON CONFLICT(account_id) DO UPDATE SET serial=excluded.serial,epoch=excluded.epoch,updated=excluded.updated "
                    "WHERE normal_conversation_focus.serial=?",
                    (owner, pending.serial + 1, session.epoch, now, pending.serial),
                )
                if db.execute("SELECT changes()").fetchone()[0] != 1:
                    return unavailable
            # No new conversation turn or task; do not allow a stale repeat
            # source from the former recall focus to replay in this session.
            session._repeat_source = None
            session._repeat_candidate = None
        return {
            "status": "started",
            "started_at": utc(now),
            "previous_dialogue_retained": True,
            "saved_facts_retained": True,
            "work_unchanged": True,
        }
    except ERRORS:
        return unavailable
