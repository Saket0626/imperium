"""Exact verified selected Calendar event -> separate local reminder review."""

from datetime import datetime, timezone
import json
import time

from . import studio_calendar_reschedule as calendar
from .studio_calendar_offer import _ERRORS, _ID, _DIGEST, _match, _source_row
from .studio_reminder_entry import arguments as reminder_arguments, PREFIX as REMINDER_PREFIX, SEPARATOR
from .studio_reminders import KIND
from .google import _reject_json_constant, _unique_json_object
from .store import encode
from .contracts import ProviderError

PREFIX = "Create local reminder for selected Calendar event from exact form "
VERSION = "studio-calendar-reminder-v1"
_OFFSETS = {5, 10, 15, 30, 60, 120, 1440}
_KEYS = (
    "source_action_id",
    "source_digest",
    "event_id",
    "event_digest",
    "timezone",
    "at",
    "text",
    "offset_minutes",
)


def recognizes(text):
    return type(text) is str and (text == PREFIX.rstrip() or text.startswith(PREFIX))


def command(form):
    try:
        if (
            type(form) is not dict
            or set(form) != set(_KEYS)
            or not _match(_ID, form["source_action_id"])
            or not _match(_DIGEST, form["source_digest"])
            or not _match(calendar._EVENT, form["event_id"])
            or not _match(_DIGEST, form["event_digest"])
            or not (
                form["offset_minutes"] is None
                or type(form["offset_minutes"]) is int
                and form["offset_minutes"] in _OFFSETS
            )
            or type(form["at"]) is not str
            or type(form["text"]) is not str
            or type(form["timezone"]) is not str
        ):
            raise ValueError()
        result = PREFIX + json.dumps(
            {k: form[k] for k in _KEYS}, ensure_ascii=False, separators=(",", ":"), allow_nan=False
        )
        if len(result) > 1800:
            raise ValueError()
        return result
    except _ERRORS:
        raise ProviderError("calendar-reminder-form-invalid") from None


def parse(text):
    if not recognizes(text) or len(text) > 1800:
        raise ProviderError("calendar-reminder-form-invalid")
    try:
        form = json.loads(
            text[len(PREFIX) :], object_pairs_hook=_unique_json_object, parse_constant=_reject_json_constant
        )
        if command(form) != text:
            raise ValueError()
        return form
    except _ERRORS:
        raise ProviderError("calendar-reminder-form-invalid") from None


def grant_ready(pilot, owner):
    from .studio_combined_day_plan import grant_ready as calendar_read_ready

    return bool(
        getattr(pilot, "local_reminders_enabled", False)
        and not pilot.owner_offline
        and calendar_read_ready(pilot, owner)
    )


def available(session):
    return bool(
        session is not None
        and session.local_review_enabled is True
        and session.local_reminders_enabled is True
        and not session.owner_offline
        and not session.crew_profile
        and session._carrier_live is None
        and getattr(session, "external_reviews_enabled", True)
        and grant_ready(session.pilot, session.account_id)
    )


def _eligible(db, owner, source, now):
    result = []
    for event in source["events"]:
        observed = datetime.fromisoformat(source["observed_at"]).timestamp()
        start = datetime.fromisoformat(event["start"]["instant"]).timestamp()
        if start > now and not calendar.conflict(
            db, owner, {"event_id": event["event_id"], "etag": event["etag"]}, {"observed_at": observed}
        ):
            result.append(event)
    return result


def preview(session, scope, generation, action):
    from .studio_tasks_create import _normal_scope

    try:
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
                now = session.store.clock()
                source = calendar._source(db, session.account_id, action, session.id, now)
                if not source:
                    return None
                source["events"] = _eligible(db, session.account_id, source, now)
                return calendar._public(source) if source["events"] else None
    except _ERRORS:
        return None


