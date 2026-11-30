"""Exact everyday date/time conversion between explicit local IANA zone keys."""

from datetime import datetime, timezone
from functools import lru_cache
import re
import zoneinfo

from .profiles import effective_profile
from .quick_replies import QuickReply
from .studio_calendar_entry import VERSION as WALL_VERSION, wall_time

VERSION = "vance-offline-timezone-conversion-v1"
ROUTE = "offline-timezone-conversion"
CLARIFY = "offline-timezone-clarification"
UNSUPPORTED = "offline-timezone-unsupported"

# Explicit ISO date, exact 24-hour two-digit HH:MM, or explicit AM/PM.
# A named IANA key is validated independently, not guessed from this grammar.
_DATE = r"(?P<date>[0-9]{4}-[0-9]{2}-[0-9]{2})"
_CLOCK24 = r"(?:[01][0-9]|2[0-3]):[0-5][0-9]"
_MERIDIEM = r"(?:a\.?m\.?|p\.?m\.?)"
_CLOCK12 = rf"(?:0?[1-9]|1[0-2])(?::[0-5][0-9])? ?{_MERIDIEM}"
_CLOCK = rf"(?P<clock>{_CLOCK12}|{_CLOCK24})"
_ZONE = r"[A-Za-z][A-Za-z0-9_+/-]{0,79}"
_PREFIX = r"(?:(?:(?:can|could|would) you(?: please)? |please )?convert(?: the time)? |what time is |what(?: is|'s) )?"
_SOURCE = rf"(?:in |from )?(?P<src>{_ZONE})(?: (?P<choice>first|second) occurrence)?"
_DEST = rf"(?:to|into|in) (?P<dst>{_ZONE})"
_DATE_FIRST = re.compile(rf"{_PREFIX}{_DATE}(?:T| at | ){_CLOCK} {_SOURCE} {_DEST}", re.I | re.ASCII)
_CLOCK_FIRST = re.compile(
    rf"(?:(?:(?:can|could|would) you(?: please)? |please )?convert(?: the time)? |what time is |what(?: is|'s) |at |if it's )?{_CLOCK} on {_DATE} {_SOURCE}(?:,? what time is it in | (?:to|into|in) )(?P<dst>{_ZONE})",
    re.I | re.ASCII,
)
_IANA = re.compile(r"(?:UTC|[A-Za-z][A-Za-z0-9_+-]*(?:/[A-Za-z0-9_+-]+){1,3})\Z", re.ASCII)
_AMPM = re.compile(
    rf"(?P<hour>0?[1-9]|1[0-2])(?::(?P<minute>[0-5][0-9]))? ?(?P<meridiem>{_MERIDIEM})\Z", re.I | re.ASCII
)
_CLOCK_HINT = re.compile(rf"[0-9]{{1,2}}:[0-9]{{2}}|[0-9]{{1,2}} ?{_MERIDIEM}(?![A-Za-z])", re.I | re.ASCII)
_DATE_HINT = re.compile(r"[0-9]{4}-[0-9]{1,2}-[0-9]{1,2}|[0-9]{1,2}/[0-9]{1,2}/[0-9]{2,4}", re.ASCII)
_ZONE_HINT = re.compile(
    r"[A-Za-z][A-Za-z0-9_+-]*/[A-Za-z0-9_+/-]+|\b(?:UTC|GMT|CST|CDT|EST|EDT|PST|PDT|MST|MDT|IST|BST|time ?zone)\b",
    re.I | re.ASCII,
)
_CONVERT = re.compile(r"\bconvert\b", re.I | re.ASCII)
_QUESTION = re.compile(r"^(?:what time is |what(?: is|'s) |at |if it's |[0-9]{4}-)", re.I | re.ASCII)
_TIME_QUESTION = re.compile(r"^(?:what time is |at |if it's )", re.I | re.ASCII)
_RELATION = re.compile(r"\b(?:in|to|into|from)\b", re.I | re.ASCII)
_RESTRICTED = re.compile(
    r"\b(?:mission|spacecraft|flight|dive|diving|scuba|decompression|life[- ]support|navigation|oxygen|"
    r"medication|medicine|dose|medical|clinical|emergency|launch|landing|weapon|ballistic)\b",
    re.I | re.ASCII,
)
_MIXED = re.compile(
    r"\b(?:and|then) (?:send|text|email|schedule|book|remind|approve|update|call|create|delete)\b",
    re.I | re.ASCII,
)
_FOLD_ONLY = re.compile(r"(?:first|second) occurrence\Z", re.I | re.ASCII)
_MONTHS = (
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
)
_ERRORS = (ValueError, TypeError, KeyError, OverflowError, OSError, zoneinfo.ZoneInfoNotFoundError)


