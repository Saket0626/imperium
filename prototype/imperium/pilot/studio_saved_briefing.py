"""Read an already prepared, current owner briefing without a model or I/O."""

import json
import sqlite3

from .contracts import ProviderError
from .policy import render_briefing
from .presence import private_action
from .privacy import blocked
from .store import parse_provider_time, utc
from .studio_briefing_controls import _account, _valid_binding

VERSION = "studio-saved-briefing-v1"
DISPLAY_MS = 30000


def _literal(value, maximum, *, multiline=False):
    return (
        type(value) is str
        and bool(value.strip())
        and len(value.encode("utf-8")) <= maximum
        and all(c.isprintable() or (multiline and c in "\n\r\t") for c in value)
    )


def _snapshot(session, scope, generation, db):
    account = _account(session, scope, generation, db)
    if account is None:
        return None
    now = session.store.clock()
    owner = account["id"]
    # Pick the newest saved run first, even if its exact reply has been erased
    # or the evidence is stale; never fall back to an older, still-readable run.
    task = db.execute(
        "SELECT t.id,t.parent,t.stage,t.result,t.kind,t.args,t.created,t.approved_until,t.action_digest,"
        "(SELECT MAX(a.id) FROM activity a WHERE a.account_id=t.account_id AND a.task_id=t.id AND a.event='verified') AS audit_id,"
        "(SELECT MAX(a.created) FROM activity a WHERE a.account_id=t.account_id AND a.task_id=t.id AND a.event='verified') AS verified_at "
        "FROM tasks t WHERE t.account_id=? AND t.epoch=? AND (t.kind='briefing' OR (t.kind='action' AND json_extract(t.args,'$.name')='briefing.prepare')) AND t.state='verified' "
        "ORDER BY COALESCE(verified_at,t.created) DESC,t.created DESC,audit_id DESC,t.rowid DESC LIMIT 1",
        (owner, account["epoch"]),
    ).fetchone()
    if (
        task is None
        or task["audit_id"] is None
        or task["verified_at"] > now
        or task["stage"] == "erased"
        or blocked(db, owner, task["id"])
        or private_action(db, owner, task["id"])
        or (
            task["parent"] is not None
            and (blocked(db, owner, task["parent"]) or private_action(db, owner, task["parent"]))
        )
    ):
        return None
    messages = db.execute(
        "SELECT content FROM messages WHERE account_id=? AND event_id=? AND role='assistant' "
        "AND journal_reply=1 AND created<=? LIMIT 2",
        (owner, task["id"], now),
    ).fetchall()
    if len(messages) != 1 or not _literal(messages[0]["content"], 12000, multiline=True):
        return None
    content = messages[0]["content"]
    result = json.loads(task["result"] or "null")
    if task["kind"]=="action":
        from .studio_briefing_now import historical_current
        if not historical_current(session,db,task,content,result):
            return None
    preferences = json.loads(
        db.execute("SELECT preferences FROM accounts WHERE id=?", (owner,)).fetchone()[0]
    )
    if not session.store.briefing_snapshot_current(db, owner, result, preferences, now, reply=content):
        return None
    at = parse_provider_time(result["generated_at"])
    if at is None or at > now:
        return None
    # Same deterministic rendering at the original generation instant. Do
    # not reveal corrupted or substituted journal text even when a receipt
    # without a completed-work section otherwise passes the current check.
    categories = result["categories"]
    sources = result["sources"]
    activity = (
        session.store.briefing_activity(db, owner, at, event_ids=result.get("completed_event_ids"))
        if "completed" in categories
        else []
    )
    google_derived = any(
        item.get("provider") == "google" or item.get("uses_google") is True for item in sources
    ) or any(
        isinstance(item.get("operation"), str) and item["operation"].startswith(("calendar.", "gmail."))
        for item in activity
    )
    if google_derived:
        # _account already checks the active session's normal Google/privacy
        # fence. Additionally require current local protected authorization
        # whenever the snapshot depends on Google. No token refresh or HTTP.
        tokens = session.pilot.local_token_store
        if (
            session.pilot.connector is None
            or session.store.google_connection_change(owner, _db=db) is not None
            or (tokens is not None and tokens.status(owner, timeout=0).get("connected") is not True)
        ):
            return None
    if content != render_briefing(sources, activity, at, categories=categories):
        return None
    # A closed coverage projection. No source links, IDs, raw records, or
    # provider data outside the exact existing journal rendering.
    coverage = []
    for category in categories:
        if category == "completed":
            coverage.append(
                {"category": category, "status": "journal", "retrieved_at": utc(at), "coverage": None}
            )
            continue
        source = next((item for item in sources if item["category"] == category), None)
        if source is None:
            coverage.append(
                {"category": category, "status": "not-retrieved", "retrieved_at": None, "coverage": None}
            )
            continue
        retrieved = parse_provider_time(source.get("retrieved_at"))
        raw_coverage = source.get("coverage")
        if retrieved is None or retrieved > now or source.get("status") not in {"ok", "unavailable"}:
            return None
        if raw_coverage is not None and not _literal(raw_coverage, 256):
            return None
        coverage.append(
            {
                "category": category,
                "status": "retrieved" if source["status"] == "ok" else "unavailable",
                "retrieved_at": utc(retrieved),
                "coverage": raw_coverage,
            }
        )
    return {
        "version": VERSION,
        "as_of": utc(now),
        "generated_at": utc(at),
        "content": content,
        "coverage": coverage,
        "display_ms": DISPLAY_MS,
    }


def project(session, scope, generation):
    """Current normal authenticated owner, one read-only snapshot.

    Recheck exact result and visibility before returning; no new task, message,
    audit, model reservation, provider call, or scheduled work.
    """
    if not _valid_binding(scope, generation):
        return None
    try:
        with session.lock:
            with session.store.read_db(timeout=0.05) as db:
                page = _snapshot(session, scope, generation, db)
            if page is None:
                return None
            with session.store.read_db(timeout=0.05) as db:
                latest = _snapshot(session, scope, generation, db)
            if latest is None or any(latest[k] != page[k] for k in page if k != "as_of"):
                return None
            return latest
    except (
        ProviderError,
        sqlite3.Error,
        ValueError,
        KeyError,
        TypeError,
        AttributeError,
        OSError,
        OverflowError,
    ):
        return None
