"""Finite, exactly reviewed recurring local visual reminders.

No carrier schedule, broker action, model input, background provider worker,
or automatic extension. Each reviewed civil date has one durable occurrence.
"""

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from hashlib import sha256
import hmac
import json
import re
import secrets
import threading
from zoneinfo import ZoneInfo

from .store import encode, parse_provider_time, utc
from .studio_reference_shelf import (
    _eligible,
    _hex,
    _literal,
    _serial,
    _time,
    _ERRORS,
    _ID,
    _DIGEST,
    REVIEW_SECONDS,
)
from .studio_reminder_entry import wall_time
from .studio_reminders import _session_lock, _session_state, MAX_LATE_SECONDS
from .privacy import _table
from .studio_dialogue_erase import _no_concurrent_owner_context

VERSION = "studio-reminder-series-v1"
MAX_DAYS = 31
MAX_ACTIVE = 8
MAX_RETAINED = 32
_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}\Z", re.ASCII)
_CLOCK = re.compile(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]\Z", re.ASCII)
_FIELDS = frozenset({"text", "frequency", "timezone", "clock", "start_date", "end_date", "fold", "missing"})
SCHEMA = """
CREATE TABLE IF NOT EXISTS studio_reminder_series (
 account_id TEXT NOT NULL REFERENCES accounts(id), id TEXT NOT NULL, epoch INTEGER NOT NULL,
 plan TEXT NOT NULL, plan_digest TEXT NOT NULL, created REAL NOT NULL,
 state TEXT NOT NULL CHECK(state IN ('active','finished','stopped','invalidated')), settled REAL,
 PRIMARY KEY(account_id,id),
 CHECK((state='active' AND settled IS NULL) OR (state!='active' AND settled IS NOT NULL AND settled>=created))
);
CREATE TABLE IF NOT EXISTS studio_reminder_series_occurrences (
 account_id TEXT NOT NULL, series_id TEXT NOT NULL, id TEXT NOT NULL, civil_date TEXT NOT NULL,
 due REAL, notify_until REAL, state TEXT NOT NULL CHECK(state IN ('scheduled','due','acknowledged','expired','cancelled','invalidated','skipped-nonexistent')),
 due_recorded REAL, settled REAL,
 PRIMARY KEY(account_id,id), UNIQUE(account_id,series_id,civil_date),
 FOREIGN KEY(account_id,series_id) REFERENCES studio_reminder_series(account_id,id),
 CHECK((state='skipped-nonexistent' AND due IS NULL AND notify_until IS NULL) OR (state!='skipped-nonexistent' AND due IS NOT NULL AND notify_until>due))
);
CREATE TABLE IF NOT EXISTS studio_reminder_series_events (
 account_id TEXT NOT NULL, series_id TEXT NOT NULL, event_key TEXT NOT NULL, recorded REAL NOT NULL,
 PRIMARY KEY(account_id,series_id,event_key),
 FOREIGN KEY(account_id,series_id) REFERENCES studio_reminder_series(account_id,id)
);
CREATE TABLE IF NOT EXISTS studio_reminder_series_tombstones (
 account_id TEXT NOT NULL REFERENCES accounts(id), id TEXT NOT NULL, epoch INTEGER NOT NULL,
 deleted REAL NOT NULL, PRIMARY KEY(account_id,id)
);
"""


def _civil(value):
    if type(value) is not str or not _DATE.fullmatch(value):
        raise ValueError("series-invalid-date")
    day = date.fromisoformat(value)
    if day.isoformat() != value:
        raise ValueError("series-invalid-date")
    return day