def proof(db, owner, event_id, now):
    try:
        row = _source_row(db, owner, event_id)
        if (
            row is None
            or row["created"] > now
            or not db.execute(
                "SELECT 1 FROM local_voice_sessions WHERE id=? AND account_id=? AND expires>?",
                (row["session_id"], owner, now),
            ).fetchone()
        ):
            raise ValueError()
        form = parse(row["content"])
        source = calendar._source(db, owner, form["source_action_id"], row["session_id"], now)
        if (
            not source
            or source["source_digest"] != form["source_digest"]
            or form["timezone"] != source["timezone"]
            or form["timezone"] != row["intake_timezone"]
            or form["timezone"] != row["timezone"]
        ):
            raise ValueError()
        event = next(
            (
                e
                for e in _eligible(db, owner, source, now)
                if e["event_id"] == form["event_id"] and calendar.event_digest(e) == form["event_digest"]
            ),
            None,
        )
        if not event:
            raise ValueError()
        observed = datetime.fromisoformat(source["observed_at"]).timestamp()
        if not observed <= row["created"] < source["expires_at"]:
            raise ValueError()
        literal = (
            REMINDER_PREFIX
            + form["at"]
            + " in "
            + form["timezone"]
            + SEPARATOR
            + json.dumps(form["text"], ensure_ascii=False, separators=(",", ":"))
        )
        args = reminder_arguments(literal, form["timezone"], arrival=row["created"], now=now)
        start = datetime.fromisoformat(event["start"]["instant"]).astimezone(timezone.utc).timestamp()
        due = datetime.fromisoformat(args["at"]).timestamp()
        if form["offset_minutes"] is not None and due != start - form["offset_minutes"] * 60:
            raise ValueError()
        if len(KIND + encode(args)) > 1000:
            raise ValueError()
        meta = {
            "version": VERSION,
            "source_action_id": source["source_action_id"],
            "source_digest": source["source_digest"],
            "source_identity_digest": calendar.event_digest(event),
            "source_event_id": event_id,
            "observed_at": observed,
            "expires_at": source["expires_at"],
        }
        return args, meta
    except _ERRORS:
        raise ProviderError("calendar-reminder-source-invalid") from None


def source_current(db, owner, event_id, name, args, metadata, now):
    try:
        return name == KIND and type(metadata) is dict and proof(db, owner, event_id, now) == (args, metadata)
    except _ERRORS:
        return False


def duplicate(db, owner, args, metadata, *, exclude=None):
    return bool(
        db.execute(
            "SELECT 1 FROM tasks WHERE account_id=? AND kind='action' AND json_extract(args,'$.name')=? "
            "AND json_extract(args,'$.calendar_reminder_source.source_identity_digest')=? "
            "AND json_extract(args,'$.arguments.at')=? AND json_extract(args,'$.arguments.text')=? "
            "AND (? IS NULL OR id!=?) AND state IN ('proposed','waiting','running','uncertain','verified') LIMIT 1",
            (owner, KIND, metadata["source_identity_digest"], args["at"], args["text"], exclude, exclude),
        ).fetchone()
    )


def respond_exact(session, account, text, event_id, current, *, timings=None):
    if not recognizes(text):
        return None
    if not available(session) or not current():
        return (
            "Choose the verified Calendar event in your current normal connected Studio. No reminder was scheduled.",
            None,
        )
    from .studio_tasks_create import _normal_scope
    from .voice_conversation import _propose_review

    store, owner = session.store, session.account_id
    try:
        with store.read_db() as db:
            scope = session.context_generation(db)
            row = _source_row(db, owner, event_id)
            if not _normal_scope(session, db, scope) or row is None or row["content"] != text:
                raise ValueError()
            args, metadata = proof(db, owner, event_id, store.clock())
            if duplicate(db, owner, args, metadata):
                return (
                    "That exact event reminder already has a review or saved outcome. Check Activity; no new reminder was scheduled.",
                    None,
                )
    except _ERRORS:
        return (
            "The selected event or reminder time is no longer current. Read Calendar again and check the exact reminder time. Nothing was scheduled.",
            None,
        )

    def exact_current():
        if not current() or not available(session):
            return False
        with store.read_db() as db:
            return _normal_scope(session, db, scope) and source_current(
                db, owner, event_id, KIND, args, metadata, store.clock()
            )

    started = time.monotonic()
    action, route = _propose_review(
        session.pilot,
        account,
        event_id,
        KIND,
        args,
        current=exact_current,
        local_review=True,
        calendar_reminder_source=metadata,
    )
    if timings is not None:
        timings.update(
            model_ms=0.0,
            proposal_ms=(time.monotonic() - started) * 1000,
            planning_path="exact-selected-calendar-reminder",
            tool_state="not-dispatched",
        )
    if not action or route != "LOCAL":
        return "The exact reminder review is no longer available. Nothing was scheduled.", None
    return (
        "Review the exact local reminder below. The Calendar event is unchanged, and nothing has been scheduled yet.",
        action,
    )
