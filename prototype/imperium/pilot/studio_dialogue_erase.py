"""Explicit erasure of the latest fully presented ordinary Studio exchange.

This intentionally does not support older, interrupted, carrier, work, or
private exchanges. Existing RepeatSource is positive ordinary-dialogue and
presentation provenance; its latest-message fence avoids deleting a source
after a later recorded conversational response could have copied it. No
semantic unlearning, independent saved fact, backup, external, or forensic
erasure is implied. The caller owns an ephemeral one-use review slot.
"""

from dataclasses import dataclass
from hashlib import sha256
import hmac
import math
import re
import secrets
import sqlite3

from .contracts import ProviderError
from .privacy import blocked, _table
from .presence import current_db, private_revision_turn, unbound_private_action
from .store import encode, identity, utc
from .studio_conversation_activity import _current
from .studio_recent_dialogue import _ordinary_text
from .voice_repeat import RepeatSource


VERSION = "studio-dialogue-erasure-v1"
REVIEW_SECONDS = 90
_TOKEN = re.compile(r"[a-f0-9]{32}\Z", re.ASCII)
_DIGEST = re.compile(r"[a-f0-9]{64}\Z", re.ASCII)
_REQUEST = re.compile(r"[a-f0-9]{24}\Z", re.ASCII)
_ERRORS = (
    sqlite3.Error,
    ProviderError,
    ValueError,
    TypeError,
    KeyError,
    UnicodeError,
    OverflowError,
    OSError,
)


def _hex(pattern, value):
    return type(value) is str and pattern.fullmatch(value) is not None


def _bound(value):
    return type(value) is int and value >= 0


def _time(value):
    return type(value) in (int, float) and 0 <= value <= 253402300799 and math.isfinite(value)


@dataclass(frozen=True)
class Pending:
    account_id: str
    session_id: str
    epoch: int
    scope: int
    generation: int
    event_id: str
    request_id: str
    token: str
    digest: str
    created: float
    expires: float


def _no_concurrent_owner_context(db, session, now):
    """Fail closed on another live voice context or outstanding model work.

    A BEGIN IMMEDIATE at confirmation serializes this check against new
    journal intake/worker claims. Independently queued future reminders are
    untouched; pending conversation work and all running work refuse deletion.
    """
    owner = session.account_id
    if db.execute(
        "SELECT 1 FROM local_voice_sessions WHERE account_id=? AND id!=? AND expires>? LIMIT 1",
        (owner, session.id, now),
    ).fetchone():
        return False
    if (
        _table(db, "voice_sessions")
        and db.execute(
            "SELECT 1 FROM voice_sessions WHERE account_id=? AND expires>? LIMIT 1", (owner, now)
        ).fetchone()
    ):
        return False
    return (
        db.execute(
            "SELECT 1 FROM tasks WHERE account_id=? AND (state='running' OR (kind='conversation' AND state='waiting')) LIMIT 1",
            (owner,),
        ).fetchone()
        is None
    )


