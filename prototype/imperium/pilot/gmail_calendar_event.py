"""Literal owner-directed Gmail context -> separately reviewed personal Calendar creation."""

from datetime import datetime, timedelta, timezone
import re
import time
from zoneinfo import ZoneInfo

from . import gmail_reply_conversation as display, studio_calendar_entry as calendar
from .calendar_offer_conversation import _row
from .google import GMAIL_READ
from .contracts import ProviderError
from .studio_calendar_offer import _ERRORS, _hash
from .studio_conversation_focus import event_serial, current_serial

VERSION = "studio-gmail-calendar-create-v1"
QUESTION = (
    "What should the event be called, and what day, start time, duration and timezone should I use? "
    'For example: "Project review" on 2026-12-03 at 3 PM for 30 minutes in America/Chicago. '
    "No guests will be invited."
)
_LANE = re.compile(
    r"^\s*(?:please,? +)?(?:(?:can|could|would) you +(?:please +)?)?"
    r"(?:create|schedule|add) +(?:an? +)?(?:calendar +event|event +on +(?:my|the) +calendar) +"
    r"(?:from|for) +(?:that|this|the|those|these) +(?:email|message)s?\b",
    re.I,
)
_SINGLE = re.compile(r"\b(?:that|this|the) +(?:email|message)$", re.I)
_DETAILS = re.compile(
    r'^\s*(?:(?:(?:called|titled|call it) +)?"(?P<title>[^"\r\n]+)"|(?:called|titled|call it) +(?P<spoken>[^"\r\n]+?)) +on +(?P<day>[0-9]{4}-[0-9]{2}-[0-9]{2}) +at +'
    r"(?P<clock>(?:0?[1-9]|1[0-2])(?::[0-5][0-9])? *(?:am|pm)|(?:[01][0-9]|2[0-3]):[0-5][0-9])"
    r"(?: +(?P<fold>first|second) +occurrence)? +for +(?P<duration>[1-9][0-9]{0,3}) +"
    r"(?P<unit>minutes?|hours?) +in +(?P<zone>[A-Za-z0-9_+/-]{1,80})[.!?]?\s*$",
    re.I,
)


def recognizes(text):
    return type(text) is str and len(text) <= 2000 and bool(_LANE.match(text))


def exact_details(text):
    return type(text) is str and len(text) <= 1000 and bool(_DETAILS.fullmatch(text))


def answer_candidate(text):
    return (
        type(text) is str
        and len(text) <= 1000
        and bool(re.match(r"^\s*(?:(?:called|titled|call it) +|\")", text, re.I))
    )


def _details(text, row):
    m = _DETAILS.fullmatch(text)
    if not m:
        return None
    from .gmail_followup_reminder import _clock

    if m["zone"] != row["timezone"]:
        raise ValueError()
    zone = ZoneInfo(m["zone"])
    fold = m["fold"].lower() if m["fold"] else None
    view = calendar.wall_time(m["day"], _clock(m["clock"]), m["zone"], fold)
    if not view or view["status"] != "ready" or not view["selected"]:
        raise ValueError()
    start = datetime.fromisoformat(view["selected"]["instant"])
    if start.timestamp() <= row["created"]:
        raise ValueError()
    minutes = int(m["duration"]) * (60 if m["unit"].lower().startswith("hour") else 1)
    end = (start.astimezone(timezone.utc) + timedelta(minutes=minutes)).astimezone(zone)
    form = {
        "summary": m["title"] if m["title"] is not None else m["spoken"],
        "start": start.isoformat(timespec="seconds"),
        "end": end.isoformat(timespec="seconds"),
        "timezone": m["zone"],
    }
    return calendar.arguments(calendar.command(form))


def grant_ready(pilot, owner):
    try:
        if not calendar.grant_ready(pilot, owner) or "gmail.read" not in pilot.capabilities:
            return False
        status = pilot.local_token_store.status(owner, timeout=0.05)
        return status.get("connected") is True and GMAIL_READ in status.get("scopes", [])
    except _ERRORS:
        return False


def available(session):
    return bool(calendar.available(session) and grant_ready(session.pilot, session.account_id))


def _prior_request(db, owner, event_id, *, current_normal=True):
    row = _row(db, owner, event_id, current_normal=current_normal)
    if not row or row["prior_message_id"] is None:
        return None
    boundary = min(row["id"] - 1, row["prior_message_id"])
    prev = db.execute(
        "SELECT event_id,id FROM messages WHERE account_id=? AND role='user' AND id<=? ORDER BY id DESC LIMIT 1",
        (owner, boundary),
    ).fetchone()
    if not prev:
        return None
    pid = prev["event_id"]
    pre = _row(db, owner, pid)
    if (
        not pre
        or not recognizes(pre["content"])
        or pre["session_id"] != row["session_id"]
        or pre["generation"] >= row["generation"]
        or pre["action_id"] is not None
        or (not current_normal and event_serial(db, owner, pid) != current_serial(db, owner))
        or (current_normal and event_serial(db, owner, pid) != event_serial(db, owner, event_id))
        or db.execute(
            "SELECT 1 FROM messages WHERE account_id=? AND id>? AND id<=? AND event_id!=?",
            (owner, prev["id"], boundary, pid),
        ).fetchone()
    ):
        return None
    lane = _LANE.match(pre["content"])
    if not _SINGLE.search(lane[0].strip()) or pre["content"][lane.end() :].strip(" .!?"):
        return None
    return row, pre, pid


