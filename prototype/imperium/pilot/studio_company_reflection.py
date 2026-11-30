"""Private literal reflection page; no model, transfer, activity or work authority."""

from hashlib import sha256
import re
import secrets

from .contracts import ProviderError
from .store import encode, utc
from .studio_home_discard import _context as _crew_context
from .studio_offline_handoff import _context as _offline_context
from .studio_reference_shelf import _ERRORS, _literal, _serial, _time, MAX_SERIAL

VERSION = "studio-company-reflection-v1"
MAX_BODY_BYTES = 2400
SCHEMA = """
CREATE TABLE IF NOT EXISTS studio_company_reflection (
 account_id TEXT NOT NULL REFERENCES accounts(id),
 context TEXT NOT NULL CHECK(context IN ('personal','habitat','drycrew')),
 incarnation TEXT NOT NULL, revision INTEGER NOT NULL CHECK(revision>0 AND revision<=9007199254740991),
 body TEXT, updated REAL,
 CHECK((body IS NULL AND updated IS NULL) OR (body IS NOT NULL AND updated IS NOT NULL)),
 PRIMARY KEY(account_id,context)
);
"""
_REQUEST = re.compile(r"[0-9a-f]{24}\Z")
_INCARNATION = re.compile(r"[0-9a-f]{32}\Z")
_DIGEST = re.compile(r"[0-9a-f]{64}\Z")


def _hex(pattern, value):
    return type(value) is str and pattern.fullmatch(value) is not None


def _body(value):
    return _literal(value, MAX_BODY_BYTES, multiline=True) and "\r" not in value


def _context(session, db, scope, generation, priority):
    if session.crew_profile:
        context = _crew_context(session, db, scope, generation, priority)
        return context if context in ("habitat", "drycrew") else None
    if not session.owner_offline:
        return None
    binding = _offline_context(session, db, scope, generation)
    return binding[0] if binding is not None else None


def _state(session, context, scope, generation, row):
    """Current exact content token, including the empty incarnation/revision.

    An empty deleted record retains only non-content CAS metadata, preventing
    a stale initial-empty save from reviving text after a later delete.
    """
    base = [VERSION, session.account_id, context, session.id, scope, generation]
    if row is None:
        digest = sha256(encode(base + [None]).encode()).hexdigest()
        return digest, None
    if not (
        _hex(_INCARNATION, row["incarnation"])
        and _serial(row["revision"], positive=True)
        and (row["body"] is None and row["updated"] is None or _body(row["body"]) and _time(row["updated"]))
    ):
        raise ValueError("reflection-page-invalid")
    digest = sha256(
        encode(base + [row["incarnation"], row["revision"], row["body"], row["updated"]]).encode()
    ).hexdigest()
    page = None if row["body"] is None else {"body": row["body"], "saved_at": utc(row["updated"])}
    return digest, page


def execute(session, frame, priority=None):
    denied = {"status": "unavailable"}
    if type(frame) is not dict:
        return denied
    operation = frame.get("operation")
    fields = {"inspect": set(), "save": {"expected", "body"}, "delete": {"expected", "confirmed"}}
    if (
        type(operation) is not str
        or operation not in fields
        or set(frame) != {"type", "operation", "request", "scope", "generation"} | fields[operation]
        or frame["type"] != "studio-company-reflection"
        or not _hex(_REQUEST, frame["request"])
        or (operation != "inspect" and not _hex(_DIGEST, frame["expected"]))
        or (operation == "save" and not _body(frame["body"]))
        or (operation == "delete" and frame["confirmed"] is not True)
    ):
        return denied
    scope, generation = frame["scope"], frame["generation"]
    try:
        with session.lock, session.store.db(timeout=0.05) as db:
            db.execute("BEGIN" if operation == "inspect" else "BEGIN IMMEDIATE")
            context = _context(session, db, scope, generation, priority)
            if context is None:
                return denied
            account = session.account_id
            query = "SELECT * FROM studio_company_reflection WHERE account_id=? AND context=?"
            row = db.execute(query, (account, context)).fetchone()
            digest, page = _state(session, context, scope, generation, row)
            base = {"version": VERSION, "context": context}
            if operation == "inspect":
                if _context(session, db, scope, generation, priority) != context:
                    return denied
                return {**base, "status": "inspected", "revision": digest, "page": page}
            if frame["expected"] != digest:
                return {"status": "changed"}
            if (row and row["revision"] >= MAX_SERIAL) or (operation == "delete" and page is None):
                return denied
            if operation == "delete":
                db.execute("PRAGMA secure_delete=ON")
                db.execute(
                    "UPDATE studio_company_reflection SET body=NULL,updated=NULL,revision=revision+1 WHERE account_id=? AND context=?",
                    (account, context),
                )
            else:
                now = session.store.clock()
                if not _time(now):
                    return denied
                if row:
                    db.execute(
                        "UPDATE studio_company_reflection SET body=?,updated=?,revision=revision+1 WHERE account_id=? AND context=?",
                        (frame["body"], now, account, context),
                    )
                else:
                    db.execute(
                        "INSERT INTO studio_company_reflection VALUES(?,?,?,1,?,?)",
                        (account, context, secrets.token_hex(16), frame["body"], now),
                    )
            # If crew priority changed during the operation, roll back rather
            # than returning an unavailable response with a committed write.
            if _context(session, db, scope, generation, priority) != context:
                raise ProviderError("reflection-context-changed")
            digest, page = _state(
                session, context, scope, generation, db.execute(query, (account, context)).fetchone()
            )
            return {
                **base,
                "status": "deleted" if operation == "delete" else "saved",
                "revision": digest,
                "page": page,
            }
    except _ERRORS:
        return denied
