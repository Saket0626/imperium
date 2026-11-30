"""Literal offline owner notes, never a home-send draft or conversation input."""

from hashlib import sha256
import re

from .store import encode, identity, utc
from .studio_reference_shelf import _ERRORS, _literal, _serial, _time
from .studio_dialogue_erase import _no_concurrent_owner_context


VERSION = "studio-offline-handoff-v1"
CONTEXTS = ("personal", "habitat")
MAX_NOTES = 16
SCHEMA = """
CREATE TABLE IF NOT EXISTS studio_offline_handoff (
 account_id TEXT NOT NULL REFERENCES accounts(id), context TEXT NOT NULL CHECK(context IN ('personal','habitat')),
 id TEXT NOT NULL, revision INTEGER NOT NULL CHECK(revision>0 AND revision<=9007199254740991),
 subject TEXT NOT NULL, body TEXT NOT NULL, updated REAL NOT NULL,
 PRIMARY KEY(account_id,context,id)
);
"""
_ID = re.compile(r"[0-9a-f]{32}\Z")
_DIGEST = re.compile(r"[0-9a-f]{64}\Z")
_REQUEST = re.compile(r"[0-9a-f]{24}\Z")


def _hex(pattern, value):
    return type(value) is str and pattern.fullmatch(value) is not None


def _payload(subject, body):
    return (
        _literal(subject, 120)
        and _literal(body, 480, multiline=True)
        and "\r" not in body
        and len(encode({"subject": subject, "body": body})) <= 650
    )


def _context(session, db, scope, generation):
    now = session.store.clock()
    if (
        not _serial(scope)
        or not _serial(generation)
        or not _time(now)
        or session.crew_profile
        or session._transport_live is None
        or getattr(session, "_carrier_live", None) is not None
        or not session._valid(db)
        or session.generation != generation
        or session.busy
        or session.reply is not None
        or session.listening_context is not None
        or session.playback_offer is not None
        or session._repeat_active
        or session._repeat_candidate is not None
        or session._pending_prefix is not None
        or not _no_concurrent_owner_context(db, session, now)
    ):
        return None
    row = db.execute(
        "SELECT s.context,s.link,s.enabled,s.muted,s.generation,a.enabled AS owner_enabled,a.epoch,a.provisioned,a.sms_provider "
        "FROM company_state s JOIN accounts a ON a.id=s.account_id WHERE s.account_id=?",
        (session.account_id,),
    ).fetchone()
    origin = db.execute(
        "SELECT mode FROM studio_session_origins WHERE session_id=?", (session.id,)
    ).fetchone()
    if (
        row is None
        or origin is None
        or origin[0] != ("offline" if session.owner_offline else "normal")
        or not row["owner_enabled"]
        or row["epoch"] != session.epoch
        or not row["provisioned"]
        or row["sms_provider"] == "local"
        or not row["enabled"]
        or row["muted"]
        or row["generation"] != scope
        or row["context"] not in CONTEXTS
        or db.execute(
            "SELECT 1 FROM privacy_jobs WHERE id=? AND state!='complete'",
            (identity(session.account_id, "company-content-erasure", row["context"]),),
        ).fetchone()
    ):
        return None
    return row["context"], not session.owner_offline and row["link"] == "online"


def _note(account, context, row, full=False):
    if not (
        _hex(_ID, row["id"])
        and _serial(row["revision"], positive=True)
        and _time(row["updated"])
        and _payload(row["subject"], row["body"])
    ):
        raise ValueError("handoff-record-invalid")
    digest = sha256(
        encode(
            [
                VERSION,
                account,
                context,
                row["id"],
                row["revision"],
                row["updated"],
                row["subject"],
                row["body"],
            ]
        ).encode()
    ).hexdigest()
    result = {
        "id": row["id"],
        "digest": digest,
        "subject": row["subject"],
        "saved_at": utc(row["updated"]),
    }
    if full:
        result["body"] = row["body"]
    return result