def _unlinked(db, owner, event, user_id, assistant_id):
    """No known direct action/memory/projection copies; never delete their records."""
    checks = (
        (
            "SELECT 1 FROM owner_action_links WHERE account_id=? AND (event_id=? OR action_id=?) LIMIT 1",
            (owner, event, event),
        ),
        (
            "SELECT 1 FROM action_revisions WHERE account_id=? AND (event_id=? OR target_id=? OR replacement_id=?) LIMIT 1",
            (owner, event, event, event),
        ),
        ("SELECT 1 FROM revision_turns WHERE account_id=? AND event_id=? LIMIT 1", (owner, event)),
        (
            "SELECT 1 FROM voice_handoff_reuses WHERE account_id=? AND (event_id=? OR task_id=?) LIMIT 1",
            (owner, event, event),
        ),
        (
            "SELECT 1 FROM tasks WHERE account_id=? AND (id=? OR parent=? OR instr(args,?)>0 OR instr(COALESCE(result,''),?)>0) LIMIT 1",
            (owner, event, event, event, event),
        ),
        ("SELECT 1 FROM memories WHERE account_id=? AND source=? LIMIT 1", (owner, event)),
        ("SELECT 1 FROM company_facts WHERE account_id=? AND source=? LIMIT 1", (owner, event)),
        (
            "SELECT 1 FROM home_drafts WHERE account_id=? AND (review_id=? OR copy_origin=? OR instr(payload,?)>0) LIMIT 1",
            (owner, event, event, event),
        ),
        ("SELECT 1 FROM schedules WHERE account_id=? AND instr(args,?)>0 LIMIT 1", (owner, event)),
        (
            "SELECT 1 FROM activity WHERE account_id=? AND (task_id=? OR instr(detail,?)>0) LIMIT 1",
            (owner, event, event),
        ),
        ("SELECT 1 FROM receipts WHERE account_id=? AND event_id=? LIMIT 1", (owner, event)),
        (
            "SELECT 1 FROM messages WHERE account_id=? AND event_id!=? AND prior_message_id IN (?,?) LIMIT 1",
            (owner, event, user_id, assistant_id),
        ),
    )
    if any(db.execute(sql, args).fetchone() for sql, args in checks):
        return False
    for table in ("voice_events", "voice_bridge_turns"):
        if (
            _table(db, table)
            and db.execute(
                f"SELECT 1 FROM {table} WHERE account_id=? AND event_id=? LIMIT 1", (owner, event)
            ).fetchone()
        ):
            return False
    return True


def _eligible(session, scope, generation, db, now):
    if (
        not _bound(scope)
        or not _bound(generation)
        or not _time(now)
        or not _current(session, scope, generation, db)
        or session._transport_live is None
        or session._repeat_active
        or session._repeat_candidate is not None
        or session._pending_prefix is not None
        or session.playback_offer is not None
        or not _hex(_REQUEST, session.request_id)
    ):
        return None
    source = session._repeat_source
    owner, event = session.account_id, session.event_id
    if (
        type(source) is not RepeatSource
        or source.event_id != event
        or source.scope != scope
        or source.generation != generation
        or event != f"local-voice:{session.id}:{generation}"
        or blocked(db, owner, event)
        or not current_db(db, owner, event)
        or private_revision_turn(db, owner, event)
        or unbound_private_action(db, owner, event)
    ):
        return None
    mode = db.execute("SELECT mode FROM studio_session_origins WHERE session_id=?", (session.id,)).fetchone()
    if mode is None or mode[0] != ("offline" if session.owner_offline else "normal"):
        return None
    exact = source.exact_text(db, owner, session.id)
    if exact is None or not _no_concurrent_owner_context(db, session, now):
        return None
    row = db.execute(
        "SELECT u.id AS user_id,u.content AS owner_text,u.created AS received_at,"
        "a.id AS assistant_id,a.content AS reply_text,a.created AS reply_at,"
        "t.state,t.heard,t.reply,t.action_id FROM local_voice_turns t "
        "JOIN messages u ON u.account_id=t.account_id AND u.event_id=t.event_id AND u.role='user' "
        "JOIN messages a ON a.account_id=t.account_id AND a.event_id=t.event_id AND a.role='assistant' "
        "WHERE t.account_id=? AND t.session_id=? AND t.event_id=? AND t.generation=? "
        "AND u.journal_reply=0 AND a.journal_reply=0",
        (owner, session.id, event, generation),
    ).fetchone()
    if (
        row is None
        or row["reply"] is not None
        or row["action_id"] is not None
        or row["reply_text"] != exact
        or not _ordinary_text(row["owner_text"])
        or not _ordinary_text(exact)
        or row["user_id"] >= row["assistant_id"]
        or not _time(row["received_at"])
        or not _time(row["reply_at"])
        or not row["received_at"] <= row["reply_at"] <= now
        or not _unlinked(db, owner, event, row["user_id"], row["assistant_id"])
    ):
        return None
    presentation = (
        "displayed"
        if row["state"] == "displayed"
        else "playback-acknowledged"
        if row["state"] == "played"
        else None
    )
    if presentation is None:
        return None
    value = {
        "owner_text": row["owner_text"],
        "reply_text": exact,
        "received_at": utc(row["received_at"]),
        "reply_at": utc(row["reply_at"]),
        "presentation": presentation,
    }
    digest = sha256(
        encode(
            [
                VERSION,
                owner,
                session.id,
                session.epoch,
                scope,
                generation,
                event,
                session.request_id,
                row["user_id"],
                row["assistant_id"],
                row["state"],
                row["heard"],
                value,
            ]
        ).encode("utf-8")
    ).hexdigest()
    return value, digest