def plan(fields, saved_timezone, now):
    """Enumerate ≤31 reviewed civil days with explicit DST handling.

    All actual occurrences must be future at review and confirmation. A
    nonexistent wall minute is recorded as skipped, never silently shifted.
    """
    try:
        if (
            type(fields) is not dict
            or set(fields) != _FIELDS
            or not _time(now)
            or not _literal(fields["text"], 4800, multiline=True)
            or len(fields["text"]) > 1200
            or fields["frequency"] not in {"daily", "weekdays"}
            or type(fields["timezone"]) is not str
            or fields["timezone"] != saved_timezone
            or type(fields["clock"]) is not str
            or not _CLOCK.fullmatch(fields["clock"])
            or fields["fold"] not in {"first", "second"}
            or fields["missing"] != "skip"
        ):
            return None
        start, end = _civil(fields["start_date"]), _civil(fields["end_date"])
        span = (end - start).days + 1
        if not 1 <= span <= MAX_DAYS:
            return None
        rows = []
        for offset in range(span):
            day = start + timedelta(days=offset)
            if fields["frequency"] == "weekdays" and day.weekday() >= 5:
                continue
            stamp = day.isoformat()
            checked = wall_time(stamp, fields["clock"], saved_timezone, now)
            if checked is None:
                return None
            if checked["status"] == "nonexistent":
                rows.append(
                    {
                        "date": stamp,
                        "status": "skipped-nonexistent",
                        "local_at": None,
                        "utc_at": None,
                        "notify_until": None,
                    }
                )
                continue
            if checked["status"] == "ambiguous":
                checked = wall_time(stamp, fields["clock"], saved_timezone, now, fields["fold"])
            if checked is None or checked["status"] != "ready" or checked["selected"] is None:
                return None
            exact = checked["selected"]
            rows.append(
                {
                    "date": stamp,
                    "status": "scheduled",
                    "local_at": exact["instant"],
                    "utc_at": exact["utc"],
                    "notify_until": None,
                }
            )
        valid = [row for row in rows if row["status"] == "scheduled"]
        if not valid:
            return None
        for i, row in enumerate(valid):
            due = parse_provider_time(row["utc_at"])
            next_due = (
                parse_provider_time(valid[i + 1]["utc_at"]) if i + 1 < len(valid) else due + MAX_LATE_SECONDS
            )
            if due is None or next_due is None or not due < next_due:
                return None
            row["notify_until"] = utc(min(due + MAX_LATE_SECONDS, next_due))
        return {"version": VERSION, **fields, "occurrences": rows}
    except _ERRORS + (AttributeError,):
        return None


def _hash(value):
    return sha256(encode(value).encode()).hexdigest()


def _occurrence_id(account, series_id, civil):
    return _hash([VERSION, account, series_id, civil])[:32]


def _plan_digest(account, epoch, series_id, created, value):
    return _hash([VERSION, account, epoch, series_id, float(created), value])


def _mark(db, account, series_id, event, now):
    db.execute("INSERT INTO studio_reminder_series_events VALUES(?,?,?,?)", (account, series_id, event, now))


def _owner(session, scope, generation, db, now):
    if (
        not _eligible(session, scope, generation, db, now)
        or not session.local_reminders_enabled
        or not session.local_review_enabled
    ):
        return None
    row = db.execute(
        "SELECT timezone FROM accounts WHERE id=? AND epoch=? AND provisioned=1",
        (session.account_id, session.epoch),
    ).fetchone()
    return row["timezone"] if row is not None else None


def _notice_state(session, db, now, scope=None):
    state = _session_state(session, db, scope, now=now)
    if state is None or session._transport_live is None or not session.local_review_enabled or not _time(now):
        return None
    origin = db.execute(
        "SELECT mode FROM studio_session_origins WHERE session_id=?", (session.id,)
    ).fetchone()
    if origin is None or origin[0] != ("offline" if session.owner_offline else "normal"):
        return None
    row = db.execute(
        "SELECT timezone,provisioned,sms_provider FROM accounts WHERE id=? AND epoch=? AND enabled=1",
        (session.account_id, session.epoch),
    ).fetchone()
    if row is None or not row["provisioned"] or row["sms_provider"] == "local":
        return None
    peer = db.execute(
        "SELECT 1 FROM local_voice_sessions WHERE account_id=? AND id!=? AND expires>? LIMIT 1",
        (session.account_id, session.id, now),
    ).fetchone() is not None or (
        _table(db, "voice_sessions")
        and db.execute(
            "SELECT 1 FROM voice_sessions WHERE account_id=? AND expires>? LIMIT 1",
            (session.account_id, now),
        ).fetchone()
        is not None
    )
    return state | {
        "timezone": row["timezone"],
        "allowed": state["allowed"] and not peer,
    }


