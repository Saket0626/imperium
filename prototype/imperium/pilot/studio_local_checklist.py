"""Explicit owner-local checklist, not broker work or scheduled reminders."""

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from hashlib import sha256
import hmac
import json
import re
import secrets
import threading
from zoneinfo import ZoneInfo

from .store import encode, utc
from .policy import unquoted_instructions
from .presence import current_db
from .profiles import effective_profile
from .studio_dialogue_erase import _no_concurrent_owner_context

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
BROWSE_VERSION = "studio-local-checklist-browse-v2"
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
CHECKLIST_HISTORY_REFERENCE = (
    "Earlier local checklist status. Open Activity > Local checklist for the current exact list."
)
_STATUS_QUERIES = (
    ("all", re.compile(r"(?:list|show|read)(?: me)?(?: my| the)? local checklist(?: items)?")),
    ("open", re.compile(r"(?:list|show|read)(?: me)?(?: my| the)? open local checklist items?")),
    ("completed", re.compile(r"(?:list|show|read)(?: me)?(?: my| the)? completed local checklist items?")),
    ("open", re.compile(r"(?:what|which) local checklist items? are open")),
    ("completed", re.compile(r"(?:what|which) local checklist items? are (?:completed|marked complete)")),
    ("next", re.compile(r"what(?:'s| is) next on my local checklist")),
)
_DAY_SELECTOR = r"(?P<day>today|tomorrow|this week|next week|(?:in the )?next (?:7|seven) days|(?:on )?[0-9]{4}-[0-9]{2}-[0-9]{2})"
_DATED_QUERIES = (
    re.compile(
        r"(?:list|show|read)(?: me)?(?: my| the)?(?: open)? local checklist items? due " + _DAY_SELECTOR
    ),
    re.compile(r"(?:what|which)(?: open)? local checklist items? (?:are )?due " + _DAY_SELECTOR),
    re.compile(r"what(?:'s| is) due " + _DAY_SELECTOR + r" on my local checklist"),
)
_OTHER_FILTERS = (
    ("overdue", re.compile(r"(?:list|show|read)(?: me)?(?: my| the)? overdue local checklist items?")),
    ("overdue", re.compile(r"(?:what|which) local checklist items? are overdue")),
    ("overdue", re.compile(r"what(?:'s| is) overdue on my local checklist")),
    ("undated", re.compile(r"(?:list|show|read)(?: me)?(?: my| the)? undated local checklist items?")),
    ("undated", re.compile(r"(?:what|which) local checklist items? (?:have no|don't have a) due date")),
    ("undated", re.compile(r"what(?:'s| is) undated on my local checklist")),
)
_PLAN_QUERIES = (
    re.compile(
        r"(?:what(?:'s| is) on|what(?:'s| is)|(?:list|show|read)(?: me)?) (?:my|the) local (?:daily )?plan "
        + _DAY_SELECTOR
    ),
    re.compile(r"(?:what(?:'s| is)|(?:list|show|read)(?: me)?) (?:today's local plan)"),
)


def status_request(text):
    """Closed whole-turn local checklist read, not an action or general task query."""
    if type(text) is not str or not 1 <= len(text) <= 2000 or unquoted_instructions(text) != text:
        return None
    wording = " ".join(text.casefold().replace("’", "'").split()).strip(" .!?")
    wording = re.sub(r"^(?:vance[, :]+)?(?:please )?(?:(?:can|could|would) you (?:please )?)?", "", wording)
    wording = re.sub(r"(?:,? please)$", "", wording).strip(" .!?")
    for patterns, prefix in ((_DATED_QUERIES, "date"), (_PLAN_QUERIES, "plan")):
        for pattern in patterns:
            match = pattern.fullmatch(wording)
            if match:
                day = match.groupdict().get("day") or "today"
                day = day.removeprefix("on ").removeprefix("in the ").replace("seven days", "7 days")
                return prefix + ":" + day
    for kind, pattern in _OTHER_FILTERS:
        if pattern.fullmatch(wording):
            return kind
    return next((kind for kind, pattern in _STATUS_QUERIES if pattern.fullmatch(wording)), None)


