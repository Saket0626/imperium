"""Durable, local visual-only reminders for an authenticated normal Studio.

This journal is intentionally separate from the carrier schedules table: the
general worker must never interpret a Studio notification as an outbound SMS,
call, or briefing. Nothing here runs an external provider or speaks audio.
"""

from datetime import date, datetime, timedelta
from contextlib import contextmanager
import json
import math
import re
import sqlite3
from zoneinfo import ZoneInfo

from .contracts import ProviderError
from .local_review import dispatch_approved
from .policy import contact_decision, schedule_status, unquoted_instructions
from .presence import private_action
from .privacy import blocked
from .profiles import effective_profile
from .store import _action_digest, encode, utc
from . import studio_reminder_snooze as snoozing


KIND = "reminder.create"
PROVIDER = "local-studio"
MAX_LATE_SECONDS = 24 * 60 * 60
MAX_FUTURE_SECONDS = 366 * 24 * 60 * 60
MAX_ACTIVE = 100
_ID = re.compile(r"[a-f0-9]{32}\Z")
_DIGEST = re.compile(r"[a-f0-9]{64}\Z")
_SCHEMA = """
CREATE TABLE IF NOT EXISTS studio_reminders (
  action_id TEXT PRIMARY KEY REFERENCES tasks(id),
  account_id TEXT NOT NULL REFERENCES accounts(id), epoch INTEGER NOT NULL,
  action_digest TEXT NOT NULL, created_at REAL NOT NULL,
  due_at REAL NOT NULL, notify_until REAL NOT NULL,
  state TEXT NOT NULL CHECK(state IN ('scheduled','due','acknowledged','cancelled','expired','invalidated')),
  due_recorded_at REAL, settled_at REAL,
  CHECK(notify_until > due_at)
)
"""


def _schema(db):
    db.execute(_SCHEMA)
    db.execute("CREATE INDEX IF NOT EXISTS studio_reminders_due ON studio_reminders(account_id,state,due_at)")
    snoozing.initialize(db)


def initialize(store):
    """Idempotent startup migration; no worker, timer, or contact is started."""
    with store.db() as db:
        db.execute("BEGIN IMMEDIATE")
        _schema(db)


def _arguments(value):
    if type(value) is not dict or set(value) != {"at", "text"}:
        raise ProviderError("invalid-reminder")
    instant, text = value["at"], value["text"]
    if (
        type(instant) is not str
        or len(instant) > 64
        or type(text) is not str
        or not text.strip()
        or not 1 <= len(text) <= 1200
        or any(ord(char) < 32 and char not in "\t\n\r" for char in text)
    ):
        raise ProviderError("invalid-reminder")
    try:
        at = datetime.fromisoformat(instant.replace("Z", "+00:00"))
        if at.tzinfo is None or at.utcoffset() is None:
            raise ValueError
        due = at.timestamp()
        text.encode("utf-8")
        if not math.isfinite(due):
            raise ValueError
    except (ValueError, OverflowError, OSError, UnicodeError):
        raise ProviderError("invalid-reminder") from None
    return due, text


def _record(db, account_id, action_id, event, now, detail=None):
    db.execute(
        "INSERT INTO activity(account_id,task_id,event,detail,created) VALUES(?,?,?,?,?)",
        (account_id, action_id, "studio-reminder-" + event, encode(detail or {}), now),
    )


