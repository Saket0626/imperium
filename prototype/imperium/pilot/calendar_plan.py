"""Compile model calendar intent into frozen provider arguments; never execute it."""

from copy import deepcopy
from datetime import date, datetime, time, timedelta, timezone
import hashlib
import json
import math
import re
from time import monotonic
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .contracts import ProviderError
from .policy import leading_mail_addresses, mentioned_addresses, unquoted_instructions


VERSION = 3
CLOCK_FOLLOWUP_VERSION = 4
PREPROPOSAL_REPAIR_VERSION = 5
DATE_FOLLOWUP_VERSION = 6
GUEST_FOLLOWUP_VERSION = 7
_QUESTION_FIELDS = {
    CLOCK_FOLLOWUP_VERSION: "clock_question",
    DATE_FOLLOWUP_VERSION: "date_question",
    GUEST_FOLLOWUP_VERSION: "guest_question",
}
CLOCK_QUESTION = "calendar-clock-question"
CLOCK_QUESTION_REPLY = "What are the final start and end times, including AM or PM or 24-hour time? No new calendar action was queued."
PERIOD_QUESTION = "calendar-period-question"
PERIOD_QUESTION_REPLY = "Did you mean AM or PM for that calendar window? No calendar action was queued."
GUEST_QUESTION = "calendar-guest-question"
GUEST_HANDOFF_VOICE = (
    'Say "text me instead" to answer the guest question in your text thread. '
    "Or repeat the full meeting request and include each guest's email address or specify no guests."
)
_HANDOFF_QUESTION_SECONDS = 900
CALENDAR_HANDOFF_EVENTS = {
    CLOCK_QUESTION: "text_handoff_calendar_clock",
    PERIOD_QUESTION: "text_handoff_calendar_period",
    GUEST_QUESTION: "text_handoff_calendar_guests",
}
CARRIER_TIME_QUESTIONS = {
    CLOCK_QUESTION_REPLY: (
        'Say "text me instead" to give the start and end times in your text thread. '
        "Or repeat the full request with both times and AM or PM."
    ),
    PERIOD_QUESTION_REPLY: (
        'Say "text me instead" to confirm AM or PM in your text thread. '
        "Or repeat the full request with the time and AM or PM."
    ),
}
_HANDOFF_UNAVAILABLE = {
    CLOCK_QUESTION: "calendar-clock-question-unavailable",
    PERIOD_QUESTION: "calendar-period-question-unavailable",
    GUEST_QUESTION: "calendar-guest-question-unavailable",
}
NAME = "calendar.plan"
OPERATIONS = {"calendar.availability", "calendar.list", "calendar.create", "calendar.update"}
WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
MONTHS = (
    "january",
    "february",
    "march",
    "april",
    "may",
    "june",
    "july",
    "august",
    "september",
    "october",
    "november",
    "december",
)
_WEEKDAYS = "|".join(WEEKDAYS)
_MONTHS = "|".join(MONTHS)
_DAY_MENTION = re.compile(
    rf"\b(?:{_WEEKDAYS}|today|tomorrow|yesterday|\d{{4}}-\d{{2}}-\d{{2}}|"
    rf"(?:{_MONTHS})\s+\d|\d{{1,2}}/\d{{1,2}})\b"
)
_REPAIR = re.compile(r"\b(?:actually|make that|correction)\b[\s,:—–-]*", re.IGNORECASE)
_DATE_REPAIR = re.compile(
    rf"(?:(?P<label>{_WEEKDAYS}),?\s+)?"
    rf"(?:(?P<iso>\d{{4}}-\d{{2}}-\d{{2}})|"
    rf"(?P<month>{_MONTHS})\s+(?P<day>\d{{1,2}})(?:st|nd|rd|th)?,?\s+(?P<year>\d{{4}}))\b"
)
_DATE_ANSWER = re.compile(rf"use\s+{_DATE_REPAIR.pattern}[.!]?", re.IGNORECASE)
_DAY_REPAIR = re.compile(rf"(?:(this|next)\s+)?({_WEEKDAYS})(?:\s+(this|next)\s+week)?\b")
_HOURS = {
    word: hour
    for hour, word in enumerate("one two three four five six seven eight nine ten eleven twelve".split(), 1)
}
_CLOCK_SEPARATORS = {"to", "until", "through", "-", "–", "—"}
_CLOCK = re.compile(
    r"(?<![\w:+-])(?:"
    rf"(?:(\d{{1,2}})(?::([0-5]\d))?|({'|'.join(_HOURS)})(?:\s+(fifteen|thirty|forty[- ]five))?)"
    r"\s*([ap])\.?\s*m\b\.?|([01]\d|2[0-3]):([0-5]\d)\b)"
)
_SHARED_PERIOD_START = re.compile(
    rf"\b(?P<lead>from|between)\s+(?P<clock>(?P<hour>\d{{1,2}}|{'|'.join(_HOURS)})"
    r"(?::[0-5]\d)?)\s+(?P<separator>to|until|through|and)\s*$"
)
_CLOCK_CUE = re.compile(
    r"\b(?:at|from|between|until|after|before|morning|afternoon|evening|noon|midnight|later|earlier|hours?|minutes?)\b"
    rf"|\b(?:\d{{1,2}}|{'|'.join(_HOURS)})\s+(?:to|through|and|instead)\b|\d:\d"
)
_EXPLICIT_ZONE = re.compile(r"(?<![\w/])(?:[A-Za-z][A-Za-z_]+(?:/[\w+-]+)+|UTC)(?![\w/])")
_ZONE_CUE = re.compile(
    r"\b(?:(?:[ECMP][DS]T|GMT|BST|CET|IST|JST|AEST)|(?:eastern|central|mountain|pacific)\s+time|time\s*zone)\b",
    re.IGNORECASE,
)
_OFFSET = re.compile(r"(?<!\d)[+-]\d{2}:[0-5]\d\b")
_BARE_CLOCK = rf"(?:\d{{1,2}}(?::[0-5]\d)?|(?:{'|'.join(_HOURS)})(?:\s+(?:fifteen|thirty|forty[- ]five))?)"
_ANSWER_CLOCK = rf"{_BARE_CLOCK}(?:\s*[ap]\.?\s*m\.?)?"
_CLOCK_ANSWER = re.compile(
    rf"(?:from\s+|between\s+)?{_ANSWER_CLOCK}\s+(?:to|until|through|and|[-–—])\s+"
    rf"{_ANSWER_CLOCK}(?:[,]?\s+please)?[.!]?",
    re.IGNORECASE,
)
_CLOCK_FRAGMENT = re.compile(
    rf"(?:from|between|at)\s+(?:(?:{_BARE_CLOCK}|to|and)\s+[a-z]{{1,16}}\s+)?{_ANSWER_CLOCK}[.!]?",
    re.IGNORECASE,
)
_OWNER_PERIOD = r"(?:[ap]\.?\s*m\.?|in the (?:morning|afternoon|evening))"
_OWNER_CLOCK = rf"(?:{_BARE_CLOCK}(?:\s*{_OWNER_PERIOD}(?!\w)|(?![\w:]))|noon\b|midnight\b)"
_OWNER_RANGE = re.compile(
    rf"\b(?:(?P<lead>at|from|between)\s+)?(?P<start>{_OWNER_CLOCK})\s*"
    rf"(?:\b(?:to|until|through|and)\b|[-–—])\s*(?P<end>{_OWNER_CLOCK})",
    re.IGNORECASE,
)
_OWNER_POINT = re.compile(rf"\bat\s+(?P<clock>{_OWNER_CLOCK})", re.IGNORECASE)
_OWNER_PERIOD_SUFFIX = re.compile(rf"({_OWNER_PERIOD})$", re.IGNORECASE)
_CLOCK_CONFIRMATION = re.compile(
    rf"(?:(?:was that|did you say)\s+{_OWNER_CLOCK}|what time (?:was that|did i ask for))[?.]?",
    re.IGNORECASE,
)
_PRIMARY_CHECK = re.compile(
    r"^(?:(?:can|could|would) you\s+)?(?:please\s+)?check (?:my |the )?primary calendar\b"
)
_POLITE_REQUEST = r"(?:(?:can|could|would) you\s+)?(?:please\s+)?"
_AVAILABILITY_REQUEST = (
    rf"(?:{_POLITE_REQUEST}check\s+(?:(?:my |the )?(?:primary )?calendar|"
    r"(?:when|if|whether)\s+i(?:\s+am|['’]m)\s+free)|(?:when\s+)?am\s+i\s+free)\s+(?:on\s+)?"
)
_RELATIVE_DAY = rf"(?:today|tomorrow|yesterday|this (?:{_WEEKDAYS})|(?:{_WEEKDAYS}) (?:this|next) week)"
_DIRECT_RANGE = rf"(?:from|between)\s+{_ANSWER_CLOCK}\s+(?:to|until|through|and|[-–—])\s+{_ANSWER_CLOCK}"
_DIRECT_ZONE = rf"(?:\s+(?:in\s+)?(?P<zone>{_EXPLICIT_ZONE.pattern}))?"
_RANGE_OPEN = r"(?:(?P<between>between)|from)\s+"
_RANGE_JOIN = r"\s+(?(between)and|(?:to|until|through|[-–—]))\s+"
_DIRECT_AVAILABILITY = re.compile(
    rf"{_AVAILABILITY_REQUEST}(?P<reference>{_RELATIVE_DAY})"
    rf"(?:\s+{_RANGE_OPEN}(?P<start>{_OWNER_CLOCK}){_RANGE_JOIN}(?P<end>{_OWNER_CLOCK}))?"
    rf"{_DIRECT_ZONE}[.!?]?",
    re.IGNORECASE,
)
# Retain proof for previously delivered date questions with the older wording.
_LEGACY_RELATIVE_AVAILABILITY = re.compile(
    rf"{_POLITE_REQUEST}check (?:my |the )?(?:primary )?calendar\s+(?:on\s+)?{_RELATIVE_DAY}"
    rf"(?:\s+{_DIRECT_RANGE})?{_DIRECT_ZONE}[.!?]?",
    re.IGNORECASE,
)
_ABSOLUTE_WINDOW = (
    rf"{_DATE_REPAIR.pattern}"
    rf"\s+(?:from|between)\s+(?P<start>{_OWNER_CLOCK})\s+(?:to|until|through|and|[-–—])\s+"
    rf"(?P<end>{_OWNER_CLOCK}){_DIRECT_ZONE}"
)
_ABSOLUTE_AVAILABILITY = re.compile(
    rf"{_POLITE_REQUEST}check (?:my |the )?(?:primary )?calendar\s+(?:on\s+)?{_ABSOLUTE_WINDOW}[.!?]?",
    re.IGNORECASE,
)
_ABSOLUTE_BOOKING = re.compile(
    rf"{_POLITE_REQUEST}(?:schedule|book)\s+(?P<title>[\w][\w -]{{0,79}}?)\s+(?:for|on)\s+"
    rf"{_ABSOLUTE_WINDOW}(?:,\s+no (?:invitees|attendees|notifications))?[.!?]?",
    re.IGNORECASE,
)
_DATE_CHANGE_START = r"(?:(?:on|move (?:it|that) to|change (?:it|that) to)\s+)?"
_DATE_CHANGE_END = r"(?:(?:[,;]\s*|\s+)(?:at (?:the )?same time|same time|keep (?:the )?time))?[.!?]?"
_ABSOLUTE_DATE_CHANGE = re.compile(
    rf"{_DATE_CHANGE_START}{_DATE_REPAIR.pattern}{_DATE_CHANGE_END}", re.IGNORECASE
)
_ANCHORED_WEEKDAY_CHANGE = re.compile(
    rf"{_DATE_CHANGE_START}(?P<weekday>{_WEEKDAYS})\s+(?:of|in)\s+that\s+(?:same\s+)?week{_DATE_CHANGE_END}",
    re.IGNORECASE,
)
_DIRECT_BOOKING = re.compile(
    rf"{_POLITE_REQUEST}(?:schedule|book)\s+(?P<title>[\w][\w -]{{0,79}}?)\s+(?:for\s+)?{_RELATIVE_DAY}"
    rf"\s+{_DIRECT_RANGE}{_DIRECT_ZONE}(?:,\s+no (?:invitees|attendees|notifications))?[.!?]?",
    re.IGNORECASE,
)
_PERIOD_ANSWER = re.compile(r"([ap])\.?\s*m\.?(?:\s*,?\s*please)?[.!]?", re.IGNORECASE)
_DAYPART_ANSWER = re.compile(r"in the (morning|afternoon|evening)(?:\s*,?\s*please)?[.!]?", re.IGNORECASE)
_PERIOD_DAY = rf"(?P<day>{_RELATIVE_DAY}|\d{{4}}-\d{{2}}-\d{{2}})"
_PERIOD_RANGE = (
    rf"(?:from|between)\s+(?P<start>{_BARE_CLOCK})\s+(?:to|until|through|and|[-–—])\s+"
    rf"(?P<end>{_BARE_CLOCK})"
)
_PERIOD_POINT = (
    rf"at\s+(?P<point>{_BARE_CLOCK})\s+for\s+(?P<count>[1-9]\d{{0,2}}|a|an|one)\s+"
    r"(?P<unit>minutes?|hours?)"
)
_PERIOD_CHECK = re.compile(
    rf"{_AVAILABILITY_REQUEST}{_PERIOD_DAY}\s+{_RANGE_OPEN}(?P<start>{_BARE_CLOCK})"
    rf"{_RANGE_JOIN}(?P<end>{_BARE_CLOCK}){_DIRECT_ZONE}[.!?]?",
    re.IGNORECASE,
)
_LEGACY_PERIOD_CHECK = re.compile(
    rf"{_POLITE_REQUEST}check (?:my |the )?(?:primary )?calendar\s+(?:on\s+)?{_PERIOD_DAY}"
    rf"\s+{_PERIOD_RANGE}{_DIRECT_ZONE}[.!?]?",
    re.IGNORECASE,
)
_PERIOD_BOOK = re.compile(
    rf"{_POLITE_REQUEST}(?:schedule|book)\s+(?P<title>[\w][\w -]{{0,79}}?)\s+(?:(?:for|on)\s+)?{_PERIOD_DAY}"
    rf"\s+(?:{_PERIOD_RANGE}|{_PERIOD_POINT}){_DIRECT_ZONE}[.!?]?",
    re.IGNORECASE,
)
_OTHER_SCHEDULE = re.compile(
    r"\b(?:reminders?|messages?|emails?|texts?|alarms?|posts?|payments?|calls?|and then|instead|or|maybe)\b",
    re.IGNORECASE,
)
_CREATE_REQUEST = re.compile(
    r"^(?:\s|hey vance[,!]?\s+|new request:\s*)*(?:(?:please|can you|could you|would you|can we|could we|"
    r"i need you to|i'd like you to|i would like you to|let's|por favor|puedes|podrías)\s+){0,2}"
    r"(?:schedule|book|add|create|prepare|propose|arrange|set up|make|put|block|"
    r"agenda|agéndame|agendar|programa|programar|añade|añadir|crea|crear)\s+"
    r"(?!(?:is|was|looks|shows|says)\b)",
    re.IGNORECASE,
)
_CREATE_FOLLOWUP = re.compile(
    r"^(?:for\s+(?:(?:the|my|our|a)\s+)?(?P<first>[^,\n]+?)(?:,\s*|\s+)(?:use|go with)\b|"
    r"use\s+.+?\bfor\s+(?:(?:the|my|our|a)\s+)?(?P<last>[^.!?\n]+))",
    re.IGNORECASE,
)
_INVITE_CLAUSE = re.compile(
    r"(?:^\s*(?:(?:please|also|then)\s+)*|,\s*|\s+and\s+)"
    r"(?:invite(?:\s+only)?\s+|add\s+(?:these\s+)?(?:invitees|attendees|guests)\s*[: ]\s*|"
    r"(?:invitees|attendees|guests)\s*:\s*)",
    re.IGNORECASE,
)
_MEETING_WITH = re.compile(
    r"\b(?:meeting|appointment|event|call|session|rehearsal|sync|review)\s+with\s+"
    r"(?!(?:no\b|(?:an?\s+)?(?:agenda|description|reminder|title)\b))",
    re.IGNORECASE,
)
_INVITE_DATA = re.compile(
    r"\b(?:summary|title|description|location|notes)\s*(?:exactly\b|is\b|:)", re.IGNORECASE
)
_NO_INVITES = re.compile(
    r"\b(?:no|without)\s+(?:invitees|attendees|guests)\b|\b(?:do not|don['’]t|never)\s+invite\b",
    re.IGNORECASE,
)
_INVITE_TAIL = re.compile(
    r"\s*(?:[,.!]\s*)?(?:(?:and\s+)?(?:please|send (?:all |no )?(?:attendee )?updates|"
    r"(?:don't|do not) send (?:attendee )?updates)[.!]?\s*)?$",
    re.IGNORECASE,
)
_WITH_TIME = re.compile(
    rf"^\s+(?:(?:for|on|at|from|between|tomorrow|today|this|next|{_WEEKDAYS})\b|\d{{4}}-\d{{2}}-\d{{2}})",
    re.IGNORECASE,
)
_GUEST_ANSWER_PREFIX = re.compile(
    r"^(?:please\s+)?(?:invite(?:\s+only)?\s+|use\s+|guests\s*:\s*)", re.IGNORECASE
)
_GUEST_ANSWER_TAIL = re.compile(r"\s*(?:,?\s+please)?[.!]?", re.IGNORECASE)


