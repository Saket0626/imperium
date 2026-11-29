"""Explicit owner-local checklist, not broker work or scheduled reminders."""

from dataclasses import dataclass, field
from datetime import date
from hashlib import sha256
import hmac
import re
import secrets
import threading

from .store import encode, utc

# Reuse the exact established normal/Offline Studio review boundary. This
# avoids inventing separate owner, peer-session, scope or playback rules.
from .studio_reference_shelf import (
    _eligible,
    _hex,
    _serial,
    _time,
    _literal,
    _ERRORS,
    MAX_SERIAL,
    REVIEW_SECONDS,
    _ID,
    _DIGEST,
)

VERSION = "studio-local-checklist-v1"
PROVENANCE = "owner-entered-local"
MAX_ITEMS = 32
MAX_TITLE_BYTES = 240
SCHEMA = """
CREATE TABLE IF NOT EXISTS studio_local_checklist (
 account_id TEXT NOT NULL REFERENCES accounts(id), id TEXT NOT NULL,
 revision INTEGER NOT NULL CHECK(revision>0 AND revision<=9007199254740991),
 title TEXT NOT NULL CHECK(length(CAST(title AS BLOB)) BETWEEN 1 AND 240),
 due_date TEXT, state TEXT NOT NULL CHECK(state IN ('open','completed')),
 created REAL NOT NULL, updated REAL NOT NULL, completed REAL,
 PRIMARY KEY(account_id,id),
 CHECK(updated>=created),
 CHECK((state='open' AND completed IS NULL) OR (state='completed' AND completed IS NOT NULL AND completed>=created AND completed<=updated))
);
"""
_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}\Z", re.ASCII)
_FIELDS = "id,revision,title,due_date,state,created,updated,completed"


def _due(value):
    if value is None:
        return True
    try:
        return (
            type(value) is str
            and _DATE.fullmatch(value) is not None
            and date.fromisoformat(value).isoformat() == value
        )
    except ValueError:
        return False


def _values(title, due_date, state):
    if not _literal(title, MAX_TITLE_BYTES) or not _due(due_date) or state not in {"open", "completed"}:
        raise ValueError("local-checklist-invalid")
    return {"title": title, "due_date": due_date, "state": state, "provenance": PROVENANCE}


def _item(account, row):
    values = _values(row["title"], row["due_date"], row["state"])
    completed = row["completed"]
    if (
        not _hex(_ID, row["id"])
        or not _serial(row["revision"], positive=True)
        or not _time(row["created"])
        or not _time(row["updated"])
        or row["created"] > row["updated"]
        or (row["state"] == "open" and completed is not None)
        or (
            row["state"] == "completed"
            and (not _time(completed) or not row["created"] <= completed <= row["updated"])
        )
    ):
        raise ValueError("local-checklist-invalid")
    digest = sha256(
        encode(
            [VERSION, account, row["id"], row["revision"], values, row["created"], row["updated"], completed]
        ).encode()
    ).hexdigest()
    return {
        "id": row["id"],
        "digest": digest,
        "revision": row["revision"],
        **values,
        "created_at": utc(row["created"]),
        "updated_at": utc(row["updated"]),
        "completed_at": utc(completed) if completed is not None else None,
    }


def _items(db, account, now):
    rows = db.execute(
        f"SELECT {_FIELDS} FROM studio_local_checklist WHERE account_id=? "
        "ORDER BY CASE state WHEN 'open' THEN 0 ELSE 1 END, "
        "CASE WHEN state='open' AND due_date IS NULL THEN 1 ELSE 0 END, "
        "CASE WHEN state='open' THEN due_date END ASC, updated DESC,id ASC LIMIT ?",
        (account, MAX_ITEMS + 1),
    ).fetchall()
    if len(rows) > MAX_ITEMS or any(row["updated"] > now for row in rows):
        raise ValueError("local-checklist-invalid")
    return [_item(account, row) for row in rows]


def _selected(items, id, digest):
    if not _hex(_ID, id) or not _hex(_DIGEST, digest):
        return None
    return next(
        (item for item in items if item["id"] == id and hmac.compare_digest(item["digest"], digest)), None
    )


def browse(session, scope, generation):
    try:
        with session.lock, session.store.read_db(timeout=0.05) as db:
            now = session.store.clock()
            if not _eligible(session, scope, generation, db, now):
                return None
            items = _items(db, session.account_id, now)
            count = sum(item["state"] == "open" for item in items)
            return {
                "version": VERSION,
                "items": items,
                "open_count": count,
                "completed_count": len(items) - count,
                "more": False,
            }
    except _ERRORS:
        return None


@dataclass(frozen=True)
class Pending:
    account_id: str
    session_id: str
    epoch: int
    scope: int
    generation: int
    operation: str
    id: str
    old_digest: str | None
    values: tuple[str, str | None, str] | None = field(repr=False)
    token: str = field(repr=False)
    created: float
    expires: float
    _used: threading.Event = field(default_factory=threading.Event, repr=False, compare=False)


