"""One-use exact private Company fact erasure with existing Forget semantics."""

from dataclasses import dataclass
from hashlib import sha256
import hmac
import re
import secrets

from .offline_owner import memory_current, runtime_current
from .store import encode, utc
from .studio_offline_handoff import _context
from .studio_reference_shelf import _ERRORS, _literal, _serial, _time, MAX_SERIAL

VERSION = "studio-company-fact-forget-v1"
REVIEW_SECONDS = 90
_TOKEN = re.compile(r"[a-f0-9]{32}\Z")
_DIGEST = re.compile(r"[a-f0-9]{64}\Z")


@dataclass(frozen=True)
class Pending:
    account: str
    session: str
    scope: int
    generation: int
    context: str
    name: str
    digest: str
    token: str
    expires: float


def current_context(session, db, scope, generation):
    if not session.owner_offline or not runtime_current(session.pilot) or scope == MAX_SERIAL:
        return None
    binding = _context(session, db, scope, generation)
    return binding[0] if binding else None


def fact(session, db, context, row, now):
    if (
        not memory_current(db, session.account_id, row, context=context)
        or not _literal(row["name"], 320)
        or not _literal(row["content"], 8000, multiline=True)
        or not _time(row["updated"])
        or row["updated"] > now + 1
    ):
        return None
    digest = sha256(
        encode(
            [VERSION, session.account_id, context, row["name"], row["content"], row["source"], row["updated"]]
        ).encode()
    ).hexdigest()
    return {"name": row["name"], "content": row["content"], "digest": digest, "saved_at": utc(row["updated"])}


def _lookup(session, db, context, name, digest, now):
    row = db.execute(
        "SELECT name,content,source,updated FROM company_facts WHERE account_id=? AND context=? AND name=?",
        (session.account_id, context, name),
    ).fetchone()
    result = fact(session, db, context, row, now) if row else None
    return result if result and hmac.compare_digest(digest, result["digest"]) else None


def preview(session, scope, generation, name, digest):
    denied = {"status": "unavailable"}
    if not _literal(name, 320) or len(name) > 80 or type(digest) is not str or not _DIGEST.fullmatch(digest):
        return None, denied
    try:
        with session.lock, session.store.read_db(timeout=0.05) as db:
            now = session.store.clock()
            context = current_context(session, db, scope, generation)
            if context is None:
                return None, denied
            selected = _lookup(session, db, context, name, digest, now)
            if selected is None:
                return None, {"status": "changed"}
            pending = Pending(
                session.account_id,
                session.id,
                scope,
                generation,
                context,
                name,
                digest,
                secrets.token_hex(16),
                min(now + REVIEW_SECONDS, session.expires),
            )
            return pending, {
                "status": "review",
                "version": VERSION,
                "context": context,
                "fact": selected,
                "token": pending.token,
                "expires_at": utc(pending.expires),
            }
    except _ERRORS:
        return None, denied


def confirm(session, pending, scope, generation, token, confirmed):
    denied = {"status": "unavailable"}
    if (
        type(pending) is not Pending
        or type(token) is not str
        or not _TOKEN.fullmatch(token)
        or confirmed is not True
        or pending.token != token
        or pending.account != session.account_id
        or pending.session != session.id
        or pending.scope != scope
        or pending.generation != generation
        or not _serial(scope)
        or not _serial(generation)
    ):
        return denied
    try:
        with session.lock, session.store.db(timeout=0.05) as db:
            db.execute("BEGIN IMMEDIATE")
            now = session.store.clock()
            if now >= pending.expires:
                return {"status": "expired"}
            context = current_context(session, db, scope, generation)
            if context is None or context != pending.context:
                return denied
            selected = _lookup(session, db, context, pending.name, pending.digest, now)
            if selected is None:
                return {"status": "changed"}
            account = session.account_id
            db.execute("PRAGMA secure_delete=ON")
            removed = db.execute(
                "DELETE FROM company_facts WHERE account_id=? AND context=? AND name=?",
                (account, context, pending.name),
            ).rowcount
            if removed != 1:
                raise ValueError("private-fact-changed")
            copies = db.execute(
                "DELETE FROM messages WHERE account_id=? AND event_id IN (SELECT event_id FROM company_turns WHERE account_id=? AND context=?)",
                (account, account, context),
            ).rowcount
            # Existing Forget semantics: leave separate facts, home drafts,
            # notes/routines, tasks/receipts, audit metadata and account epoch
            # intact. Fence the old private conversation's pending responses.
            if (
                db.execute(
                    "UPDATE company_state SET generation=generation+1 WHERE account_id=? AND context=? AND enabled=1 AND muted=0 AND generation=?",
                    (account, context, scope),
                ).rowcount
                != 1
            ):
                raise ValueError("private-context-changed")
            return {
                "status": "forgotten",
                "version": VERSION,
                "context": context,
                "digest": pending.digest,
                "cleared_copies": copies,
                "new_scope": scope + 1,
            }
    except _ERRORS:
        return denied