def _normalize(text):
    if (
        type(text) is not str
        or not text.strip()
        or len(text) > 240
        or any(ord(c) < 32 or 127 <= ord(c) <= 159 for c in text)
    ):
        return None
    normalized = re.sub(r" +", " ", text.strip().replace("’", "'"))
    return re.sub(r",? please$", "", normalized.rstrip(".?!").strip(), flags=re.I | re.ASCII)


def _intent(text):
    clock = bool(_CLOCK_HINT.search(text))
    date = bool(_DATE_HINT.search(text))
    zone = bool(_ZONE_HINT.search(text))
    relation = bool(_RELATION.search(text))
    return bool(
        (_CONVERT.search(text) and (clock or date or (zone and relation)))
        or (_QUESTION.search(text) and zone and (clock or date))
        or (_TIME_QUESTION.search(text) and (clock or date) and relation)
        or (clock and _CLOCK_HINT.match(text) and len(_RELATION.findall(text)) >= 2)
    )


@lru_cache(maxsize=1)
def _available_zones():
    # Exact IANA spellings even on hosts with a case-insensitive filesystem.
    return frozenset(zoneinfo.available_timezones())


def _named_zone(value):
    return bool(_IANA.fullmatch(value) and value in _available_zones())


def _rules_version():
    # On Windows with no system TZPATH, ZoneInfo's data source is the local
    # tzdata package. With an OS path, don't guess which release was used.
    if zoneinfo.TZPATH:
        return None
    try:
        import tzdata

        release = tzdata.IANA_VERSION
        return release if re.fullmatch(r"[0-9]{4}[a-z]+", release, re.ASCII) else None
    except (ImportError, AttributeError, TypeError):
        return None


def _clock(text):
    if re.fullmatch(_CLOCK24, text, re.ASCII):
        return text
    match = _AMPM.fullmatch(text)
    if not match:
        raise ValueError("clock")
    hour = int(match["hour"]) % 12 + (12 if match["meridiem"].casefold().startswith("p") else 0)
    return f"{hour:02d}:{int(match['minute'] or '0'):02d}"