def commit_approved(pilot, task):
    """Atomically schedule exactly one already-approved local review action.

    Call from the scoped local executor, instead of its normal reminder path.
    A cancelled, changed, unapproved, expired or stale action cannot create
    a schedule, even when supplied a syntactically valid reminder payload.
    """
    store = pilot.store
    if (
        getattr(pilot, "local_reminders_enabled", False) is not True
        or type(task) is not dict
        or task.get("kind") != "action"
        or type(task.get("args")) is not dict
        or task["args"].get("name") != KIND
        or "local_review" not in task["args"]
    ):
        raise ProviderError("local-reminder-review-required")
    if "task_reminder_source" in task["args"]:
        from .studio_task_reminder import binding_current as task_reminder_binding
        if not task_reminder_binding(pilot,task["account_id"],task["args"]):
            raise ProviderError("task-reminder-source-unavailable")
    if "gmail_reminder_source" in task["args"]:
        from .gmail_followup_reminder import grant_ready

        if not grant_ready(pilot, task["account_id"]):
            raise ProviderError("gmail-reminder-source-unavailable")
    if "calendar_reminder_source" in task["args"]:
        from .studio_calendar_reminder import grant_ready

        if not grant_ready(pilot, task["account_id"]):
            raise ProviderError("calendar-reminder-source-unavailable")
    due, _text = _arguments(task["args"].get("arguments"))
    with store.db() as db:
        db.execute("BEGIN IMMEDIATE")
        _schema(db)
        now = store.clock()
        if not dispatch_approved(db, task, now) or not store.current(task, _db=db):
            raise ProviderError("local-reminder-review-required")
        store.require_action_deadline(task, _db=db)
        context = db.execute(
            "SELECT enabled,muted FROM company_state WHERE account_id=?", (task["account_id"],)
        ).fetchone()
        if context and (context["enabled"] or context["muted"]):
            raise ProviderError("local-reminder-review-required")
        if "task_reminder_source" in task["args"] and not task_reminder_binding(pilot,task["account_id"],task["args"]):
            raise ProviderError("task-reminder-source-unavailable")
        if not now < due < now + MAX_FUTURE_SECONDS:
            raise ProviderError("invalid-reminder")
        account_id, action_id = task["account_id"], task["id"]
        account = db.execute("SELECT timezone FROM accounts WHERE id=?", (account_id,)).fetchone()
        if (
            account is None
            or db.execute("SELECT 1 FROM studio_reminders WHERE action_id=?", (action_id,)).fetchone()
        ):
            raise ProviderError("local-reminder-conflict")
        active = db.execute(
            "SELECT COUNT(*) FROM studio_reminders WHERE account_id=? AND epoch=? AND state IN ('scheduled','due')",
            (account_id, task["epoch"]),
        ).fetchone()[0]
        replacing = "reminder_replace_source" in task["args"]
        if active >= MAX_ACTIVE and not replacing:
            raise ProviderError("local-reminder-capacity")
        db.execute(
            "INSERT INTO studio_reminders(action_id,account_id,epoch,action_digest,created_at,due_at,notify_until,state) "
            "VALUES(?,?,?,?,?,?,?,'scheduled')",
            (action_id, account_id, task["epoch"], task["action_digest"], now, due, due + MAX_LATE_SECONDS),
        )
        if replacing:
            from .studio_reminder_replace import retire_original
            retire_original(db, task, store.clock())
        receipt = {
            "provider": PROVIDER,
            "operation": KIND,
            "verified": True,
            "schedule_id": action_id,
            "next_at": utc(due),
            "notification": "local-visual-only",
            "notify_until": utc(due + MAX_LATE_SECONDS),
        }
        wording = schedule_status("reminder", True, due, now, account["timezone"])
        reply = ("I replaced the previous local reminder. " if replacing else "") + wording + " It can appear here in Studio when you're connected. No text or call is scheduled."
        if "task_reminder_source" in task["args"] and not task_reminder_binding(pilot,task["account_id"],task["args"]):
            raise ProviderError("task-reminder-source-unavailable")
        if not store.finish(task, "verified", result=receipt, reply=reply, _db=db):
            raise ProviderError("local-reminder-authority-changed")
        _record(db, account_id, action_id, "scheduled", now)
    return receipt


def _session_state(session, db, scope=None, *, now=None):
    """Read identity, current normal/private scope and contact policy together."""
    if (
        getattr(session.pilot, "local_reminders_enabled", False) is not True
        or getattr(session, "local_reminders_enabled", False) is not True
        or getattr(session, "_carrier_live", None) is not None
        or getattr(session, "crew_profile", False)
        or session._active_session(db) is None
    ):
        return None
    account = db.execute(
        "SELECT epoch,preferences FROM accounts WHERE id=? AND enabled=1 AND epoch=?",
        (session.account_id, session.epoch),
    ).fetchone()
    if account is None:
        return None
    state = db.execute(
        "SELECT generation,enabled,muted FROM company_state WHERE account_id=?", (session.account_id,)
    ).fetchone()
    generation = state["generation"] if state else 0
    if scope is not None and (type(scope) is not int or scope != generation):
        return None
    normal = not state or (not state["enabled"] and not state["muted"])
    prefs = json.loads(account["preferences"])
    # Text-equivalent contact policy governs unsolicited local visual notices.
    # Calling this policy with 'sms' is not a request to any carrier.
    allowed = (
        normal
        and contact_decision(prefs, session.store.clock() if now is None else now, channel="sms")["allowed"]
    )
    return {"scope": generation, "normal": normal, "allowed": allowed}


def _payload(db, row):
    """Read exact content only from the original task; fail closed on erasure."""
    raw = db.execute(
        "SELECT t.args,t.action_digest,t.result,t.epoch,t.state FROM tasks t JOIN accounts a ON a.id=t.account_id "
        "WHERE t.id=? AND t.account_id=? AND t.kind='action' AND t.epoch=a.epoch AND a.enabled=1",
        (row["action_id"], row["account_id"]),
    ).fetchone()
    if raw is None or raw["state"] != "verified" or raw["epoch"] != row["epoch"]:
        return None
    try:
        task_args = json.loads(raw["args"])
        result = json.loads(raw["result"])
        due, text = _arguments(task_args["arguments"])
        if (
            task_args.get("name") != KIND
            or "local_review" not in task_args
            or raw["action_digest"] != row["action_digest"]
            or row["action_digest"] != _action_digest(row["account_id"], row["action_id"], task_args)
            or due != row["due_at"]
            or row["notify_until"] != due + MAX_LATE_SECONDS
            or result.get("provider") != PROVIDER
            or result.get("verified") is not True
            or result.get("operation") != KIND
            or result.get("schedule_id") != row["action_id"]
            or result.get("next_at") != utc(due)
            or result.get("notification") != "local-visual-only"
            or result.get("notify_until") != utc(row["notify_until"])
            or blocked(db, row["account_id"], row["action_id"])
            or private_action(db, row["account_id"], row["action_id"])
        ):
            return None
        return text
    except (ValueError, TypeError, KeyError, AttributeError, ProviderError, OverflowError):
        return None