def _guest_answer(text):
    text = text.strip()
    if re.fullmatch(r"no (?:guests|invitees|attendees)(?:,? please)?[.!]?", text, re.IGNORECASE):
        return []
    addresses, tail = leading_mail_addresses(_GUEST_ANSWER_PREFIX.sub("", text, count=1))
    return (
        addresses
        if addresses and len(set(addresses)) == len(addresses) and _GUEST_ANSWER_TAIL.fullmatch(tail)
        else None
    )


def is_guest_answer(text):
    return _guest_answer(text) is not None


class GuestListQuestion(ProviderError):
    def __init__(self, plan, compiled, source_text):
        super().__init__("calendar-invitees-unverified")
        self.source_digest = hashlib.sha256(source_text.encode()).hexdigest()
        self.fields = {key: value for key, value in plan.items() if key != "attendees"}
        day, end = (datetime.fromisoformat(compiled[key]).date().isoformat() for key in ("start", "end"))
        self.fields["day"] = {"kind": "date", "value": day}
        if "end_day" in self.fields or day != end:
            self.fields["end_day"] = {"kind": "date", "value": end}


def check_create_invitees(text, arguments):
    """Guests must come from an owner invitation field, outside event content."""
    invitees = arguments.get("attendees", [])
    addresses = []
    prohibited = False
    for sentence in re.split(r"(?<=[.!?。？！])\s+|\n", unquoted_instructions(text)):
        instructions = _INVITE_DATA.split(sentence, maxsplit=1)[0]
        for part in instructions.split(";"):
            no_guests = _NO_INVITES.search(part)
            prohibited |= no_guests is not None
            direct = _INVITE_CLAUSE.search(part)
            meeting = _MEETING_WITH.search(part) if not no_guests else None
            if direct and meeting:
                raise ProviderError("calendar-invitees-unverified")
            field = direct or meeting
            if field is None:
                continue
            named, tail = leading_mail_addresses(part[field.end() :])
            timed = (
                meeting
                and _WITH_TIME.match(tail)
                and not mentioned_addresses(tail)
                and not re.search(r"\b(?:or|if|unless|except)\b", tail, re.IGNORECASE)
            )
            if not named or not (_INVITE_TAIL.fullmatch(tail) or timed):
                raise ProviderError("calendar-invitees-unverified")
            addresses.extend(named)
    if (
        (prohibited and (addresses or invitees))
        or type(invitees) is not list
        or not all(isinstance(address, str) for address in invitees)
        or set(addresses) != set(invitees)
        or len(invitees) != len(set(invitees))
    ):
        raise ProviderError("calendar-invitees-unverified")


def invitees_current(db, account_id, action_id, action, *, checked=()):
    """Recheck older linked creates as well as newly compiled proposals."""
    if action.get("name") != "calendar.create":
        return True
    if action_id in checked or len(checked) >= 8:
        return False
    source = db.execute(
        "SELECT l.event_id,m.content,v.revision_id FROM owner_action_links l "
        "LEFT JOIN messages m ON m.account_id=l.account_id AND m.event_id=l.event_id AND m.role='user' "
        "LEFT JOIN revision_turns v ON v.account_id=l.account_id AND v.event_id=l.event_id "
        "WHERE l.account_id=? AND l.action_id=?",
        (account_id, action_id),
    ).fetchall()
    if not source:
        return True  # Scheduled or explicitly seeded work has its own authority path.
    if len(source) != 1 or source[0]["content"] is None:
        return False
    from .privacy import blocked

    if blocked(db, account_id, source[0]["event_id"]):
        return False
    metadata = action.get("calendar_plan", {})
    if metadata.get("version") == GUEST_FOLLOWUP_VERSION:
        account = db.execute("SELECT timezone FROM accounts WHERE id=?", (account_id,)).fetchone()
        try:
            followup = _guest_followup(db, account_id, source[0]["event_id"], account[0]) if account else None
        except ProviderError:
            return False
        return bool(
            followup
            and followup[1] == metadata.get("guest_question")
            and followup[0]["attendees"] == action["arguments"].get("attendees")
        )
    if revision_id := source[0]["revision_id"]:
        prior = db.execute(
            "SELECT t.id,t.args FROM action_revisions r JOIN tasks t ON t.id=r.target_id "
            "AND t.account_id=r.account_id AND t.epoch=r.epoch WHERE r.account_id=? AND r.id=? "
            "AND r.replacement_id=?",
            (account_id, revision_id, action_id),
        ).fetchone()
        guests = action["arguments"].get("attendees", [])
        if not guests:
            return True
        if prior is None or blocked(db, account_id, prior["id"]):
            return False
        previous = json.loads(prior["args"])
        if previous["arguments"].get("attendees", []) == guests:
            return invitees_current(db, account_id, prior["id"], previous, checked=(*checked, action_id))
        return True  # The correction compiler checks an explicit attendee edit before publication.
    try:
        check_create_invitees(source[0]["content"], action["arguments"])
    except ProviderError:
        return False
    return True


def _create_requested(text, summary):
    # A validated date can still belong to a different activity. For a new
    # write, accept a current request or a follow-up that names its event.
    from .reply_guard import _normalized_text

    text = _normalized_text(text)
    unquoted = re.sub(r'"(?:[^"\\]|\\.)*"', " <quoted> ", text)
    if any(_CREATE_REQUEST.match(part) for part in re.split(r"(?<=[.!?。？！])\s+|\n+", unquoted)):
        return True
    link = _CREATE_FOLLOWUP.match(text)
    if link is None or type(summary) is not str:
        return False
    subject = link["first"] or link["last"]
    words = re.findall(r"[^\W_]+", subject.casefold())
    title = re.findall(r"[^\W_]+", summary.casefold())
    return bool(words) and title == words


def _clock_response(text):
    text = text.strip()
    return _CLOCK_ANSWER.fullmatch(text) or _CLOCK_FRAGMENT.fullmatch(text)


def _can_answer_clock(text):
    text = text.strip()
    return bool(_clock_response(text) or _PERIOD_ANSWER.fullmatch(text) or _DAYPART_ANSWER.fullmatch(text))


def is_clock_confirmation(text):
    return _CLOCK_CONFIRMATION.fullmatch(text.strip()) is not None


def is_date_only_change(text):
    return bool(
        _ABSOLUTE_DATE_CHANGE.fullmatch(text.strip()) or _ANCHORED_WEEKDAY_CHANGE.fullmatch(text.strip())
    )


def clarification(error, *, preferences=None, channel="sms"):
    if isinstance(error, ClockAnswerBeforeDelivery):
        return "Your reply arrived before I could confirm delivery of the Calendar question. Please send your answer again."
    if error.code == "calendar-create-request-unverified":
        return "I left your calendar alone."
    if error.code == "calendar-invitees-unverified":
        from .profiles import render_event

        return render_event("calendar_invitees_unverified", preferences=preferences, channel=channel)
    if error.code == "calendar-guest-question-unavailable":
        return "I couldn't match that guest list to a current meeting. Please send the meeting details and guest list together."
    if error.code == "calendar-clock-period-unverified":
        return "Please give the full calendar window with AM or PM. No new calendar action was queued."
    if error.code == "calendar-period-question-unavailable":
        return (
            "Please give the day and full time for the calendar request. No new calendar action was queued."
        )
    if error.code == "calendar-clock-source-mismatch":
        return "I couldn't match the proposed time to your request. No new calendar action was queued."
    if error.code == "calendar-text-date-conflict":
        return "Which exact calendar date should I use? The message and its arrival fall on different dates."
    if error.code == "calendar-absolute-date-invalid":
        return "Which exact calendar date should I use? The date or weekday in your request doesn't match."
    if error.code == "calendar-repair-duration-changed":
        return "The clock change affects the duration. Which exact start and end times should I use?"
    if error.code == "calendar-repair-week-boundary-unverified":
        return "Which exact calendar date do you mean for that week?"
    if error.code == "calendar-plan-timezone-changed":
        return "Your default timezone changed while that request was waiting. Which timezone should I use? No new calendar action was queued."
    if error.code == "calendar-wall-time-needs-clarification":
        return "That local time is repeated or unavailable because of a clock change. Please specify another time or the UTC offset. No new calendar action was queued."
    if error.code == "calendar-inline-repair-date":
        return "Which exact date should I use for the correction? No new calendar action was queued."
    if error.code == "calendar-inline-repair-time":
        return CLOCK_QUESTION_REPLY
    if error.code == "calendar-clock-question-unavailable":
        return "Please give the day and full time range for the calendar check. No new calendar action was queued."
    if error.code == "calendar-date-answer-needs-window":
        return "Please send the exact date and the start and end times together. No new calendar action was queued."
    if error.code == "calendar-inline-repair-zone":
        return "Which time zone should I use for the corrected window? No new calendar action was queued."
    if error.code in {"calendar-plan-source-unavailable", "calendar-plan-needs-fresh-review"}:
        return "That calendar request is no longer current. Please make a fresh request. No new calendar action was queued."
    return "I couldn't resolve an exact calendar window. Please specify the date, start/end times and timezone. No new calendar action was queued."


