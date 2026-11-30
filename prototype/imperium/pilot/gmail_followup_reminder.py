"""Natural same-thread follow-up reminder after an exact displayed Gmail read.

No email action or provider lookup is performed. The ordinary separately
approved local reminder executor owns the durable effect.
"""

from datetime import datetime, timedelta
import re
import time
from zoneinfo import ZoneInfo

from . import gmail_reply_conversation as display
from .calendar_offer_conversation import _row
from .contracts import ProviderError
from .google import GMAIL_READ
from .studio_calendar_offer import _ERRORS, _hash
from .studio_reminder_entry import wall_time
from .studio_reminders import KIND
from .studio_conversation_focus import current_serial, event_serial
from .store import encode

VERSION = "studio-gmail-followup-reminder-v1"
QUESTION = (
    "What day and exact time should I remind you? For example, tomorrow at 3 PM. I won't send an email."
)
QUESTION_TIME_TOMORROW = "What time tomorrow? For example, 3 PM. I won't send an email."
QUESTION_DAY = "Which day should I remind you? For example, tomorrow. I won't send an email."
QUESTION_FOLD = "That local time occurs twice. Which occurrence, first or second? I won't send an email."
QUESTION_FUTURE = "That time isn't available. Give me an exact future day and time. I won't send an email."
_LANE = re.compile(r"^\s*(?:please,? +)?(?:(?:can|could|would) you +(?:please +)?)?remind +me\b", re.I)
_REF = r"(?:reply|respond) +to|follow +up +on"
_TARGET = r"(?:that|this|the) +(?:email|message)"
_PLURAL = r"(?:those|these|the) +(?:emails|messages)"
_REFERENCE = re.compile(rf"\b(?:{_REF}) +(?:{_TARGET}|{_PLURAL})\b", re.I)
_AFTER = re.compile(rf"^\s+to +(?:{_REF}) +{_TARGET}(?P<when>.*)$", re.I)
_BEFORE = re.compile(rf"^\s+(?P<when>.+?) +to +(?:{_REF}) +{_TARGET}\s*[.!?]?\s*$", re.I)
_DATE = r"(?:today|tomorrow|(?:on +)?[0-9]{4}-[0-9]{2}-[0-9]{2})"
_CLOCK = r"(?:(?:0?[1-9]|1[0-2])(?::[0-5][0-9])? *(?:am|pm)|(?:[01][0-9]|2[0-3]):[0-5][0-9])"
_FOLD = r"(?: +(first|second) +occurrence)?"
_TIMES = (
    re.compile(rf"^(?P<day>{_DATE}) +at +(?P<clock>{_CLOCK}){_FOLD}$", re.I),
    re.compile(rf"^(?:at +)?(?P<clock>{_CLOCK}) +(?P<day>{_DATE}){_FOLD}$", re.I),
)
_PART_DAY = re.compile(rf"^(?P<day>{_DATE})$", re.I)
_PART_CLOCK = re.compile(rf"^(?:at +)?(?P<clock>{_CLOCK}){_FOLD}$", re.I)


def recognizes(text):
    return type(text) is str and len(text) <= 2000 and bool(_LANE.match(text) and _REFERENCE.search(text))


def _when(text):
    if not recognizes(text):
        raise ValueError()
    tail = text[_LANE.match(text).end() :]
    match = _AFTER.fullmatch(tail) or _BEFORE.fullmatch(tail)
    if not match:
        raise ValueError()
    return match["when"].strip().rstrip(".!?").strip()


def _parse_when(text):
    value = text.strip().rstrip(".!?").strip()
    if not value:
        return None, None, None
    if fold := re.fullmatch(r"(first|second) +occurrence", value, re.I):
        return None, None, fold[1].lower()
    for pattern in (*_TIMES, _PART_DAY, _PART_CLOCK):
        match = pattern.fullmatch(value)
        if match:
            d = match.groupdict().get("day")
            c = match.groupdict().get("clock")
            # Fold is the final optional unnamed capture for clocks.
            fold = match.groups()[-1] if pattern is not _PART_DAY else None
            return d, c, fold.lower() if fold else None
    raise ValueError()


def _clock(value):
    if value is None:
        return None
    match = re.fullmatch(r"(0?[1-9]|1[0-2])(?::([0-5][0-9]))? *(am|pm)", value, re.I)
    if match:
        return f"{int(match[1]) % 12 + (12 if match[3].lower() == 'pm' else 0):02d}:{int(match[2] or 0):02d}"
    return value