def preview(session, scope, generation):
    """Return an ephemeral Pending + exact pair for explicit destructive review."""
    try:
        with session.lock, session.store.read_db(timeout=0.05) as db:
            now = session.store.clock()
            selected = _eligible(session, scope, generation, db, now)
            if selected is None or not _time(now + REVIEW_SECONDS):
                return None
            pair, digest = selected
            pending = Pending(
                session.account_id,
                session.id,
                session.epoch,
                scope,
                generation,
                session.event_id,
                session.request_id,
                secrets.token_hex(16),
                digest,
                now,
                now + REVIEW_SECONDS,
            )
            return pending, {
                "version": VERSION,
                "token": pending.token,
                "digest": digest,
                "scope": scope,
                "generation": generation,
                "expires_in": REVIEW_SECONDS,
                **pair,
            }
    except _ERRORS:
        return None


def confirm(session, pending, *, scope, generation, token, digest, confirmed):
    """Consume one host-owned preview and atomically erase exactly two rows.

    The caller must remove its Pending slot before invoking this function.
    Success is a local logical-journal result, not physical/backup erasure.
    """
    unavailable = {"status": "unavailable"}
    if (
        type(pending) is not Pending
        or confirmed is not True
        or not _bound(scope)
        or not _bound(generation)
        or not _hex(_TOKEN, token)
        or not _hex(_DIGEST, digest)
        or not _hex(_TOKEN, pending.token)
        or not _hex(_DIGEST, pending.digest)
        or not hmac.compare_digest(token, pending.token)
        or not hmac.compare_digest(digest, pending.digest)
        or scope != pending.scope
        or generation != pending.generation
    ):
        return unavailable
    try:
        with session.lock:
            with session.store.db(timeout=0.05) as db:
                db.execute("PRAGMA secure_delete=ON")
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
                    or session.event_id != pending.event_id
                    or session.request_id != pending.request_id
                ):
                    return unavailable
                selected = _eligible(session, scope, generation, db, now)
                if selected is None or not hmac.compare_digest(selected[1], pending.digest):
                    return unavailable
                owner, event = session.account_id, pending.event_id
                job = identity(owner, "studio-dialogue-erasure", event)
                result = {
                    "active_journal_deleted": True,
                    "message_rows_removed": 2,
                    "physical_erasure_verified": False,
                    "external_or_backups_deleted": False,
                }
                db.execute(
                    "INSERT INTO privacy_jobs VALUES(?,?,?,'complete',?,?)",
                    (job, owner, "studio-dialogue:" + event, now, encode(result)),
                )
                db.execute("INSERT INTO privacy_items VALUES(?,?,?,'event')", (job, owner, event))
                removed = db.execute(
                    "DELETE FROM messages WHERE account_id=? AND event_id=? AND role IN ('user','assistant')",
                    (owner, event),
                ).rowcount
                if removed != 2:
                    raise ProviderError("studio-dialogue-erasure-race")
            # Retire the current session's ephemeral repeat/copy source only
            # after the tombstone/deletion transaction successfully commits.
            session._repeat_source = None
            session._repeat_candidate = None
        return {"status": "deleted", **result}
    except _ERRORS:
        return unavailable