def acknowledge_unlinked_create(pilot, account, task, text, *, channel, current, cancellation=None):
    """Give the latest utterance a reply-only pass after the host has held a create."""
    from .profiles import effective_profile
    from .reply_guard import present
    from .store import utc

    reasoner = pilot.reasoner
    ready = getattr(reasoner, "acknowledgment_ready", None)
    if not callable(ready) or not ready() or not current():
        return None
    if not pilot.store.reserve_reasoning(account["id"], task["id"], pilot.daily_model_calls):
        return None
    if not current():
        return None
    started = monotonic()
    try:
        plan, usage = reasoner.acknowledge(
            text=text,
            now=utc(pilot.store.clock()),
            timezone=account["timezone"],
            wording_profile=effective_profile(account["preferences"], channel),
            channel=channel,
            cancellation=cancellation,
        )
        pilot.store.record_usage(
            task,
            "reasoning-tokens",
            units=usage.get("total_tokens"),
            unit="token",
            latency_ms=(monotonic() - started) * 1000,
            outcome="completed",
        )
        if plan.get("action") is not None or not current():
            return None
        result = present(plan["reply"], account["preferences"], channel=channel, user_text=text)
        return result if result.reason is None else None
    except ProviderError:
        return None


DAY_SCHEMA = {
    "anyOf": [
        {
            "type": "object",
            "properties": {"kind": {"type": "string", "enum": ["today", "tomorrow", "yesterday"]}},
            "required": ["kind"],
            "additionalProperties": False,
        },
        {
            "type": "object",
            "properties": {
                "kind": {"const": "date"},
                "value": {"type": "string", "pattern": "^[0-9]{4}-[0-9]{2}-[0-9]{2}$"},
            },
            "required": ["kind", "value"],
            "additionalProperties": False,
        },
        {
            "type": "object",
            "properties": {
                "kind": {"const": "offset"},
                "days": {"type": "integer", "minimum": -31, "maximum": 366},
            },
            "required": ["kind", "days"],
            "additionalProperties": False,
        },
        {
            "type": "object",
            "properties": {
                "kind": {"const": "weekday"},
                "weekday": {"type": "string", "enum": list(WEEKDAYS)},
                "week": {"type": "string", "enum": ["this", "next"]},
            },
            "required": ["kind", "weekday", "week"],
            "additionalProperties": False,
        },
    ]
}
PROPERTIES: dict[str, dict[str, Any]] = {
    "operation": {"type": "string"},
    "day": DAY_SCHEMA,
    "start_time": {"type": "string", "description": "Resolved 24-hour HH:MM; ask about unclear AM/PM."},
    "end_time": {"type": "string", "description": "Resolved 24-hour HH:MM."},
    "end_day": DAY_SCHEMA,
    "timezone": {"type": "string", "description": "IANA zone only if explicitly specified; otherwise omit."},
    "start_offset": {
        "type": "string",
        "description": "Explicit UTC offset for repeated DST time, e.g. -05:00.",
    },
    "end_offset": {"type": "string"},
    "calendar_id": {
        "type": "string",
        "description": "One calendar ID; defaults to primary. For availability use this or calendar_ids, not conflicting values.",
    },
    "calendar_ids": {"type": "array", "items": {"type": "string"}},
    "summary": {"type": "string"},
    "description": {"type": "string"},
    "attendees": {"type": "array", "items": {"type": "string"}},
    "send_updates": {"type": "string", "enum": ["none", "all"]},
    "event_id": {"type": "string"},
    "etag": {"type": "string"},
}
TEMPORAL_FIELDS = {
    "operation",
    "day",
    "start_time",
    "end_time",
    "end_day",
    "timezone",
    "start_offset",
    "end_offset",
}
OPERATION_FIELDS = {
    "calendar.availability": {"calendar_id", "calendar_ids"},
    "calendar.list": {"calendar_id"},
    "calendar.create": {"summary", "description", "attendees", "send_updates", "calendar_id"},
    "calendar.update": {
        "summary",
        "description",
        "attendees",
        "send_updates",
        "calendar_id",
        "event_id",
        "etag",
    },
}


def _operation_schema(operation, capability):
    fields = TEMPORAL_FIELDS | OPERATION_FIELDS[operation]
    properties = {key: deepcopy(value) for key, value in PROPERTIES.items() if key in fields}
    properties["operation"] = {"type": "string", "const": operation, "description": capability["description"]}
    required = ["operation", "day", "start_time", "end_time"]
    required += [
        key for key in capability["parameters"].get("required", []) if key in OPERATION_FIELDS[operation]
    ]
    return {
        "type": "object",
        "properties": properties,
        "required": required,
        "additionalProperties": False,
    }


def _catalog_schema(parameters):
    """Share repeated day definitions in prompt text; wire grammar stays expanded."""
    catalog = deepcopy(parameters)
    for branch in catalog["anyOf"]:
        for key in ("day", "end_day"):
            branch["properties"][key] = {"$ref": "#/$defs/calendar_day"}
    catalog["$defs"] = {"calendar_day": deepcopy(DAY_SCHEMA)}
    return catalog


def model_capabilities(capabilities):
    operations = sorted(
        name for name in OPERATIONS & capabilities.keys() if _supports_window(name, capabilities)
    )
    result = {k: v for k, v in capabilities.items() if k not in operations}
    if operations:
        parameters = {"anyOf": [_operation_schema(name, capabilities[name]) for name in operations]}
        result[NAME] = {
            "description": (
                "Propose calendar work for host compilation, never execution. Use day references instead of "
                "calculating dates or UTC offsets. today/tomorrow/yesterday/offset bind to the accepted owner "
                "request time. For weekday choose explicit this/next calendar week (Monday-based); clarify "
                "if uncertain. Omit irrelevant fields. Host computes exact dates and obtains needed approval."
                " For create include summary; update also needs the journal's exact event_id, etag and attendees. "
                "Never invent contact addresses or event identifiers."
            ),
            "mutation": True,
            "parameters": parameters,
            "catalog_parameters": _catalog_schema(parameters),
        }
    return result


def _supports_window(name, capabilities):
    keys = (
        {"time_min", "time_max"} if name in {"calendar.availability", "calendar.list"} else {"start", "end"}
    )
    return keys <= capabilities.get(name, {}).get("parameters", {}).get("properties", {}).keys()


def _day(value, anchor):
    if type(value) is not dict or type(value.get("kind")) is not str:
        raise ValueError()
    kind = value["kind"]
    if kind in {"today", "tomorrow", "yesterday"} and set(value) == {"kind"}:
        return anchor + timedelta(days={"today": 0, "tomorrow": 1, "yesterday": -1}[kind])
    if (
        kind == "offset"
        and set(value) == {"kind", "days"}
        and type(value["days"]) is int
        and -31 <= value["days"] <= 366
    ):
        return anchor + timedelta(days=value["days"])
    if (
        kind == "date"
        and set(value) == {"kind", "value"}
        and type(value["value"]) is str
        and re.fullmatch(r"\d{4}-\d{2}-\d{2}", value["value"])
    ):
        return date.fromisoformat(value["value"])
    if (
        kind == "weekday"
        and set(value) == {"kind", "weekday", "week"}
        and value["weekday"] in WEEKDAYS
        and value["week"] in {"this", "next"}
    ):
        return (
            anchor
            - timedelta(days=anchor.weekday())
            + timedelta(days=WEEKDAYS.index(value["weekday"]) + (7 if value["week"] == "next" else 0))
        )
    raise ValueError()


def _agreed_day(reference, local_day, provider_day):
    chosen = _day(reference, local_day)
    if provider_day is not None and provider_day != local_day and _day(reference, provider_day) != chosen:
        raise ProviderError("calendar-text-date-conflict")
    return chosen


def _provider_day(timestamp, zone):
    return datetime.fromtimestamp(timestamp, zone).date() if timestamp is not None else None


def _instant(day, clock, zone, offset):
    if type(clock) is not str or not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", clock):
        raise ValueError()
    if offset is not None and (type(offset) is not str or not re.fullmatch(r"[+-]\d{2}:[0-5]\d", offset)):
        raise ValueError()
    wall = datetime.combine(day, time.fromisoformat(clock))
    candidates = {}
    for fold in (0, 1):
        candidate = wall.replace(tzinfo=zone, fold=fold)
        if candidate.astimezone(timezone.utc).astimezone(zone).replace(tzinfo=None) != wall:
            continue  # Nonexistent spring-forward wall time.
        formatted = candidate.isoformat()[-6:]
        if offset is None or formatted == offset:
            candidates[candidate.timestamp()] = candidate
    if len(candidates) != 1:
        raise ProviderError("calendar-wall-time-needs-clarification")
    return next(iter(candidates.values()))


def digest(name, arguments):
    return hashlib.sha256(
        json.dumps(
            [name, arguments], sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":")
        ).encode()
    ).hexdigest()


def _source_reference(text, plan):
    # This is a calendar argument cross-check, never an action/conversation router.
    # Quoted data and composed payloads cannot redefine the requested day.
    masked = re.sub(
        r'\b(?:summary|description)\s+(?:exactly|is|:)\s*"(?:[^"\\]|\\.)*"',
        " ",
        text,
        flags=re.IGNORECASE,
    )
    masked = re.sub(r'"(?:[^"\\]|\\.)*"', " ", masked).casefold()
    masked = re.sub(r"[\w.+%-]+@[\w.-]+\.[a-z]{2,}", " ", masked)
    # Only owner-delimited text is masked. Model-selected event fields must not
    # decide which parts of the owner's request count as instructions.
    # This deliberately narrow cross-check does not resolve negation, competing
    # absolute dates or unquoted literal payloads; leave those to interpretation
    # and exact review rather than silently replacing the selected day.
    day_words = r"\b(?:today|tomorrow|yesterday|hoy|" + "|".join(WEEKDAYS) + r")\b"
    if any(
        re.search(day_words, clause)
        and re.search(r"\b(?:not|never|instead|except|rather|don't|do\s+not|cannot|can't)\b", clause)
        for clause in re.split(r"[.!?;\n]", masked)
    ):
        return None
    if re.search(
        r"\b(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|"
        r"aug(?:ust)?|sep(?:tember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\s+\d"
        r"|\b\d{4}-\d{2}-\d{2}\b|\b\d{1,2}/\d{1,2}\b",
        masked,
    ):
        return None
    if any(
        re.search(day_words, match[1])
        for match in re.finditer(r"\b(?:summary|description)\s+(?:exactly|is|:)\s*([^.!?;\n]*)", masked)
    ):
        return None
    references = []
    for match in re.finditer(r"\b(today|tomorrow|yesterday)\b", masked):
        references.append({"kind": match[1]})
    if re.search(r"\bhoy\s+(?:de|a|entre)(?:\s+las)?\s+\d", masked):
        references.append({"kind": "today"})
    weekdays = "|".join(WEEKDAYS)
    for match in re.finditer(r"\bthis\s+(" + weekdays + r")\b", masked):
        references.append({"kind": "weekday", "weekday": match[1], "week": "this"})
    for match in re.finditer(r"\b(" + weekdays + r")\s+(this|next)\s+week\b", masked):
        references.append({"kind": "weekday", "weekday": match[1], "week": match[2]})
    unique = {json.dumps(ref, sort_keys=True): ref for ref in references}
    return next(iter(unique.values())) if len(unique) == 1 else None


def _repair_clocks(text):
    matches = list(_CLOCK.finditer(text))
    if len(matches) == 1:
        # One trailing meridiem can qualify a range inside the same named
        # hour. A missing meridiem on a different hour still needs review.
        end = matches[0]
        start = _SHARED_PERIOD_START.search(text[: end.start()])
        if start and end[5]:
            first_hour = _HOURS.get(start["hour"], start["hour"])
            last_hour = _HOURS.get(end[3], end[1])
            expected_separator = "and" if start["lead"] == "between" else None
            if int(first_hour) == int(last_hour) and (
                start["separator"] == expected_separator
                if expected_separator
                else start["separator"] in _CLOCK_SEPARATORS
            ):
                index = start.end("clock")
                text = text[:index] + " " + end[5] + "m" + text[index:]
                matches = list(_CLOCK.finditer(text))
    if len(matches) != 2:
        raise ProviderError("calendar-inline-repair-time")
    separator = text[matches[0].end() : matches[1].start()].strip()
    if separator not in _CLOCK_SEPARATORS and not (
        separator == "and" and re.search(r"\bbetween\s*$", text[: matches[0].start()])
    ):
        raise ProviderError("calendar-inline-repair-time")
    clocks = []
    for match in matches:
        clock, minutes, spoken_hour, spoken_minute, period, hour_24, minutes_24 = match.groups()
        if period is not None:
            hour = _HOURS[spoken_hour] if spoken_hour else int(clock)
            if not 1 <= hour <= 12:
                raise ProviderError("calendar-inline-repair-time")
            if spoken_minute:
                minutes = {"fifteen": "15", "thirty": "30"}.get(spoken_minute, "45")
            clocks.append(f"{hour % 12 + (12 if period == 'p' else 0):02d}:{minutes or '00'}")
        else:
            clocks.append(f"{int(hour_24):02d}:{minutes_24}")
    if all(m[5] is None for m in matches) and not (
        any(clock[:2] == "00" or clock[:2] >= "13" for clock in clocks) or re.search(r"\b24[- ]hour\b", text)
    ):
        raise ProviderError("calendar-inline-repair-time")
    if clocks[0] >= clocks[1] or re.search(r"\b(?:or|not|maybe|around|about|later|earlier)\b", text):
        raise ProviderError("calendar-inline-repair-time")
    return clocks