def _loaded_material(db, row):
    """Prove saved material against original exact review, not mutable due rows."""
    account, sid, epoch, created = row["account_id"], row["id"], row["epoch"], row["created"]
    if (
        not _hex(_ID, sid)
        or not _serial(epoch)
        or not _time(created)
        or not _hex(_DIGEST, row["plan_digest"])
    ):
        return None
    value = json.loads(row["plan"])
    if (
        type(value) is not dict
        or set(value) != _FIELDS | {"version", "occurrences"}
        or value["version"] != VERSION
    ):
        return None
    if not hmac.compare_digest(row["plan_digest"], _plan_digest(account, epoch, sid, created, value)):
        return None
    # Any timezone database change that alters a reviewed UTC instant retires
    # future notices; no implicit rescheduling. Use the original review clock.
    if plan({key: value[key] for key in _FIELDS}, value["timezone"], created) != value:
        return None
    if row["state"] not in {"active", "finished", "stopped", "invalidated"} or (row["state"] == "active") != (
        row["settled"] is None
    ):
        return None
    if row["settled"] is not None and (not _time(row["settled"]) or row["settled"] < created):
        return None
    events = db.execute(
        "SELECT event_key,recorded FROM studio_reminder_series_events WHERE account_id=? AND series_id=? LIMIT ?",
        (account, sid, MAX_DAYS * 2 + 3),
    ).fetchall()
    expected_events = {"created": created}
    if row["state"] != "active":
        expected_events[row["state"]] = row["settled"]
    if len(events) > MAX_DAYS * 2 + 2:
        return None
    occurrences = db.execute(
        "SELECT * FROM studio_reminder_series_occurrences WHERE account_id=? AND series_id=? ORDER BY civil_date",
        (account, sid),
    ).fetchall()
    if len(occurrences) != len(value["occurrences"]):
        return None
    public_rows = []
    for actual, exact in zip(occurrences, value["occurrences"]):
        if actual["civil_date"] != exact["date"] or actual["id"] != _occurrence_id(
            account, sid, exact["date"]
        ):
            return None
        state = actual["state"]
        due, expires, recorded, settled = (
            actual[k] for k in ("due", "notify_until", "due_recorded", "settled")
        )
        if exact["status"] == "skipped-nonexistent":
            if state != exact["status"] or any(v is not None for v in (due, expires, recorded, settled)):
                return None
        else:
            if (
                due != parse_provider_time(exact["utc_at"])
                or expires != parse_provider_time(exact["notify_until"])
                or state not in {"scheduled", "due", "acknowledged", "expired", "cancelled", "invalidated"}
            ):
                return None
            if recorded is not None and (not _time(recorded) or not due <= recorded < expires):
                return None
            if state == "scheduled" and (recorded is not None or settled is not None):
                return None
            if state == "due" and (recorded is None or settled is not None):
                return None
            if state in {"acknowledged", "expired", "cancelled", "invalidated"} and (
                not _time(settled) or settled < created or recorded is not None and settled < recorded
            ):
                return None
            if state == "acknowledged" and recorded is None or state == "cancelled" and recorded is not None:
                return None
            if state == "expired" and settled < expires:
                return None
            if recorded is not None:
                expected_events[actual["id"] + ":due"] = recorded
            if settled is not None:
                expected_events[actual["id"] + ":" + state] = settled
        public_rows.append(
            {
                "id": actual["id"],
                "date": exact["date"],
                "state": state,
                "local_at": exact["local_at"],
                "utc_at": exact["utc_at"],
                "notify_until": exact["notify_until"],
                "due_recorded_at": utc(recorded) if recorded is not None else None,
                "settled_at": utc(settled) if settled is not None else None,
            }
        )
    if row["state"] != "active" and any(x["state"] == "scheduled" for x in public_rows):
        return None
    if row["state"] in {"finished", "invalidated"} and any(x["state"] == "due" for x in public_rows):
        return None
    if {event["event_key"]: event["recorded"] for event in events} != expected_events:
        return None
    digest = _hash([row["plan_digest"], row["state"], row["settled"], public_rows])
    return {
        "id": sid,
        "digest": digest,
        "plan_digest": row["plan_digest"],
        "plan": value,
        "state": row["state"],
        "created_at": utc(created),
        "settled_at": utc(row["settled"]) if row["settled"] is not None else None,
        "occurrences": public_rows,
    }


def _loaded(db, row):
    """One damaged saved series cannot create a notice or block its peers."""
    try:
        return _loaded_material(db, row)
    except _ERRORS + (AttributeError,):
        return None


