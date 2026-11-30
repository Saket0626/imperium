"""Exact, inert owner form contract for one primary Google Calendar event.

Only literal title, two minute-precision offset-bearing instants and an IANA
zone are accepted. No provider calls, model interpretation or review authority.
The host independently binds owner/session/current grant and dispatch approval.
"""

from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
import math
import re
import sqlite3
import time
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .calendar_plan import digest
from .contracts import ProviderError
from .google import _unique_json_object, _reject_json_constant
from .google_tasks_provider import _literal

VERSION = "studio-calendar-entry-v1"
CREATE = "calendar.create"
PREFIX = "Create Google calendar event from exact form "
MAX_SUMMARY = 200
MAX_COMMAND = 1800
MAX_DURATION = timedelta(days=7)
_FORM_KEYS = ("summary", "start", "end", "timezone")
_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}\Z", re.ASCII)
_CLOCK = re.compile(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]\Z", re.ASCII)
_ZONE = re.compile(r"[A-Za-z0-9_+/-]{1,80}\Z", re.ASCII)
_INSTANT = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}T(?:[01][0-9]|2[0-3]):[0-5][0-9]:00[+-](?:[01][0-9]|2[0-3]):[0-5][0-9]\Z",
    re.ASCII,
)
_ACCOUNT = re.compile(r"[A-Za-z0-9_-]{1,128}\Z", re.ASCII)
_EVENT = re.compile(r"local-voice:[a-f0-9]{32}:[1-9][0-9]{0,18}\Z", re.ASCII)
_ERRORS = (
    ProviderError,
    ValueError,
    TypeError,
    KeyError,
    AttributeError,
    UnicodeError,
    OverflowError,
    ZoneInfoNotFoundError,
    OSError,
    RecursionError,
    sqlite3.Error,
)


def _match(pattern, value):
    return type(value) is str and pattern.fullmatch(value) is not None


def _clock_zone(value):
    if not _match(_ZONE, value):
        raise ValueError()
    return ZoneInfo(value)


def _candidates(date, clock, zone):
    if not _match(_DATE, date) or not _match(_CLOCK, clock):
        raise ValueError()
    naive = datetime.fromisoformat(date + "T" + clock)
    candidates = {}
    for fold in (0, 1):
        local = naive.replace(tzinfo=zone, fold=fold)
        utc = local.astimezone(timezone.utc)
        if utc.astimezone(zone).replace(tzinfo=None) != naive:
            continue
        instant = local.isoformat(timespec="seconds")
        if not _match(_INSTANT, instant):
            # Historical sub-minute offsets cannot be represented exactly by
            # this minute form. No lossy conversion or guessed offset.
            raise ValueError()
        candidates[utc] = instant
    return [(utc, instant) for utc, instant in sorted(candidates.items())]


def wall_time(date, clock, timezone_name, choice=None):
    """Public local wall-time calculation, no data lookup or action authority."""
    try:
        if not (choice is None or type(choice) is str and choice in {"only", "first", "second"}):
            return None
        zone = _clock_zone(timezone_name)
        candidates = _candidates(date, clock, zone)
        choices = [
            {
                "choice": ("first", "second")[index] if len(candidates) == 2 else "only",
                "instant": instant,
                "utc": utc.isoformat(timespec="seconds"),
            }
            for index, (utc, instant) in enumerate(candidates)
        ]
        selected = None
        if not choices:
            status = "nonexistent"
        elif len(choices) == 2 and choice is None:
            status = "ambiguous"
        else:
            selected = (
                next((item for item in choices if item["choice"] == choice), None) if choice else choices[0]
            )
            if selected is None:
                return None
            status = "ready"
        return {
            "version": VERSION,
            "status": status,
            "timezone": timezone_name,
            "date": date,
            "time": clock,
            "choices": choices,
            "selected": selected,
        }
    except _ERRORS:
        return None


def _instant(value, zone):
    if not _match(_INSTANT, value):
        raise ValueError()
    # Canonical IANA offset and an actual UTC round-trip. A matching date/time
    # label alone cannot authorize a fold selection (or a nonexistent time).
    candidate = next(
        (utc for utc, instant in _candidates(value[:10], value[11:16], zone) if instant == value), None
    )
    if candidate is None:
        raise ValueError()
    return candidate


def _form(raw):
    if type(raw) is not dict or set(raw) != set(_FORM_KEYS):
        raise ValueError()
    summary = _literal(raw["summary"], MAX_SUMMARY)
    zone = _clock_zone(raw["timezone"])
    start, end = _instant(raw["start"], zone), _instant(raw["end"], zone)
    if not timedelta(0) < end - start <= MAX_DURATION:
        raise ValueError()
    return {"summary": summary, "start": raw["start"], "end": raw["end"], "timezone": raw["timezone"]}


def recognizes(text):
    return type(text) is str and (text == PREFIX.rstrip() or text.startswith(PREFIX))