def foreground_result(db, task, account, *, received_at, now):
    """Read the exact newly saved active local schedule for foreground speech."""
    if (
        task.get("kind") != "action"
        or task.get("state") != "verified"
        or task.get("epoch") != account["epoch"]
        or task.get("args", {}).get("name") != KIND
        or db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='studio_reminders'").fetchone()
        is None
    ):
        return None
    row = db.execute(
        "SELECT * FROM studio_reminders WHERE action_id=? AND account_id=? AND epoch=? AND state='scheduled'",
        (task["id"], account["id"], account["epoch"]),
    ).fetchone()
    if (
        row is None
        or row["action_digest"] != task["action_digest"]
        or type(row["created_at"]) not in (int, float)
        or type(row["due_at"]) not in (int, float)
        or not math.isfinite(row["created_at"])
        or not math.isfinite(row["due_at"])
        or not received_at <= row["created_at"] <= now + 1
        or not now < row["due_at"]
        or _payload(db, row) is None
    ):
        return None
    wording = schedule_status("reminder", True, row["due_at"], row["created_at"], account["timezone"])
    return (
        wording + " It can appear here in Studio when you're connected. No text or call is scheduled.",
        utc(row["created_at"]),
    )


def _transition(db, row, state, now):
    due = now if state == "due" else None
    terminal = None if state == "due" else now
    changed = db.execute(
        "UPDATE studio_reminders SET state=?,due_recorded_at=COALESCE(?,due_recorded_at),settled_at=? "
        "WHERE action_id=? AND account_id=? AND state=?",
        (state, due, terminal, row["action_id"], row["account_id"], row["state"]),
    ).rowcount
    if changed:
        _record(db, row["account_id"], row["action_id"], state, now)
    return bool(changed)


@contextmanager
def _session_lock(session):
    """A background notice never blocks the live voice control loop."""
    if not session.lock.acquire(timeout=0.02):
        raise TimeoutError
    try:
        yield
    finally:
        session.lock.release()


def tick(session):
    """Journal at most one due occurrence per valid local reminder.

    Called periodically by the bounded Studio host, independently of chat or
    speech. Reconnect can surface unread due notices, but cannot clone them.
    Late or suppressed notices expire rather than sending a catch-up burst.
    """
    counts = {"due": 0, "expired": 0, "invalidated": 0}
    try:
        with _session_lock(session), session.store.db(timeout=0.05) as db:
            db.execute("BEGIN IMMEDIATE")
            state = _session_state(session, db)
            if state is None:
                return None
            now = session.store.clock()
            rows = db.execute(
                "SELECT * FROM studio_reminders WHERE account_id=? AND state IN ('scheduled','due') "
                "ORDER BY due_at LIMIT ?",
                (session.account_id, MAX_ACTIVE),
            ).fetchall()
            for row in rows:
                if _payload(db, row) is None:
                    next_state = "invalidated"
                elif now >= row["notify_until"]:
                    next_state = "expired"
                elif row["state"] == "scheduled" and row["due_at"] <= now and state["allowed"]:
                    next_state = "due"
                else:
                    continue
                if _transition(db, row, next_state, now):
                    counts[next_state] += 1
    except (sqlite3.Error, ProviderError, OSError, ValueError, TimeoutError):
        return None
    return counts


def _public(row, text, snooze):
    return {
        "action_id": row["action_id"],
        "digest": row["action_digest"],
        "text": text,
        "state": row["state"],
        "due_at": row["due_at"],
        "notify_until": row["notify_until"],
        "due_recorded_at": row["due_recorded_at"],
        "settled_at": row["settled_at"],
        "snooze_revision": snooze.revision,
        "snoozed_until": snooze.resume_at if snooze.active else None,
    }


def _rows(session, db, *, due_only, offset):
    now = session.store.clock()
    params: tuple[object, ...]
    if due_only:
        # Apply the exact snooze/receipt gates before pagination; otherwise a
        # page of postponed notices could hide other actually visible ones.
        query = "SELECT * FROM studio_reminders WHERE account_id=? AND epoch=? AND state='due' AND due_at<=? AND notify_until>? ORDER BY due_at,action_id LIMIT ?"
        params = (session.account_id, session.epoch, now, now, MAX_ACTIVE)
    else:
        query = "SELECT * FROM studio_reminders WHERE account_id=? AND epoch=? ORDER BY due_at DESC,action_id LIMIT 25 OFFSET ?"
        params = (session.account_id, session.epoch, offset)
    result = []
    for row in db.execute(query, params):
        text = _payload(db, row)
        if text is not None:
            snooze = snoozing.current(db, row, now)
            if not due_only or not snooze.active:
                value = _public(row, text, snooze)
                from .studio_reminder_replace import offer,replaced_by
                account = db.execute("SELECT timezone FROM accounts WHERE id=?",(session.account_id,)).fetchone()
                if account and not session.owner_offline:
                    replacement = offer(db,row,text,now,account["timezone"])
                    if replacement is not None:
                        value["replacement_offer"] = replacement
                new_id = replaced_by(db,row)
                if new_id is not None:
                    value["replaced_by"] = new_id
                result.append(value)
    return result[offset : offset + 25] if due_only else result