def _turn_account(session, db, scope, generation, event_id, text, now):
    # Unlike the idle panel, this is the current generating conversation turn.
    # A valid session is not sufficient: prove exact owner intake and scope.
    if (
        not _serial(scope)
        or not _serial(generation)
        or not _time(now)
        or session.crew_profile
        or getattr(session, "_carrier_live", None) is not None
        or session._transport_live is None
        or session._active_session(db) is None
        or not session.busy
        or session.reply is not None
        or session._repeat_active
        or session.listening_context is not None
        or session.generation != generation
        or session.event_id != event_id
        or event_id != f"local-voice:{session.id}:{generation}"
        or not current_db(db, session.account_id, event_id)
        or not _no_concurrent_owner_context(db, session, now)
    ):
        return None
    origin = db.execute(
        "SELECT mode FROM studio_session_origins WHERE session_id=?", (session.id,)
    ).fetchone()
    if origin is None or origin[0] != ("offline" if session.owner_offline else "normal"):
        return None
    account = db.execute(
        "SELECT preferences,timezone FROM accounts WHERE id=? AND enabled=1 AND provisioned=1 AND epoch=? AND sms_provider!='local'",
        (session.account_id, session.epoch),
    ).fetchone()
    state = db.execute(
        "SELECT enabled,muted,generation FROM company_state WHERE account_id=?", (session.account_id,)
    ).fetchone()
    if (
        account is None
        or scope != (state["generation"] if state else 0)
        or state
        and (state["enabled"] or state["muted"])
    ):
        return None
    exact = db.execute(
        "SELECT 1 FROM local_voice_turns t JOIN messages m ON m.account_id=t.account_id AND m.event_id=t.event_id "
        "JOIN normal_turns n ON n.account_id=t.account_id AND n.event_id=t.event_id "
        "WHERE t.session_id=? AND t.account_id=? AND t.event_id=? AND t.generation=? AND t.state='generating' "
        "AND t.action_id IS NULL AND n.generation=? AND m.role='user' AND m.content=? "
        "AND NOT EXISTS(SELECT 1 FROM company_turns c WHERE c.account_id=t.account_id AND c.event_id=t.event_id)",
        (session.id, session.account_id, event_id, generation, scope, text),
    ).fetchone()
    return account if exact else None


def _status_wording(items, kind, profile):
    opens = sum(item["state"] == "open" for item in items)
    completed = len(items) - opens
    if kind == "all":
        heading = {
            "friend": f"Your local checklist has {opens} open and {completed} marked complete by you.",
            "butler": f"I found {opens} open items and {completed} marked complete by you in your local checklist.",
            "robotic": f"Local checklist: {opens} open; {completed} owner-marked complete.",
        }[profile]
        selected = items
    elif kind == "completed":
        heading = {
            "friend": f"You've marked {completed} local checklist item{'s' if completed != 1 else ''} complete.",
            "butler": f"You have marked {completed} local checklist item{'s' if completed != 1 else ''} complete.",
            "robotic": f"Owner-marked complete local checklist items: {completed}.",
        }[profile]
        selected = [item for item in items if item["state"] == "completed"]
    else:
        heading = {
            "friend": f"You've got {opens} open local checklist item{'s' if opens != 1 else ''}.",
            "butler": f"You have {opens} open local checklist item{'s' if opens != 1 else ''}.",
            "robotic": f"Open local checklist items: {opens}.",
        }[profile]
        selected = [item for item in items if item["state"] == "open"]
    parts = [heading]
    if kind == "next" and selected:
        parts.append(
            "First open item in your saved order (earliest dated first, undated afterward; this is not a priority decision):"
        )
    visible = selected[: 1 if kind == "next" else 3]
    for index, item in enumerate(visible, 1):
        label = "Open" if item["state"] == "open" else "Marked complete by you"
        due = "No due date" if item["due_date"] is None else f"Due date: {item['due_date']} (date only)"
        parts.append(f'{index}. {label}. "{item["title"]}". {due}.')
    if kind != "next" and len(selected) > len(visible):
        parts.append(f"Showing the first {len(visible)} of {len(selected)} matching items.")
    parts.append(
        "Open Activity, then Local checklist, for the exact saved list. Local checklist only; not reminders or connected tasks. Completion is your mark, not proof VANCE performed work."
    )
    return "\n".join(parts)


def _date_bounds(selector, today):
    """Date-only owner-local intervals, with explicit inclusive endpoints."""
    if selector == "today":
        return today, today
    if selector == "tomorrow":
        day = today + timedelta(days=1)
        return day, day
    if selector in {"this week", "next week"}:
        start = today - timedelta(days=today.weekday())
        if selector == "next week":
            start += timedelta(days=7)
        return start, start + timedelta(days=6)
    if selector == "next 7 days":
        return today, today + timedelta(days=6)
    if not _due(selector):
        raise ValueError("local-checklist-date-invalid")
    day = date.fromisoformat(selector)
    return day, day


def _range_label(start, end):
    label = f"{start:%A, %B} {start.day}, {start.year}"
    if end != start:
        label += f" through {end:%A, %B} {end.day}, {end.year} (inclusive)"
    return label