def execute(session, frame):
    """One local scoped journal operation. No account/provider work or external task."""
    denied = {"status": "unavailable"}
    if type(frame) is not dict:
        return denied
    operation = frame.get("operation")
    fields = {
        "list": set(),
        "get": {"id", "digest"},
        "save": {"subject", "body"},
        "update": {"id", "digest", "subject", "body"},
        "delete": {"id", "digest"},
        "transfer": {"id", "digest"},
    }
    if (
        type(operation) is not str
        or operation not in fields
        or set(frame) != {"type", "operation", "request", "scope", "generation"} | fields[operation]
        or frame["type"] != "studio-offline-handoff"
        or not _hex(_REQUEST, frame["request"])
    ):
        return denied
    if "id" in frame and (not _hex(_ID, frame["id"]) or not _hex(_DIGEST, frame["digest"])):
        return denied
    if "subject" in frame and not _payload(frame["subject"], frame["body"]):
        return denied
    editing = operation in {"save", "update", "delete"}
    try:
        with session.lock, session.store.db(timeout=0.05) as db:
            db.execute("BEGIN IMMEDIATE" if editing else "BEGIN")
            binding = _context(session, db, frame["scope"], frame["generation"])
            if binding is None:
                return denied
            context, transfer = binding
            account = session.account_id
            if (
                operation in {"save", "update"}
                and not session.owner_offline
                or operation == "transfer"
                and not transfer
            ):
                return denied
            now = session.store.clock()
            if not _time(now):
                return denied
            base = {
                "version": VERSION,
                "context": context,
                "offline": session.owner_offline,
                "transfer": transfer,
            }
            if operation == "list":
                rows = db.execute(
                    "SELECT * FROM studio_offline_handoff WHERE account_id=? AND context=? ORDER BY updated DESC,id LIMIT ?",
                    (account, context, MAX_NOTES + 1),
                ).fetchall()
                if len(rows) > MAX_NOTES:
                    return denied
                return {**base, "status": "listed", "notes": [_note(account, context, row) for row in rows]}
            if operation == "save":
                if (
                    db.execute(
                        "SELECT count(*) FROM studio_offline_handoff WHERE account_id=? AND context=?",
                        (account, context),
                    ).fetchone()[0]
                    >= MAX_NOTES
                ):
                    return {"status": "full"}
                note_id = identity(account, context, session.id, VERSION, frame["request"])
                db.execute(
                    "INSERT INTO studio_offline_handoff VALUES(?,?,?,1,?,?,?)",
                    (account, context, note_id, frame["subject"], frame["body"], now),
                )
            else:
                note_id = frame["id"]
                row = db.execute(
                    "SELECT * FROM studio_offline_handoff WHERE account_id=? AND context=? AND id=?",
                    (account, context, note_id),
                ).fetchone()
                if row is None or _note(account, context, row)["digest"] != frame["digest"]:
                    return {"status": "changed"}
                if operation in {"get", "transfer"}:
                    return {
                        **base,
                        "status": "opened" if operation == "get" else "transfer-ready",
                        "note": _note(account, context, row, True),
                    }
                if operation == "delete":
                    db.execute("PRAGMA secure_delete=ON")
                    db.execute(
                        "DELETE FROM studio_offline_handoff WHERE account_id=? AND context=? AND id=?",
                        (account, context, note_id),
                    )
                    return {**base, "status": "deleted", "id": note_id, "digest": frame["digest"]}
                if row["revision"] >= 2**53 - 1:
                    return denied
                db.execute(
                    "UPDATE studio_offline_handoff SET revision=revision+1,subject=?,body=?,updated=? WHERE account_id=? AND context=? AND id=?",
                    (frame["subject"], frame["body"], now, account, context, note_id),
                )
            row = db.execute(
                "SELECT * FROM studio_offline_handoff WHERE account_id=? AND context=? AND id=?",
                (account, context, note_id),
            ).fetchone()
            return {**base, "status": "saved", "note": _note(account, context, row, True)}
    except _ERRORS:
        return denied