def _list(session, scope, *, due_only, offset=0):
    if type(scope) is not int or scope < 0 or type(offset) is not int or not 0 <= offset <= 10000:
        return None
    try:
        with _session_lock(session), session.store.read_db(timeout=0.05) as db:
            state = _session_state(session, db, scope)
            if state is None or not state["normal"]:
                return None
            if due_only and not state["allowed"]:
                return []
            return _rows(session, db, due_only=due_only, offset=offset)
    except (sqlite3.Error, ProviderError, OSError, ValueError, TimeoutError):
        return None


def notifications(session, scope, *, offset=0):
    """Unsolicited local visual projection; respects current quiet/contact policy."""
    return _list(session, scope, due_only=True, offset=offset)


def projection(session):
    """Automatic push projection with scope and content in one DB snapshot."""
    try:
        with _session_lock(session), session.store.read_db(timeout=0.05) as db:
            state = _session_state(session, db)
            if state is None:
                return None
            return {
                "scope": state["scope"],
                "notifications": (
                    None
                    if not state["normal"]
                    else _rows(session, db, due_only=True, offset=0)
                    if state["allowed"]
                    else []
                ),
            }
    except (sqlite3.Error, ProviderError, OSError, ValueError):
        return None


def read(session, scope, *, offset=0):
    """User-initiated reminder list, even in quiet hours; never a private scope."""
    return _list(session, scope, due_only=False, offset=offset)


def _settle(session, scope, action_id, digest, target):
    if (
        type(scope) is not int
        or scope < 0
        or type(action_id) is not str
        or not _ID.fullmatch(action_id)
        or type(digest) is not str
        or not _DIGEST.fullmatch(digest)
    ):
        return "unavailable"
    try:
        with _session_lock(session), session.store.db(timeout=0.05) as db:
            db.execute("BEGIN IMMEDIATE")
            state = _session_state(session, db, scope)
            if state is None or not state["normal"]:
                return "unavailable"
            row = db.execute(
                "SELECT * FROM studio_reminders WHERE action_id=? AND account_id=? AND epoch=? AND action_digest=?",
                (action_id, session.account_id, session.epoch, digest),
            ).fetchone()
            if row is None or _payload(db, row) is None:
                return "unavailable"
            if row["state"] == target:
                return target
            now = session.store.clock()
            if row["state"] in {"scheduled", "due"} and now >= row["notify_until"]:
                _transition(db, row, "expired", now)
                return "expired"
            if target == "acknowledged" and (row["state"] != "due" or now < row["due_at"]):
                return "unavailable"
            if target == "cancelled" and row["state"] not in {"scheduled", "due"}:
                return "unavailable"
            return target if _transition(db, row, target, now) else "unavailable"
    except (sqlite3.Error, ProviderError, OSError, ValueError, TimeoutError):
        return "unavailable"


def acknowledge(session, scope, action_id, digest):
    """Mark an exact due notification read, without external effects."""
    return _settle(session, scope, action_id, digest, "acknowledged")


def cancel(session, scope, action_id, digest):
    """Explicitly stop this local reminder; never change any external task."""
    return _settle(session, scope, action_id, digest, "cancelled")


# An exact, local-journal query contract, not a general conversational intent
# table. Mixed requests and quoted recipient-facing text are not commands.
_REMINDER_FILTER = r"due|upcoming|scheduled|pending|active|saved|all|past|expired|missed|snoozed"
_REMINDER_QUERIES = (
    re.compile(
        rf"(?:list|show|read)(?: me)?(?: my| the| any)?(?: (?P<filter>{_REMINDER_FILTER}))? (?:local )?reminders?"
    ),
    re.compile(
        rf"(?:what|which) (?:local )?reminders? (?:do i have|did i (?:save|set)|are (?P<filter>{_REMINDER_FILTER}))"
    ),
    re.compile(
        rf"(?:do i have|have i got|have i set)(?: any)?(?: (?P<filter>{_REMINDER_FILTER}))? (?:local )?reminders?"
    ),
    re.compile(rf"any (?P<filter>{_REMINDER_FILTER}) (?:local )?reminders?"),
    re.compile(r"what(?:'s| is) on my (?:local )?reminder list"),
)
_NEXT_REMINDER = re.compile(r"(?:when|what) (?:is|'s) my next (?:local )?reminder")
_CANCEL_REMINDER = re.compile(
    r"(?:cancel|delete|remove|dismiss|mark read) (?:my |the |this |that |all )?(?:next |last |due |local )?reminders?(?: (?:for|about|called|with|on|at|to) .+)?"
)
_READ_REMINDER_CONTROL = re.compile(
    r"mark (?:my |the |this |that )?(?:next |last |due |local )?reminders? (?:as )?read"
)
_SNOOZE_REMINDER_CONTROL = re.compile(
    r"snooze (?:my |the |this |that )?(?:next |last |due |local )?reminders?(?: for (?:10 minutes?|an hour|1 hour|one hour))?"
)
_DAY_SUFFIX = (
    r"(?:(?P<relative>today|tomorrow|this week|next week)|"
    r"(?P<rolling>(?:in )?(?:the )?next (?:7|seven) days)|for (?P<date>[0-9]{4}-[0-9]{2}-[0-9]{2}))"
)
_DAY_QUERIES = (
    re.compile(rf"(?:what|which) local reminders? (?:do i have|are scheduled) {_DAY_SUFFIX}"),
    re.compile(rf"(?:list|show|read)(?: me)?(?: my| the| any)? local reminders? {_DAY_SUFFIX}"),
    re.compile(rf"what(?:'s| is) on my local agenda {_DAY_SUFFIX}"),
    re.compile(rf"(?:show|read)(?: me)? my local agenda {_DAY_SUFFIX}"),
)