def _filtered_wording(items, kind, profile, today, *, start=None, end=None, plan=False):
    """Only owner-entered open checklist items, never inferred work completion."""
    opens = [item for item in items if item["state"] == "open"]
    if kind == "overdue":
        selected = [
            item for item in opens if item["due_date"] is not None and item["due_date"] < today.isoformat()
        ]
        label = f"overdue (dated before {_range_label(today, today)})"
    elif kind == "undated":
        selected = [item for item in opens if item["due_date"] is None]
        label = "with no due date"
    else:
        selected = [
            item
            for item in opens
            if item["due_date"] is not None and start.isoformat() <= item["due_date"] <= end.isoformat()
        ]
        label = "due in this selection" if plan else "due " + _range_label(start, end)
    count = len(selected)
    noun = "item" if count == 1 else "items"
    heading = {
        "friend": f"You've got {count} open local checklist {noun} {label}.",
        "butler": f"I found {count} open local checklist {noun} {label}.",
        "robotic": f"Open local checklist {noun} {label}: {count}.",
    }[profile]
    parts = [heading]
    for index, item in enumerate(selected[:3], 1):
        due = "No due date" if item["due_date"] is None else f"Due date: {item['due_date']} (date only)"
        parts.append(f'{index}. "{item["title"]}". {due}.')
    if count > 3:
        parts.append(f"Showing the first 3 of {count} matching open items.")
    if plan and start == today and end == today:
        overdue = sum(item["due_date"] is not None and item["due_date"] < today.isoformat() for item in opens)
        undated = sum(item["due_date"] is None for item in opens)
        if overdue or undated:
            parts.append(
                f"Outside today's dated selection: {overdue} open overdue and {undated} open undated checklist items."
            )
    if not plan:
        parts.append(
            "Open Activity > Local checklist for the exact saved list. These are your date-only entries, not verified work completion."
        )
        parts.append("Local checklist only; I haven't checked reminders or connected tasks.")
    return "\n".join(parts)


def _local_plan_reminders(session, db, scope, now, timezone, zone, start, end, profile):
    """Same authenticated read snapshot; reuse verified active reminder projection."""
    from . import studio_reminders as reminders, studio_reminder_series as series

    unavailable = "I couldn't verify local reminders in this session. This is not a complete local plan."
    try:
        state = reminders._session_state(session, db, scope, now=now)
        if (
            state is None
            or not state["normal"]
            or not db.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='studio_reminders'"
            ).fetchone()
        ):
            return unavailable
        coverage = {"complete": True}
        items = reminders._status_items(
            session, db, "day", now, selected_day=start, selected_end=end, zone=zone, coverage=coverage
        )
        recurring = series.status_occurrences(
            session, db, scope, "day", now, timezone, selected_day=start, selected_end=end
        )
        # Present the same verified agenda projection without repeating the
        # date heading on each same-day item. Keep original versus snoozed
        # time, due versus posted, and incomplete coverage independent.
        occurrences = recurring["items"]
        combined = sorted(
            items + occurrences,
            key=lambda item: (item[0]["day_order"], bool(item[0].get("recurring")), item[0]["action_id"]),
        )
        count = len(combined)
        complete = coverage["complete"] and recurring["complete"]
        heading = {
            "friend": f"I found {count} active local reminder {'entry' if count == 1 else 'entries'}.",
            "butler": f"I found {count} active local reminder {'entry' if count == 1 else 'entries'}.",
            "robotic": f"Active local reminder {'entry' if count == 1 else 'entries'}: {count}.",
        }[profile]
        parts = [
            heading,
            f"{len(items)} one-time reminder{'s' if len(items) != 1 else ''}; "
            f"{len(occurrences)} recurring occurrence{'s' if len(occurrences) != 1 else ''} verified.",
        ]
        if not complete:
            parts.append(
                "Some local reminder records could not be verified. This local plan may be incomplete."
            )

        def clock(instant):
            local = datetime.fromtimestamp(instant, zone)
            if start == end == local.date():
                label = local.strftime("%I:%M %p %Z").lstrip("0")
            else:
                label = reminders._spoken_date(instant, zone)
            # Distinguish repeated wall clocks even when a zone retains its
            # abbreviation across an offset change.
            if local.replace(fold=0).utcoffset() != local.replace(fold=1).utcoffset():
                offset = local.strftime("%z")
                label += f" (UTC{offset[:3]}:{offset[3:]})"
            return label

        descriptions = {
            "scheduled": "Scheduled",
            "due": "A due notice is saved; not marked read",
            "due-unposted": "Due; no notice has been posted yet",
            "snoozed": "Snoozed",
        }
        for index, (row, text, status) in enumerate(combined[:3], 1):
            source = "Recurring" if row.get("recurring") else "One-time"
            content = f'"{text}"' if len(text) <= 140 else "Longer reminder text saved; see Manage."
            status_text = descriptions[status]
            if row.get("series_stopped"):
                status_text += "; series stopped, this saved notice only"
            if status == "snoozed":
                status_text += f"; the same notice can return at {clock(row['snoozed_until'])}"
            elif row.get("day_snooze_resume") is not None:
                status_text += f"; saved snooze ended at {clock(row['day_snooze_resume'])}"
            parts.append(f"{index}. {source}, original due {clock(row['due_at'])}: {content}. {status_text}.")
        if count > 3:
            parts.append(f"Showing the first 3 of {count} matching verified reminder entries.")
        if any(
            status in {"due", "due-unposted", "snoozed"}
            and not (recurring["allowed"] if row.get("recurring") else state["allowed"])
            for row, _, status in combined[:3]
        ):
            parts.append(
                "Automatic local notices are currently held by your contact settings or session boundary."
            )
        return "\n".join(parts)
    except _ERRORS:
        return unavailable