def _owner_clock(text):
    value = text.casefold()
    if value in {"noon", "midnight"}:
        return (12 if value == "noon" else 0), 0, None, True
    suffix = _OWNER_PERIOD_SUFFIX.search(value)
    if suffix:
        value = value[: suffix.start()].strip()
    hour, _, minute = value.partition(":")
    if not hour.isdigit():
        hour, _, spoken = value.partition(" ")
        hour = _HOURS[hour]
        minute = {"fifteen": "15", "thirty": "30", "forty-five": "45", "forty five": "45"}.get(spoken, "0")
        military = False
    else:
        military = int(hour) == 0 or int(hour) >= 13 or bool(minute and hour.startswith("0"))
        hour = int(hour)
    if not suffix:
        return hour, int(minute or 0), None, military
    if not 1 <= hour <= 12:
        raise ProviderError("calendar-clock-source-mismatch")
    period = suffix[1].startswith("p") or suffix[1] in {"in the afternoon", "in the evening"}
    return hour, int(minute or 0), period, False


def _clock_value(clock, shared=None, *, use_24_hour=False):
    hour, minute, period, military = clock
    if military or use_24_hour:
        return f"{hour:02}:{minute:02}"
    half = shared if period is None else period
    if half is None:
        raise ProviderError("calendar-clock-period-unverified")
    return f"{hour % 12 + 12 * half:02}:{minute:02}"


def _owner_clock_range(first, last):
    start, end = map(_owner_clock, (first, last))
    # One explicit period can cover a forward range within that half-day.
    forward = (start[0] % 12, start[1]) < (end[0] % 12, end[1])
    use_24_hour = all(
        ":" in token and not _OWNER_PERIOD_SUFFIX.search(token) for token in (first, last)
    ) and (start[3] or end[3])
    return (
        _clock_value(start, end[2] if forward else None, use_24_hour=use_24_hour),
        _clock_value(end, start[2] if forward else None, use_24_hour=use_24_hour),
    )


def _check_owner_clocks(text, plan):
    """Cross-check a single recognizable clock clause against a fresh model plan."""
    text = re.sub(r'"(?:[^"\\]|\\.)*"|“[^”]*”|‘[^’]*’', " ", text)
    text = re.sub(r"\b(?:summary|description)\s+(?:exactly|is|:)\s*[^.!?;\n]*", " ", text, flags=re.I)
    ranges = [
        match
        for match in _OWNER_RANGE.finditer(text)
        if match["lead"]
        or any(
            ":" in token or _OWNER_PERIOD_SUFFIX.search(token) or token.casefold() in {"noon", "midnight"}
            for token in (match["start"], match["end"])
        )
    ]
    points = [
        match
        for match in _OWNER_POINT.finditer(text)
        if not any(window.start() <= match.start() < window.end() for window in ranges)
    ]
    if len(ranges) + len(points) != 1:
        return
    expected = [plan.get("start_time")]
    if ranges:
        actual = list(_owner_clock_range(ranges[0]["start"], ranges[0]["end"]))
        expected.append(plan.get("end_time"))
    else:
        actual = [_clock_value(_owner_clock(points[0]["clock"]))]
    if actual != expected:
        raise ProviderError("calendar-clock-source-mismatch")


def _absolute_date(match):
    chosen = (
        date.fromisoformat(match["iso"])
        if match["iso"]
        else date(int(match["year"]), MONTHS.index(match["month"].casefold()) + 1, int(match["day"]))
    )
    if match["label"] and WEEKDAYS[chosen.weekday()] != match["label"].casefold():
        raise ValueError("date-weekday-conflict")
    return chosen


def _repair_date(text):
    """Extract the corrected date before interpreting the clock range."""
    masked = re.sub(r'"(?:[^"\\]|\\.)*"|“[^”]*”|‘[^’]*’', " ", text)
    masked = re.sub(r"[\w.+%-]+@[\w.-]+\.[a-z]{2,}", " ", masked)
    masked = re.sub(
        r"\b(?:(?:summary|description|title)\s*(?:exactly|is\b|:)|titled|named|called)\s+[^.!?;\n]*",
        " ",
        masked,
        flags=re.IGNORECASE,
    )
    # Use case-insensitive extraction without changing the spelling of IANA zones.
    markers = list(_REPAIR.finditer(masked))
    if not markers:
        return None
    before, after = masked[: markers[0].start()], masked[markers[0].end() :].lstrip()
    after = re.sub(r"^(?:on|for)\s+", "", after, flags=re.IGNORECASE)
    if not _DAY_MENTION.search(before.lower()):
        return None

    explicit = _DATE_REPAIR.match(after.lower())
    relative = re.match(r"\b(today|tomorrow|yesterday)\b", after.lower())
    weekday = _DAY_REPAIR.match(after.lower())
    chosen = explicit or relative or weekday
    if chosen is None:
        if _DAY_MENTION.match(re.sub(r"^not\s+", "", after.lower())):
            raise ProviderError("calendar-inline-repair-date")
        return None
    tail = after[chosen.end() :]
    if (
        len(markers) != 1
        or _DAY_MENTION.search(tail.lower())
        or re.match(r"\s+(?:this|next)\s+week\b", tail.lower())
    ):
        raise ProviderError("calendar-inline-repair-date")
    if explicit:
        try:
            corrected = _absolute_date(explicit)
        except ValueError:
            raise ProviderError("calendar-inline-repair-date") from None
        reference = {"kind": "date", "value": corrected.isoformat()}
    elif relative:
        reference = {"kind": relative[1]}
    else:
        assert weekday is not None
        first_week, day, last_week = weekday.groups()
        if first_week and last_week and first_week != last_week:
            raise ProviderError("calendar-inline-repair-date")
        prior = _source_reference(before, {}) or {}
        # "Next Friday" can mean either week. "Friday next week" is explicit.
        week = last_week or first_week or prior.get("week")
        if first_week == "next" and last_week is None:
            raise ProviderError("calendar-inline-repair-date")
        if not week:
            raise ProviderError("calendar-inline-repair-date")
        reference = {"kind": "weekday", "weekday": day, "week": week}

    return reference, before, tail, masked


def _repair_zone(before, tail):
    zone_source = tail if _EXPLICIT_ZONE.search(tail) or _ZONE_CUE.search(tail) else before
    zones = set(_EXPLICIT_ZONE.findall(zone_source))
    if (
        len(zones) > 1
        or _ZONE_CUE.search(_EXPLICIT_ZONE.sub(" ", zone_source))
        or (zones and re.search(r"\b(?:not|or|maybe)\b", zone_source, re.IGNORECASE))
    ):
        raise ProviderError("calendar-inline-repair-zone")
    return next(iter(zones), None)


def _inline_day_repair(text):
    corrected = _repair_date(text)
    if corrected is None:
        return None
    reference, before, tail, masked = corrected
    if _CLOCK_CUE.search(tail.lower()) or _CLOCK.search(tail.lower()):
        clocks = _repair_clocks(tail.lower())
    else:
        clocks = _repair_clocks(before.lower())
    if _OFFSET.search(masked):
        # Offset-specific or overnight corrections need a separately specified window.
        raise ProviderError("calendar-inline-repair-time")
    return reference, clocks, _repair_zone(before, tail)


def _effective_action(action, source_text, anchor, owner_timezone, *, version=VERSION, check_clock=False):
    effective = deepcopy(action)
    plan = effective["arguments"]
    repaired = _inline_day_repair(source_text) if version >= 3 else None
    zone_name = plan.get("timezone", owner_timezone)
    if repaired is not None:
        reference, clocks, explicit_zone = repaired
        if explicit_zone is None:
            if zone_name != owner_timezone:
                raise ProviderError("calendar-inline-repair-zone")
            plan.pop("timezone", None)
        else:
            plan["timezone"] = explicit_zone
        zone_name = explicit_zone or owner_timezone
    try:
        local_day = datetime.fromtimestamp(anchor, ZoneInfo(zone_name)).date()
    except ZoneInfoNotFoundError:
        raise ProviderError("calendar-inline-repair-zone" if repaired else "invalid-calendar-plan") from None
    _day(plan["day"], local_day)  # Reject invalid structures rather than repairing them.
    if repaired is not None:
        if "end_day" in plan and _day(plan["end_day"], local_day) != _day(reference, local_day):
            raise ProviderError("calendar-inline-repair-time")
        plan.pop("start_offset", None)
        plan.pop("end_offset", None)
        plan["day"] = reference
        plan["start_time"], plan["end_time"] = clocks
        return effective, reference
    if check_clock:
        _check_owner_clocks(source_text, plan)
    reference = _source_reference(source_text, plan)
    if reference is not None:
        plan["day"] = reference
    return effective, reference


_TURN_SOURCE = (
    "SELECT m.content,m.created,m.intake_timezone,m.id,m.prior_message_id,m.event_id,"
    "COALESCE(r.bandwidth_created_at,r.rcs_sent_at,r.imessage_sent_at,r.telegram_sent_at) AS provider_time "
    "FROM messages m LEFT JOIN receipts r ON r.account_id=m.account_id AND r.event_id=m.event_id "
    "WHERE m.account_id=? AND m.role='user'"
)


def source_turn(db, account_id, event_id):
    return db.execute(_TURN_SOURCE + " AND m.event_id=?", (account_id, event_id)).fetchone()


def _owner_source(store, account_id, event_id):
    with store.db() as db:
        from .privacy import blocked

        if blocked(db, account_id, event_id):
            return None
        return source_turn(db, account_id, event_id)


def _direct_relative_request(text):
    match = _DIRECT_AVAILABILITY.fullmatch(text) or _LEGACY_RELATIVE_AVAILABILITY.fullmatch(text)
    if match is not None:
        return "calendar.availability", match
    match = _DIRECT_BOOKING.fullmatch(text)
    if match is not None and not _OTHER_SCHEDULE.search(match["title"]):
        return "calendar.create", match
    return None


def _date_followup(db, account_id, event_id, owner_timezone):
    """Recover only a complete direct request with a proved date question."""
    from .presence import current_db
    from .store import identity

    source = source_turn(db, account_id, event_id)
    answer = _DATE_ANSWER.fullmatch(source["content"].strip().casefold()) if source else None
    if answer is None:
        return None
    previous = _prior_owner_turn(db, account_id, source)
    if not previous or previous["provider_time"] is None:
        return None
    text = previous["content"].strip()
    original = _direct_relative_request(text)
    reference = _source_reference(text, {}) if original else None
    if reference is None:
        return None
    operation, match = original
    prompt = clarification(ProviderError("calendar-text-date-conflict"))
    earlier = previous["event_id"]
    conversation = identity(account_id, "conversation", earlier)
    shown = db.execute(
        "SELECT event_id,created FROM messages WHERE account_id=? AND role='assistant' "
        "AND event_id IN (?,?) AND id<=? AND created>=? AND content=? LIMIT 1",
        (account_id, earlier, conversation, source["prior_message_id"], previous["created"], prompt),
    ).fetchone()
    if shown is None:
        return None
    epoch = db.execute("SELECT epoch FROM accounts WHERE id=?", (account_id,)).fetchone()
    explicit_zone = match["zone"]
    if (
        not epoch
        or not 0 <= source["created"] - previous["created"] < 900
        or not current_db(db, account_id, earlier)
        or not current_db(db, account_id, event_id)
        or not _question_available_before_answer(
            db, account_id, source, shown, conversation, epoch[0], prompt
        )
        or (
            explicit_zone is None
            and (source["intake_timezone"] != owner_timezone or previous["intake_timezone"] != owner_timezone)
        )
    ):
        raise ProviderError("calendar-plan-needs-fresh-review")
    try:
        zone = ZoneInfo(explicit_zone or owner_timezone)
        local_day = datetime.fromtimestamp(previous["created"], zone).date()
        provider_day = _provider_day(previous["provider_time"], zone)
        if provider_day is None or _day(reference, local_day) == _day(reference, provider_day):
            return None
        chosen = _absolute_date(answer)
    except (ValueError, OverflowError, ZoneInfoNotFoundError):
        raise ProviderError("calendar-absolute-date-invalid") from None
    try:
        if operation == "calendar.availability" and match.groupdict().get("start") is not None:
            start, end = _owner_clock_range(match["start"], match["end"])
            if start >= end:
                raise ProviderError("calendar-inline-repair-time")
        else:
            start, end = _repair_clocks(text.casefold())
    except ProviderError:
        raise ProviderError("calendar-date-answer-needs-window") from None
    fields = {
        "operation": operation,
        "day": {"kind": "date", "value": chosen.isoformat()},
        "start_time": start,
        "end_time": end,
    }
    if operation == "calendar.create":
        fields["summary"] = match["title"]
    else:
        fields["calendar_ids"] = ["primary"]
    if explicit_zone is not None:
        fields["timezone"] = explicit_zone
    return fields, {
        "event_id": earlier,
        "source_digest": hashlib.sha256(previous["content"].encode()).hexdigest(),
    }


