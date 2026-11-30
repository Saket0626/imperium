"""Explicit bounded private offline snapshot export; no send, import or history."""

from hashlib import sha256
import re

from .offline_owner import memory_current
from .store import encode, utc
from .studio_offline_handoff import _context, _note, MAX_NOTES
from .studio_reference_shelf import _ERRORS, _literal, _time


VERSION = "studio-private-export-v1"
MAX_FACTS = 20
MAX_FACT_SCAN = 64
MAX_RECORDS = MAX_FACTS + MAX_NOTES
_REF = re.compile(r"[0-9a-f]{64}\Z")
_REQUEST = re.compile(r"[0-9a-f]{24}\Z")


def _ref(*values):
    return sha256(encode([VERSION, *values]).encode()).hexdigest()


def _records(db, account, context, now):
    rows = db.execute(
        "SELECT name,content,source,updated FROM company_facts WHERE account_id=? AND context=? "
        "ORDER BY updated DESC,name ASC LIMIT ?",
        (account, context, MAX_FACT_SCAN + 1),
    ).fetchall()
    records = []
    more = len(rows) > MAX_FACT_SCAN
    for row in rows[:MAX_FACT_SCAN]:
        if not (
            memory_current(db, account, row, context=context)
            and _literal(row["name"], 320)
            and _literal(row["content"], 8000, multiline=True)
            and _time(row["updated"])
            and row["updated"] <= now + 1
        ):
            continue
        if len(records) == MAX_FACTS:
            more = True
            break
        records.append(
            {
                "ref": _ref(
                    account, context, "fact", row["name"], row["content"], row["source"], row["updated"]
                ),
                "kind": "fact",
                "name": row["name"],
                "content": row["content"],
                "saved_at": utc(row["updated"]),
                "provenance": "explicit-owner-company-fact",
            }
        )
    notes = db.execute(
        "SELECT * FROM studio_offline_handoff WHERE account_id=? AND context=? ORDER BY updated DESC,id LIMIT ?",
        (account, context, MAX_NOTES + 1),
    ).fetchall()
    if len(notes) > MAX_NOTES:
        raise ValueError("private-export-note-bounds")
    for row in notes:
        note = _note(account, context, row, True)
        if row["updated"] > now + 1:
            continue
        records.append(
            {
                "ref": _ref(account, context, "note", note["id"], note["digest"]),
                "kind": "note",
                "subject": note["subject"],
                "body": note["body"],
                "saved_at": note["saved_at"],
                "provenance": "owner-authored-offline-handoff",
            }
        )
    if len({record["ref"] for record in records}) != len(records):
        raise ValueError("private-export-ambiguous-record")
    return records, more


def execute(session, frame):
    """Explicit inspect or revalidate exact selected rows in one read snapshot."""
    denied = {"status": "unavailable"}
    if type(frame) is not dict or not session.owner_offline or session.crew_profile:
        return denied
    operation = frame.get("operation")
    common = {"type", "operation", "request", "scope", "generation"}
    if (
        type(operation) is not str
        or operation not in {"inspect", "download"}
        or set(frame) != common | ({"selected"} if operation == "download" else set())
        or frame["type"] != "studio-private-context-export"
        or type(frame["request"]) is not str
        or _REQUEST.fullmatch(frame["request"]) is None
    ):
        return denied
    selected = frame.get("selected")
    if operation == "download" and (
        type(selected) is not list
        or not 1 <= len(selected) <= MAX_RECORDS
        or not all(type(ref) is str and _REF.fullmatch(ref) for ref in selected)
        or len(set(selected)) != len(selected)
    ):
        return denied
    try:
        with session.lock, session.store.read_db(timeout=0.05) as db:
            binding = _context(session, db, frame["scope"], frame["generation"])
            if binding is None:
                return denied
            context = binding[0]
            now = session.store.clock()
            if not _time(now):
                return denied
            records, more = _records(db, session.account_id, context, now)
            base = {"version": VERSION, "context": context, "checked_at": utc(now)}
            if operation == "inspect":
                return {**base, "status": "inspected", "records": records, "facts_more": more}
            by_ref = {r["ref"]: r for r in records}
            if not all(ref in by_ref for ref in selected):
                return {"status": "changed"}
            # File excludes refs, source/session/account IDs, and anything not
            # explicitly selected. No new journal content or provider data.
            payload = {
                "version": VERSION,
                "context": context,
                "exported_at": utc(now),
                "records": [{k: v for k, v in by_ref[ref].items() if k != "ref"} for ref in selected],
            }
            return {**base, "status": "download-ready", "selected": selected, "payload": payload}
    except _ERRORS:
        return denied