def _wording(text):
    wording = " ".join(text.casefold().replace("’", "'").split()).strip(" .!?")
    wording = re.sub(r"^(?:vance[, :]+)?(?:please )?(?:(?:can|could|would) you (?:please )?)?", "", wording)
    return re.sub(r"(?:,? please)$", "", wording).strip(" .!?")


def reminder_request(text):
    """Recognize only explicit local reminders list, status or UI controls."""
    if type(text) is not str or not 1 <= len(text) <= 2000:
        return None
    unquoted = unquoted_instructions(text)
    wording = _wording(unquoted)
    # The dated lane is whole-turn and explicitly local. Quoted data may
    # neither supply nor be silently removed from the recognized command.
    if unquoted == text:
        for pattern in _DAY_QUERIES:
            match = pattern.fullmatch(wording)
            if match:
                return "day:" + (match["relative"] or ("next 7 days" if match["rolling"] else match["date"]))
    if (
        _NEXT_REMINDER.fullmatch(wording)
        or wording == "what's my next reminder"
        or wording == "when's my next reminder"
    ):
        return "next"
    if (
        _CANCEL_REMINDER.fullmatch(wording)
        or _READ_REMINDER_CONTROL.fullmatch(wording)
        or _SNOOZE_REMINDER_CONTROL.fullmatch(wording)
    ):
        return "manage"
    for pattern in _REMINDER_QUERIES:
        match = pattern.fullmatch(wording)
        if match:
            selected = match.groupdict().get("filter")
            if selected in {"due"}:
                return "due"
            if selected == "snoozed":
                return "snoozed"
            if selected in {"upcoming", "scheduled"}:
                return "upcoming"
            if selected in {"expired", "missed"}:
                return "expired"
            if selected == "past":
                return "past"
            if selected in {"saved", "all"}:
                return "history"
            return "active"
    return None


_UNAVAILABLE = {
    "butler": "I'm unable to access your local reminders in this session.",
    "robotic": "Local reminders are unavailable in this session.",
    "friend": "I can't access your local reminders in this session.",
}
_MANAGE = {
    "butler": "To change a reminder, please open Reminders, select Manage, and use the control beside the exact item. I have not changed anything.",
    "robotic": "Open Reminders, then Manage. Select the exact item to mark read, snooze a visible due notice, or cancel. No change made.",
    "friend": "Open Reminders and choose Manage. You can mark the exact reminder read, snooze a visible due notice, or cancel it there. I haven't changed anything.",
}


def _spoken_date(value, zone):
    local = datetime.fromtimestamp(value, zone)
    clock = local.strftime("%I:%M %p %Z").lstrip("0")
    return f"{local:%A, %B} {local.day}, {local.year} at {clock}"