def answer_lane(db, owner, event_id, *, current_normal=True):
    try:
        row = _row(db, owner, event_id, current_normal=current_normal)
        return bool(
            row
            and answer_candidate(row["content"])
            and _prior_request(db, owner, event_id, current_normal=current_normal)
        )
    except _ERRORS:
        return False


def resolve(db, owner, event_id, now):
    row = _row(db, owner, event_id)
    if not row or not row["created"] <= now < row["expires"]:
        raise ProviderError("gmail-calendar-source-invalid")
    question_id = None
    if recognizes(row["content"]):
        lane = _LANE.match(row["content"])
        if not _SINGLE.search(lane[0].strip()):
            raise ProviderError("gmail-calendar-source-ambiguous")
        source, presentation = display.context_for_turn(db, owner, event_id, now)
        tail = row["content"][lane.end() :].strip(" .!?")
        if not tail:
            return None, None
        args = _details(tail, row)
    else:
        prior = _prior_request(db, owner, event_id)
        if not prior:
            raise ProviderError("gmail-calendar-source-invalid")
        _, pre, question_id = prior
        q = db.execute(
            "SELECT content,created FROM messages WHERE account_id=? AND event_id=? AND role='assistant'",
            (owner, question_id),
        ).fetchone()
        if (
            pre["state"] not in {"displayed", "played"}
            or not q
            or q["content"] != QUESTION
            or not pre["created"] <= q["created"] <= row["created"]
        ):
            raise ProviderError("gmail-calendar-unconfirmed-question")
        source, presentation = display.context_for_turn(db, owner, question_id, now)
        args = _details(row["content"], row)
    if args is None:
        raise ProviderError("gmail-calendar-details-invalid")
    return args, {
        "version": VERSION,
        "source_action_id": source["source_action_id"],
        "source_digest": source["source_digest"],
        "source_identity_digest": _hash([source["thread_id"], source["anchor"], source["message_id"]]),
        "source_event_id": event_id,
        "positive_display": presentation,
        "question_event_id": question_id,
        "expires_at": source["expires_at"],
    }


def source_current(db, owner, event_id, name, args, metadata, now):
    try:
        return (
            name == calendar.CREATE
            and type(metadata) is dict
            and resolve(db, owner, event_id, now) == (args, metadata)
            and datetime.fromisoformat(args["start"]).timestamp() > now
        )
    except _ERRORS:
        return False


def duplicate(db, owner, args, metadata, *, exclude=None):
    return bool(
        db.execute(
            "SELECT 1 FROM tasks WHERE account_id=? AND kind='action' AND json_extract(args,'$.name')=? "
            "AND json_extract(args,'$.gmail_calendar_source.source_identity_digest')=? "
            "AND json_extract(args,'$.arguments.summary')=? AND julianday(json_extract(args,'$.arguments.start'))=julianday(?) "
            "AND julianday(json_extract(args,'$.arguments.end'))=julianday(?) AND (? IS NULL OR id!=?) "
            "AND state IN ('proposed','waiting','running','uncertain','verified') LIMIT 1",
            (
                owner,
                calendar.CREATE,
                metadata["source_identity_digest"],
                args["summary"],
                args["start"],
                args["end"],
                exclude,
                exclude,
            ),
        ).fetchone()
    )


def respond(session, account, text, event_id, current, *, timings=None):
    direct = recognizes(text)
    if not direct:
        if session is None:
            return None
        with session.store.read_db() as db:
            if not answer_lane(db, session.account_id, event_id):
                return None
    if not available(session) or not current():
        return (
            "This needs your current displayed Gmail message and Calendar access in connected Studio. No event was created.",
            None,
        )
    from .studio_tasks_create import _normal_scope
    from .voice_conversation import _propose_review

    store, owner = session.store, session.account_id
    try:
        with store.read_db() as db:
            scope = session.context_generation(db)
            row = _row(db, owner, event_id)
            if not _normal_scope(session, db, scope) or not row or row["content"] != text:
                raise ValueError()
            args, metadata = resolve(db, owner, event_id, store.clock())
            if args is None:
                return QUESTION, None
            if duplicate(db, owner, args, metadata) or calendar.unresolved_same(db, owner, args):
                return (
                    "That exact event already has a review or saved outcome. Check Activity; nothing was duplicated.",
                    None,
                )
    except _ERRORS:
        return (
            "I couldn't verify the message or exact future event details. Read the message again and provide a literal title, date, start time, duration and your saved timezone. No event was created.",
            None,
        )

    def exact_current():
        if not current() or not available(session):
            return False
        with store.read_db() as db:
            return _normal_scope(session, db, scope) and source_current(
                db, owner, event_id, calendar.CREATE, args, metadata, store.clock()
            )

    begun = time.monotonic()
    action, route = _propose_review(
        session.pilot,
        account,
        event_id,
        calendar.CREATE,
        args,
        current=exact_current,
        local_review=True,
        gmail_calendar_source=metadata,
    )
    if timings is not None:
        timings.update(
            model_ms=0.0,
            proposal_ms=(time.monotonic() - begun) * 1000,
            planning_path="displayed-gmail-calendar-event",
            tool_state="not-dispatched",
        )
    if not action or route != "LOCAL":
        return "That exact Calendar review is no longer available. No event was created.", None
    return (
        "Review the exact personal Calendar event and time. No event has been created and no guests will be invited.",
        action,
    )