def status_reply(session, scope, generation, event_id, text):
    """Read-only exact saved checklist; None only means no such local request."""
    kind = status_request(text)
    if kind is None:
        return None
    unavailable = "I can't access the local checklist in this session. Open Activity > Local checklist in a current normal Studio session."
    if session is None:
        return unavailable
    try:
        with session.lock, session.store.read_db(timeout=0.05) as db:
            now = session.store.clock()
            account = _turn_account(session, db, scope, generation, event_id, text, now)
            if account is None:
                return unavailable
            items = _items(db, session.account_id, now)
            profile = effective_profile(json.loads(account["preferences"]), "voice")
            if kind.startswith(("date:", "plan:")) or kind in {"overdue", "undated"}:
                plan = kind.startswith("plan:")
                # Undated items do not require a host date at all. Everything
                # temporal uses a single host clock sample in the saved zone.
                if kind == "undated":
                    return _filtered_wording(items, kind, profile, None)
                zone = ZoneInfo(account["timezone"])
                today = datetime.fromtimestamp(now, zone).date()
                if kind == "overdue":
                    return _filtered_wording(items, kind, profile, today)
                try:
                    start, end = _date_bounds(kind.split(":", 1)[1], today)
                except (ValueError, OverflowError):
                    return "That local date isn't valid. Please use a valid YYYY-MM-DD date. I haven't changed your checklist or reminders."
                wording = _filtered_wording(items, kind, profile, today, start=start, end=end, plan=plan)
                if not plan:
                    return wording
                return (
                    f"Local plan for {_range_label(start, end)}. Saved timezone: {account['timezone']}.\n\n"
                    + wording
                    + "\n\n"
                    + _local_plan_reminders(
                        session, db, scope, now, account["timezone"], zone, start, end, profile
                    )
                    + "\n\nSee Activity > Local checklist and Reminders > Manage (one-time or recurring) for exact records. "
                    "Checklist dates are owner-entered, not proof of completed work. "
                    "This is a saved local view, not a priority decision or a connected Calendar or task check."
                )
            return _status_wording(items, kind, profile)
    except _ERRORS:
        return unavailable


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
    """One bounded list plus the owner's host-observed planning date.

    The browser may filter this exact snapshot, but the date is not taken
    from its device or from a title. The item/review digest contract is
    independent of this read-only projection.
    """
    try:
        with session.lock, session.store.read_db(timeout=0.05) as db:
            now = session.store.clock()
            if not _eligible(session, scope, generation, db, now):
                return None
            account = db.execute(
                "SELECT timezone FROM accounts WHERE id=? AND epoch=?",
                (session.account_id, session.epoch),
            ).fetchone()
            if account is None or not _literal(account["timezone"], 128):
                return None
            timezone = account["timezone"]
            today = datetime.fromtimestamp(now, ZoneInfo(timezone)).date()
            _, through = _date_bounds("next 7 days", today)
            items = _items(db, session.account_id, now)
            count = sum(item["state"] == "open" for item in items)
            return {
                "version": BROWSE_VERSION,
                "items": items,
                "open_count": count,
                "completed_count": len(items) - count,
                "more": False,
                "as_of": utc(now),
                "timezone": timezone,
                "planning_day": today.isoformat(),
                "next_7_days_end": through.isoformat(),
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