def arrival_date_question(pilot, account, event_id, text):
    """Clarify a direct Calendar request whose authenticated clocks disagree."""
    request = _direct_relative_request(text)
    if request is None:
        return None
    operation, match = request
    source = _owner_source(pilot.store, account["id"], event_id)
    if (
        not source
        or source["content"].strip() != text
        or source["provider_time"] is None
        or not 0 <= pilot.store.clock() - source["created"] < 86400
        or (match["zone"] is None and source["intake_timezone"] != account["timezone"])
    ):
        return None
    reference = _source_reference(text, {})
    if reference is None:
        return None
    try:
        zone = ZoneInfo(match["zone"] or account["timezone"])
        intake_day = datetime.fromtimestamp(source["created"], zone).date()
        _agreed_day(reference, intake_day, _provider_day(source["provider_time"], zone))
    except ProviderError as error:
        if _supports_window(operation, pilot.model_capabilities(account["id"])):
            return clarification(error)
    except (ValueError, OverflowError, ZoneInfoNotFoundError):
        pass
    return None


def _direct_clock_opening(before, after):
    """Scope model-free clarification to an explicit check and temporal clauses."""
    before, after = (_EXPLICIT_ZONE.sub("", text).strip().lower() for text in (before, after))
    request = _PRIMARY_CHECK.match(before)
    if request is None:
        return False
    original = re.sub(r"^on\s+", "", before[request.end() :].lstrip(" ,"))
    first_day = (
        _DATE_REPAIR.match(original)
        or _DAY_REPAIR.match(original)
        or re.match(r"\b(?:today|tomorrow|yesterday)\b", original)
    )
    if first_day is None:
        return False
    earlier_time, corrected_time = (text.strip(" ,.!?—–") for text in (original[first_day.end() :], after))
    return (not earlier_time or _clock_response(earlier_time)) and (
        not corrected_time
        or _clock_response(corrected_time)
        or re.fullmatch(r"at [a-z]{1,12}", corrected_time)
    )


def _clock_question_day(source, owner_timezone, *, direct=False):
    """Only carry the day of an explicitly targeted primary-calendar check."""
    try:
        corrected = _repair_date(source["content"])
        if not corrected:
            return None
        masked = corrected[3].casefold()
        if (
            not re.search(r"\bcheck (?:my |the )?primary calendar\b", masked)
            or len(re.findall(r"\bcalendars?\b", masked)) != 1
            or re.search(r"\b(?:not|don't|rather|or|maybe)\b", masked)
        ):
            return None
        if direct and not _direct_clock_opening(corrected[1], corrected[2]):
            return None
        _inline_day_repair(source["content"])
    except ProviderError as error:
        if error.code != "calendar-inline-repair-time":
            return None
        reference, before, tail, masked = corrected
        if _OFFSET.search(masked):
            return None
        try:
            explicit_zone = _repair_zone(before, tail)
            if explicit_zone is None and source["intake_timezone"] != owner_timezone:
                return None
            zone = ZoneInfo(explicit_zone or owner_timezone)
            anchor = datetime.fromtimestamp(source["created"], zone).date()
            return _agreed_day(reference, anchor, _provider_day(source["provider_time"], zone)), explicit_zone
        except ProviderError as error:
            if error.code == "calendar-text-date-conflict":
                raise
            return None
        except (ValueError, OverflowError, ZoneInfoNotFoundError):
            return None
    return None


def _save_clock_question(store, account, event_id, source, *, question=CLOCK_QUESTION, detail=None):
    with store.db() as db:
        from .presence import current_db

        db.execute("BEGIN IMMEDIATE")
        latest = source_turn(db, account["id"], event_id)
        enabled = db.execute(
            "SELECT 1 FROM accounts WHERE id=? AND epoch=? AND enabled=1", (account["id"], account["epoch"])
        ).fetchone()
        if enabled and latest == source and current_db(db, account["id"], event_id):
            db.execute(
                "INSERT INTO activity(account_id,task_id,event,detail,created) VALUES(?,?,?,?,?)",
                (
                    account["id"],
                    event_id,
                    question,
                    json.dumps(
                        {
                            "epoch": account["epoch"],
                            "digest": hashlib.sha256(source[0].encode()).hexdigest(),
                            **(detail or {}),
                        }
                    ),
                    store.clock(),
                ),
            )
            return True
    return False


def _period_check(text):
    return _PERIOD_CHECK.fullmatch(text) or _LEGACY_PERIOD_CHECK.fullmatch(text)


def _period_plan(source, owner_timezone, pm):
    """Derive a complete direct Calendar request from owner text and a period."""
    text = source["content"].strip()
    match = _period_check(text)
    operation = "calendar.availability"
    if match is None:
        match = _PERIOD_BOOK.fullmatch(text)
        operation = "calendar.create"
        if match is None or _OTHER_SCHEDULE.search(match["title"]):
            return None
    if not match["zone"] and source["intake_timezone"] != owner_timezone:
        return None
    zone = ZoneInfo(match["zone"] or owner_timezone)
    local_day = datetime.fromtimestamp(source["created"], zone).date()
    reference = _source_reference(match["day"], {})
    if reference is None:
        reference = {"kind": "date", "value": date.fromisoformat(match["day"]).isoformat()}
    day = _agreed_day(reference, local_day, _provider_day(source["provider_time"], zone))
    end_day = day
    point = match.groupdict().get("point")
    if point:
        start = _owner_clock(point)
        count = int(match["count"]) if match["count"].isdigit() else 1
        duration = count * (60 if match["unit"].casefold().startswith("hour") else 1)
        if start[3] or not 1 <= start[0] <= 12 or not 1 <= duration <= 720:
            return None
        end_minute = 60 * (start[0] % 12 + pm * 12) + start[1] + duration
        next_days, end_minute = divmod(end_minute, 1440)
        end_day = day + timedelta(days=next_days)
        clocks = (_clock_value(start, pm), f"{end_minute // 60:02}:{end_minute % 60:02}")
        if (
            _instant(day, clocks[0], zone, None).utcoffset()
            != _instant(end_day, clocks[1], zone, None).utcoffset()
        ):
            return None
    else:
        start, end = (_owner_clock(match[key]) for key in ("start", "end"))
        if (
            start[3]
            or end[3]
            or not all(1 <= clock[0] <= 12 for clock in (start, end))
            or (start[0] % 12, start[1]) >= (end[0] % 12, end[1])
        ):
            return None
        clocks = (_clock_value(start, pm), _clock_value(end, pm))
    fields: dict[str, Any] = {
        "operation": operation,
        "day": {"kind": "date", "value": day.isoformat()},
        "start_time": clocks[0],
        "end_time": clocks[1],
    }
    if match["zone"]:
        fields["timezone"] = match["zone"]
    if end_day != day:
        fields["end_day"] = {"kind": "date", "value": end_day.isoformat()}
    if operation == "calendar.create":
        fields["summary"] = match["title"]
    else:
        fields["calendar_ids"] = ["primary"]
    return fields


def _open_period_question(pilot, account, event_id, text):
    if not (_period_check(text) or _PERIOD_BOOK.fullmatch(text)):
        return None
    source = _owner_source(pilot.store, account["id"], event_id)
    if (
        not source
        or source["content"].strip() != text
        or not 0 <= pilot.store.clock() - source["created"] < 900
    ):
        return None
    try:
        preview = _period_plan(source, account["timezone"], False)
    except ProviderError as error:
        if error.code == "calendar-text-date-conflict":
            return clarification(error)
        return None
    except (ValueError, OverflowError, ZoneInfoNotFoundError):
        return None
    if (
        preview
        and _supports_window(preview["operation"], pilot.model_capabilities(account["id"]))
        and _save_clock_question(pilot.store, account, event_id, source, question=PERIOD_QUESTION)
    ):
        return PERIOD_QUESTION_REPLY
    return None


def open_clock_question(pilot, account, event_id, text):
    """Ask for the missing clock detail on a recognizable direct request."""
    period_question = _open_period_question(pilot, account, event_id, text)
    if period_question is not None:
        return period_question
    if (
        not _PRIMARY_CHECK.match(text.strip().lower())
        or not _REPAIR.search(text)
        or re.search(r'["“”‘’]', text)
        or not _supports_window("calendar.availability", pilot.model_capabilities(account["id"]))
    ):
        return None
    source = _owner_source(pilot.store, account["id"], event_id)
    if (
        not source
        or source["content"].strip() != text
        or not 0 <= pilot.store.clock() - source["created"] < 86400
    ):
        return None
    try:
        day = _clock_question_day(source, account["timezone"], direct=True)
    except ProviderError as error:
        return clarification(error)
    if day and _save_clock_question(pilot.store, account, event_id, source):
        return CLOCK_QUESTION_REPLY
    return None


def record_calendar_question(store, account, event_id, action, error, *, channel="sms"):
    """Save a grounded clock question or ask for the date if its clocks disagree."""
    if isinstance(error, GuestListQuestion):
        from .profiles import render_event

        source = _owner_source(store, account["id"], event_id)
        reply = render_event("calendar_guest_question", preferences=account["preferences"], channel=channel)
        if (
            source
            and 0 <= store.clock() - source["created"] < 900
            and hashlib.sha256(source[0].encode()).hexdigest() == error.source_digest
            and _save_clock_question(
                store,
                account,
                event_id,
                source,
                question=GUEST_QUESTION,
                detail={"fields": error.fields, "reply": reply},
            )
        ):
            return reply
        return None
    plan = action.get("arguments", {})
    if (
        error.code != "calendar-inline-repair-time"
        or action.get("name") != NAME
        or plan.get("operation") != "calendar.availability"
        or plan.get("calendar_id", "primary") != "primary"
        or plan.get("calendar_ids", ["primary"]) != ["primary"]
    ):
        return None
    source = _owner_source(store, account["id"], event_id)
    try:
        day = _clock_question_day(source, account["timezone"]) if source else None
    except ProviderError as conflict:
        return clarification(conflict)
    if day and _save_clock_question(store, account, event_id, source):
        return CLOCK_QUESTION_REPLY
    return None


def _prior_owner_turn(db, account_id, source):
    from .studio_conversation_focus import same_focus

    previous = db.execute(
        _TURN_SOURCE + " AND m.id<=? AND m.id<? ORDER BY m.id DESC LIMIT 1",
        (account_id, source["prior_message_id"], source["id"]),
    ).fetchone()
    # Never skip a different/unbound intervening turn to recover an older
    # question. The ordinary focus is separate from work's current_db fence.
    return (
        previous
        if previous and same_focus(db, account_id, source["event_id"], previous["event_id"])
        else None
    )


def _clock_sources(db, account_id, source, question):
    from .studio_conversation_focus import same_focus

    previous = _prior_owner_turn(db, account_id, source)
    recent = db.execute(
        "SELECT task_id,detail,created FROM activity WHERE account_id=? AND event=? AND created BETWEEN ? AND ? "
        "ORDER BY id DESC LIMIT 1",
        (account_id, question, source["created"] - 900, source["created"]),
    ).fetchone()
    if recent and not same_focus(db, account_id, source["event_id"], recent["task_id"]):
        recent = None
    if previous and recent and previous["event_id"] != recent["task_id"] and _answer_uses_delivery(source):
        original = source_turn(db, account_id, recent["task_id"])
        if original and _can_retry_from(db, account_id, previous, original):
            previous = original
    return previous, recent


class ClockAnswerBeforeDelivery(ProviderError):
    def __init__(self, proof, expires):
        super().__init__("calendar-answer-before-question-delivery")
        self.proof, self.expires = proof, expires


def _can_retry_from(db, account_id, previous, question, *, handoff_task_id=None):
    from .presence import current_db
    from .store import identity
    from .studio_conversation_focus import same_focus

    if not same_focus(db, account_id, previous["event_id"], question["event_id"]):
        return False

    response = identity(account_id, "conversation", previous["event_id"])
    proof = db.execute(
        "SELECT json_extract(t.result,'$.presentation.calendar_clock_retry') FROM tasks t "
        "JOIN accounts a ON a.id=t.account_id AND a.epoch=t.epoch "
        "WHERE t.account_id=? AND t.id=? AND t.kind='conversation' AND t.state='verified' "
        "AND json_type(t.result,'$.presentation.calendar_clock_retry')='object'",
        (account_id, response),
    ).fetchone()
    expected = {
        "event_id": question["event_id"],
        "source_digest": hashlib.sha256(question["content"].encode()).hexdigest(),
    }
    if handoff_task_id is not None:
        expected["handoff_task_id"] = handoff_task_id
    return bool(
        proof
        and proof[0]
        and current_db(db, account_id, previous["event_id"])
        and current_db(db, account_id, response)
        and json.loads(proof[0]) == expected
    )


