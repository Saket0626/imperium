"""Current owner-local contact quiet hours and read-only check-in schedule truth."""

from datetime import datetime
import json
import re
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .company_controls import settings_db, _checkin_route
from .policy import contact_decision
from .profiles import update_preferences
from .store import encode, utc
from .studio_reference_shelf import _eligible, _ERRORS, _time


VERSION = "studio-quiet-hours-v1"
CHECKIN_VERSION = "studio-checkin-schedule-v1"
_CLOCK = re.compile(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]\Z")
_REASONS = (
    "allowed",
    "quiet-hours",
    "channel-not-preferred",
    "temporary-restriction",
    "invalid-policy",
    "urgent-exception",
)


def _clock(value):
    return type(value) is str and _CLOCK.fullmatch(value) is not None


def _zone(value):
    if type(value) is not str or not 1 <= len(value) <= 64:
        return False
    try:
        ZoneInfo(value)
        return True
    except (ValueError, ZoneInfoNotFoundError):
        return False


def _saved(preferences, timezone):
    if not _zone(timezone) or preferences.get("timezone") != timezone:
        return None
    start, end = preferences.get("quiet_start"), preferences.get("quiet_end")
    if start is None and end is None:
        mode = "off"
    elif _clock(start) and _clock(end):
        mode = "all-day" if start == end else "window"
    else:
        return None
    return {"timezone": timezone, "start": start, "end": end, "mode": mode}


def _decision(preferences, now, channel):
    value = contact_decision(preferences, now, channel=channel)
    reason = value["reason"] if value["reason"] in _REASONS else "invalid-policy"
    return {"allowed": value["allowed"] is True, "reason": reason}


def projection(preferences, timezone, scope, now):
    saved = _saved(preferences, timezone)
    if saved is None or not _time(now):
        return None
    return {
        "version": VERSION,
        "scope": scope,
        "saved": saved,
        "checked_at": utc(now),
        "routine": {channel: _decision(preferences, now, channel) for channel in ("sms", "voice")},
    }


def patch(mode, start, end):
    if mode == "off" and start is None and end is None:
        return {"quiet_start": None, "quiet_end": None}
    if mode == "all-day" and start is None and end is None:
        return {"quiet_start": "00:00", "quiet_end": "00:00"}
    if mode == "window" and _clock(start) and _clock(end) and start != end:
        return {"quiet_start": start, "quiet_end": end}
    return None


def expected(value):
    return (
        type(value) is dict
        and set(value) == {"timezone", "start", "end"}
        and _zone(value["timezone"])
        and (
            value["start"] is None and value["end"] is None or _clock(value["start"]) and _clock(value["end"])
        )
    )


def superseded_signed_edit(db, account_id, sent_at):
    """A delayed time-window edit cannot replace a newer saved quiet/timezone choice."""
    latest = db.execute(
        "SELECT MAX(MIN(a.created,COALESCE(r.bandwidth_created_at,r.rcs_sent_at,r.imessage_sent_at,r.telegram_sent_at,a.created))) "
        "FROM activity a LEFT JOIN receipts r ON r.account_id=a.account_id "
        "AND r.event_id=json_extract(a.detail,'$.source') "
        "WHERE a.account_id=? AND a.event='preferences-updated' AND a.created>=? AND ("
        "json_type(a.detail,'$.update.timezone') IS NOT NULL OR "
        "json_type(a.detail,'$.update.quiet_start') IS NOT NULL OR json_type(a.detail,'$.update.quiet_end') IS NOT NULL)",
        (account_id, sent_at),
    ).fetchone()[0]
    return latest is not None and latest >= sent_at