def _status_items(session, db, kind, now, *, selected_day=None, selected_end=None, zone=None, coverage=None):
    # Bound the active scan to the same capacity as the schedule table. For
    # history, inspect only the newest 25 exact records; never claim total
    # counts over older pages that were not inspected.
    if kind == "expired":
        rows = db.execute(
            "SELECT * FROM studio_reminders WHERE account_id=? AND epoch=? AND (state='expired' OR (state IN ('scheduled','due') AND notify_until<=?)) ORDER BY due_at DESC,action_id LIMIT 25",
            (session.account_id, session.epoch, now),
        ).fetchall()
    elif kind == "past":
        rows = db.execute(
            "SELECT * FROM studio_reminders WHERE account_id=? AND epoch=? AND due_at<=? ORDER BY due_at DESC,action_id LIMIT 25",
            (session.account_id, session.epoch, now),
        ).fetchall()
    elif kind == "history":
        rows = db.execute(
            "SELECT * FROM studio_reminders WHERE account_id=? AND epoch=? ORDER BY due_at DESC,action_id LIMIT 25",
            (session.account_id, session.epoch),
        ).fetchall()
    else:
        rows = db.execute(
            "SELECT * FROM studio_reminders WHERE account_id=? AND epoch=? AND state IN ('scheduled','due') "
            "ORDER BY due_at,action_id LIMIT ?",
            (session.account_id, session.epoch, MAX_ACTIVE + int(coverage is not None)),
        ).fetchall()
        if coverage is not None and len(rows) > MAX_ACTIVE:
            coverage["complete"] = False
            rows = rows[:MAX_ACTIVE]
    items = []
    for row in rows:
        text = _payload(db, row)
        if text is None:
            if coverage is not None:
                coverage["complete"] = False
            continue
        state = row["state"]
        snooze = snoozing.current(db, row, now)
        if state in {"scheduled", "due"}:
            # Time can pass while Studio is offline. Reading an ended window
            # is not a due event, a new journal write, or evidence of delivery.
            if now >= row["notify_until"]:
                state = "expired"
            elif row["due_at"] <= now:
                state = "due" if row["state"] == "due" else "due-unposted"
            else:
                state = "scheduled"
        # A backwards host-clock step must not prematurely make an already
        # recorded postponement sound like a fresh ordinary schedule.
        if row["state"] == "due" and snooze.active:
            state = "snoozed"
        include = {
            "active": state in {"scheduled", "due", "due-unposted", "snoozed"},
            "day": state in {"scheduled", "due", "due-unposted", "snoozed"},
            "due": state in {"due", "due-unposted"},
            "snoozed": state == "snoozed",
            "upcoming": state in {"scheduled", "snoozed"},
            "next": state in {"scheduled", "snoozed"},
            "expired": state == "expired",
            "history": True,
            "past": True,
        }[kind]
        if include:
            details = dict(row)
            details["snoozed_until"] = snooze.resume_at if snooze.active else None
            if kind == "day":
                # Original reviewed due stays immutable. A saved snooze can
                # move the same active notice across local midnight; count
                # once on either date, even after its pause elapsed.
                resume = snooze.resume_at if row["state"] == "due" else None
                original_day = datetime.fromtimestamp(row["due_at"], zone).date()
                resume_day = datetime.fromtimestamp(resume, zone).date() if resume is not None else None
                end = selected_end if selected_end is not None else selected_day
                original_in_range = selected_day <= original_day <= end
                resume_in_range = resume_day is not None and selected_day <= resume_day <= end
                if not (original_in_range or resume_in_range):
                    continue
                details["day_snooze_resume"] = resume
                details["day_order"] = resume if resume_in_range else row["due_at"]
            items.append((details, text, state))
    if kind in {"upcoming", "next"}:
        items.sort(key=lambda item: (item[0]["snoozed_until"] or item[0]["due_at"], item[0]["action_id"]))
    elif kind == "day":
        items.sort(key=lambda item: (item[0]["day_order"], item[0]["action_id"]))
    return items


_LOCAL_DAY_LIMIT = (
    "This is only your local reminder list; I haven't checked your connected calendar or external tasks."
)
SERIES_HISTORY_REFERENCE = "Earlier local reminder status. Open Reminders > Manage or Manage recurring reminders for the current exact lists."
_SERIES_ROUTE = "Open Reminders, then Manage for one-time reminders or Manage recurring reminders for the exact saved series."
_SEPARATE_SERIES = "This result covers one-time reminders only. Recurring reminder history and controls are in Reminders > Manage recurring reminders; they are not included here. Recurring occurrences do not have a snooze control."


