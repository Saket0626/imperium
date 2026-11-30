"""Minimal identity and eligibility for exact personal Calendar time-only updates."""

from datetime import datetime, timezone
from hashlib import sha256
import json
import re
import unicodedata
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

_ID = re.compile(r"[A-Za-z0-9_-]{1,1024}\Z")


def _literal(value, limit):
    return (
        type(value) is str
        and 0 < len(value) <= limit
        and bool(value.strip())
        and all(c in "\u200c\u200d" or not unicodedata.category(c).startswith("C") for c in value)
    )


def _point(value):
    if type(value) is not dict or "date" in value or not _literal(value.get("dateTime"), 80):
        raise ValueError()
    instant = datetime.fromisoformat(value["dateTime"].replace("Z", "+00:00"))
    if instant.tzinfo is None or instant.utcoffset() is None:
        raise ValueError()
    zone = value.get("timeZone")
    if zone is not None:
        if not _literal(zone, 128):
            raise ValueError()
        ZoneInfo(zone)
    return {"instant": instant.astimezone(timezone.utc).isoformat(), "zone": zone}


def snapshot(event, *, projected=False):
    """No guests, nondefault/recurring/locked events, all-day or non-self organizers."""
    try:
        if (
            type(event) is not dict
            or type(event.get("id")) is not str
            or not _ID.fullmatch(event["id"])
            or not _literal(event.get("etag"), 256)
            or not _literal(event.get("summary"), 200)
            or event.get("status") != "confirmed"
            or type(event.get("organizer")) is not dict
            or event["organizer"].get("self") is not True
            or event.get("attendees", []) != []
            or event.get("attendeesOmitted", False) is not False
            or event.get("eventType", "default") != "default"
            or event.get("locked", False) is not False
            or event.get("recurrence")
            or event.get("recurringEventId")
            or event.get("originalStartTime")
        ):
            return None
        start, end = _point(event["start"]), _point(event["end"])
        if datetime.fromisoformat(end["instant"]) <= datetime.fromisoformat(start["instant"]):
            return None
        value = {
            "event_id": event["id"],
            "etag": event["etag"],
            "summary": event["summary"],
            "start": start,
            "end": end,
        }
        if projected and event.get("personal_reschedule_digest") != digest(value):
            return None
        return value
    except (
        TypeError,
        ValueError,
        KeyError,
        AttributeError,
        OverflowError,
        UnicodeError,
        ZoneInfoNotFoundError,
    ):
        return None


def digest(snapshot):
    return sha256(
        json.dumps(
            snapshot, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False
        ).encode("utf-8")
    ).hexdigest()