def _rows(db, session):
    rows = db.execute(
        "SELECT * FROM studio_reminder_series WHERE account_id=? AND epoch=? ORDER BY created DESC,id ASC LIMIT ?",
        (session.account_id, session.epoch, MAX_RETAINED + 1),
    ).fetchall()
    if len(rows) > MAX_RETAINED:
        raise ValueError("series-capacity-invalid")
    return rows


def has_current_series(db, session):
    """Presence is metadata-only; no title or plan is read here."""
    return bool(
        _table(db, "studio_reminder_series")
        and db.execute(
            "SELECT 1 FROM studio_reminder_series WHERE account_id=? AND epoch=? LIMIT 1",
            (session.account_id, session.epoch),
        ).fetchone()
    )


def status_occurrences(session, db, scope, kind, now, timezone, *, selected_day=None, selected_end=None):
    """Return bounded verified active occurrences in the caller's read snapshot.

    No tick, catch-up, notice creation, cancellation, model or provider work.
    ``complete`` means all current saved recurrence records were checkable;
    a damaged/zone-stale record is omitted and reported as incomplete.
    """
    if not has_current_series(db, session):
        return {"items": [], "complete": True, "allowed": True}
    items = []
    complete = True
    allowed = False
    try:
        if kind not in {"active", "day", "due", "upcoming", "next"}:
            raise ValueError("series-status-kind")
        state = _notice_state(session, db, now, scope)
        if (
            state is None
            or not state["normal"]
            or state["timezone"] != timezone
            or not _no_concurrent_owner_context(db, session, now)
        ):
            return {"items": [], "complete": False, "allowed": False}
        zone = ZoneInfo(timezone)
        allowed = state["allowed"]
        if kind == "day" and (
            type(selected_day) is not date
            or selected_end is not None
            and (type(selected_end) is not date or selected_end < selected_day)
        ):
            raise ValueError("series-status-date")
        for row in _rows(db, session):
            item = _loaded(db, row)
            if item is None or parse_provider_time(item["created_at"]) > now:
                complete = False
                continue
            if item["state"] not in {"active", "stopped"}:
                continue
            if item["plan"]["timezone"] != timezone or (
                item["settled_at"] is not None and parse_provider_time(item["settled_at"]) > now
            ):
                complete = False
                continue
            for occurrence in item["occurrences"]:
                stored = occurrence["state"]
                if stored not in {"scheduled", "due"} or item["state"] == "stopped" and stored != "due":
                    continue
                due, expiry = (
                    parse_provider_time(occurrence["utc_at"]),
                    parse_provider_time(occurrence["notify_until"]),
                )
                if not _time(due) or not _time(expiry) or not due < expiry:
                    complete = False
                    continue
                if now >= expiry:
                    continue  # Ended window is not an active/catch-up notice.
                if stored == "due":
                    recorded = parse_provider_time(occurrence["due_recorded_at"])
                    if not _time(recorded) or not due <= recorded <= now < expiry:
                        complete = False
                        continue
                    status = "due"
                else:
                    status = "due-unposted" if due <= now else "scheduled"
                if (
                    kind == "due"
                    and status not in {"due", "due-unposted"}
                    or kind in {"upcoming", "next"}
                    and status != "scheduled"
                ):
                    continue
                actual_day = datetime.fromtimestamp(due, zone).date()
                if actual_day.isoformat() != occurrence["date"]:
                    complete = False
                    continue
                if kind == "day" and not selected_day <= actual_day <= (selected_end or selected_day):
                    continue
                items.append(
                    (
                        {
                            "recurring": True,
                            "series_stopped": item["state"] == "stopped",
                            "action_id": occurrence["id"],
                            "due_at": due,
                            "day_order": due,
                            "snoozed_until": None,
                            "day_snooze_resume": None,
                        },
                        item["plan"]["text"],
                        status,
                    )
                )
        return {"items": items, "complete": complete, "allowed": allowed}
    except _ERRORS + (AttributeError, TimeoutError):
        return {"items": [], "complete": False, "allowed": False}


def browse(session, scope, generation):
    try:
        with session.lock, session.store.read_db(timeout=0.05) as db:
            now = session.store.clock()
            if _owner(session, scope, generation, db, now) is None:
                return None
            items = [_loaded(db, row) for row in _rows(db, session)]
            if any(item is None for item in items):
                return None
            return {
                "version": VERSION,
                "series": items,
                "max_days": MAX_DAYS,
                "max_active": MAX_ACTIVE,
                "max_retained": MAX_RETAINED,
            }
    except _ERRORS + (AttributeError,):
        return None


