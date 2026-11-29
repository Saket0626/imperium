"""Explicit normal-owner reference notes, isolated from recall and execution."""

from dataclasses import dataclass, field
from hashlib import sha256
import hmac
import math
import re
import secrets
import sqlite3
import threading

from .contracts import ProviderError
from .store import encode, utc
from .studio_conversation_activity import _current
from .studio_dialogue_erase import _no_concurrent_owner_context


VERSION = "studio-reference-shelf-v1"
PROVENANCE = "owner-provided-unverified"
REVIEW_SECONDS = 90
MAX_NOTES = 32
MAX_TOTAL_BYTES = 256 * 1024
MAX_TITLE_BYTES = 120
MAX_SOURCE_BYTES = 160
MAX_TEXT_BYTES = 12000
MAX_QUERY_BYTES = 160
MAX_SNIPPET_BYTES = 160
MAX_SERIAL = 2**53 - 1

SCHEMA = """
CREATE TABLE IF NOT EXISTS studio_reference_notes (
 account_id TEXT NOT NULL REFERENCES accounts(id), id TEXT NOT NULL,
 revision INTEGER NOT NULL CHECK(revision>0 AND revision<=9007199254740991),
 title TEXT NOT NULL CHECK(length(CAST(title AS BLOB)) BETWEEN 1 AND 120),
 source_label TEXT NOT NULL CHECK(length(CAST(source_label AS BLOB)) BETWEEN 1 AND 160),
 text TEXT NOT NULL CHECK(length(CAST(text AS BLOB)) BETWEEN 1 AND 12000),
 updated REAL NOT NULL, PRIMARY KEY(account_id,id)
);
"""
_ID = re.compile(r"[a-f0-9]{32}\Z", re.ASCII)
_DIGEST = re.compile(r"[a-f0-9]{64}\Z", re.ASCII)
_ERRORS = (
    sqlite3.Error,
    ProviderError,
    ValueError,
    TypeError,
    KeyError,
    UnicodeError,
    OSError,
    OverflowError,
)
_FIELDS = ("title", "source_label", "text")


def _hex(pattern, value):
    return type(value) is str and pattern.fullmatch(value) is not None


def _serial(value, *, positive=False):
    return type(value) is int and int(positive) <= value <= MAX_SERIAL


def _time(value):
    return type(value) in (int, float) and math.isfinite(value) and 0 <= value <= 253402300799


def _literal(value, max_bytes, *, multiline=False, query=False):
    if type(value) is not str:
        return False
    if not query and (not value.strip() or (not multiline and value != value.strip())):
        return False
    if any((ord(c) < 32 or 127 <= ord(c) <= 159) and not (multiline and c in "\r\n\t") for c in value):
        return False
    try:
        return len(value.encode("utf-8")) <= max_bytes
    except UnicodeError:
        return False


def _values(fields):
    title, source, text = (fields[k] for k in _FIELDS)
    if not (
        _literal(title, MAX_TITLE_BYTES)
        and _literal(source, MAX_SOURCE_BYTES)
        and _literal(text, MAX_TEXT_BYTES, multiline=True)
    ):
        raise ValueError("reference-note-invalid")
    return title, source, text


def _size(values):
    return sum(len(value.encode("utf-8")) for value in values)


def _eligible(session, scope, generation, db, now):
    if (
        not _serial(scope)
        or not _serial(generation)
        or not _time(now)
        or not _current(session, scope, generation, db)
        or session._transport_live is None
        or session._repeat_active
        or session._repeat_candidate is not None
        or session._pending_prefix is not None
        or session.playback_offer is not None
        or not _no_concurrent_owner_context(db, session, now)
    ):
        return False
    row = db.execute("SELECT mode FROM studio_session_origins WHERE session_id=?", (session.id,)).fetchone()
    return row is not None and row[0] == ("offline" if session.owner_offline else "normal")


def _note(account, row):
    if not _hex(_ID, row["id"]) or not _serial(row["revision"], positive=True) or not _time(row["updated"]):
        raise ValueError("reference-note-invalid")
    values = _values(row)
    digest = sha256(
        encode([VERSION, account, row["id"], row["revision"], row["updated"], *values]).encode()
    ).hexdigest()
    return {
        "id": row["id"],
        "digest": digest,
        "revision": row["revision"],
        **dict(zip(_FIELDS, values)),
        "updated_at": utc(row["updated"]),
        "provenance": PROVENANCE,
    }


def _rows(db, account):
    rows = db.execute(
        "SELECT id,revision,title,source_label,text,updated FROM studio_reference_notes "
        "WHERE account_id=? ORDER BY updated DESC,id ASC LIMIT ?",
        (account, MAX_NOTES + 1),
    ).fetchall()
    if len(rows) > MAX_NOTES or sum(_size(_values(row)) for row in rows) > MAX_TOTAL_BYTES:
        raise ValueError("reference-shelf-invalid")
    return [_note(account, row) for row in rows]


def _selection(notes, note_id, digest):
    if not _hex(_ID, note_id) or not _hex(_DIGEST, digest):
        return None
    return next(
        (note for note in notes if note["id"] == note_id and hmac.compare_digest(note["digest"], digest)),
        None,
    )


def _snippet(text, folded_query):
    # Map the casefold offset back to actual characters, including expansions
    # such as ß→ss. Slice on UTF-8 character boundaries, never HTML or regex.
    match = text.casefold().find(folded_query)
    if match < 0:
        return ""
    start = 0
    folded_length = 0
    for index, character in enumerate(text):
        folded_length += len(character.casefold())
        if folded_length > match:
            start = max(0, index - 24)
            break
    return text[start:].encode("utf-8")[:MAX_SNIPPET_BYTES].decode("utf-8", errors="ignore")