def change(session, scope, generation, operation, mode, start, end, prior):
    """Preview or exact CAS; never opt in to check-ins or create work."""
    denied = {"status": "unavailable"}
    if (
        type(operation) is not str
        or operation not in {"preview", "save"}
        or type(mode) is not str
        or not expected(prior)
    ):
        return denied
    edit = patch(mode, start, end)
    if edit is None:
        return denied
    try:
        with session.lock, session.store.db(timeout=0.05) as db:
            db.execute("BEGIN IMMEDIATE" if operation == "save" else "BEGIN")
            now = session.store.clock()
            if not _eligible(session, scope, generation, db, now):
                return denied
            row = db.execute(
                "SELECT preferences,timezone FROM accounts WHERE id=? AND epoch=? AND enabled=1",
                (session.account_id, session.epoch),
            ).fetchone()
            if row is None:
                return denied
            preferences = json.loads(row["preferences"])
            before = projection(preferences, row["timezone"], scope, now)
            if before is None:
                return denied
            if any(before["saved"][key] != prior[key] for key in prior):
                return {"status": "changed", "view": before}
            updated = update_preferences(preferences, edit)
            candidate = projection(updated, row["timezone"], scope, now)
            if operation == "preview":
                return {"status": "preview", "view": before, "candidate": candidate}
            if (
                before["saved"]["start"] == candidate["saved"]["start"]
                and before["saved"]["end"] == candidate["saved"]["end"]
            ):
                return {"status": "unchanged", "view": before}
            if (
                db.execute(
                    "UPDATE accounts SET preferences=? WHERE id=? AND epoch=? AND enabled=1",
                    (encode(updated), session.account_id, session.epoch),
                ).rowcount
                != 1
            ):
                return denied
            # Same exact update shape used by current authenticated preference
            # ordering. No separate check-in consent or delivery authority.
            db.execute(
                "INSERT INTO activity(account_id,event,detail,created) VALUES(?,'preferences-updated',?,?)",
                (session.account_id, encode({"source": "studio-quiet-hours", "update": edit}), now),
            )
            return {"status": "saved", "view": candidate}
    except _ERRORS:
        return denied


def checkin_projection(session, db, scope, preferences, now):
    """Current connected private Company only, no provider or retained body."""
    if session.owner_offline or session.crew_profile or not _time(now):
        return None
    state = db.execute(
        "SELECT context,generation,enabled,muted,link FROM company_state WHERE account_id=?",
        (session.account_id,),
    ).fetchone()
    if (
        state is None
        or not state["enabled"]
        or state["muted"]
        or state["generation"] != scope
        or state["context"] == "drycrew"
    ):
        return None
    value = settings_db(db, session.account_id, state["context"])
    base = {"version": CHECKIN_VERSION, "scope": scope, "context": state["context"], "checked_at": utc(now)}
    if value["cadence"] == "off":
        return {**base, "state": "off"}
    cadence, local_time, zone, weekday, slot = (
        value[k] for k in ("cadence", "local_time", "timezone", "weekday", "next_at")
    )
    if (
        cadence not in {"daily", "weekly"}
        or not _clock(local_time)
        or not _zone(zone)
        or not _time(slot)
        or (cadence == "daily" and weekday is not None)
        or (cadence == "weekly" and (type(weekday) is not int or not 0 <= weekday <= 6))
    ):
        return {**base, "state": "unavailable"}
    try:
        local = datetime.fromtimestamp(slot, ZoneInfo(zone))
    except (ValueError, OverflowError, OSError):
        return {**base, "state": "unavailable"}
    route = _checkin_route(db, session.account_id, value["anchor"])
    status = "scheduled" if value["authorization_current"] and route is not None else "needs-opt-in"
    link = state["link"] if state["link"] in {"online", "offline", "unknown"} else "unknown"
    return {
        **base,
        "state": status,
        "cadence": cadence,
        "time": local_time,
        "timezone": zone,
        "weekday": weekday,
        "slot_at": utc(slot),
        "slot_local": local.strftime("%Y-%m-%d %H:%M %Z"),
        "slot_due": slot <= now,
        "link": link,
        "routine_at_slot": _decision(preferences, slot, "sms"),
    }
