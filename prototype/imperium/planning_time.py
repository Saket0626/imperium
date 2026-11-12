"""Explicit planning times, not an ICS/NLP parser or a complete planner.

Dates stay dates. Instants require explicit offsets or validated local times.
UTC results make elapsed arithmetic independent of wall-clock DST arithmetic.
"""
from datetime import date, datetime, timedelta, timezone
import re
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}\Z")
_CLOCK = re.compile(r"[0-9]{2}:[0-9]{2}:[0-9]{2}\Z")
_INSTANT = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(Z|[+-][0-9]{2}:[0-9]{2})\Z")


class TimeFault(ValueError):
    """A bounded interpretation reason, never source content."""


def parse_date(value):
    if type(value) is not str or not _DATE.fullmatch(value):
        raise TimeFault("date-format")
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise TimeFault("date-format") from None


def reviewed_day_window(day, zone, now, *, include_past=False):
    """Resolve one explicit local date. Only the deadline view includes past dates."""
    requested = parse_date(day)
    tz = _zone(zone)
    today = now.astimezone(tz).date()
    first_offset = -7 if include_past else 0
    if not first_offset <= (requested - today).days <= 7:
        raise TimeFault("planning-day-range")
    try:
        next_day = (requested + timedelta(days=1)).isoformat()
        first = resolve_local(day, "00:00:00", zone)
        end = resolve_local(next_day, "00:00:00", zone)
    except OverflowError:
        raise TimeFault("planning-day-range") from None
    start = first if requested < today else max(now, first)
    if end <= start:
        raise TimeFault("planning-day-range")
    return first, start, end


def reviewed_day_free_interval(day, zone, start_local, end_local, window):
    """Convert one explicitly supplied same-day interval without guessing DST folds."""
    for value in (start_local, end_local):
        if type(value) is not str or re.fullmatch(r"[0-9]{2}:[0-9]{2}", value) is None:
            raise TimeFault("clock-format")
    _, available_start, day_end = window
    start = resolve_local(day, start_local + ":00", zone)
    end = day_end if end_local == "24:00" else resolve_local(day, end_local + ":00", zone)
    if not available_start <= start < end <= day_end:
        raise TimeFault("planning-free-time-range")
    return {"start": start.isoformat().replace("+00:00", "Z"),
            "end": end.isoformat().replace("+00:00", "Z")}


def _clock(value):
    if type(value) is not str or not _CLOCK.fullmatch(value):
        raise TimeFault("clock-format")
    if int(value[:2]) > 23 or int(value[3:5]) > 59 or int(value[6:]) > 59:
        raise TimeFault("clock-format")


def _zone(name):
    if type(name) is not str or not 1 <= len(name) <= 80:
        raise TimeFault("zone")
    try:
        return ZoneInfo(name)
    except (ValueError, ZoneInfoNotFoundError):
        raise TimeFault("zone") from None


def parse_instant(value, zone):
    """Strict ISO seconds; zone=None accepts the source's known offset alone.

    A named zone asserts agreement with the supplied wall time and offset;
    it does not reinterpret an instant into a guessed school timezone.
    """
    if type(value) is not str or not _INSTANT.fullmatch(value):
        raise TimeFault("instant-format")
    _clock(value[11:19])
    suffix = _INSTANT.fullmatch(value).group(1)
    # RFC3339 allows this known-UTC/unknown-local-offset form. This narrow
    # profile declines it rather than losing the unknown-local distinction.
    if suffix == "-00:00":
        raise TimeFault("unknown-offset")
    if suffix != "Z" and (int(suffix[1:3]) > 23 or int(suffix[4:]) > 59):
        raise TimeFault("instant-format")
    try:
        parsed = datetime.fromisoformat(value[:-1] + "+00:00" if suffix == "Z" else value)
        utc = parsed.astimezone(timezone.utc)
        if zone is not None:
            local = utc.astimezone(_zone(zone))
            if (local.replace(tzinfo=None) != parsed.replace(tzinfo=None)
                    or local.utcoffset() != parsed.utcoffset()):
                raise TimeFault("offset-zone-mismatch")
        return utc
    except (ValueError, OverflowError) as error:
        if isinstance(error, TimeFault):
            raise
        raise TimeFault("instant-format") from None


def resolve_local(day, clock, zone, fold=None):
    """Reject gaps; ambiguous times need explicit earlier(0)/later(1) choice.

    Never infer the machine's timezone, current date or end-of-day time.
    Nonambiguous times reject fold=1 as an invalid instance.
    """
    parsed_day = parse_date(day)
    _clock(clock)
    if fold is not None and (type(fold) is not int or fold not in (0, 1)):
        raise TimeFault("fold")
    tz = _zone(zone)
    try:
        wall = datetime.fromisoformat(parsed_day.isoformat() + "T" + clock)
        candidates = {}
        for choice in (0, 1):
            instant = wall.replace(tzinfo=tz, fold=choice).astimezone(timezone.utc)
            returned = instant.astimezone(tz)
            if returned.replace(tzinfo=None) == wall and returned.fold == choice:
                candidates[choice] = instant
    except (ValueError, OverflowError):
        raise TimeFault("clock-format") from None
    if not candidates:
        raise TimeFault("missing-local-time")
    if len(candidates) == 2 and fold is None:
        raise TimeFault("ambiguous-local-time")
    choice = 0 if fold is None else fold
    if choice not in candidates:
        raise TimeFault("fold")
    return candidates[choice]