@dataclass(frozen=True)
class Pending:
    account_id: str
    session_id: str
    epoch: int
    scope: int
    generation: int
    operation: str
    series_id: str
    old_digest: str | None
    plan_json: str | None = field(repr=False)
    token: str = field(repr=False)
    created: float
    expires: float
    _used: threading.Event = field(default_factory=threading.Event, repr=False, compare=False)


def preview(session, scope, generation, operation, fields):
    if (
        type(operation) is not str
        or operation not in {"create", "stop", "delete"}
        or type(fields) is not dict
        or set(fields) != (_FIELDS if operation == "create" else {"id", "digest"})
    ):
        return None
    try:
        with session.lock, session.store.read_db(timeout=0.05) as db:
            now = session.store.clock()
            zone = _owner(session, scope, generation, db, now)
            if zone is None or not _time(now + REVIEW_SECONDS):
                return None
            rows = _rows(db, session)
            selected = None
            exact = None
            if operation == "create":
                if len(rows) >= MAX_RETAINED or sum(row["state"] == "active" for row in rows) >= MAX_ACTIVE:
                    return None
                exact = plan(fields, zone, now)
                if exact is None:
                    return None
            else:
                if not _hex(_ID, fields["id"]) or not _hex(_DIGEST, fields["digest"]):
                    return None
                row = next((row for row in rows if row["id"] == fields["id"]), None)
                selected = _loaded(db, row) if row is not None else None
                if selected is None or not hmac.compare_digest(selected["digest"], fields["digest"]):
                    return None
                if operation == "stop" and (
                    selected["state"] != "active"
                    or not any(x["state"] == "scheduled" for x in selected["occurrences"])
                ):
                    return None
                if operation == "delete" and (
                    selected["state"] == "active"
                    or any(x["state"] in {"scheduled", "due"} for x in selected["occurrences"])
                ):
                    return None
            pending = Pending(
                session.account_id,
                session.id,
                session.epoch,
                scope,
                generation,
                operation,
                secrets.token_hex(16) if selected is None else selected["id"],
                selected["digest"] if selected else None,
                encode(exact) if exact else None,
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
                "plan": exact,
                "series": selected,
            }
    except _ERRORS + (AttributeError,):
        return None


def _settle_occurrence(db, account, sid, row, state, now):
    if (
        db.execute(
            "UPDATE studio_reminder_series_occurrences SET state=?,due_recorded=CASE WHEN ?='due' THEN ? ELSE due_recorded END,settled=? WHERE account_id=? AND series_id=? AND id=? AND state=?",
            (state, state, now, None if state == "due" else now, account, sid, row["id"], row["state"]),
        ).rowcount
        != 1
    ):
        raise ValueError("series-occurrence-changed")
    _mark(db, account, sid, row["id"] + ":" + state, now)