def _combined_status_wording(
    one_time,
    recurring,
    kind,
    profile,
    zone,
    allowed,
    *,
    selected_day=None,
    selected_end=None,
    one_time_complete=True,
):
    series_items = recurring["items"]
    complete = recurring["complete"] and one_time_complete
    items = sorted(
        one_time + series_items,
        key=lambda item: (
            item[0].get("day_order", item[0]["due_at"])
            if kind == "day"
            else item[0]["snoozed_until"] or item[0]["due_at"],
            bool(item[0].get("recurring")),
            item[0]["action_id"],
        ),
    )
    count = len(items)
    label = "active" if kind == "day" else "upcoming" if kind == "next" else kind
    interval = ""
    if kind == "day":
        start = f"{selected_day:%A, %B} {selected_day.day}, {selected_day.year}"
        if selected_end is not None and selected_end != selected_day:
            end = f"{selected_end:%A, %B} {selected_end.day}, {selected_end.year}"
            interval = f" from {start} through {end} (inclusive)"
        else:
            interval = " for " + start
    if kind == "next":
        intro = (
            "Here is the earliest verified upcoming local reminder across both lists."
            if complete and items
            else "No upcoming local reminders were found across both lists."
            if complete
            else "I couldn't verify which local reminder is next across both lists."
        )
        if items and not complete:
            intro += " Here is the earliest verified upcoming entry I found."
    else:
        noun = "entry" if count == 1 else "entries"
        intro = {
            "friend": f"I found {count} {label} local reminder {noun}{interval}.",
            "butler": f"I found {count} {label} local reminder {noun}{interval}.",
            "robotic": f"{label.capitalize()} local reminder {noun}{interval}: {count}.",
        }[profile]
    parts = [
        intro,
        f"{len(one_time)} one-time reminder{'s' if len(one_time) != 1 else ''}; {len(series_items)} recurring occurrence{'s' if len(series_items) != 1 else ''} verified for this selection.",
    ]
    if not recurring["complete"]:
        parts.append(
            "Some recurring reminder records could not be verified in this session or the current timezone. The combined result may be incomplete."
        )
    if not one_time_complete:
        parts.append(
            "Some one-time reminder records could not be verified. The combined result may be incomplete."
        )
    visible = items[: 1 if kind == "next" else 3]
    descriptions = {
        "scheduled": "Scheduled",
        "due": "A due notice is saved; not marked read",
        "due-unposted": "Due; no notice has been posted yet",
        "snoozed": "Snoozed",
    }
    for index, (row, text, state) in enumerate(visible, 1):
        recurring_item = row.get("recurring") is True
        source = "Recurring occurrence" if recurring_item else "One-time reminder"
        content = (
            f'Reminder text: "{text}"'
            if len(text) <= 140
            else (
                "A longer reminder text is saved; read the exact text in Manage recurring reminders."
                if recurring_item
                else "A longer reminder text is saved; read the exact text in Manage reminders."
            )
        )
        description = descriptions[state]
        if row.get("series_stopped"):
            description += "; series stopped, this previously saved due notice only"
        if state == "snoozed":
            description += f"; the same local notice can return at {_spoken_date(row['snoozed_until'], zone)}"
        elif kind == "day" and row.get("day_snooze_resume") is not None:
            description += f"; the saved snooze ended at {_spoken_date(row['day_snooze_resume'], zone)}"
        parts.append(
            f"{index}. {source}. Original due: {_spoken_date(row['due_at'], zone)}. {content}. {description}."
        )
    if any(
        state in {"due", "due-unposted", "snoozed"}
        and not (recurring["allowed"] if row.get("recurring") else allowed)
        for row, _, state in visible
    ):
        parts.append(
            "Automatic local notices are currently held by your contact settings or session boundary."
        )
    if kind != "next" and count > len(visible):
        parts.append(f"Showing the first {len(visible)} of {count} matching verified entries.")
    parts.extend((_SERIES_ROUTE, _LOCAL_DAY_LIMIT))
    return "\n".join(parts)


def _status_wording(items, kind, profile, zone, allowed, *, selected_day=None, selected_end=None):
    labels = {
        "active": "active",
        "day": "active",
        "due": "due",
        "snoozed": "snoozed",
        "upcoming": "upcoming",
        "next": "upcoming",
        "expired": "expired",
        "history": "saved",
        "past": "past",
    }
    count = len(items)
    if kind == "next":
        items = items[:1]
    else:
        items = items[:3]
    label = labels[kind]
    if kind == "day":
        day = f"{selected_day:%A, %B} {selected_day.day}, {selected_day.year}"
        if selected_end is not None and selected_end != selected_day:
            day += f" through {selected_end:%A, %B} {selected_end.day}, {selected_end.year} (inclusive)"
        noun = "reminder" if count == 1 else "reminders"
        intro = {
            "butler": f"I found {count} active local {noun} for {day}.",
            "robotic": f"Active local reminders for {day}: {count}.",
            "friend": f"For {day}, I found {count} active local {noun} here.",
        }[profile]
    elif kind in {"history", "expired", "past"}:
        # The count is only the bounded recent history scan, not a full total.
        intro = {
            "butler": f"I found {count} {label} local reminder{'s' if count != 1 else ''} in recent history.",
            "robotic": f"Recent {label} local reminders: {count}.",
            "friend": f"I found {count} {label} reminder{'s' if count != 1 else ''} in your recent local history.",
        }[profile]
    elif not count:
        intro = {
            "butler": f"You have no {label} local reminders.",
            "robotic": f"No {label} local reminders.",
            "friend": f"You don't have any {label} reminders here.",
        }[profile]
    elif kind == "next":
        intro = {
            "butler": "Your next local reminder is:",
            "robotic": "Next local reminder:",
            "friend": "Here's your next reminder:",
        }[profile]
    else:
        intro = {
            "butler": f"You have {count} {label} local reminder{'s' if count != 1 else ''}.",
            "robotic": f"{label.capitalize()} local reminders: {count}.",
            "friend": f"You've got {count} {label} reminder{'s' if count != 1 else ''} here.",
        }[profile]
    parts = [intro]
    descriptions = {
        "scheduled": "Scheduled",
        "due": "A due notice is saved; not marked read",
        "due-unposted": "Due; no notice has been posted yet",
        "snoozed": "Snoozed",
        "expired": "The local notice window ended",
        "acknowledged": "Marked read",
        "cancelled": "Cancelled",
    }
    for index, (row, text, state) in enumerate(items, 1):
        # Keep full short literal reminder content; do not silently truncate a
        # longer instruction into a potentially different one. The exact
        # original text remains available in the authenticated Manage view.
        content = (
            f'Reminder text: "{text}"'
            if len(text) <= 140
            else "A longer reminder text is saved; read the exact text in Manage reminders."
        )
        description = descriptions.get(state, "Unavailable")
        if state == "snoozed":
            description += f"; the same local notice can return at {_spoken_date(row['snoozed_until'], zone)}"
        elif kind == "day" and row["day_snooze_resume"] is not None:
            description += f"; the saved snooze ended at {_spoken_date(row['day_snooze_resume'], zone)}"
        due_label = "Original due: " if kind == "day" else ""
        parts.append(f"{index}. {due_label}{_spoken_date(row['due_at'], zone)}. {content}. {description}.")
    if not allowed and any(
        state in {"due", "due-unposted"} or kind == "day" and state == "snoozed" for _, _, state in items
    ):
        parts.append("Automatic local notices are currently held by your contact settings.")
    if kind == "day" and count > len(items):
        interval = (
            "that date range" if selected_end is not None and selected_end != selected_day else "that day"
        )
        parts.append(
            f"Showing the first {len(items)} of {count} active local reminders found for {interval}."
        )
    if (kind != "next" and count > len(items)) or kind in {"history", "expired", "past"}:
        parts.append("Open Reminders, then Manage, for the saved list and exact controls.")
    if kind == "day":
        parts.append(_LOCAL_DAY_LIMIT)
    return "\n".join(parts)


