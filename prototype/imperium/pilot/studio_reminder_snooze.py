"""Exact local visual-reminder postponement, never a new scheduled action.

The original verified payload, due time, occurrence and expiry stay immutable.
Only one bounded current postponement row is retained per reminder. Every
successful owner control also records a metadata-only journal event.
"""

from dataclasses import dataclass
import math
import re
import sqlite3

from .contracts import ProviderError


MINUTES = (10, 60)
_ID = re.compile(r"[a-f0-9]{32}\Z")
_DIGEST = re.compile(r"[a-f0-9]{64}\Z")
_SCHEMA = """
CREATE TABLE IF NOT EXISTS studio_reminder_snoozes (
    action_id TEXT PRIMARY KEY REFERENCES studio_reminders(action_id),
    account_id TEXT NOT NULL REFERENCES accounts(id), epoch INTEGER NOT NULL,
    action_digest TEXT NOT NULL, due_recorded_at REAL NOT NULL,
    revision INTEGER NOT NULL CHECK(revision > 0),
    minutes INTEGER NOT NULL CHECK(minutes IN (10,60)),
    updated_at REAL NOT NULL, resume_at REAL NOT NULL,
    CHECK(resume_at > updated_at)
)
"""


@dataclass(frozen=True)
class SnoozeState:
    revision: int = 0
    resume_at: float | None = None
    active: bool = False


def initialize(db):
    """Writer's idempotent schema addition inside its existing transaction."""
    db.execute(_SCHEMA)


def _timestamp(value):
    return type(value) in (int, float) and math.isfinite(value) and value >= 0


def current(db, reminder, now) -> SnoozeState:
    """Read the exact occurrence's suppression in the caller's scoped snapshot.

    The caller must already have validated the original reminder receipt and
    privacy/identity. A pre-migration database has no snoozes. Inconsistent
    metadata does not produce a misleading due cue or silently rebind a row.
    This function does not initialize or write a schema (monitor-safe).
    """
    if not _timestamp(now):
        raise ProviderError("local-reminder-snooze-unverified")
    if not db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='studio_reminder_snoozes'"
    ).fetchone():
        return SnoozeState()
    saved = db.execute(
        "SELECT * FROM studio_reminder_snoozes WHERE action_id=?", (reminder["action_id"],)
    ).fetchone()
    if saved is None:
        return SnoozeState()
    recorded = reminder["due_recorded_at"]
    due, deadline = reminder["due_at"], reminder["notify_until"]
    updated, resume = saved["updated_at"], saved["resume_at"]
    if (
        saved["account_id"] != reminder["account_id"]
        or saved["epoch"] != reminder["epoch"]
        or saved["action_digest"] != reminder["action_digest"]
        or saved["due_recorded_at"] != recorded
        or not all(_timestamp(value) for value in (recorded, due, deadline, updated, resume))
        or type(saved["revision"]) is not int
        or not 1 <= saved["revision"] < 2**31
        or type(saved["minutes"]) is not int
        or saved["minutes"] not in MINUTES
        or not due <= recorded <= updated < resume < deadline
        or resume != updated + saved["minutes"] * 60
    ):
        raise ProviderError("local-reminder-snooze-unverified")
    active = reminder["state"] == "due" and now < resume and now < deadline
    return SnoozeState(saved["revision"], float(resume), active)


def snooze(session, scope, action_id, digest, revision, minutes):
    """Postpone a currently visible exact due notice, using a revision CAS.

    No natural-language/model authority, no carrier/profile work and no
    retry. One exact user control is enough for this reversible local-only
    display setting; it does not approve or modify the original action.
    """
    from . import studio_reminders as reminders

    if (
        type(scope) is not int
        or scope < 0
        or type(action_id) is not str
        or not _ID.fullmatch(action_id)
        or type(digest) is not str
        or not _DIGEST.fullmatch(digest)
        or type(revision) is not int
        or not 0 <= revision < 2**31 - 1
        or type(minutes) is not int
        or minutes not in MINUTES
    ):
        return "unavailable"
    try:
        with reminders._session_lock(session), session.store.db(timeout=0.05) as db:
            db.execute("BEGIN IMMEDIATE")
            state = reminders._session_state(session, db, scope)
            if state is None or not state["normal"] or not state["allowed"]:
                return "unavailable"
            row = db.execute(
                "SELECT * FROM studio_reminders WHERE action_id=? AND account_id=? AND epoch=? AND action_digest=?",
                (action_id, session.account_id, session.epoch, digest),
            ).fetchone()
            if row is None or reminders._payload(db, row) is None or row["state"] != "due":
                return "unavailable"
            now = session.store.clock()
            if not all(
                _timestamp(value)
                for value in (now, row["due_at"], row["due_recorded_at"], row["notify_until"])
            ):
                return "unavailable"
            if not row["due_at"] <= row["due_recorded_at"] <= now < row["notify_until"]:
                return "unavailable"
            latest = current(db, row, now)
            if latest.revision != revision or latest.active:
                return "stale"
            resume = now + minutes * 60
            if resume >= row["notify_until"]:
                return "window-too-short"
            # No write happens before all original scope, receipt, time and
            # revision checks pass. BEGIN IMMEDIATE serializes competing joins.
            initialize(db)
            args = (
                action_id,
                session.account_id,
                session.epoch,
                digest,
                row["due_recorded_at"],
                revision + 1,
                minutes,
                now,
                resume,
            )
            changed = db.execute(
                "INSERT INTO studio_reminder_snoozes(action_id,account_id,epoch,action_digest,due_recorded_at,"
                "revision,minutes,updated_at,resume_at) VALUES(?,?,?,?,?,?,?,?,?) "
                "ON CONFLICT(action_id) DO UPDATE SET revision=excluded.revision,minutes=excluded.minutes,"
                "updated_at=excluded.updated_at,resume_at=excluded.resume_at "
                "WHERE studio_reminder_snoozes.account_id=excluded.account_id "
                "AND studio_reminder_snoozes.epoch=excluded.epoch "
                "AND studio_reminder_snoozes.action_digest=excluded.action_digest "
                "AND studio_reminder_snoozes.due_recorded_at=excluded.due_recorded_at "
                "AND studio_reminder_snoozes.revision=? AND studio_reminder_snoozes.resume_at<=?",
                (*args, revision, now),
            ).rowcount
            if changed != 1:
                return "stale"
            reminders._record(
                db,
                session.account_id,
                action_id,
                "snoozed",
                now,
                {"revision": revision + 1, "minutes": minutes, "resume_at": resume},
            )
            return "snoozed"
    except (sqlite3.Error, ProviderError, OSError, ValueError, TimeoutError, OverflowError):
        return "unavailable"