def _day(value, row):
    if value is None:
        return None
    zone = ZoneInfo(row["timezone"])
    local = datetime.fromtimestamp(row["created"], zone).date()
    value = value.lower()
    if value == "today":
        return local.isoformat()
    if value == "tomorrow":
        return (local + timedelta(days=1)).isoformat()
    return datetime.fromisoformat(re.sub(r"^on +", "", value)).date().isoformat()


def _timing(when, row):
    day, clock, fold = _parse_when(when)
    return _day(day, row), _clock(clock), fold


def _partial_timing(when, row):
    try:
        return _timing(when, row)
    except ValueError:
        match = re.fullmatch(rf"(?P<day>{_DATE}) +at +[0-9:]+", when, re.I)
        if match:
            return _day(match["day"], row), None, None
        if re.fullmatch(r"(?:at +)?[0-9:]+", when, re.I):
            return None, None, None
        raise


def question_for(row):
    """Exact focused question derived solely from the owner's unresolved time."""
    try:
        when = _when(row["content"])
        day, clock, fold = _partial_timing(when, row)
    except ValueError:
        raise ProviderError("gmail-followup-form-invalid") from None
    if day is not None and clock is None:
        local = datetime.fromtimestamp(row["created"], ZoneInfo(row["timezone"])).date()
        if day == (local + timedelta(days=1)).isoformat():
            return QUESTION_TIME_TOMORROW
        if day == local.isoformat():
            return "What time today? For example, 3 PM. I won't send an email."
        return f"What time on {day}? For example, 3 PM. I won't send an email."
    if day is None and clock is not None:
        return QUESTION_DAY
    if day is None or clock is None:
        return QUESTION
    view = wall_time(day, clock, row["timezone"], row["created"], fold)
    if view and view["status"] == "ambiguous":
        return QUESTION_FOLD
    return QUESTION_FUTURE


def grant_ready(pilot, owner):
    try:
        if (
            not getattr(pilot, "local_reminders_enabled", False)
            or pilot.owner_offline
            or pilot.connector is None
            or pilot.local_token_store is None
            or "gmail.read" not in pilot.capabilities
            or pilot.store.google_connection_change(owner) is not None
        ):
            return False
        status = pilot.local_token_store.status(owner, timeout=0.05)
        return status.get("connected") is True and GMAIL_READ in status.get("scopes", [])
    except _ERRORS:
        return False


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


def _prior_request(db, owner, event_id, *, current_normal=True):
    row = _row(db, owner, event_id, current_normal=current_normal)
    if row is None or row["prior_message_id"] is None:
        return None
    boundary = min(row["id"] - 1, row["prior_message_id"])
    prior = db.execute(
        "SELECT event_id,id FROM messages WHERE account_id=? AND role='user' AND id<=? ORDER BY id DESC LIMIT 1",
        (owner, boundary),
    ).fetchone()
    if not prior:
        return None
    q = _row(db, owner, prior["event_id"])
    if (
        not q
        or not recognizes(q["content"])
        or q["session_id"] != row["session_id"]
        or q["generation"] >= row["generation"]
        or q["action_id"] is not None
        or (not current_normal and event_serial(db, owner, prior["event_id"]) != current_serial(db, owner))
        or (
            current_normal and event_serial(db, owner, prior["event_id"]) != event_serial(db, owner, event_id)
        )
        or db.execute(
            "SELECT 1 FROM messages WHERE account_id=? AND id>? AND id<=? AND event_id!=?",
            (owner, prior["id"], boundary, prior["event_id"]),
        ).fetchone()
    ):
        return None
    return row, q, prior["event_id"]


def _prior_question(db, owner, event_id):
    found = _prior_request(db, owner, event_id)
    if not found:
        return None
    row, q, question_id = found
    if q["state"] not in {"displayed", "played"}:
        return None
    reply = db.execute(
        "SELECT content,created FROM messages WHERE account_id=? AND event_id=? AND role='assistant'",
        (owner, question_id),
    ).fetchone()
    if (
        not reply
        or reply["content"] != question_for(q)
        or not q["created"] <= reply["created"] <= row["created"]
    ):
        return None
    return found