def command(form):
    """Canonical UI command. Preserve exact owner-entered summary bytes."""
    try:
        value = _form(form)
        return PREFIX + json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    except _ERRORS:
        raise ProviderError("invalid-calendar-entry-form") from None


def arguments(text):
    """Strict literal parse; fixed primary/personal envelope, no extra fields."""
    try:
        if not recognizes(text) or len(text) > MAX_COMMAND:
            raise ValueError()
        raw = json.loads(
            text[len(PREFIX) :], object_pairs_hook=_unique_json_object, parse_constant=_reject_json_constant
        )
        form = _form(raw)
        return form | {"calendar_id": "primary", "attendees": [], "send_updates": "none"}
    except _ERRORS:
        raise ProviderError("invalid-calendar-entry-form") from None


def _timestamp(value):
    return type(value) in (int, float) and 0 <= value <= 253402300799 and math.isfinite(value)


def proof(owner, event_id, source_text, source_created, source_zone, args):
    """Exact source/payload binding; caller independently proves ownership.

    This initial form uses the saved owner IANA zone. A changed account zone
    invalidates the review rather than silently interpreting a new wall clock.
    """
    try:
        if (
            not _match(_ACCOUNT, owner)
            or not _match(_EVENT, event_id)
            or not _timestamp(source_created)
            or type(args) is not dict
        ):
            raise ValueError()
        parsed = arguments(source_text)
        # JSON/dict equality alone could admit noncanonical boolean/integer
        # equivalence; all accepted fields are strings and exact empty array.
        if args != parsed or type(args.get("attendees")) is not list or args["timezone"] != source_zone:
            raise ValueError()
        _clock_zone(source_zone)
        return {
            "version": VERSION,
            "account_id": owner,
            "source_event_id": event_id,
            "source_created": source_created,
            "source_timezone": source_zone,
            "source_digest": sha256(source_text.encode("utf-8")).hexdigest(),
            "payload_digest": digest(CREATE, parsed),
        }
    except _ERRORS:
        raise ProviderError("calendar-entry-proof-invalid") from None


def validate_proof(
    metadata, name, args, *, owner, event_id, source_text, source_created, source_zone, owner_timezone, now
):
    """Recompute exact host-bound literal proof; never grant authority itself."""
    try:
        if (
            name != CREATE
            or type(metadata) is not dict
            or not _timestamp(now)
            or not _timestamp(source_created)
            or not 0 <= now - source_created < 86400
            or owner_timezone != source_zone
            or metadata != proof(owner, event_id, source_text, source_created, source_zone, args)
        ):
            raise ValueError()
        return True
    except _ERRORS:
        raise ProviderError("calendar-entry-proof-invalid") from None


def source_row(db, owner, event_id):
    """Only an authenticated normal local browser journal source is eligible."""
    from .presence import current_db
    from .privacy import blocked

    if blocked(db, owner, event_id) or not current_db(db, owner, event_id):
        return None
    return db.execute(
        "SELECT m.content,m.created,m.intake_timezone,a.timezone,t.session_id,t.generation "
        "FROM messages m JOIN local_voice_turns t ON t.account_id=m.account_id AND t.event_id=m.event_id "
        "JOIN local_voice_sessions s ON s.id=t.session_id AND s.account_id=t.account_id "
        "JOIN accounts a ON a.id=t.account_id AND a.epoch=s.epoch "
        "JOIN normal_turns n ON n.account_id=m.account_id AND n.event_id=m.event_id "
        "WHERE m.account_id=? AND m.event_id=? AND m.role='user' AND a.enabled=1 "
        "AND a.provisioned=1 AND a.sms_provider!='local'",
        (owner, event_id),
    ).fetchone()


def source_current(db, owner, event_id, name, args, metadata, now):
    try:
        row = source_row(db, owner, event_id)
        return row is not None and validate_proof(
            metadata,
            name,
            args,
            owner=owner,
            event_id=event_id,
            source_text=row["content"],
            source_created=row["created"],
            source_zone=row["intake_timezone"],
            owner_timezone=row["timezone"],
            now=now,
        )
    except _ERRORS:
        return False


def unresolved_same(db, owner, args):
    """Fence an identical personal event while a prior write is unresolved."""
    return (
        db.execute(
            "SELECT 1 FROM tasks WHERE account_id=? AND kind='action' "
            "AND json_extract(args,'$.name')=? AND (state='uncertain' OR (state='running' AND stage='issuing') "
            "OR (state IN ('waiting','running') AND epoch=(SELECT epoch FROM accounts WHERE id=tasks.account_id))) "
            "AND json_extract(args,'$.arguments.summary')=? "
            "AND julianday(json_extract(args,'$.arguments.start'))=julianday(?) "
            "AND julianday(json_extract(args,'$.arguments.end'))=julianday(?) "
            "AND COALESCE(json_extract(args,'$.arguments.calendar_id'),'primary')='primary' "
            "AND COALESCE(json_array_length(args,'$.arguments.attendees'),0)=0 LIMIT 1",
            (owner, CREATE, args["summary"], args["start"], args["end"]),
        ).fetchone()
        is not None
    )