def preview(session, scope, generation, operation, fields):
    expected = {
        "create": {"title", "due_date"},
        "replace": {"id", "digest", "title", "due_date"},
        "complete": {"id", "digest"},
        "reopen": {"id", "digest"},
        "delete": {"id", "digest"},
    }
    if (
        type(operation) is not str
        or operation not in expected
        or type(fields) is not dict
        or set(fields) != expected[operation]
    ):
        return None
    try:
        with session.lock, session.store.read_db(timeout=0.05) as db:
            now = session.store.clock()
            if not _eligible(session, scope, generation, db, now) or not _time(now + REVIEW_SECONDS):
                return None
            items = _items(db, session.account_id, now)
            selected = None if operation == "create" else _selected(items, fields["id"], fields["digest"])
            if operation == "create":
                if len(items) >= MAX_ITEMS:
                    return None
                after = _values(fields["title"], fields["due_date"], "open")
            elif selected is None:
                return None
            elif operation == "delete":
                after = None
            elif operation == "replace":
                if selected["state"] != "open" or selected["revision"] >= MAX_SERIAL:
                    return None
                after = _values(fields["title"], fields["due_date"], "open")
                if selected["title"] == after["title"] and selected["due_date"] == after["due_date"]:
                    return None
            else:
                state = "completed" if operation == "complete" else "open"
                if selected["state"] == state or selected["revision"] >= MAX_SERIAL:
                    return None
                after = _values(selected["title"], selected["due_date"], state)
            values = (after["title"], after["due_date"], after["state"]) if after is not None else None
            pending = Pending(
                session.account_id,
                session.id,
                session.epoch,
                scope,
                generation,
                operation,
                secrets.token_hex(16) if selected is None else selected["id"],
                selected["digest"] if selected is not None else None,
                values,
                secrets.token_hex(16),
                now,
                now + REVIEW_SECONDS,
            )
            return pending, {
                "version": VERSION,
                "token": pending.token,
                "scope": scope,
                "generation": generation,
                "expires_in": REVIEW_SECONDS,
                "operation": operation,
                "before": selected,
                "after": after,
            }
    except _ERRORS:
        return None


def confirm(session, pending, *, scope, generation, token, confirmed):
    unavailable = {"status": "unavailable"}
    if (
        type(pending) is not Pending
        or type(confirmed) is not bool
        or not _hex(_ID, token)
        or not _hex(_ID, pending.token)
        or not hmac.compare_digest(token, pending.token)
        or (session.account_id, session.id, session.epoch)
        != (pending.account_id, pending.session_id, pending.epoch)
    ):
        return unavailable
    try:
        with session.lock:
            if pending._used.is_set():
                return unavailable
            pending._used.set()
            if (
                not confirmed
                or not _serial(scope)
                or not _serial(generation)
                or scope != pending.scope
                or generation != pending.generation
                or not _hex(_ID, pending.id)
                or pending.operation not in {"create", "replace", "complete", "reopen", "delete"}
                or not _time(pending.created)
                or not _time(pending.expires)
                or pending.expires - pending.created != REVIEW_SECONDS
                or (pending.operation == "create" and pending.old_digest is not None)
                or (pending.operation != "create" and not _hex(_DIGEST, pending.old_digest))
                or (pending.operation == "delete" and pending.values is not None)
            ):
                return unavailable
            values = None
            if pending.operation != "delete":
                if type(pending.values) is not tuple or len(pending.values) != 3:
                    return unavailable
                values = _values(*pending.values)
                if values["state"] != ("completed" if pending.operation == "complete" else "open"):
                    return unavailable
            with session.store.db(timeout=0.05) as db:
                db.execute("BEGIN IMMEDIATE")
                now, account = session.store.clock(), session.account_id
                if (
                    not _time(now)
                    or not pending.created <= now < pending.expires
                    or not _eligible(session, scope, generation, db, now)
                ):
                    return unavailable
                items = _items(db, account, now)
                selected = next((item for item in items if item["id"] == pending.id), None)
                if pending.operation == "create":
                    if selected is not None:
                        return {"status": "changed"}
                    if len(items) >= MAX_ITEMS:
                        return {"status": "capacity"}
                    db.execute(
                        "INSERT INTO studio_local_checklist VALUES(?,?,1,?,?,'open',?,?,NULL)",
                        (account, pending.id, values["title"], values["due_date"], now, now),
                    )
                    status = "created"
                elif selected is None or not hmac.compare_digest(selected["digest"], pending.old_digest):
                    return {"status": "changed"}
                elif pending.operation == "delete":
                    db.execute(
                        "DELETE FROM studio_local_checklist WHERE account_id=? AND id=? AND revision=?",
                        (account, pending.id, selected["revision"]),
                    )
                    status = "deleted"
                elif pending.operation == "replace":
                    if (
                        selected["state"] != "open"
                        or selected["revision"] >= MAX_SERIAL
                        or (
                            selected["title"] == values["title"]
                            and selected["due_date"] == values["due_date"]
                        )
                    ):
                        return {"status": "changed"}
                    db.execute(
                        "UPDATE studio_local_checklist SET title=?,due_date=?,updated=?,revision=revision+1 "
                        "WHERE account_id=? AND id=? AND revision=? AND state='open'",
                        (values["title"], values["due_date"], now, account, pending.id, selected["revision"]),
                    )
                    status = "replaced"
                else:
                    if (
                        selected["revision"] >= MAX_SERIAL
                        or selected["state"] == values["state"]
                        or selected["title"] != values["title"]
                        or selected["due_date"] != values["due_date"]
                    ):
                        return {"status": "changed"}
                    db.execute(
                        "UPDATE studio_local_checklist SET state=?,completed=?,updated=?,revision=revision+1 "
                        "WHERE account_id=? AND id=? AND revision=?",
                        (
                            values["state"],
                            now if values["state"] == "completed" else None,
                            now,
                            account,
                            pending.id,
                            selected["revision"],
                        ),
                    )
                    status = "completed" if pending.operation == "complete" else "reopened"
                if db.execute("SELECT changes()").fetchone()[0] != 1:
                    raise ValueError("local-checklist-conflict")
                row = db.execute(
                    f"SELECT {_FIELDS} FROM studio_local_checklist WHERE account_id=? AND id=?",
                    (account, pending.id),
                ).fetchone()
                result = {
                    "status": status,
                    "id": pending.id,
                    "digest": _item(account, row)["digest"] if row else None,
                }
            return result
    except _ERRORS:
        return unavailable