def _settle_series(db, account, sid, state, now):
    if (
        db.execute(
            "UPDATE studio_reminder_series SET state=?,settled=? WHERE account_id=? AND id=? AND state='active'",
            (state, now, account, sid),
        ).rowcount
        != 1
    ):
        raise ValueError("series-changed")
    _mark(db, account, sid, state, now)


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
                or (scope, generation) != (pending.scope, pending.generation)
                or pending.operation not in {"create", "stop", "delete"}
                or not _hex(_ID, pending.series_id)
                or not _time(pending.created)
                or not _time(pending.expires)
                or pending.expires - pending.created != REVIEW_SECONDS
            ):
                return unavailable
            with session.store.db(timeout=0.05) as db:
                db.execute("BEGIN IMMEDIATE")
                now, account = session.store.clock(), session.account_id
                zone = _owner(session, scope, generation, db, now)
                if zone is None or not pending.created <= now < pending.expires:
                    return unavailable
                rows = _rows(db, session)
                if pending.operation == "create":
                    if (
                        pending.old_digest is not None
                        or pending.plan_json is None
                        or any(row["id"] == pending.series_id for row in rows)
                        or db.execute(
                            "SELECT 1 FROM studio_reminder_series_tombstones WHERE account_id=? AND id=?",
                            (account, pending.series_id),
                        ).fetchone()
                        is not None
                    ):
                        return {"status": "changed"}
                    if (
                        len(rows) >= MAX_RETAINED
                        or sum(row["state"] == "active" for row in rows) >= MAX_ACTIVE
                    ):
                        return {"status": "capacity"}
                    saved = json.loads(pending.plan_json)
                    exact = plan({key: saved[key] for key in _FIELDS}, zone, now)
                    if exact is None or encode(exact) != pending.plan_json:
                        return {"status": "changed"}
                    sid = pending.series_id
                    digest = _plan_digest(account, session.epoch, sid, now, exact)
                    db.execute(
                        "INSERT INTO studio_reminder_series VALUES(?,?,?,?,?,?,'active',NULL)",
                        (account, sid, session.epoch, encode(exact), digest, now),
                    )
                    for row in exact["occurrences"]:
                        due = parse_provider_time(row["utc_at"]) if row["utc_at"] is not None else None
                        expires = (
                            parse_provider_time(row["notify_until"])
                            if row["notify_until"] is not None
                            else None
                        )
                        db.execute(
                            "INSERT INTO studio_reminder_series_occurrences VALUES(?,?,?,?,?,?,?,NULL,NULL)",
                            (
                                account,
                                sid,
                                _occurrence_id(account, sid, row["date"]),
                                row["date"],
                                due,
                                expires,
                                row["status"],
                            ),
                        )
                    _mark(db, account, sid, "created", now)
                    result = {
                        "status": "created",
                        "id": sid,
                        "scheduled": sum(row["status"] == "scheduled" for row in exact["occurrences"]),
                        "skipped": sum(
                            row["status"] == "skipped-nonexistent" for row in exact["occurrences"]
                        ),
                    }
                else:
                    if pending.plan_json is not None or not _hex(_DIGEST, pending.old_digest):
                        return unavailable
                    row = next((row for row in rows if row["id"] == pending.series_id), None)
                    selected = _loaded(db, row) if row is not None else None
                    if selected is None or not hmac.compare_digest(selected["digest"], pending.old_digest):
                        return {"status": "changed"}
                    if pending.operation == "delete":
                        if selected["state"] == "active" or any(
                            x["state"] in {"scheduled", "due"} for x in selected["occurrences"]
                        ):
                            return {"status": "changed"}
                        sid = selected["id"]
                        db.execute(
                            "DELETE FROM studio_reminder_series_events WHERE account_id=? AND series_id=?",
                            (account, sid),
                        )
                        db.execute(
                            "DELETE FROM studio_reminder_series_occurrences WHERE account_id=? AND series_id=?",
                            (account, sid),
                        )
                        if (
                            db.execute(
                                "DELETE FROM studio_reminder_series WHERE account_id=? AND id=? AND epoch=?",
                                (account, sid, session.epoch),
                            ).rowcount
                            != 1
                        ):
                            raise ValueError("series-delete-conflict")
                        # A content-free retirement marker prevents accidental
                        # identity reuse. It contains no plan, digest or text.
                        db.execute(
                            "INSERT INTO studio_reminder_series_tombstones VALUES(?,?,?,?)",
                            (account, sid, session.epoch, now),
                        )
                        return {"status": "deleted", "id": sid}
                    if selected["state"] != "active":
                        return {"status": "changed"}
                    scheduled = [row for row in selected["occurrences"] if row["state"] == "scheduled"]
                    if not scheduled:
                        return {"status": "changed"}
                    for occurrence in scheduled:
                        _settle_occurrence(db, account, selected["id"], occurrence, "cancelled", now)
                    _settle_series(db, account, selected["id"], "stopped", now)
                    result = {
                        "status": "stopped",
                        "id": selected["id"],
                        "cancelled": len(scheduled),
                        "preserved_due": sum(row["state"] == "due" for row in selected["occurrences"]),
                    }
                return result
    except _ERRORS + (AttributeError,):
        return unavailable


