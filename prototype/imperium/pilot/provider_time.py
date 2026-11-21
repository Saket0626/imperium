"""Bound the age of provider-originated conversational text."""

from datetime import datetime
import re


_RFC3339 = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}"
    r"(?:\.[0-9]{1,9})?(?:Z|[+-][0-9]{2}:[0-5][0-9])\Z"
)
_FRESH_SECONDS = 300
_CLOCK_SKEW_SECONDS = 30


def parse_provider_time(value):
    if type(value) is not str or len(value) > 35 or not _RFC3339.fullmatch(value):
        return None
    try:
        return datetime.fromisoformat(value).timestamp()
    except (ValueError, OSError, OverflowError):
        return None


def fresh_provider_time(created, now):
    return type(created) in (int, float) and -_CLOCK_SKEW_SECONDS <= now - created <= _FRESH_SECONDS


def fresh_provider_window(now):
    return now - _FRESH_SECONDS, now + _CLOCK_SKEW_SECONDS
