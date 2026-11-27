"""Explicit, scoped inspection of locally saved facts, never model input or work."""

import math
import sqlite3

from .privacy import blocked
from .store import utc


PAGE_SIZE = 20
MAX_OFFSET = 10000


def visible_scope(session):
    """Lightweight fail-closed visibility fence for a previously opened page."""
    try:
        with session.store.read_db(timeout=0.05) as db:
            if session._active_session(db) is None:
                return None
            state = db.execute(
                "SELECT generation,muted FROM company_state WHERE account_id=?", (session.account_id,)
            ).fetchone()
            return None if state and state["muted"] else state["generation"] if state else 0
    except sqlite3.Error:
        return None


def read(session, scope, offset=0):
    """Only the current authenticated, unmuted local context may see its facts.

    The returned page is a snapshot of saved records, not a list of inferred
    memories or connected provider data. It neither changes recall nor sends
    anything outside the local Studio.
    """
    if (
        type(scope) is not int
        or scope < 0
        or type(offset) is not int
        or not 0 <= offset <= MAX_OFFSET
        or getattr(session, "_carrier_live", None) is not None
    ):
        return None
    try:
        with session.store.read_db(timeout=0.05) as db:
            if session._active_session(db) is None:
                return None
            state = db.execute(
                "SELECT enabled,muted,context,generation FROM company_state WHERE account_id=?",
                (session.account_id,),
            ).fetchone()
            if (state["generation"] if state else 0) != scope or (state and state["muted"]):
                return None
            company = bool(state and state["enabled"])
            args: tuple[str, ...]
            if company:
                table, condition = "company_facts", "AND context=?"
                args = (session.account_id, state["context"])
                space = state["context"]
            else:
                table, condition = "memories", ""
                args = (session.account_id,)
                space = None
            rows = db.execute(
                f"SELECT m.name,m.content,m.source,m.updated,EXISTS(SELECT 1 FROM messages u "
                "WHERE u.account_id=m.account_id AND u.event_id=m.source AND u.role='user' "
                "AND lower(ltrim(u.content)) LIKE 'remember %') AS owner_command "
                f"FROM {table} m WHERE m.account_id=? {condition} "
                "AND NOT EXISTS (SELECT 1 FROM privacy_items p WHERE p.account_id=m.account_id AND p.item_id=m.source) "
                "AND lower(m.source) NOT IN ('google','gmail','calendar','canvas','drive','docs','google-workspace',"
                "'google-workspace-read','github','github-read') "
                "AND NOT (lower(m.source) LIKE 'gmail:%' OR lower(m.source) LIKE 'calendar:%' "
                "OR lower(m.source) LIKE 'canvas:%' OR lower(m.source) LIKE 'drive:%' OR lower(m.source) LIKE 'docs:%' "
                "OR lower(m.source) LIKE 'google-workspace:%' OR lower(m.source) LIKE 'google-workspace-read:%' "
                "OR lower(m.source) LIKE 'github:%' OR lower(m.source) LIKE 'github-read:%') "
                "ORDER BY m.updated DESC,m.name ASC LIMIT ? OFFSET ?",
                (*args, PAGE_SIZE + 1, offset),
            ).fetchall()
            result = []
            for row in rows[:PAGE_SIZE]:
                if (
                    not isinstance(row["name"], str)
                    or not 1 <= len(row["name"]) <= 80
                    or not isinstance(row["content"], str)
                    or not 1 <= len(row["content"]) <= 2000
                    or not isinstance(row["source"], str)
                    or blocked(db, session.account_id, row["source"])
                    or type(row["updated"]) not in (int, float)
                    or not math.isfinite(row["updated"])
                    or not 0 <= row["updated"] <= session.store.clock() + 1
                ):
                    continue
                result.append(
                    {
                        "name": row["name"],
                        "content": row["content"],
                        "updated_at": utc(row["updated"]),
                        "source": "owner-saved" if company or row["owner_command"] else "local-record",
                    }
                )
            return {"context": space, "facts": result, "more": len(rows) > PAGE_SIZE}
    except (sqlite3.Error, ValueError, OverflowError, OSError):
        return None
