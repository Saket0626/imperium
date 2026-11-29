"""Open intervals proven by one complete saved Calendar free/busy receipt.

This pure presentation does not choose a meeting time, contact anyone,
refresh a provider, or establish current availability outside the checked
calendars. Open intervals are the exact complement, not suggested slots.
"""

from datetime import timezone
import re
from zoneinfo import ZoneInfo

from .profiles import timezone_label
from .receipts import _instant, _range, _spoken_context, _spoken_day, verified_availability_window


_EXPLICIT = re.compile(r"(?:show )?open times (?:for|from) calendar check ([a-f0-9]{32})", re.I)
_FOLLOWUP = re.compile(
    r"(?:what|which) (?:open|free|available) (?:times|windows) (?:did|does) "
    r"(?:that|the|my last|the last|your last) (?:calendar )?check show"
    r"|(?:when was i free|what times was i free) (?:according to|in) "
    r"(?:that|the|my last|the last|your last) (?:calendar )?check"
    r"|(?:show|list)(?: me)? (?:the )?(?:open|free|available) (?:times|windows) "
    r"(?:from|in) (?:that|the|my last|the last|your last) (?:calendar )?check",
    re.I,
)


def _normalized(text):
    if type(text) is not str or len(text) > 200 or any(c in text for c in "\r\n\x00"):
        return ""
    return " ".join(text.strip().rstrip(".!?").split())


def recognizes(text):
    candidate = _normalized(text)
    return bool(_FOLLOWUP.fullmatch(candidate) or _EXPLICIT.fullmatch(candidate))


def names_calendar(text):
    return recognizes(text) and re.search(r"\bcalendar\b", _normalized(text), re.I) is not None


def explicit_id(text):
    matched = _EXPLICIT.fullmatch(_normalized(text))
    return matched[1].lower() if matched else None


def _utc(value):
    return _instant(value).astimezone(timezone.utc)


def open_intervals(receipt, arguments, *, created, now):
    """Require exact bounds, positive same-provider evidence, each calendar,
    complete busy rows, and the actual observation timestamp. Return UTC
    half-open intervals clipped to the exact reviewed requested window.
    """
    if (
        type(receipt) is not dict
        or receipt.get("provider") != "google"
        or receipt.get("operation") != "calendar.availability"
        or receipt.get("verified") is not True
        or "external_id" not in receipt
        or receipt.get("external_id") is not None
        or type(receipt.get("data")) is not dict
        or type(arguments) is not dict
    ):
        raise ValueError("availability-evidence")
    observed = _utc(receipt["retrieved_at"])
    if not created <= observed.timestamp() <= now + 1:
        raise ValueError("availability-observation")
    data = receipt["data"]
    bound = tuple(value.astimezone(timezone.utc) for value in verified_availability_window(data))
    low, high = _utc(arguments["time_min"]), _utc(arguments["time_max"])
    if bound != (low, high) or high <= low or (high - low).total_seconds() > 31 * 86400:
        raise ValueError("availability-bounds")
    requested = arguments.get("calendar_ids", ["primary"])
    calendars = data.get("calendars")
    if (
        type(requested) is not list
        or not 1 <= len(requested) <= 10
        or any(type(value) is not str or not value for value in requested)
        or len(set(requested)) != len(requested)
        or type(calendars) is not dict
        or set(calendars) != set(requested)
    ):
        raise ValueError("availability-calendars")
    conflicts = []
    for calendar in calendars.values():
        if (
            type(calendar) is not dict
            or calendar.get("errors")
            or type(calendar.get("busy")) is not list
            or len(calendar["busy"]) > 1000
        ):
            raise ValueError("availability-incomplete")
        for period in calendar["busy"]:
            if type(period) is not dict:
                raise ValueError("availability-interval")
            start, end = _utc(period["start"]), _utc(period["end"])
            if end <= start:
                raise ValueError("availability-interval")
            if start < high and end > low:
                conflicts.append((max(start, low), min(end, high)))
    openings = []
    cursor = low
    for start, end in sorted(conflicts):
        if start > cursor:
            openings.append((cursor, start))
        cursor = max(cursor, end)
    if cursor < high:
        openings.append((cursor, high))
    return low, high, observed, openings


def render(receipt, arguments, *, created, now, zone_name, profile, spoken=False, limit=2):
    low, high, observed, openings = open_intervals(receipt, arguments, created=created, now=now)
    zone = ZoneInfo(zone_name)
    checked = observed.astimezone(zone)
    window = _range(low.isoformat(), high.isoformat(), zone, spoken=spoken)
    if spoken:
        observed_clock = (
            ("midnight" if checked.hour == 0 else "noon")
            if checked.minute == 0 and checked.hour in (0, 12)
            else (
                f"{checked.hour % 12 or 12}"
                + (f":{checked.minute:02d}" if checked.minute else "")
                + (" a.m." if checked.hour < 12 else " p.m.")
            )
        )
        observed_when = f"{_spoken_day(checked)} at {observed_clock} {timezone_label(checked, zone_name)}"
    else:
        observed_when = f"{checked:%a, %b} {checked.day}, {checked.year} at {checked:%I:%M %p %Z}"
    lead = {
        "butler": f"The saved check of your selected calendars covered {window}.",
        "robotic": f"Saved check of selected calendars: {window}.",
        "friend": f"I checked your selected calendars for {window}.",
    }[profile]
    # Full window once; compact same-day spoken subranges use this verified
    # zone/date only, preserving distinct offsets if clocks change.
    reference = _spoken_context(low, high, zone) if spoken else None
    periods = [
        _range(a.isoformat(), b.isoformat(), zone, spoken=spoken, reference=reference)
        for a, b in openings[:limit]
    ]
    if not periods:
        detail = "There was no open time in that window."
    elif len(openings) == 1 and openings[0] == (low, high):
        detail = "No busy time was returned anywhere in that window."
    else:
        detail = "Open times: " + "; ".join(periods) + "."
        if len(openings) > limit:
            detail += f" {limit} of {len(openings)} shown; see the availability result in activity for the full busy record."
    return (
        f"{lead} {detail} Checked {observed_when}; not a fresh availability check.",
        observed,
    )