def _answer_at(source):
    provider_time = source["provider_time"]
    return min(source["created"], provider_time) if provider_time is not None else source["created"]


def _answer_uses_delivery(source):
    return source["provider_time"] is not None or source["event_id"].startswith(("local-voice:", "voice:"))


def _question_available_before_answer(db, account_id, source, shown, conversation, epoch, reply):
    observed_at = _question_observed_at(db, account_id, source, shown, conversation, epoch, reply)
    return observed_at is not None and observed_at <= _answer_at(source)


def _question_observed_at(db, account_id, source, shown, conversation, epoch, reply):
    """Return the timestamp supported by the saved question and its delivery evidence."""
    from .presence import current_db
    from .provider_time import parse_provider_time

    if shown is None:
        return None
    if shown["event_id"] != conversation or not _answer_uses_delivery(source):
        return shown["created"]
    # Timed text and speech answering a text question need the exact outbound receipt.
    deliveries = db.execute(
        "SELECT id,json_extract(result,'$.retrieved_at') AS retrieved FROM tasks "
        "WHERE account_id=? AND parent=? AND kind='sms' AND epoch=? AND state='delivered' "
        "AND json_extract(args,'$.body')=? AND json_extract(result,'$.delivery')='delivered' LIMIT 2",
        (account_id, conversation, epoch, reply),
    ).fetchall()
    if len(deliveries) != 1 or not current_db(db, account_id, deliveries[0]["id"]):
        return None
    delivered_at = parse_provider_time(deliveries[0]["retrieved"])
    return delivered_at if delivered_at is not None and shown["created"] <= delivered_at else None


def _question_proof(db, account_id, source, previous, recent, reply, *, detail=None):
    from .presence import current_db
    from .store import identity
    from .studio_conversation_focus import same_focus

    if (
        not previous
        or not recent
        or recent["task_id"] != previous["event_id"]
        or not same_focus(db, account_id, source["event_id"], previous["event_id"])
    ):
        return None
    source_digest = hashlib.sha256(previous["content"].encode()).hexdigest()
    question_event = previous["event_id"]
    conversation = identity(account_id, "conversation", question_event)
    epoch = db.execute("SELECT epoch FROM accounts WHERE id=?", (account_id,)).fetchone()
    shown = db.execute(
        "SELECT event_id,created FROM messages WHERE account_id=? AND role='assistant' AND event_id IN (?,?) "
        "AND id<=? AND created>=? AND content=? LIMIT 1",
        (
            account_id,
            question_event,
            conversation,
            source["prior_message_id"],
            max(previous["created"], recent["created"]),
            reply,
        ),
    ).fetchone()
    if (
        not epoch
        or json.loads(recent["detail"])
        != {"epoch": epoch["epoch"], "digest": source_digest, **(detail or {})}
        or not 0 <= source["created"] - previous["created"] < 900
        or not current_db(db, account_id, question_event)
        or not current_db(db, account_id, source["event_id"])
    ):
        return None
    observed_at = _question_observed_at(db, account_id, source, shown, conversation, epoch["epoch"], reply)
    proof = {"event_id": question_event, "source_digest": source_digest}
    if observed_at is None:
        return None
    if observed_at <= _answer_at(source):
        return proof
    if (
        source["provider_time"] is not None
        and shown["event_id"] == conversation
        and not source["event_id"].startswith(("local-voice:", "voice:"))
    ):
        raise ClockAnswerBeforeDelivery(proof, previous["created"] + 900)
    return None


def _period_followup(db, account_id, source, owner_timezone, pm, *, daypart=False):
    previous, recent, handoff = _question_context(db, account_id, source, PERIOD_QUESTION)
    if handoff is not None:
        proof = _delivered_handoff_proof(db, account_id, source, previous, recent, handoff, PERIOD_QUESTION)
    else:
        if daypart and (previous is None or recent is None or recent["task_id"] != previous["event_id"]):
            return None  # A standalone phrase can still be ordinary conversation.
        proof = _question_proof(db, account_id, source, previous, recent, PERIOD_QUESTION_REPLY)
    if not proof:
        raise ProviderError("calendar-period-question-unavailable")
    try:
        fields = _period_plan(previous, owner_timezone, pm)
    except (ValueError, OverflowError, ZoneInfoNotFoundError):
        raise ProviderError("calendar-period-question-unavailable") from None
    if not fields or ("timezone" not in fields and source["intake_timezone"] != owner_timezone):
        raise ProviderError("calendar-period-question-unavailable")
    return fields, proof


def clock_followup(db, account_id, event_id, owner_timezone):
    """Join one clock-only reply to the immediately preceding host question."""
    source = source_turn(db, account_id, event_id)
    if not source:
        return None
    text = source["content"].strip()
    period = _PERIOD_ANSWER.fullmatch(text)
    if period:
        return _period_followup(db, account_id, source, owner_timezone, period[1].casefold() == "p")
    daypart = _DAYPART_ANSWER.fullmatch(text)
    if daypart:
        return _period_followup(
            db, account_id, source, owner_timezone, daypart[1].casefold() != "morning", daypart=True
        )
    if not _clock_response(text):
        return None
    previous, recent, handoff = _question_context(db, account_id, source, CLOCK_QUESTION)
    corrected = _clock_question_day(previous, owner_timezone) if previous else None
    if not corrected and not recent:
        return None
    if handoff is not None:
        proof = _delivered_handoff_proof(db, account_id, source, previous, recent, handoff, CLOCK_QUESTION)
    else:
        proof = _question_proof(db, account_id, source, previous, recent, CLOCK_QUESTION_REPLY)
    if not corrected or not proof:
        raise ProviderError("calendar-clock-question-unavailable")
    day, explicit_zone = corrected
    if explicit_zone is None and source["intake_timezone"] != owner_timezone:
        raise ProviderError("calendar-clock-question-unavailable")
    if not _CLOCK_ANSWER.fullmatch(source["content"].strip()):
        raise ProviderError("calendar-clock-question-unavailable")
    text = re.sub(r"[,]?\s+please[.!]?$", "", source["content"].strip().lower())
    clocks = _repair_clocks(text if text.startswith(("from ", "between ")) else "from " + text)
    fields = {
        "day": {"kind": "date", "value": day.isoformat()},
        "start_time": clocks[0],
        "end_time": clocks[1],
    }
    if explicit_zone is not None:
        fields["timezone"] = explicit_zone
    return fields, proof


def planning_reference(store, account_id, event_id, text, owner_timezone):
    """Ground temporal fields before planning, without selecting an operation."""
    clock_answer = _clock_response(text)
    if not clock_answer and not _REPAIR.search(text):
        return None
    source = _owner_source(store, account_id, event_id)
    if not source or source[0] != text or not 0 <= store.clock() - source[1] < 86400:
        return None
    if clock_answer:
        with store.db() as db:
            try:
                followup = clock_followup(db, account_id, event_id, owner_timezone)
            except ProviderError:
                return {"needs": "day and complete clock range"}
        return followup[0] if followup is not None else None
    try:
        repair = _inline_day_repair(source[0])
        if repair is None:
            return None
        reference, clocks, explicit_zone = repair
        if explicit_zone is None and source[2] != owner_timezone:
            return {"needs": "time zone"}
        zone = ZoneInfo(explicit_zone or owner_timezone)
        local_day = datetime.fromtimestamp(source[1], zone).date()
        chosen_day = _agreed_day(reference, local_day, _provider_day(source["provider_time"], zone))
        for clock in clocks:
            _instant(chosen_day, clock, zone, None)
    except ProviderError as error:
        return {
            "needs": {
                "calendar-inline-repair-date": "date",
                "calendar-text-date-conflict": "exact calendar date",
                "calendar-inline-repair-time": "start and end times with AM or PM",
                "calendar-inline-repair-zone": "time zone",
                "calendar-wall-time-needs-clarification": "unambiguous start and end times around the clock change",
            }[error.code],
        }
    except (ZoneInfoNotFoundError, ValueError, OverflowError):
        return {"needs": "exact date, start and end times, and time zone"}
    fields = {"day": reference, "start_time": clocks[0], "end_time": clocks[1]}
    if explicit_zone is not None:
        fields["timezone"] = explicit_zone
    return fields


def _effective_question_answer(action, fields):
    if "operation" in fields:
        if action != {"name": NAME, "arguments": fields}:
            raise ProviderError("calendar-period-question-unavailable")
        return deepcopy(action), fields["day"]
    plan = deepcopy(action)
    args = plan["arguments"]
    if plan["name"] != NAME or args["operation"] != "calendar.availability":
        raise ProviderError("calendar-clock-question-unavailable")
    for key in ("timezone", "end_day", "start_offset", "end_offset", "calendar_id"):
        args.pop(key, None)
    args.update(fields, calendar_ids=["primary"])
    return plan, fields["day"]


def is_date_answer(text):
    return _DATE_ANSWER.fullmatch(text.strip()) is not None


def _question_origin(db, account_id, original, recent):
    from .presence import current_db

    if not original or not recent or original["event_id"] != recent["task_id"]:
        return None
    epoch = db.execute("SELECT epoch FROM accounts WHERE id=? AND enabled=1", (account_id,)).fetchone()
    detail = json.loads(recent["detail"])
    source_digest = hashlib.sha256(original["content"].encode()).hexdigest()
    if (
        not epoch
        or detail.get("epoch") != epoch[0]
        or detail.get("digest") != source_digest
        or not current_db(db, account_id, original["event_id"])
    ):
        return None
    return detail, {"event_id": original["event_id"], "source_digest": source_digest}


def _guest_draft(db, account_id, original, recent):
    origin = _question_origin(db, account_id, original, recent)
    if origin is None:
        return None
    detail, proof = origin
    fields, reply = detail.get("fields"), detail.get("reply")
    if (
        type(fields) is not dict
        or fields.get("operation") != "calendar.create"
        or "attendees" in fields
        or not isinstance(reply, str)
    ):
        return None
    return fields, reply, {**proof, "draft_digest": digest(GUEST_QUESTION, fields)}


def _handoff_proof(db, account_id, original, recent, question):
    if question == GUEST_QUESTION:
        draft = _guest_draft(db, account_id, original, recent)
        return draft[2] if draft else None
    if question in (CLOCK_QUESTION, PERIOD_QUESTION):
        origin = _question_origin(db, account_id, original, recent)
        if origin is not None:
            return {**origin[1], "question": question}
    return None


def calendar_handoff_draft(db, account_id, event_id):
    """Find the question on the preceding owner turn or its explicit handoff."""
    from .store import Store
    from .studio_conversation_focus import same_focus

    source = source_turn(db, account_id, event_id)
    if source is None:
        return None
    previous = _prior_owner_turn(db, account_id, source)
    if not previous:
        return None
    handoff = Store.calendar_handoff_task(db, account_id, previous["event_id"])
    expected = None
    if handoff is not None:
        expected = json.loads(handoff["calendar_handoff"])
        previous = source_turn(db, account_id, expected["event_id"])
    if (
        not previous
        or not same_focus(db, account_id, source["event_id"], previous["event_id"])
        or not 0 <= source["created"] - previous["created"] < _HANDOFF_QUESTION_SECONDS
    ):
        return None
    recent = db.execute(
        "SELECT task_id,event,detail FROM activity WHERE account_id=? AND task_id=? "
        "AND event IN (?,?,?) AND created BETWEEN ? AND ? ORDER BY id DESC LIMIT 1",
        (account_id, previous["event_id"], *CALENDAR_HANDOFF_EVENTS, previous["created"], source["created"]),
    ).fetchone()
    if recent is None:
        return None
    proof = _handoff_proof(db, account_id, previous, recent, recent["event"])
    return proof if expected is None or proof == expected else None


def calendar_handoff_deadline(db, account_id, proof):
    question = proof.get("question", GUEST_QUESTION)
    original = source_turn(db, account_id, proof["event_id"])
    recent = db.execute(
        "SELECT task_id,detail FROM activity WHERE account_id=? AND event=? AND task_id=? "
        "ORDER BY id DESC LIMIT 1",
        (account_id, question, proof["event_id"]),
    ).fetchone()
    if _handoff_proof(db, account_id, original, recent, question) != proof:
        return None
    return original["created"] + _HANDOFF_QUESTION_SECONDS


def calendar_handoff_current(db, account_id, proof, now):
    deadline = calendar_handoff_deadline(db, account_id, proof)
    return deadline is not None and now < deadline


def clear_handoff_questions(db, account_id):
    db.execute(
        "DELETE FROM activity WHERE account_id=? AND event IN (?,?,?)",
        (account_id, *CALENDAR_HANDOFF_EVENTS),
    )