def answer_candidate(text):
    if type(text) is not str or len(text) > 100:
        return False
    try:
        return _parse_when(text) != (None, None, None)
    except ValueError:
        return bool(
            re.fullmatch(
                r"(?:today|tomorrow|at +[0-9:]+|on +[0-9-]+)(?: +at +[0-9:]+)?[.!?]?", text.strip(), re.I
            )
        )


def answer_lane(db, owner, event_id, *, current_normal=True):
    """Route immediate time-only answers even if question delivery is unconfirmed.

    Only the independent positive question/source proof in resolve can create
    a proposal; a stale or interrupted question cannot fall through to a model.
    """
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
    """Returns exact args and proof, or (None, None) for one safe question."""
    row = _row(db, owner, event_id)
    if row is None or row["created"] > now or row["expires"] <= now:
        raise ProviderError("gmail-followup-source-invalid")
    question_id = None
    if recognizes(row["content"]):
        source, presentation = display.context_for_turn(db, owner, event_id, now)
        when = _when(row["content"])
        try:
            day, clock, fold = _partial_timing(when, row)
        except ValueError:
            raise ProviderError("gmail-followup-form-invalid") from None
    else:
        prior = _prior_question(db, owner, event_id)
        if not prior:
            raise ProviderError("gmail-followup-source-invalid")
        _, question, question_id = prior
        source, presentation = display.context_for_turn(db, owner, question_id, now)
        try:
            previous = _partial_timing(_when(question["content"]), question)
        except ValueError:
            previous = (None, None, None)
        try:
            answer = _timing(row["content"], row)
        except ValueError:
            return None, None
        day, clock = answer[0] or previous[0], answer[1] or previous[1]
        fold = answer[2] or (previous[2] if answer[1] is None else None)
    if day is None or clock is None:
        return None, None
    view = wall_time(day, clock, row["timezone"], now, fold)
    if not view or view["status"] != "ready" or not view["selected"]:
        return None, None
    due = view["selected"]["instant"]
    if datetime.fromisoformat(due).timestamp() <= row["created"]:
        return None, None
    # Import only the exact subject and previously displayed reply address,
    # visibly as literal local reminder text. No email body or external ID.
    text = f'Reply to Gmail message "{source["subject"]}" (reply address: {source["recipient"]}).'
    args = {"at": due, "text": text}
    if len(KIND + encode(args)) > 1000:
        raise ProviderError("gmail-followup-source-invalid")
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
            name == KIND and type(metadata) is dict and resolve(db, owner, event_id, now) == (args, metadata)
        )
    except _ERRORS:
        return False


def duplicate(db, owner, args, metadata, *, exclude=None):
    return bool(
        db.execute(
            "SELECT 1 FROM tasks WHERE account_id=? AND kind='action' AND json_extract(args,'$.name')=? "
            "AND json_extract(args,'$.gmail_reminder_source.source_identity_digest')=? "
            "AND json_extract(args,'$.arguments.at')=? AND json_extract(args,'$.arguments.text')=? "
            "AND (? IS NULL OR id!=?) AND state IN ('proposed','waiting','running','uncertain','verified') LIMIT 1",
            (owner, KIND, metadata["source_identity_digest"], args["at"], args["text"], exclude, exclude),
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
            "This follow-up needs your current displayed Gmail message in normal connected Studio. No reminder was scheduled.",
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
                if direct:
                    return question_for(row), None
                return (
                    "I still need an exact future day and time. Read the Gmail message again and give me both; no reminder was scheduled.",
                    None,
                )
            if duplicate(db, owner, args, metadata):
                return (
                    "That exact Gmail follow-up reminder already has a review or saved result. Check Activity; nothing was duplicated.",
                    None,
                )
    except _ERRORS:
        return (
            "I couldn't verify the exact message you meant. Read it again and tell me when to remind you. Nothing was scheduled.",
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
        gmail_reminder_source=metadata,
    )
    if timings is not None:
        timings.update(
            model_ms=0.0,
            proposal_ms=(time.monotonic() - started) * 1000,
            planning_path="displayed-gmail-followup-reminder",
            tool_state="not-dispatched",
        )
    if not action or route != "LOCAL":
        return "That exact reminder review is no longer available. Nothing was scheduled.", None
    return (
        "Review the exact local reminder, including the message subject and reply address. Nothing has been scheduled or sent.",
        action,
    )
