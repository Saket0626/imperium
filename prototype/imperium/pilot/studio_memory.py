"""Explicit, scoped inspection and exact owner management of local saved facts."""

from hashlib import sha256
import hmac
import math
import re
import sqlite3

from .privacy import blocked
from .read_providers import READ_PROVIDERS
from .store import encode, utc


PAGE_SIZE = 20
MAX_OFFSET = 10000
_REQUEST = re.compile(r"[a-f0-9]{24}\Z")
_DIGEST = re.compile(r"[a-f0-9]{64}\Z")
_SOURCE = "studio-local-memory:"
_EXTERNAL_NAMES = {"google", "gmail", "calendar"} | {
    name for spec in READ_PROVIDERS for name in (*spec.sources, *(app for app, _ in spec.apps))
}
_SOURCE_NAMES = tuple(sorted(_EXTERNAL_NAMES))
_SOURCE_MARKERS = ",".join("?" for _ in _SOURCE_NAMES)


def _local_source(source):
    return isinstance(source, str) and source.casefold().split(":", 1)[0] not in _EXTERNAL_NAMES


def _digest(account_id, scope, row):
    return sha256(
        encode([account_id, scope, row["name"], row["content"], row["source"], row["updated"]]).encode()
    ).hexdigest()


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
            if getattr(session, "owner_offline", False):
                from .offline_owner import memory_rows

                rows = memory_rows(db, session.account_id, context=space, offset=offset, limit=PAGE_SIZE + 1)
            else:
                rows = db.execute(
                    f"SELECT m.name,m.content,m.source,m.updated,EXISTS(SELECT 1 FROM messages u "
                    "WHERE u.account_id=m.account_id AND u.event_id=m.source AND u.role='user' "
                    "AND lower(ltrim(u.content)) LIKE 'remember %') AS owner_command "
                    f"FROM {table} m WHERE m.account_id=? {condition} "
                    "AND NOT EXISTS (SELECT 1 FROM privacy_items p WHERE p.account_id=m.account_id AND p.item_id=m.source) "
                    "AND lower(CASE WHEN instr(m.source, ':')>0 THEN "
                    "substr(m.source,1,instr(m.source, ':')-1) ELSE m.source END) "
                    f"NOT IN ({_SOURCE_MARKERS}) "
                    "ORDER BY m.updated DESC,m.name ASC LIMIT ? OFFSET ?",
                    (*args, *_SOURCE_NAMES, PAGE_SIZE + 1, offset),
                ).fetchall()
            private_context = None
            if getattr(session, "owner_offline", False) and space in {"personal", "habitat"}:
                from .studio_company_forget import current_context as private_forget_context, fact as private_forget_fact

                private_context = private_forget_context(session, db, scope, session.generation)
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
                exact_private = private_forget_fact(session, db, private_context, row, session.store.clock()) if private_context is not None else None
                result.append(
                    {
                        "name": row["name"],
                        "content": row["content"],
                        "updated_at": utc(row["updated"]),
                        "source": "owner-saved"
                        if company or row["owner_command"] or row["source"].startswith(_SOURCE)
                        else "local-record",
                        **(
                            {"digest": _digest(session.account_id, scope, row)}
                            if not company and not session.crew_profile
                            else {}
                        ),
                        **({"private_forget_digest": exact_private["digest"]} if exact_private else {}),
                    }
                )
            return {
                "context": space,
                "facts": result,
                "more": len(rows) > PAGE_SIZE,
                "editable": not company and not session.crew_profile,
            }
    except (sqlite3.Error, ValueError, OverflowError, OSError):
        return None


def mutate(session, *, scope, operation, name, content, expected_digest, request, confirm_clear=False):
    """CAS against an explicit owner-selected local fact, in one transaction.

    No model, provider, carrier or work approval is invoked. A save retires
    already-started conversational responses (but preserves stored history);
    Forget has the existing account conversation-copy erasure semantics and
    requires explicit acknowledgement of that scope. Old page/reply/input
    tokens cannot mutate a later context or overwrite a more recent value.
    """
    if (
        type(scope) is not int
        or scope < 0
        or type(operation) is not str
        or operation not in {"save", "forget"}
        or not isinstance(name, str)
        or not 1 <= len(name) <= 80
        or name != name.strip()
        or any(ord(c) < 32 or ord(c) == 127 for c in name)
        or not isinstance(request, str)
        or not _REQUEST.fullmatch(request)
        or (
            expected_digest is not None
            and (not isinstance(expected_digest, str) or not _DIGEST.fullmatch(expected_digest))
        )
        or type(confirm_clear) is not bool
        or getattr(session, "_carrier_live", None) is not None
        or session.crew_profile
    ):
        return {"status": "unavailable"}
    if operation == "save" and (
        not isinstance(content, str)
        or not 1 <= len(content) <= 2000
        or not content.strip()
        or any((ord(c) < 32 and c not in "\r\n\t") or ord(c) == 127 for c in content)
        or confirm_clear
    ):
        return {"status": "invalid-fact"}
    if operation == "forget" and (
        content is not None or expected_digest is None or confirm_clear is not True
    ):
        return {"status": "confirmation-required"}
    store, account = session.store, session.account_id
    try:
        with session.lock, store.db(timeout=0.1) as db:
            db.execute("BEGIN IMMEDIATE")
            if session._active_session(db) is None or session.busy or session.listening_context is not None:
                return {"status": "unavailable"}
            state = db.execute(
                "SELECT generation,enabled,muted FROM company_state WHERE account_id=?", (account,)
            ).fetchone()
            if (state["generation"] if state else 0) != scope or (
                state and (state["enabled"] or state["muted"])
            ):
                return {"status": "unavailable"}
            if db.execute(
                "SELECT 1 FROM activity WHERE account_id=? AND event IN ('studio-memory-saved','studio-memory-forgotten') AND json_extract(detail,'$.request')=? LIMIT 1",
                (account, request),
            ).fetchone():
                return {"status": "changed"}
            row = db.execute(
                "SELECT name,content,source,updated FROM memories WHERE account_id=? AND name=?",
                (account, name),
            ).fetchone()
            if row is not None and getattr(session, "owner_offline", False):
                from .offline_owner import memory_current

                if not memory_current(db, account, row):
                    return {"status": "changed"}
            if row is None:
                if expected_digest is not None or operation == "forget":
                    return {"status": "changed"}
            elif (
                expected_digest is None
                or not _local_source(row["source"])
                or blocked(db, account, row["source"])
                or not hmac.compare_digest(expected_digest, _digest(account, scope, row))
            ):
                return {"status": "changed"}
            now = store.clock()
            # The current account/route remains admitted; fence only prior
            # conversation snapshots and their undispatched local reviews.
            db.execute(
                "INSERT INTO company_state(account_id,context,enabled,generation,muted,updated) VALUES(?,'personal',0,?,0,?) "
                "ON CONFLICT(account_id) DO UPDATE SET generation=excluded.generation,updated=excluded.updated",
                (account, scope + 1, now),
            )
            if operation == "save":
                store.remember(account, name, content, _SOURCE + request, _db=db, owner_explicit=True)
                status = "saved"
            else:
                store.forget(account, name, _db=db)
                status = "forgotten"
            db.execute(
                "INSERT INTO activity(account_id,event,detail,created) VALUES(?,?,?,?)",
                (account, "studio-memory-" + status, encode({"request": request, "scope": scope + 1}), now),
            )
            return {"status": status, "scope": scope + 1}
    except (sqlite3.Error, ValueError, TypeError, OverflowError, OSError):
        return {"status": "unavailable"}