def _question_context(db, account_id, source, question):
    from .store import Store, identity
    from .studio_conversation_focus import same_focus

    previous, recent = _clock_sources(db, account_id, source, question)
    if not previous:
        return previous, recent, None
    handoff = Store.calendar_handoff_task(db, account_id, previous["event_id"])
    if handoff is None and recent and _answer_uses_delivery(source):
        # A single early text can ask for a fresh answer after delivery.
        earlier = _prior_owner_turn(db, account_id, previous)
        original = source_turn(db, account_id, recent["task_id"])
        candidate = Store.calendar_handoff_task(db, account_id, earlier["event_id"]) if earlier else None
        if (
            candidate
            and original
            and _can_retry_from(db, account_id, previous, original, handoff_task_id=candidate["id"])
        ):
            handoff = candidate
    if handoff is None:
        return previous, recent, None
    saved = json.loads(handoff["calendar_handoff"])
    if saved.get("question", GUEST_QUESTION) != question:
        return previous, recent, None
    inbound = db.execute(
        "SELECT json_extract(t.args,'$.messages_binding') AS binding FROM tasks t "
        "JOIN accounts a ON a.id=t.account_id AND a.epoch=t.epoch AND a.enabled=1 "
        "WHERE t.account_id=? AND t.id=? AND t.kind='conversation'",
        (account_id, identity(account_id, "conversation", source["event_id"])),
    ).fetchone()
    if not inbound or inbound["binding"] != handoff["binding"]:
        raise ProviderError(_HANDOFF_UNAVAILABLE[question])
    original = source_turn(db, account_id, saved["event_id"])
    if not original or not same_focus(db, account_id, source["event_id"], original["event_id"]):
        return None, None, None
    return original, recent, handoff


def _delivered_handoff_proof(db, account_id, source, original, recent, handoff, question):
    from .presence import current_db
    from .provider_time import parse_provider_time
    from .studio_conversation_focus import same_focus

    error = _HANDOFF_UNAVAILABLE[question]
    proof = _handoff_proof(db, account_id, original, recent, question)
    if (
        not proof
        or not same_focus(db, account_id, source["event_id"], original["event_id"])
        or json.loads(handoff["calendar_handoff"]) != proof
        or not 0 <= source["created"] - original["created"] < _HANDOFF_QUESTION_SECONDS
        or not current_db(db, account_id, source["event_id"])
        or not current_db(db, account_id, handoff["id"])
    ):
        raise ProviderError(error)
    delivered_at = parse_provider_time(handoff["retrieved"])
    proof["handoff_task_id"] = handoff["id"]
    if handoff["state"] == "delivered" and delivered_at is not None and delivered_at <= _answer_at(source):
        return proof
    if handoff["state"] in {"waiting", "running", "submitted", "uncertain", "delivered"}:
        retry = {key: proof[key] for key in ("event_id", "source_digest", "handoff_task_id")}
        raise ClockAnswerBeforeDelivery(retry, original["created"] + _HANDOFF_QUESTION_SECONDS)
    raise ProviderError(error)


def _guest_followup(db, account_id, event_id, owner_timezone):
    source = source_turn(db, account_id, event_id)
    guests = _guest_answer(source["content"]) if source else None
    if guests is None:
        return None
    previous, recent, handoff = _question_context(db, account_id, source, GUEST_QUESTION)
    if not previous or not recent or recent["task_id"] != previous["event_id"]:
        if handoff is not None:
            raise ProviderError("calendar-guest-question-unavailable")
        return None
    draft = _guest_draft(db, account_id, previous, recent)
    if draft is None:
        raise ProviderError("calendar-guest-question-unavailable")
    fields, reply, proof = draft
    if "timezone" not in fields and (
        source["intake_timezone"] != owner_timezone or previous["intake_timezone"] != owner_timezone
    ):
        raise ProviderError("calendar-guest-question-unavailable")
    if handoff is not None:
        proof = _delivered_handoff_proof(db, account_id, source, previous, recent, handoff, GUEST_QUESTION)
    elif (
        _question_proof(
            db, account_id, source, previous, recent, reply, detail={"fields": fields, "reply": reply}
        )
        is None
    ):
        raise ProviderError("calendar-guest-question-unavailable")
    result = {**fields, "attendees": guests}
    if not guests:
        result["send_updates"] = "none"
    return result, proof


def _question_version(text) -> int | None:
    if is_date_answer(text):
        return DATE_FOLLOWUP_VERSION
    if is_guest_answer(text):
        return GUEST_FOLLOWUP_VERSION
    return CLOCK_FOLLOWUP_VERSION if _can_answer_clock(text) else None


def question_followup(db, account_id, event_id, owner_timezone, version):
    if version == DATE_FOLLOWUP_VERSION:
        return _date_followup(db, account_id, event_id, owner_timezone)
    if version == CLOCK_FOLLOWUP_VERSION:
        return clock_followup(db, account_id, event_id, owner_timezone)
    if version == GUEST_FOLLOWUP_VERSION:
        return _guest_followup(db, account_id, event_id, owner_timezone)
    return None


def question_answer_action(pilot, account, event_id, text):
    """Resolve a short answer against the saved owner request and question."""
    version = _question_version(text)
    if version is None:
        return None
    capabilities = pilot.model_capabilities(account["id"])
    if not any(_supports_window(name, capabilities) for name in ("calendar.availability", "calendar.create")):
        return None
    source = _owner_source(pilot.store, account["id"], event_id)
    if not source or source["content"].strip() != text:
        return None
    if not 0 <= pilot.store.clock() - source["created"] < 86400:
        raise ProviderError("calendar-plan-needs-fresh-review")
    with pilot.store.db() as db:
        followup = question_followup(db, account["id"], event_id, account["timezone"], version)
    if followup is None:
        return None
    fields = followup[0]
    operation = fields.get("operation", "calendar.availability")
    if not _supports_window(operation, capabilities):
        raise ProviderError("calendar-plan-operation-unavailable")
    return {
        "name": NAME,
        "arguments": fields
        if "operation" in fields
        else {"operation": operation, "calendar_ids": ["primary"], **fields},
    }


def _absolute_window_plan(match, operation):
    try:
        day = _absolute_date(match)
    except ValueError:
        raise ProviderError("calendar-absolute-date-invalid") from None
    return _window_plan(match, operation, {"kind": "date", "value": day.isoformat()})


def _window_plan(match, operation, reference):
    start, end = _owner_clock_range(match["start"], match["end"])
    fields = {
        "operation": operation,
        "day": reference,
        "start_time": start,
        "end_time": end,
    }
    if operation == "calendar.create":
        fields["summary"] = match["title"]
    else:
        fields["calendar_ids"] = ["primary"]
    if match["zone"]:
        fields["timezone"] = match["zone"]
    return {"name": NAME, "arguments": fields}


def direct_availability_action(pilot, account, event_id, text):
    """Compile a standalone primary-calendar read from the current owner turn."""
    absolute = _ABSOLUTE_AVAILABILITY.fullmatch(text)
    relative = _DIRECT_AVAILABILITY.fullmatch(text) if absolute is None else None
    if (absolute is None and (relative is None or relative["start"] is None)) or not _supports_window(
        "calendar.availability", pilot.model_capabilities(account["id"])
    ):
        return None
    source = _owner_source(pilot.store, account["id"], event_id)
    if not source or source["content"].strip() != text:
        return None
    if not 0 <= pilot.store.clock() - source["created"] < 86400:
        raise ProviderError("calendar-plan-needs-fresh-review")
    if absolute is not None:
        return _absolute_window_plan(absolute, "calendar.availability")
    assert relative is not None
    reference = _source_reference(relative["reference"], {})
    if reference is not None:
        return _window_plan(relative, "calendar.availability", reference)
    return None


def _absolute_request(text):
    text = text.strip()
    match = _ABSOLUTE_AVAILABILITY.fullmatch(text)
    if match is not None:
        return "calendar.availability", match
    match = _ABSOLUTE_BOOKING.fullmatch(text)
    if match is not None and not _OTHER_SCHEDULE.search(match["title"]):
        return "calendar.create", match
    return None


def pending_clock_context(store, db, account_id, epoch, owner_timezone, question_event):
    """Resolve a read-only time question against its immediate pending request."""
    from .presence import current_db, private_revision_turn
    from .revisions import pending_request

    question = source_turn(db, account_id, question_event)
    if (
        question is None
        or not is_clock_confirmation(question["content"])
        or not 0 <= store.clock() - question["created"] <= 900
        or not current_db(db, account_id, question_event)
        or private_revision_turn(db, account_id, question_event)
        or db.execute(
            "SELECT 1 FROM company_turns WHERE account_id=? AND event_id=?", (account_id, question_event)
        ).fetchone()
    ):
        return None
    previous = _prior_owner_turn(db, account_id, question)
    if previous is None:
        return None
    source = pending_request(store, db, account_id, epoch, previous["event_id"])
    if source is None or not 0 <= question["created"] - source["created"] <= 900:
        return None
    parsed = _absolute_request(source["content"])
    if parsed is None:
        return None
    operation, match = parsed
    if not match["zone"] and (
        source["intake_timezone"] != owner_timezone or question["intake_timezone"] != owner_timezone
    ):
        return None
    try:
        proposal = _absolute_window_plan(match, operation)
    except ProviderError:
        return None
    return source["event_id"], proposal, source["created"]


def preproposal_date_plan(db, account_id, event_id, owner_timezone, capabilities):
    """Carry a complete original Calendar window into one explicit date-only repair."""
    from .revisions import REPAIR, preproposal_source

    correction = source_turn(db, account_id, event_id)
    if correction is None:
        return None
    repair = REPAIR.fullmatch(correction["content"].strip())
    if repair is None:
        return None
    change = _ABSOLUTE_DATE_CHANGE.fullmatch(repair[1].strip())
    weekday_change = _ANCHORED_WEEKDAY_CHANGE.fullmatch(repair[1].strip())
    if change is None and weekday_change is None:
        return None
    original = preproposal_source(db, account_id, event_id, correction["content"])
    if original is None:
        return None
    parsed = _absolute_request(original["content"])
    if parsed is None:
        return None
    operation, match = parsed
    if not _supports_window(operation, capabilities):
        return None
    if not match["zone"] and (
        original["intake_timezone"] != owner_timezone or correction["intake_timezone"] != owner_timezone
    ):
        raise ProviderError("calendar-plan-timezone-changed")
    proposal = _absolute_window_plan(match, operation)
    try:
        if change is not None:
            chosen = _absolute_date(change)
        else:
            assert weekday_change is not None
            prior_date = date.fromisoformat(proposal["arguments"]["day"]["value"])
            old_weekday = prior_date.weekday()
            chosen_weekday = WEEKDAYS.index(weekday_change["weekday"].casefold())
            if old_weekday != chosen_weekday and 6 in (old_weekday, chosen_weekday):
                raise ProviderError("calendar-repair-week-boundary-unverified")
            chosen = prior_date + timedelta(days=chosen_weekday - old_weekday)
    except (ValueError, OverflowError):
        raise ProviderError("calendar-absolute-date-invalid") from None
    before, _ = compile_plan(
        proposal,
        anchor=original["created"],
        owner_timezone=owner_timezone,
        event_id=original["event_id"],
        capabilities=capabilities,
    )
    proposal["arguments"]["day"] = {"kind": "date", "value": chosen.isoformat()}
    planned, metadata = compile_plan(
        proposal,
        anchor=correction["created"],
        owner_timezone=owner_timezone,
        event_id=event_id,
        capabilities=capabilities,
    )
    keys = ("start", "end") if operation == "calendar.create" else ("time_min", "time_max")

    def duration(action):
        start, end = (datetime.fromisoformat(action["arguments"][key]).timestamp() for key in keys)
        return end - start

    if duration(before) != duration(planned):
        raise ProviderError("calendar-repair-duration-changed")
    metadata.update(
        version=PREPROPOSAL_REPAIR_VERSION,
        source_digest=hashlib.sha256(correction["content"].encode()).hexdigest(),
        original_source_digest=original["source_digest"],
    )
    return planned, metadata


def preproposal_date_for_turn(pilot, account, event_id, revision):
    from .store import encode

    if not revision or revision["state"] != "before-proposal":
        return None
    account_id = account["id"]
    with pilot.store.read_db() as db:
        planned = preproposal_date_plan(
            db, account_id, event_id, account["timezone"], pilot.model_capabilities(account_id)
        )
    if planned is None:
        return None
    action, metadata = planned
    if len(action["name"] + encode(action["arguments"])) > 1000:
        return None
    if not 0 <= pilot.store.clock() - metadata["anchor"] < 86400:
        raise ProviderError("calendar-plan-needs-fresh-review")
    return planned


