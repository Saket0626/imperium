"""One literal private owner-authored routine per offline Company context."""

from hashlib import sha256
import json
import re
import secrets

from .store import encode, utc
from .studio_offline_handoff import _context
from .studio_reference_shelf import _ERRORS, _literal, _serial, _time, MAX_SERIAL

VERSION = "studio-company-routine-v1"
MAX_STEPS = 8
SCHEMA = """
CREATE TABLE IF NOT EXISTS studio_company_routine (
 account_id TEXT NOT NULL REFERENCES accounts(id),
 context TEXT NOT NULL CHECK(context IN ('personal','habitat')),
 incarnation TEXT NOT NULL, revision INTEGER NOT NULL CHECK(revision>0 AND revision<=9007199254740991),
 title TEXT NOT NULL, steps TEXT NOT NULL, updated REAL NOT NULL,
 PRIMARY KEY(account_id,context)
);
"""
_REQUEST = re.compile(r"[0-9a-f]{24}\Z")
_INCARNATION = re.compile(r"[0-9a-f]{32}\Z")
_DIGEST = re.compile(r"[0-9a-f]{64}\Z")


def _hex(pattern, value):
    return type(value) is str and pattern.fullmatch(value) is not None


def _payload(title, steps):
    return bool(
        _literal(title, 100)
        and type(steps) is list
        and 2 <= len(steps) <= MAX_STEPS
        and all(_literal(step, 180) for step in steps)
        and len(encode(steps).encode("utf8")) <= 1800
    )


def _record(account, context, row):
    steps = json.loads(row["steps"])
    if not (
        _hex(_INCARNATION, row["incarnation"])
        and _payload(row["title"], steps)
        and _serial(row["revision"], positive=True)
        and _time(row["updated"])
    ):
        raise ValueError("invalid-company-routine")
    digest = sha256(
        encode(
            [
                VERSION,
                account,
                context,
                row["incarnation"],
                row["revision"],
                row["updated"],
                row["title"],
                steps,
            ]
        ).encode()
    ).hexdigest()
    return {"title": row["title"], "steps": steps, "digest": digest, "saved_at": utc(row["updated"])}


def execute(session, frame):
    denied = {"status": "unavailable"}
    if type(frame) is not dict or not session.owner_offline:
        return denied
    operation = frame.get("operation")
    fields = {"inspect": set(), "save": {"expected", "title", "steps"}, "delete": {"expected"}}
    if (
        type(operation) is not str
        or operation not in fields
        or set(frame) != {"type", "operation", "request", "scope", "generation"} | fields[operation]
        or frame["type"] != "studio-company-routine"
        or not _hex(_REQUEST, frame["request"])
        or (operation == "save" and not _payload(frame["title"], frame["steps"]))
        or (operation == "save" and frame["expected"] is not None and not _hex(_DIGEST, frame["expected"]))
        or (operation == "delete" and not _hex(_DIGEST, frame["expected"]))
    ):
        return denied
    try:
        with session.lock, session.store.db(timeout=0.05) as db:
            db.execute("BEGIN" if operation == "inspect" else "BEGIN IMMEDIATE")
            binding = _context(session, db, frame["scope"], frame["generation"])
            if binding is None:
                return denied
            account, context = session.account_id, binding[0]
            row = db.execute(
                "SELECT * FROM studio_company_routine WHERE account_id=? AND context=?", (account, context)
            ).fetchone()
            record = _record(account, context, row) if row else None
            base = {"version": VERSION, "context": context}
            if operation == "inspect":
                return {**base, "status": "inspected", "routine": record}
            if frame["expected"] != (record["digest"] if record else None):
                return {"status": "changed"}
            if operation == "delete":
                db.execute("PRAGMA secure_delete=ON")
                db.execute(
                    "DELETE FROM studio_company_routine WHERE account_id=? AND context=?", (account, context)
                )
                return {**base, "status": "deleted", "digest": frame["expected"]}
            now = session.store.clock()
            if not _time(now) or (row and row["revision"] >= MAX_SERIAL):
                return denied
            if row:
                db.execute(
                    "UPDATE studio_company_routine SET title=?,steps=?,revision=revision+1,updated=? WHERE account_id=? AND context=?",
                    (frame["title"], encode(frame["steps"]), now, account, context),
                )
            else:
                db.execute(
                    "INSERT INTO studio_company_routine VALUES(?,?,?,1,?,?,?)",
                    (account, context, secrets.token_hex(16), frame["title"], encode(frame["steps"]), now),
                )
            saved = db.execute(
                "SELECT * FROM studio_company_routine WHERE account_id=? AND context=?", (account, context)
            ).fetchone()
            return {**base, "status": "saved", "routine": _record(account, context, saved)}
    except _ERRORS:
        return denied
