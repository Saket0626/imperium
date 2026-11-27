"""Exact time binding for local reminders; the model may propose reminder text.

This deliberately recognizes bounded unambiguous temporal expressions only.
The authenticated owner's message, saved timezone and intake timestamp, not
model-guessed AM/PM or a late inference timestamp, determine the scheduled time.
The exact proposed text/time still need separate review and approval.
"""

from datetime import date, datetime, time, timedelta, timezone
import re
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .contracts import ProviderError
from .policy import unquoted_instructions
from .quick_replies import _DURATION, _parse_duration, _converted_duration, _WORD_VALUES


_ISO = re.compile(
    r"\b\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2}(?:\.\d{1,6})?)?(?:Z|[+-]\d{2}:\d{2})(?![\w:])", re.I
)
_RELATIVE = re.compile(rf"\bin\s+({_DURATION})(?=\s*(?:to\b|about\b|with\b|[,.!?;]|$))", re.I)
_NUMBER_WORDS = "|".join(_WORD_VALUES)
_DAYS = re.compile(rf"\bin\s+([1-9][0-9]{{0,2}}|{_NUMBER_WORDS})\s+days?\b", re.I)
_WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
_DAY = re.compile(
    r"\b(today|tomorrow|(?:next\s+)?(?:" + "|".join(_WEEKDAYS) + r")|\d{4}-\d{2}-\d{2})\b", re.I
)
_CLOCK = re.compile(
    r"\bat\s+(noon|midnight|(?P<hour>[0-9]{1,2})(?::(?P<minute>[0-9]{2}))?\s*(?P<period>[ap]\.?\s*m\.?)?)",
    re.I,
)
_OTHER_ZONE = re.compile(
    r"\b(?:UTC|GMT|[CEMP][SD]T|central\s+time|eastern\s+time|pacific\s+time|mountain\s+time|time\s*zone|[A-Za-z]+/[A-Za-z_]+)\b",
    re.I,
)
_ALTERNATE_TIME = re.compile(
    r"\b(?:or|and)\s+(?:at\s+)?(?:noon|midnight|\d{1,2}(?::\d{2})?\s*(?:[ap]\.?\s*m\.?))\b", re.I
)


def question(error):
    return {
        "reminder-date-needed": "Which date should I use for the reminder?",
        "reminder-clock-needed": "What time should I use, including AM or PM?",
        "reminder-time-zone-needed": "Which exact time zone or UTC offset should I use for the reminder?",
        "reminder-conflicting-time": "Which one exact date and time should I use for the reminder?",
        "reminder-time-invalid": "That time is past, ambiguous, or unavailable. Please give a future date and time.",
    }.get(error.code, "When should I remind you? Please give a date and time, or a duration from now.")


def _local_instant(day, clock, zone):
    naive = datetime.combine(day, clock)
    first = naive.replace(tzinfo=zone, fold=0)
    second = naive.replace(tzinfo=zone, fold=1)
    if (
        first.utcoffset() != second.utcoffset()
        or first.astimezone(timezone.utc).astimezone(zone).replace(tzinfo=None) != naive
    ):
        raise ProviderError("reminder-time-invalid")
    return first


def bind(text, args, *, arrival, timezone_name):
    """Return canonical exact args or an honest clarification code."""
    if (
        type(text) is not str
        or type(args) is not dict
        or set(args) != {"at", "text"}
        or not isinstance(args["text"], str)
    ):
        raise ProviderError("invalid-reminder")
    instructions = " ".join(unquoted_instructions(text).split())
    # When a complete reminder time precedes an explicit purpose/body, the
    # reminder content is not a second scheduling instruction.
    head = re.split(r"\s+(?:to|with|about)\s+", instructions, maxsplit=1, flags=re.I)[0]
    if (
        _ISO.search(head)
        or _RELATIVE.search(head)
        or _DAYS.search(head)
        or (_DAY.search(head) and _CLOCK.search(head))
    ):
        instructions = head
    instructions = re.sub(re.escape(timezone_name), "", instructions, flags=re.I)
    lower = instructions.casefold()
    try:
        zone = ZoneInfo(timezone_name)
        anchor = datetime.fromtimestamp(arrival, zone)
        iso = _ISO.findall(instructions)
        relative = list(_RELATIVE.finditer(lower))
        days = list(_DAYS.finditer(lower))
        if len(iso) + len(relative) + len(days) > 1 or _ALTERNATE_TIME.search(lower):
            raise ProviderError("reminder-conflicting-time")
        if iso:
            remaining = _ISO.sub("", instructions)
            if _DAY.search(remaining) or _CLOCK.search(remaining) or _OTHER_ZONE.search(remaining):
                raise ProviderError("reminder-conflicting-time")
            target = datetime.fromisoformat(iso[0].upper().replace("Z", "+00:00"))
        elif relative or days:
            if _DAY.search(lower) or _CLOCK.search(lower) or _OTHER_ZONE.search(instructions):
                raise ProviderError("reminder-conflicting-time")
            if relative:
                terms = _parse_duration(relative[0][1])
                if not terms:
                    raise ProviderError("reminder-time-invalid")
                seconds = sum(_converted_duration(terms, "second"))
                if seconds.denominator != 1:
                    raise ProviderError("reminder-time-invalid")
                delta = timedelta(seconds=int(seconds))
            else:
                value = days[0][1]
                delta = timedelta(days=int(value) if value.isdigit() else _WORD_VALUES[value])
            target = (anchor.astimezone(timezone.utc) + delta).astimezone(zone)
        else:
            if _OTHER_ZONE.search(instructions):
                raise ProviderError("reminder-time-zone-needed")
            dates = _DAY.findall(lower)
            clocks = list(_CLOCK.finditer(lower))
            if len(dates) > 1 or len(clocks) > 1:
                raise ProviderError("reminder-conflicting-time")
            if not dates:
                raise ProviderError("reminder-date-needed")
            if not clocks:
                raise ProviderError("reminder-clock-needed")
            given = dates[0]
            if given == "today":
                day = anchor.date()
            elif given == "tomorrow":
                day = anchor.date() + timedelta(days=1)
            elif given.removeprefix("next ") in _WEEKDAYS:
                weekday = _WEEKDAYS.index(given.removeprefix("next "))
                offset = (weekday - anchor.weekday()) % 7
                if given.startswith("next ") and offset or not offset and not given.startswith("next "):
                    raise ProviderError("reminder-date-needed")
                day = anchor.date() + timedelta(days=offset or 7)
            else:
                day = date.fromisoformat(given)
            matched = clocks[0]
            if matched[1] == "noon":
                clock = time(12)
            elif matched[1] == "midnight":
                clock = time(0)
            else:
                raw = matched["hour"]
                hour = int(raw)
                minute = int(matched["minute"] or 0)
                period = matched["period"]
                if period:
                    if not 1 <= hour <= 12:
                        raise ValueError
                    hour = hour % 12 + (12 if period.startswith("p") else 0)
                elif hour < 13 and not (raw.startswith("0") and matched["minute"] is not None):
                    raise ProviderError("reminder-clock-needed")
                clock = time(hour, minute)
            target = _local_instant(day, clock, zone)
        if not arrival < target.timestamp() < arrival + 366 * 86400:
            raise ProviderError("reminder-time-invalid")
        return {"at": target.isoformat(), "text": args["text"]}
    except (ValueError, TypeError, OverflowError, OSError, ZoneInfoNotFoundError):
        raise ProviderError("reminder-time-invalid") from None
