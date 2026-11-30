"""Exact discard of independent, never-reviewed local Company home drafts."""

from dataclasses import dataclass
from hashlib import sha256
import re
import secrets

from .presence import _payload
from .store import encode, identity, utc
from .studio_dialogue_erase import _no_concurrent_owner_context
from .studio_reference_shelf import _ERRORS, _serial, _time

VERSION = "studio-home-discard-v1"
REVIEW_SECONDS = 90
_HEX = re.compile(r"[0-9a-f]{32}\Z")


@dataclass(frozen=True)
class Pending:
    account: str
    session: str
    scope: int
    generation: int
    context: str
    id: str
    version: str
    digest: str
    priority: str | None
    token: str
    expires: float


def _hex(value):
    return type(value) is str and _HEX.fullmatch(value) is not None


def _context(session, db, scope, generation, priority):
    now = session.store.clock()
    if (
        session.owner_offline
        or not _serial(scope)
        or not _serial(generation)
        or generation != session.generation
        or not _time(now)
        or session._transport_live is None
        or session._carrier_live is not None
        or not session._valid(db)
        or session.busy
        or session.reply is not None
        or session.listening_context is not None
        or session.playback_offer is not None
        or session._pending_prefix is not None
        or session._repeat_active
        or session._repeat_candidate is not None
        or not _no_concurrent_owner_context(db, session, now)
    ):
        return None
    row = db.execute(
        "SELECT s.context,s.generation,s.enabled,s.muted,a.epoch,a.sms_provider FROM company_state s JOIN accounts a ON a.id=s.account_id WHERE s.account_id=?",
        (session.account_id,),
    ).fetchone()
    if (
        row is None
        or row["enabled"] != 1
        or row["muted"] != 0
        or row["generation"] != scope
        or row["epoch"] != session.epoch
    ):
        return None
    if session.crew_profile:
        if row["sms_provider"] != "local":
            return None
        session._check_crew_priority(db, priority)
    else:
        origin = db.execute(
            "SELECT mode FROM studio_session_origins WHERE session_id=?", (session.id,)
        ).fetchone()
        if row["sms_provider"] == "local" or origin is None or origin[0] != "normal":
            return None
    if db.execute(
        "SELECT 1 FROM privacy_jobs WHERE id=? AND state!='complete'",
        (identity(session.account_id, "company-content-erasure", row["context"]),),
    ).fetchone():
        return None
    return row["context"]


def discardable(db, account, context, epoch, draft_id):
    """Positive local-only eligibility; no linked or review lineage is removed."""
    row = db.execute(
        "SELECT * FROM home_drafts WHERE account_id=? AND context=? AND id=?", (account, context, draft_id)
    ).fetchone()
    if (
        row is None
        or row["state"] != "queued-local"
        or row["review_id"] is not None
        or row["epoch"] != epoch
        or row["copy_origin"] is not None
        or not _serial(row["edit_revision"])
        or not _time(row["created"])
    ):
        return None
    if (
        db.execute(
            "SELECT 1 FROM home_drafts WHERE account_id=? AND copy_origin=? LIMIT 1", (account, draft_id)
        ).fetchone()
        or db.execute(
            "SELECT 1 FROM tasks WHERE account_id=? AND id=? LIMIT 1",
            (account, identity(account, "action", "home:" + draft_id)),
        ).fetchone()
        or db.execute(
            "SELECT 1 FROM home_draft_retired WHERE account_id=? AND context=? AND id=?",
            (account, context, draft_id),
        ).fetchone()
    ):
        return None
    return row


def _record(account, context, row):
    payload = _payload(row["payload"])
    version = identity("home-draft-edit", row["id"], row["edit_revision"])
    digest = sha256(
        encode(
            [
                VERSION,
                account,
                context,
                row["id"],
                row["epoch"],
                row["created"],
                row["edit_revision"],
                row["last_edit_request"],
                payload,
            ]
        ).encode()
    ).hexdigest()
    return {
        "id": row["id"],
        "version": version,
        "digest": digest,
        "payload": payload,
        "saved_at": utc(row["created"]),
    }


def preview(session, scope, generation, draft_id, version, priority):
    denied = {"status": "unavailable"}
    if not _hex(draft_id) or not _hex(version):
        return None, denied
    try:
        with session.lock, session.store.read_db(timeout=0.05) as db:
            now = session.store.clock()
            context = _context(session, db, scope, generation, priority)
            if context is None:
                return None, denied
            row = discardable(db, session.account_id, context, session.epoch, draft_id)
            if row is None:
                return None, {"status": "not-discardable"}
            record = _record(session.account_id, context, row)
            if record["version"] != version:
                return None, {"status": "changed"}
            pending = Pending(
                session.account_id,
                session.id,
                scope,
                generation,
                context,
                draft_id,
                version,
                record["digest"],
                priority,
                secrets.token_hex(16),
                min(now + REVIEW_SECONDS, session.expires),
            )
            return pending, {
                "status": "review",
                "version": VERSION,
                "context": context,
                "draft": record,
                "token": pending.token,
                "expires_at": utc(pending.expires),
            }
    except _ERRORS:
        return None, denied


def confirm(session, pending, scope, generation, token, confirmed, priority):
    denied = {"status": "unavailable"}
    if (
        type(pending) is not Pending
        or not _hex(token)
        or pending.token != token
        or confirmed is not True
        or pending.account != session.account_id
        or pending.session != session.id
        or pending.scope != scope
        or pending.generation != generation
        or pending.priority != priority
    ):
        return denied
    try:
        with session.lock, session.store.db(timeout=0.05) as db:
            db.execute("BEGIN IMMEDIATE")
            now = session.store.clock()
            if now >= pending.expires:
                return {"status": "expired"}
            context = _context(session, db, scope, generation, priority)
            if context != pending.context:
                return denied
            account = session.account_id
            row = discardable(db, account, context, session.epoch, pending.id)
            if row is None:
                return {"status": "not-discardable"}
            record = _record(account, context, row)
            if record["version"] != pending.version or record["digest"] != pending.digest:
                return {"status": "changed"}
            db.execute("PRAGMA secure_delete=ON")
            db.execute(
                "INSERT INTO home_draft_retired(account_id,context,id,retired_at) VALUES(?,?,?,?)",
                (account, context, pending.id, now),
            )
            if (
                db.execute(
                    "DELETE FROM home_drafts WHERE account_id=? AND context=? AND id=? AND review_id IS NULL AND state='queued-local'",
                    (account, context, pending.id),
                ).rowcount
                != 1
            ):
                raise ValueError("changed-home-draft")
            # Operator can publish a new independent mute during this database
            # transaction. Recheck that exact acknowledged signal before commit.
            if not session._valid(db):
                raise ValueError("home-session-changed")
            if session.crew_profile:
                session._check_crew_priority(db, priority)
            return {
                "status": "discarded",
                "version": VERSION,
                "context": context,
                "id": pending.id,
                "draft_version": pending.version,
                "digest": pending.digest,
            }
    except _ERRORS:
        return denied