def for_turn(store, account, event_id, action, capabilities, *, revision=False, bound_question_answer=False):
    """Only an authenticated owner's persisted turn can supply the planning anchor."""
    if action["name"] not in OPERATIONS | {NAME}:
        return action, None
    if action["name"] in OPERATIONS and action["name"] not in capabilities:
        raise ProviderError("calendar-plan-operation-unavailable")
    if action["name"] in OPERATIONS and not _supports_window(action["name"], capabilities):
        return action, None
    source = _owner_source(store, account["id"], event_id)
    if not source:
        raise ProviderError("calendar-plan-source-unavailable")
    followup = None
    question_version = _question_version(source[0]) if not revision else None
    if question_version is not None:
        with store.db() as db:
            followup = question_followup(db, account["id"], event_id, account["timezone"], question_version)
    if bound_question_answer and followup is None:
        raise ProviderError(
            "calendar-plan-needs-fresh-review"
            if question_version == DATE_FOLLOWUP_VERSION
            else "calendar-guest-question-unavailable"
            if question_version == GUEST_FOLLOWUP_VERSION
            else "calendar-clock-question-unavailable"
        )
    if action["name"] != NAME:
        # Legacy explicit payloads and host-normalized corrections do not need
        # model date arithmetic. Fresh inferred timestamps cannot use this path.
        keys = (
            ("time_min", "time_max")
            if action["name"] in {"calendar.availability", "calendar.list"}
            else ("start", "end")
        )
        if followup is not None or (not revision and _inline_day_repair(source[0]) is not None):
            raise ProviderError("calendar-plan-reference-required")
        if revision or all(
            type(action["arguments"].get(k)) is str
            and len(action["arguments"][k]) >= 20
            and action["arguments"][k] in source[0]
            for k in keys
        ):
            if action["name"] == "calendar.create" and not revision:
                check_create_invitees(source[0], action["arguments"])
            return action, None
        raise ProviderError("calendar-plan-reference-required")
    if not 0 <= store.clock() - source[1] < 86400:
        raise ProviderError("calendar-plan-needs-fresh-review")
    # A model-supplied zone alone cannot turn a changed default into owner intent.
    if type(action.get("arguments")) is not dict:
        raise ProviderError("invalid-calendar-plan")
    proposal = action["arguments"]
    if (
        not revision
        and followup is None
        and proposal.get("operation") == "calendar.create"
        and not _create_requested(source[0], proposal.get("summary"))
    ):
        raise ProviderError("calendar-create-request-unverified")
    try:
        effective, reference = (
            _effective_question_answer(action, followup[0])
            if followup is not None
            else _effective_action(
                action, source[0], source[1], account["timezone"], check_clock=not revision
            )
        )
    except (KeyError, TypeError, ValueError, OverflowError):
        raise ProviderError("invalid-calendar-plan") from None
    explicit_zone = effective["arguments"].get("timezone")
    zone_source = re.sub(r'"(?:[^"\\]|\\.)*"', " ", source[0])
    zone_source = re.sub(
        r"\b(?:summary|description)\s+(?:exactly|is|:)\s*[^.!?;\n]*", " ", zone_source, flags=re.IGNORECASE
    )
    if (
        source[2] != account["timezone"]
        and followup is None
        and not (
            type(explicit_zone) is str
            and re.search(r"(?<![\w/])" + re.escape(explicit_zone) + r"(?![\w/])", zone_source)
        )
    ):
        raise ProviderError(
            "calendar-plan-source-unavailable" if source[2] is None else "calendar-plan-timezone-changed"
        )
    compiled, metadata = compile_plan(
        effective,
        anchor=source[1],
        owner_timezone=account["timezone"],
        event_id=event_id,
        capabilities=capabilities,
        create_defaults=not revision,
        provider_time=source["provider_time"],
    )
    if compiled["name"] == "calendar.create" and not revision and followup is None:
        try:
            check_create_invitees(source[0], compiled["arguments"])
        except ProviderError:
            raise GuestListQuestion(effective["arguments"], compiled["arguments"], source[0]) from None
    metadata.update(
        proposal=deepcopy(action),
        anchor_reference=reference,
        source_digest=hashlib.sha256(source[0].encode()).hexdigest(),
    )
    if followup is not None:
        assert question_version is not None
        metadata["version"] = question_version
        metadata[_QUESTION_FIELDS[question_version]] = followup[1]
    return compiled, metadata


def validate_saved(
    metadata,
    name,
    arguments,
    *,
    event_id,
    source_created,
    source_text,
    owner_timezone,
    capabilities,
    followup=None,
    provider_time=None,
):
    """Check the host record against the same source and frozen date references."""
    try:
        expected_fields = {
            "version",
            "source_event_id",
            "anchor",
            "zone",
            "uses_owner_timezone",
            "proposal",
            "payload_digest",
            "anchor_reference",
            "source_digest",
        }
        if type(metadata) is not dict:
            raise ValueError()
        version = metadata["version"]
        question_field = _QUESTION_FIELDS.get(version)
        if question_field is not None:
            expected_fields.add(question_field)
        if set(metadata) != expected_fields:
            raise ValueError()
        if (
            type(metadata["version"]) is not int
            or metadata["version"] not in {2, VERSION, *_QUESTION_FIELDS}
            or metadata["source_event_id"] != event_id
            or metadata["anchor"] != source_created
        ):
            raise ValueError()
        if type(metadata["anchor"]) not in (int, float) or not math.isfinite(metadata["anchor"]):
            raise ValueError()
        if metadata["payload_digest"] != digest(name, arguments):
            raise ValueError()
        if type(metadata["uses_owner_timezone"]) is not bool or (
            metadata["uses_owner_timezone"] and metadata["zone"] != owner_timezone
        ):
            raise ValueError()
        if metadata["source_digest"] != hashlib.sha256(source_text.encode()).hexdigest():
            raise ValueError()
        if question_field is not None:
            if followup is None or metadata[question_field] != followup[1]:
                raise ValueError()
            effective, reference = _effective_question_answer(metadata["proposal"], followup[0])
        else:
            effective, reference = _effective_action(
                metadata["proposal"], source_text, source_created, metadata["zone"], version=version
            )
        if metadata["anchor_reference"] != reference:
            raise ValueError()
        resolved, proof = compile_plan(
            effective,
            anchor=source_created,
            owner_timezone=metadata["zone"],
            event_id=event_id,
            capabilities=capabilities,
            provider_time=provider_time,
        )
        if (
            resolved["name"] != name
            or proof["zone"] != metadata["zone"]
            or proof["uses_owner_timezone"] != metadata["uses_owner_timezone"]
        ):
            raise ValueError()
        keys = (
            ("time_min", "time_max")
            if name in {"calendar.availability", "calendar.list"}
            else ("start", "end", "timezone")
        )
        if any(resolved["arguments"].get(k) != arguments.get(k) for k in keys):
            raise ValueError()
        if question_field is not None and resolved["arguments"] != arguments:
            raise ValueError()
    except (AttributeError, KeyError, TypeError, ValueError, OverflowError, ProviderError):
        raise ProviderError("calendar-plan-needs-fresh-review") from None


def review_valid(db, account_id, action_id, name, arguments):
    # Browser-only exact review uses the immutable action digest and persisted
    # local proposal, never a synthesized carrier delivery record.
    row = db.execute(
        "SELECT args,action_digest FROM tasks WHERE id=? AND account_id=? AND kind='action'",
        (action_id, account_id),
    ).fetchone()
    if row is not None:
        task_args = json.loads(row["args"])
        if "local_review" in task_args:
            from .local_review import calendar_review_valid

            return calendar_review_valid(
                db, account_id, action_id, name, arguments, task_args, row["action_digest"]
            )
    reviews = db.execute(
        "SELECT args FROM tasks WHERE account_id=? AND kind='sms' AND json_extract(args,'$.calendar_review_action')=?",
        (account_id, action_id),
    ).fetchall()
    expected = digest(name, arguments)
    return bool(reviews) and all(
        json.loads(row[0]).get("calendar_review_digest") == expected for row in reviews
    )


def compile_plan(
    action, *, anchor, owner_timezone, event_id, capabilities, create_defaults=True, provider_time=None
):
    """Only the caller supplies the authenticated request anchor; model data cannot."""
    try:
        if action.get("name") != NAME or type(action.get("arguments")) is not dict:
            raise ValueError()
        plan = action["arguments"]
        if set(plan) - PROPERTIES.keys() or not {"operation", "day", "start_time", "end_time"} <= plan.keys():
            raise ValueError()
        operation = plan["operation"]
        if operation not in OPERATIONS or operation not in capabilities:
            raise ValueError()
        if type(anchor) not in (int, float) or not math.isfinite(anchor):
            raise ValueError()
        zone_name = plan.get("timezone", owner_timezone)
        if type(zone_name) is not str:
            raise ValueError()
        zone = ZoneInfo(zone_name)
        local_day = datetime.fromtimestamp(anchor, zone).date()
        provider_day = _provider_day(provider_time, zone)
        start_day = _agreed_day(plan["day"], local_day, provider_day)
        end_day = _agreed_day(plan["end_day"], local_day, provider_day) if "end_day" in plan else start_day
        start = _instant(start_day, plan["start_time"], zone, plan.get("start_offset"))
        end = _instant(end_day, plan["end_time"], zone, plan.get("end_offset"))
        maximum = 31 if operation in {"calendar.availability", "calendar.list"} else 366
        if not 0 < end.timestamp() - start.timestamp() <= maximum * 86400:
            raise ValueError()
        temporal = TEMPORAL_FIELDS
        if operation == "calendar.availability":
            allowed = {"calendar_ids", "calendar_id"}
            calendars = deepcopy(plan.get("calendar_ids", [plan.get("calendar_id", "primary")]))
            if "calendar_id" in plan and "calendar_ids" in plan and calendars != [plan["calendar_id"]]:
                raise ValueError()
            arguments = {
                "time_min": start.isoformat(),
                "time_max": end.isoformat(),
                "calendar_ids": calendars,
            }
        elif operation == "calendar.list":
            allowed = {"calendar_id"}
            arguments = {
                "time_min": start.isoformat(),
                "time_max": end.isoformat(),
                "calendar_id": plan.get("calendar_id", "primary"),
            }
        else:
            allowed = {"summary", "description", "attendees", "send_updates", "calendar_id"}
            if operation == "calendar.update":
                allowed |= {"event_id", "etag"}
            arguments = {k: deepcopy(v) for k, v in plan.items() if k in allowed}
            arguments.update(start=start.isoformat(), end=end.isoformat(), timezone=zone_name)
            # A correction inherits omitted fields from the original exact
            # payload in canonical_replacement; defaults must not replace them.
            if operation == "calendar.create" and create_defaults:
                arguments.setdefault("calendar_id", "primary")
                arguments.setdefault("attendees", [])
                arguments.setdefault("send_updates", "none")
        if set(plan) - temporal - allowed:
            raise ValueError()
        from .engine import validate_arguments

        validate_arguments(capabilities[operation]["parameters"], arguments)
        metadata = {
            "version": VERSION,
            "source_event_id": event_id,
            "anchor": anchor,
            "zone": zone_name,
            "uses_owner_timezone": "timezone" not in plan,
            "proposal": deepcopy(action),
            "payload_digest": digest(operation, arguments),
        }
        return {"name": operation, "arguments": arguments}, metadata
    except ProviderError:
        raise
    except (AttributeError, KeyError, TypeError, ValueError, OverflowError):
        raise ProviderError("invalid-calendar-plan") from None


def validate_dispatch(store, task):
    """Revalidate frozen intent. Never advance a saved relative date on reconnect."""
    metadata = task["args"].get("calendar_plan")
    if metadata is None:
        return  # Existing, already frozen provider-shaped records remain unchanged.
    try:
        account = store.account(task["account_id"])
        with store.db() as db:
            from .privacy import blocked

            if blocked(db, task["account_id"], metadata["source_event_id"]):
                raise ValueError()
            source = source_turn(db, task["account_id"], metadata["source_event_id"])
            saved = db.execute("SELECT args FROM tasks WHERE id=?", (task["id"],)).fetchone()
            linked = db.execute(
                "SELECT 1 FROM owner_action_links WHERE account_id=? AND event_id=? AND action_id=?",
                (task["account_id"], metadata["source_event_id"], task["id"]),
            ).fetchone()
            if not linked or not review_valid(
                db, task["account_id"], task["id"], task["args"]["name"], task["args"]["arguments"]
            ):
                raise ValueError()
            if metadata["version"] == PREPROPOSAL_REPAIR_VERSION:
                if not saved or json.loads(saved[0]) != task["args"]:
                    raise ValueError()
                store._calendar_proof(
                    db,
                    task["account_id"],
                    metadata["source_event_id"],
                    task["args"]["name"],
                    task["args"]["arguments"],
                    metadata,
                )
                return
            followup = question_followup(
                db, task["account_id"], metadata["source_event_id"], account["timezone"], metadata["version"]
            )
        if not source or not saved or json.loads(saved[0]) != task["args"] or source[1] != metadata["anchor"]:
            raise ValueError()
        from .google import CAPABILITIES

        validate_saved(
            metadata,
            task["args"]["name"],
            task["args"]["arguments"],
            event_id=metadata["source_event_id"],
            source_created=source[1],
            source_text=source[0],
            owner_timezone=account["timezone"],
            capabilities=CAPABILITIES,
            followup=followup,
            provider_time=source["provider_time"],
        )
        if not 0 <= store.clock() - metadata["anchor"] < 86400:
            raise ValueError()
    except (KeyError, TypeError, ValueError, OverflowError, ProviderError):
        raise ProviderError("calendar-plan-needs-fresh-review") from None