def status_reply(session, scope, text, *, timings=None):
    """Answer an explicit local reminder question from one scoped snapshot.

    ``None`` means this is not a reminder status request. An unavailable or
    private session receives a generic response without any reminder content.
    This path never calls tick, marks read, cancels, or dispatches anything.
    """
    kind = reminder_request(text)
    if kind is None:
        return None
    profile = "friend"
    if type(scope) is not int or scope < 0 or session is None:
        return _UNAVAILABLE[profile]
    try:
        with _session_lock(session), session.store.read_db(timeout=0.05) as db:
            now = session.store.clock()
            state = _session_state(session, db, scope, now=now)
            if state is None or not state["normal"]:
                return _UNAVAILABLE[profile]
            account = db.execute(
                "SELECT preferences,timezone FROM accounts WHERE id=? AND epoch=? AND enabled=1",
                (session.account_id, session.epoch),
            ).fetchone()
            if account is None:
                return _UNAVAILABLE[profile]
            preferences = json.loads(account["preferences"])
            profile = effective_profile(preferences, "voice")
            from . import studio_reminder_series

            has_series = studio_reminder_series.has_current_series(db, session)
            if kind == "manage":
                return _MANAGE[profile] + (" " + _SEPARATE_SERIES if has_series else "")
            zone = ZoneInfo(account["timezone"])
            selected_day = None
            selected_end = None
            if kind.startswith("day:"):
                selector = kind[4:]
                if selector in {"today", "tomorrow", "this week", "next week", "next 7 days"}:
                    today = datetime.fromtimestamp(now, zone).date()
                    if selector in {"this week", "next week"}:
                        # A named week is Monday through Sunday; expose exact
                        # inclusive endpoints so no locale convention is hidden.
                        selected_day = today - timedelta(days=today.weekday())
                        if selector == "next week":
                            selected_day += timedelta(days=7)
                        selected_end = selected_day + timedelta(days=6)
                    elif selector == "next 7 days":
                        selected_day, selected_end = today, today + timedelta(days=6)
                    else:
                        selected_day = today + timedelta(days=selector == "tomorrow")
                else:
                    try:
                        selected_day = date.fromisoformat(selector)
                    except ValueError:
                        return (
                            "That local reminder date isn't valid. Please use a valid YYYY-MM-DD date. "
                            + _LOCAL_DAY_LIMIT
                        )
                kind = "day"
            combined = has_series and kind in {"active", "day", "due", "upcoming", "next"}
            coverage = {"complete": True} if combined else None
            items = _status_items(
                session,
                db,
                kind,
                now,
                selected_day=selected_day,
                selected_end=selected_end,
                zone=zone,
                coverage=coverage,
            )
            if combined:
                recurring = studio_reminder_series.status_occurrences(
                    session,
                    db,
                    scope,
                    kind,
                    now,
                    account["timezone"],
                    selected_day=selected_day,
                    selected_end=selected_end,
                )
                if timings is not None:
                    # The exact combined literal presentation must not become
                    # a durable duplicate of the separately deletable series.
                    timings["local_reminder_series_status"] = True
                return _combined_status_wording(
                    items,
                    recurring,
                    kind,
                    profile,
                    zone,
                    state["allowed"],
                    selected_day=selected_day,
                    selected_end=selected_end,
                    one_time_complete=coverage is not None and coverage["complete"],
                )
            wording = _status_wording(
                items,
                kind,
                profile,
                zone,
                state["allowed"],
                selected_day=selected_day,
                selected_end=selected_end,
            )
            return wording + ("\n" + _SEPARATE_SERIES if has_series else "")
    except (sqlite3.Error, ProviderError, OSError, ValueError, KeyError, TimeoutError, OverflowError):
        return _UNAVAILABLE.get(profile, _UNAVAILABLE["friend"])