def grant_ready(pilot, owner):
    from .google import CALENDAR_EVENTS

    try:
        if pilot.connector is None or pilot.local_token_store is None or pilot.owner_offline:
            return False
        if pilot.store.google_connection_change(owner) is not None or CREATE not in pilot.capabilities:
            return False
        status = pilot.local_token_store.status(owner, timeout=0.05)
        return status.get("connected") is True and CALENDAR_EVENTS in status.get("scopes", [])
    except _ERRORS:
        return False


def available(session):
    return (
        session is not None
        and session.local_review_enabled is True
        and not session.owner_offline
        and session._carrier_live is None
        and not session.crew_profile
        and getattr(session, "external_reviews_enabled", True)
        and grant_ready(session.pilot, session.account_id)
    )


def checklist_draft(session, scope, generation, item_id, digest):
    """Resolve one still-open exact checklist row in current connected normal Studio.

    This is read-only draft input, not a Calendar proposal or durable link.
    The independent Calendar form owns all choices, validation and approval.
    """
    from .studio_local_checklist import browse, _selected

    try:
        if not available(session):
            return None
        with session.lock:
            page = browse(session, scope, generation)
            if page is None or not available(session):
                return None
            item = _selected(page["items"], item_id, digest)
            if item is None or item["state"] != "open":
                return None
            title = _literal(item["title"], MAX_SUMMARY)
            return {
                "id": item["id"],
                "digest": item["digest"],
                "title": title,
                "due_date": item["due_date"],
                "timezone": page["timezone"],
            }
    except _ERRORS:
        return None


def check(session, scope, generation, start_date, start_clock, start_choice, end_date, end_clock, end_choice):
    """Read-only host wall time calculation in the actual saved account zone."""
    from .studio_tasks_create import _normal_scope

    with session.lock:
        if (
            not available(session)
            or type(generation) is not int
            or generation != session.generation
            or session.busy
            or session.listening_context is not None
        ):
            return None
        with session.store.read_db() as db:
            if not _normal_scope(session, db, scope):
                return None
            row = db.execute(
                "SELECT timezone FROM accounts WHERE id=? AND epoch=?", (session.account_id, session.epoch)
            ).fetchone()
        if row is None:
            return None
        zone = row[0]
        start, end = (
            wall_time(start_date, start_clock, zone, start_choice),
            wall_time(end_date, end_clock, zone, end_choice),
        )
        if start is None or end is None:
            return None
        ready, reason = False, None
        if start["selected"] is not None and end["selected"] is not None:
            elapsed = datetime.fromisoformat(end["selected"]["utc"]) - datetime.fromisoformat(
                start["selected"]["utc"]
            )
            ready = timedelta(0) < elapsed <= MAX_DURATION
            if not ready:
                reason = "End must be after start, with a duration of at most seven days."
        return {"timezone": zone, "start": start, "end": end, "ready": ready, "reason": reason}


def respond_exact(session, account, text, event_id, current, *, timings=None):
    if not recognizes(text):
        return None
    if not available(session) or not current():
        return "New Calendar event requires your normal connected Studio session. No event was created.", None
    from .studio_tasks_create import _normal_scope
    from .voice_conversation import _propose_review

    store, owner = session.store, session.account_id
    try:
        args = arguments(text)
        with store.read_db() as db:
            scope = session.context_generation(db)
            row = source_row(db, owner, event_id)
            if not _normal_scope(session, db, scope) or row is None or row["content"] != text:
                return "The Calendar review is no longer current. No event was created.", None
            metadata = proof(owner, event_id, text, row["created"], row["intake_timezone"], args)
            if not source_current(db, owner, event_id, CREATE, args, metadata, store.clock()):
                return "The Calendar review is no longer current. No event was created.", None
            if unresolved_same(db, owner, args):
                return (
                    "An identical Calendar event is still unresolved. Check its status in Activity before retrying.",
                    None,
                )
    except _ERRORS:
        return "The exact Calendar title, date, time or timezone is invalid. Reopen New Calendar event.", None

    def exact_current():
        if not current() or not available(session):
            return False
        with store.read_db() as db:
            return _normal_scope(session, db, scope) and source_current(
                db, owner, event_id, CREATE, args, metadata, store.clock()
            )

    started = time.monotonic()
    action, route = _propose_review(
        session.pilot,
        account,
        event_id,
        CREATE,
        args,
        current=exact_current,
        local_review=True,
        calendar_entry=metadata,
    )
    if timings is not None:
        timings.update(
            model_ms=0.0,
            proposal_ms=(time.monotonic() - started) * 1000,
            planning_path="exact-owner-calendar-event-form",
            tool_state="not-dispatched",
        )
    if not action or route != "LOCAL":
        return "The Calendar review is no longer available. No new event was submitted.", None
    return "Review the exact Calendar event here before I create it. No event has been created yet.", action