def tick(session):
    """Advance each finite series without catch-up, duplicate or carrier work."""
    counts = {"due": 0, "expired": 0, "invalidated": 0, "finished": 0}
    try:
        with _session_lock(session), session.store.db(timeout=0.05) as db:
            db.execute("BEGIN IMMEDIATE")
            now = session.store.clock()
            state = _notice_state(session, db, now)
            if state is None:
                return None
            for row in _rows(db, session):
                if row["state"] not in {"active", "stopped"}:
                    continue
                item = _loaded(db, row)
                if item is None:
                    # Corrupt material is never emitted. Preserve it for
                    # inspection/diagnosis; no guessed due or row rewrite.
                    continue
                account, sid = session.account_id, item["id"]
                live = [occ for occ in item["occurrences"] if occ["state"] in {"scheduled", "due"}]
                if item["plan"]["timezone"] != state["timezone"] and item["state"] == "active":
                    for occ in live:
                        _settle_occurrence(db, account, sid, occ, "invalidated", now)
                        counts["invalidated"] += 1
                    _settle_series(db, account, sid, "invalidated", now)
                    continue
                remaining = 0
                for occ in live:
                    if now >= parse_provider_time(occ["notify_until"]):
                        _settle_occurrence(db, account, sid, occ, "expired", now)
                        counts["expired"] += 1
                    else:
                        remaining += 1
                        if (
                            item["state"] == "active"
                            and occ["state"] == "scheduled"
                            and parse_provider_time(occ["utc_at"]) <= now
                            and state["allowed"]
                        ):
                            _settle_occurrence(db, account, sid, occ, "due", now)
                            counts["due"] += 1
                if item["state"] == "active" and remaining == 0:
                    _settle_series(db, account, sid, "finished", now)
                    counts["finished"] += 1
            return counts
    except _ERRORS + (AttributeError, TimeoutError):
        return None


def projection(session):
    """One normal, allowed, current authenticated local visual projection."""
    try:
        with _session_lock(session), session.store.read_db(timeout=0.05) as db:
            now = session.store.clock()
            state = _notice_state(session, db, now)
            if state is None:
                return None
            notices: list[dict] | None = None if not state["normal"] else []
            if notices is not None and state["allowed"]:
                for row in _rows(db, session):
                    if row["state"] not in {"active", "stopped"}:
                        continue
                    item = _loaded(db, row)
                    if item is None or item["plan"]["timezone"] != state["timezone"]:
                        continue
                    for occ in item["occurrences"]:
                        if occ["state"] == "due" and parse_provider_time(
                            occ["due_recorded_at"]
                        ) <= now < parse_provider_time(occ["notify_until"]):
                            notices.append(
                                {
                                    "series_id": item["id"],
                                    "occurrence_id": occ["id"],
                                    "digest": _hash([item["plan_digest"], occ]),
                                    "text": item["plan"]["text"],
                                    "date": occ["date"],
                                    "local_at": occ["local_at"],
                                    "utc_at": occ["utc_at"],
                                    "notify_until": occ["notify_until"],
                                    "series_stopped": item["state"] == "stopped",
                                }
                            )
            return {"version": VERSION, "scope": state["scope"], "notices": notices}
    except _ERRORS + (AttributeError, TimeoutError):
        return None


def acknowledge(session, scope, generation, series_id, occurrence_id, digest):
    """Mark only the exact already-raised occurrence read; no future changes."""
    if (
        not _serial(scope)
        or not _serial(generation)
        or not _hex(_ID, series_id)
        or not _hex(_ID, occurrence_id)
        or not _hex(_DIGEST, digest)
    ):
        return "unavailable"
    try:
        with _session_lock(session), session.store.db(timeout=0.05) as db:
            db.execute("BEGIN IMMEDIATE")
            now = session.store.clock()
            zone = _owner(session, scope, generation, db, now)
            if zone is None:
                return "unavailable"
            row = next((r for r in _rows(db, session) if r["id"] == series_id), None)
            item = _loaded(db, row) if row is not None else None
            if item is None or item["plan"]["timezone"] != zone:
                return "unavailable"
            occ = next((r for r in item["occurrences"] if r["id"] == occurrence_id), None)
            if (
                occ is None
                or occ["state"] != "due"
                or not hmac.compare_digest(digest, _hash([item["plan_digest"], occ]))
                or not parse_provider_time(occ["due_recorded_at"])
                <= now
                < parse_provider_time(occ["notify_until"])
            ):
                return "unavailable"
            _settle_occurrence(db, session.account_id, series_id, occ, "acknowledged", now)
            return "acknowledged"
    except _ERRORS + (AttributeError, TimeoutError):
        return "unavailable"