def _offset(local):
    delta = local.utcoffset()
    if delta is None or delta.total_seconds() % 60:
        raise ValueError("non-minute-offset")
    minute = int(delta.total_seconds() // 60)
    h, m = divmod(abs(minute), 60)
    return f"UTC{'+' if minute >= 0 else '-'}{h:02d}:{m:02d}"


def _when(local):
    if local.second or local.microsecond:
        raise ValueError("non-minute-local-time")
    day = f"{_MONTHS[local.month - 1]} {local.day}, {local.year:04d}"
    return f"{day} at {local.hour % 12 or 12}:{local.minute:02d} {'AM' if local.hour < 12 else 'PM'}"


def _utc_stamp(utc):
    if utc.second or utc.microsecond:
        raise ValueError("non-minute-utc")
    return f"{utc.date().isoformat()} {utc.hour:02d}:{utc.minute:02d} UTC"


def _zoned(local, name, choice):
    occurrence = "" if choice == "only" else f", {choice} occurrence"
    return f"{_when(local)} in {name} ({_offset(local)}{occurrence})"


def _clarify(text):
    return QuickReply(text, CLARIFY)


def _unsupported():
    return QuickReply(
        "I only convert one ordinary date and time between explicitly named local timezones. I didn't calculate operational or medical timing, schedule anything or send a message.",
        UNSUPPORTED,
    )


def _format_clarification():
    return _clarify(
        "Please give a date as YYYY-MM-DD, a 24-hour HH:MM or explicit AM/PM time, and both exact IANA zones. For example: Convert 2026-12-01 15:30 America/Chicago to Europe/London."
    )


def answer(text, preferences, *, channel="voice"):
    """Local installed rules only. No current-clock, provider or action inference."""
    normalized = _normalize(text)
    if normalized is None:
        return _unsupported() if type(text) is str and _intent(text[:240]) else None
    if _FOLD_ONLY.fullmatch(normalized):
        return _clarify(
            "Please restate the full exact date, time and both IANA zones, with first occurrence or second occurrence after the source zone."
        )
    match = _DATE_FIRST.fullmatch(normalized) or _CLOCK_FIRST.fullmatch(normalized)
    if not match and not _intent(normalized):
        return None
    if _RESTRICTED.search(normalized) or _MIXED.search(normalized):
        return _unsupported()
    if match is None:
        return _format_clarification()
    day, src, choice = match["date"], match["src"], match["choice"]
    choice = choice.casefold() if choice else None
    dest = match["dst"]
    try:
        if not isinstance(dest, str) or not _named_zone(src) or not _named_zone(dest):
            return _clarify(
                "Please specify both exact, case-sensitive IANA timezone names, such as America/Chicago and Europe/London, or UTC. I can't infer abbreviations or city names."
            )
        clock = _clock(match["clock"])
        initial = wall_time(day, clock, src)
        if initial is None:
            return _clarify(
                "I couldn't resolve that exact date and time with the installed timezone rules. Please check the date, time and timezone."
            )
        if initial["status"] == "nonexistent":
            return _clarify(
                f"That local time does not exist in {src} on {day} because the clock changes. Please choose another exact local time."
            )
        if initial["status"] == "ambiguous" and choice is None:
            candidates = []
            for item in initial["choices"]:
                local = datetime.fromisoformat(item["instant"])
                candidates.append(
                    f"{item['choice']} occurrence: {_offset(local)} ({_utc_stamp(datetime.fromisoformat(item['utc']))})"
                )
            return _clarify(
                f"That time occurs twice in {src}. {'; '.join(candidates)}. Restate the full conversion with first occurrence or second occurrence after the source zone."
            )
        if initial["status"] == "ready" and choice is not None:
            return _clarify(
                "That local time is not repeated. Please restate the conversion without an occurrence choice."
            )
        resolved = wall_time(day, clock, src, choice) if choice else initial
        if not resolved or resolved["status"] != "ready" or not resolved["selected"]:
            raise ValueError("source-unconfirmed")
        selected = resolved["selected"]
        utc = datetime.fromisoformat(selected["utc"])
        source_local = datetime.fromisoformat(selected["instant"])
        if utc.tzinfo is None or utc.utcoffset() != timezone.utc.utcoffset(utc):
            raise ValueError("utc-unconfirmed")
        target_local = utc.astimezone(zoneinfo.ZoneInfo(dest))
        target_clock = f"{target_local.hour:02d}:{target_local.minute:02d}"
        if target_local.second or target_local.microsecond:
            raise ValueError("non-minute-target")
        target = wall_time(target_local.date().isoformat(), target_clock, dest)
        target_match = (
            [item for item in target["choices"] if item["utc"] == selected["utc"]] if target else []
        )
        if len(target_match) != 1:
            raise ValueError("target-unconfirmed")
        source_text = _zoned(source_local, src, selected["choice"])
        target_text = _zoned(target_local, dest, target_match[0]["choice"])
        profile = effective_profile(preferences, channel)
        phrase = {
            "butler": f"{source_text} corresponds to {target_text}.",
            "robotic": f"{source_text} equals {target_text}.",
            "friend": f"{source_text} is {target_text}.",
        }[profile]
        reply = f"{phrase} UTC instant: {_utc_stamp(utc)}. Installed timezone rules; not checked live."
        source = {
            "kind": ROUTE,
            "version": VERSION,
            "resolver": WALL_VERSION,
            "rules": "installed-local-IANA-zoneinfo",
            "rule_release": _rules_version(),
            "source_zone": src,
            "target_zone": dest,
            "source_occurrence": selected["choice"],
            "target_occurrence": target_match[0]["choice"],
            "minute_precision": True,
        }
        return QuickReply(reply, ROUTE, (source,))
    except _ERRORS:
        return _clarify(
            "I couldn't verify this conversion exactly using the installed timezone data. Please check the date, time and both exact IANA zones."
        )


def record_timing(timings, reply):
    if timings is not None:
        timings.update(reply_route=f"{VERSION}:{reply.route}", fact_sources=list(reply.sources))