def browse(session, scope, generation, query):
    """Bounded literal listing; an empty query never exposes source or body."""
    if not _literal(query, MAX_QUERY_BYTES, query=True):
        return None
    try:
        with session.lock, session.store.read_db(timeout=0.05) as db:
            if not _eligible(session, scope, generation, db, session.store.clock()):
                return None
            folded = query.casefold()
            result = []
            for note in _rows(db, session.account_id):
                if not query or any(folded in note[key].casefold() for key in _FIELDS):
                    row = {key: note[key] for key in ("id", "digest", "revision", "title", "updated_at")}
                    if query:
                        row.update(source_label=note["source_label"], snippet=_snippet(note["text"], folded))
                    result.append(row)
            return {"version": VERSION, "query": query, "notes": result, "more": False}
    except _ERRORS:
        return None


def get(session, scope, generation, id, digest):  # noqa: A002 - exact wire field name
    """Read only an explicitly selected, current note revision."""
    if not _hex(_ID, id) or not _hex(_DIGEST, digest):
        return None
    try:
        with session.lock, session.store.read_db(timeout=0.05) as db:
            if not _eligible(session, scope, generation, db, session.store.clock()):
                return None
            selected = _selection(_rows(db, session.account_id), id, digest)
            return {"version": VERSION, "note": selected} if selected is not None else None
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
    values: tuple[str, str, str] | None = field(repr=False)
    token: str = field(repr=False)
    created: float
    expires: float
    _used: threading.Event = field(default_factory=threading.Event, repr=False, compare=False)


def _capacity(notes, *, operation, selected, values):
    if operation == "delete":
        return True
    count = len(notes) + int(operation == "create")
    total = sum(_size(_values(note)) for note in notes if selected is None or note["id"] != selected["id"])
    return values is not None and count <= MAX_NOTES and total + _size(values) <= MAX_TOTAL_BYTES


def preview(session, scope, generation, operation, fields):
    expected = {
        "create": {*_FIELDS},
        "replace": {*_FIELDS, "id", "digest"},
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
        values = _values(fields) if operation != "delete" else None
        with session.lock, session.store.read_db(timeout=0.05) as db:
            now = session.store.clock()
            if not _eligible(session, scope, generation, db, now) or not _time(now + REVIEW_SECONDS):
                return None
            notes = _rows(db, session.account_id)
            selected = None if operation == "create" else _selection(notes, fields["id"], fields["digest"])
            if operation != "create" and selected is None:
                return None
            if operation == "replace" and (selected["revision"] >= MAX_SERIAL or _values(selected) == values):
                return None
            if not _capacity(notes, operation=operation, selected=selected, values=values):
                return None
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
                "after": (
                    {**dict(zip(_FIELDS, values)), "provenance": PROVENANCE} if values is not None else None
                ),
            }
    except _ERRORS:
        return None


def confirm(session, pending, *, scope, generation, token, confirmed):
    """One-use RAM review, exact note CAS, no provider/model/other data writes."""
    unavailable = {"status": "unavailable"}
    if (
        type(pending) is not Pending
        or type(confirmed) is not bool
        or not _hex(_ID, token)
        or not _hex(_ID, pending.token)
        or not hmac.compare_digest(token, pending.token)
        or session.account_id != pending.account_id
        or session.id != pending.session_id
        or session.epoch != pending.epoch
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
                or pending.operation not in {"create", "replace", "delete"}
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
                if type(pending.values) is not tuple or len(pending.values) != len(_FIELDS):
                    return unavailable
                values = _values(dict(zip(_FIELDS, pending.values)))
            with session.store.db(timeout=0.05) as db:
                db.execute("BEGIN IMMEDIATE")
                now, account = session.store.clock(), session.account_id
                if (
                    not _time(now)
                    or not pending.created <= now < pending.expires
                    or not _eligible(session, scope, generation, db, now)
                ):
                    return unavailable
                notes = _rows(db, account)
                selected = next((note for note in notes if note["id"] == pending.id), None)
                if pending.operation == "create":
                    if selected is not None:
                        return {"status": "changed"}
                elif selected is None or not hmac.compare_digest(selected["digest"], pending.old_digest):
                    return {"status": "changed"}
                if not _capacity(notes, operation=pending.operation, selected=selected, values=values):
                    return {"status": "capacity"}
                if pending.operation == "create":
                    db.execute(
                        "INSERT INTO studio_reference_notes VALUES(?,?,1,?,?,?,?)",
                        (account, pending.id, *values, now),
                    )
                    status = "created"
                elif pending.operation == "replace":
                    if selected["revision"] >= MAX_SERIAL or _values(selected) == values:
                        return {"status": "changed"}
                    db.execute(
                        "UPDATE studio_reference_notes SET title=?,source_label=?,text=?,updated=?,revision=revision+1 "
                        "WHERE account_id=? AND id=? AND revision=?",
                        (*values, now, account, pending.id, selected["revision"]),
                    )
                    status = "replaced"
                else:
                    db.execute(
                        "DELETE FROM studio_reference_notes WHERE account_id=? AND id=? AND revision=?",
                        (account, pending.id, selected["revision"]),
                    )
                    status = "deleted"
                if db.execute("SELECT changes()").fetchone()[0] != 1:
                    raise ValueError("reference-shelf-conflict")
                row = db.execute(
                    "SELECT id,revision,title,source_label,text,updated FROM studio_reference_notes WHERE account_id=? AND id=?",
                    (account, pending.id),
                ).fetchone()
                result = {
                    "status": status,
                    "id": pending.id,
                    "digest": _note(account, row)["digest"] if row is not None else None,
                }
            return result
    except _ERRORS:
        return unavailable
