"""Exact owner-local read and stop control for verified daily briefings.

Use the existing saved schedule evidence and durable cancellation transaction.
Never resume, schedule, dispatch, reconcile provider effects, or call a model.
"""

from __future__ import annotations

from hashlib import sha256
import hmac
import math
import re
import sqlite3

from .contracts import ProviderError
from .store import encode
from .work_status import _briefing_schedule_status

VERSION = "studio-briefing-stop-v1"
PROOF_LIFETIME = 120
_ID = re.compile(r"[a-f0-9]{32}\Z")
_DIGEST = re.compile(r"[a-f0-9]{64}\Z")


def _valid_binding(scope, generation):
    return type(scope) is int and scope >= 0 and type(generation) is int and generation >= 0


def _account(session, scope, generation, db):
    if (
        not _valid_binding(scope, generation)
        or session.generation != generation
        or session.busy
        or session.listening_context is not None
        or session.crew_profile
        or getattr(session, "owner_offline", False)
        or getattr(session, "_carrier_live", None) is not None
        or session._active_session(db) is None
    ):
        return None
    row = db.execute(
        "SELECT id,epoch,timezone,enabled,provisioned,sms_provider FROM accounts WHERE id=? AND epoch=? AND enabled=1 AND provisioned=1 AND sms_provider!='local'",
        (session.account_id, session.epoch),
    ).fetchone()
    state = db.execute(
        "SELECT generation,enabled,muted FROM company_state WHERE account_id=?", (session.account_id,)
    ).fetchone()
    if (
        row is None
        or (state["generation"] if state else 0) != scope
        or (state and (state["enabled"] or state["muted"]))
    ):
        return None
    return dict(row)


def _page(session, scope, generation, db):
    account = _account(session, scope, generation, db)
    if not account:
        return None
    _, evidence = _briefing_schedule_status(db, account, session.store.clock())
    return {
        "version": VERSION,
        "scope": scope,
        "generation": generation,
        "as_of": evidence["as_of"],
        "schedules": evidence["schedules"],
        "setup_pending": evidence.get("setup_pending") is True,
        "visible_schedule_limit": evidence["visible_schedule_limit"],
    }


def project(session, scope, generation):
    if not _valid_binding(scope, generation):
        return None
    try:
        with session.lock:
            with session.store.read_db(timeout=0.05) as db:
                page = _page(session, scope, generation, db)
            if page is None:
                return None
            with session.store.read_db(timeout=0.05) as db:
                if _account(session, scope, generation, db) is None:
                    return None
            return page
    except (ProviderError, sqlite3.Error, ValueError, KeyError, TypeError, AttributeError, OSError):
        return None


def _target(page, schedule_id):
    if not page:
        return None
    return next(
        (row for row in page["schedules"] if row["schedule_id"] == schedule_id and row["enabled"] is True),
        None,
    )


def _digest(session, scope, generation, schedule, expires):
    # The original next occurrence is material; the derived due-now flag
    # may change with wall time, but an actual schedule tick changes next_at.
    fields = {
        name: schedule[name] for name in ("schedule_id", "local_time", "timezone", "enabled", "next_at")
    }
    return sha256(
        encode(
            [VERSION, session.id, session.account_id, session.epoch, scope, generation, fields, expires]
        ).encode()
    ).hexdigest()


def prepare(session, scope, generation, schedule_id):
    if type(schedule_id) is not str or not _ID.fullmatch(schedule_id):
        return None
    try:
        with session.lock:
            with session.store.read_db(timeout=0.05) as db:
                schedule = _target(_page(session, scope, generation, db), schedule_id)
                if schedule is None:
                    return None
                expires = session.store.clock() + PROOF_LIFETIME
                proof = {
                    "scope": scope,
                    "generation": generation,
                    "schedule": schedule,
                    "expires_at": expires,
                    "digest": _digest(session, scope, generation, schedule, expires),
                }
            with session.store.read_db(timeout=0.05) as db:
                fresh = _target(_page(session, scope, generation, db), schedule_id)
                if fresh is None or _digest(session, scope, generation, fresh, expires) != proof["digest"]:
                    return None
            return proof
    except (ProviderError, sqlite3.Error, ValueError, KeyError, TypeError, AttributeError, OSError):
        return None


def confirm(session, scope, generation, schedule_id, digest, proof):
    """Consume the server-held exact preview, recheck and stop atomically."""
    if (
        not _valid_binding(scope, generation)
        or type(schedule_id) is not str
        or not _ID.fullmatch(schedule_id)
        or type(digest) is not str
        or not _DIGEST.fullmatch(digest)
        or type(proof) is not dict
        or set(proof) != {"scope", "generation", "schedule", "expires_at", "digest"}
        or proof["scope"] != scope
        or proof["generation"] != generation
        or type(proof["schedule"]) is not dict
        or proof["schedule"].get("schedule_id") != schedule_id
        or type(proof["digest"]) is not str
        or not hmac.compare_digest(proof["digest"], digest)
        or type(proof["expires_at"]) not in (int, float)
        or not math.isfinite(proof["expires_at"])
    ):
        return "unavailable"
    try:
        with session.lock, session.store.db() as db:
            db.execute("BEGIN IMMEDIATE")
            page = _page(session, scope, generation, db)
            if page is None:
                return "unavailable"
            if session.store.clock() >= proof["expires_at"]:
                return "changed"
            schedule = _target(page, schedule_id)
            if schedule is None or not hmac.compare_digest(
                _digest(session, scope, generation, schedule, proof["expires_at"]), digest
            ):
                return "changed"
            # Same exact owner cancellation contract as authenticated SMS.
            # Only future schedule + pending non-issuing descendants are
            # retired. Already dispatched/issuing effects are not undone.
            if not session.store._cancel(db, session.account_id, schedule_id):
                return "changed"
            row = db.execute(
                "SELECT enabled FROM schedules WHERE account_id=? AND id=? AND kind='briefing'",
                (session.account_id, schedule_id),
            ).fetchone()
            if row is None or row["enabled"] != 0:
                raise ProviderError("briefing-stop-not-confirmed")
            db.execute(
                "INSERT INTO activity(account_id,task_id,event,detail,created) VALUES(?,?,'studio-briefing-stop-confirmed',?,?)",
                (
                    session.account_id,
                    schedule_id,
                    encode(
                        {
                            "version": VERSION,
                            "digest": digest,
                            "scope": scope,
                            "generation": generation,
                            "future_schedule_stopped": True,
                        }
                    ),
                    session.store.clock(),
                ),
            )
        # The write transaction has committed. Re-read the exact durable
        # state before success. No retry if a database outcome is uncertain.
        with session.store.read_db(timeout=0.05) as db:
            row = db.execute(
                "SELECT enabled FROM schedules WHERE account_id=? AND id=? AND kind='briefing'",
                (session.account_id, schedule_id),
            ).fetchone()
            if row is None or row["enabled"] != 0:
                return "uncertain"
        return "stopped"
    except (ProviderError, sqlite3.Error, ValueError, KeyError, TypeError, AttributeError, OSError):
        return "uncertain"
