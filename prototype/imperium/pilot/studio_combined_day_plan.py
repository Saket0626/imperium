"""Exact owner daily plan: separately reviewed primary Calendar read plus local snapshot.

Local checklist and reminder content is scoped, ephemeral presentation; never
saved as a duplicate Calendar receipt, memory, notification or provider mutation.
"""

from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
import json
import re
from time import perf_counter
from zoneinfo import ZoneInfo

from .contracts import ProviderError
from .google import CALENDAR_EVENTS
from .presence import current_db, private_action
from .store import _action_digest, encode
from .studio_calendar_offer import _ERRORS, _timestamp, _source_row
from .studio_conversation_focus import current_serial, event_serial

VERSION = "studio-combined-day-plan-v1"
OPERATION = "calendar.list"
FRESH_SECONDS = 900
_LANE = re.compile(
    r"^(?:vance[, ]+)?(?:please[, ]+)?(?:(?:can|could|would) you +(?:please +)?)?"
    r"(?:plan my day|(?:show|read)(?: me)? (?:my )?(?:combined )?daily plan|"
    r"what(?:'s| is) on my (?:combined )?daily plan)\b",
    re.I,
)
_SELECTION = re.compile(r"(?: today| tomorrow| on ([0-9]{4}-[0-9]{2}-[0-9]{2}))?\s*[.!?]?", re.I)


def recognizes(text):
    return type(text) is str and _LANE.match(text.strip()) is not None


def arguments(text, *, anchor, zone):
    from .calendar_plan import _instant

    if not recognizes(text) or len(text) > 240:
        raise ValueError()
    text = text.strip()
    rest = text[_LANE.match(text).end() :]
    match = _SELECTION.fullmatch(rest)
    if match is None:
        raise ValueError()
    info = ZoneInfo(zone)
    local_day = datetime.fromtimestamp(anchor, info).date()
    if match[1]:
        day = date.fromisoformat(match[1])
    elif rest.strip().casefold().rstrip(".!?") == "tomorrow":
        day = local_day + timedelta(days=1)
    else:
        day = local_day
    start = _instant(day, "00:00", info, None)
    end = _instant(day + timedelta(days=1), "00:00", info, None)
    if not 0 < end.timestamp() - start.timestamp() <= 27 * 3600:
        raise ValueError()
    return day, {"calendar_id": "primary", "time_min": start.isoformat(), "time_max": end.isoformat()}


def proof(db, owner, event_id, now, *, require_fresh=True):
    try:
        row = _source_row(db, owner, event_id)
        if (
            row is None
            or not _timestamp(now)
            or not _timestamp(row["created"])
            or row["created"] > now
            or row["timezone"] != row["intake_timezone"]
            or (require_fresh and now - row["created"] >= FRESH_SECONDS)
            or event_serial(db, owner, event_id) is None
        ):
            raise ValueError()
        day, args = arguments(row["content"], anchor=row["created"], zone=row["timezone"])
        metadata = {
            "version": VERSION,
            "account_id": owner,
            "event_id": event_id,
            "source_digest": sha256(row["content"].encode("utf-8")).hexdigest(),
            "zone": row["timezone"],
            "day": day.isoformat(),
            "focus": event_serial(db, owner, event_id),
            "source_created": row["created"],
            "expires_at": row["created"] + FRESH_SECONDS,
        }
        return args, metadata
    except _ERRORS:
        raise ProviderError("day-plan-exact-date-required") from None


def source_current(db, owner, event_id, name, args, metadata, now, *, require_fresh=True):
    try:
        return (
            name == OPERATION
            and type(metadata) is dict
            and proof(db, owner, event_id, now, require_fresh=require_fresh) == (args, metadata)
        )
    except _ERRORS:
        return False


def grant_ready(pilot, owner):
    try:
        if (
            pilot.connector is None
            or pilot.local_token_store is None
            or pilot.owner_offline
            or OPERATION not in pilot.capabilities
            or pilot.store.google_connection_change(owner) is not None
        ):
            return False
        grant = pilot.local_token_store.status(owner, timeout=0.05)
        return grant.get("connected") is True and CALENDAR_EVENTS in grant.get("scopes", [])
    except _ERRORS:
        return False


def _available(session):
    return (
        session is not None
        and session.local_review_enabled is True
        and not session.owner_offline
        and session._carrier_live is None
        and not session.crew_profile
        and getattr(session, "external_reviews_enabled", True)
    )


def _utc(value):
    return datetime.fromtimestamp(value, timezone.utc).isoformat()


def _local_sections(session, db, scope, now, account, day):
    from . import studio_local_checklist as checklist
    from .profiles import effective_profile

    zone = ZoneInfo(account["timezone"])
    profile = effective_profile(json.loads(account["preferences"]), "voice")
    today = datetime.fromtimestamp(now, zone).date()
    try:
        items = checklist._items(db, session.account_id, now)
        checklist_text = checklist._filtered_wording(
            items, "plan", profile, today, start=day, end=day, plan=True
        )
    except _ERRORS:
        checklist_text = "Local checklist records could not be verified. Checklist coverage is unavailable."
    reminders_text = checklist._local_plan_reminders(
        session, db, scope, now, account["timezone"], zone, day, day, profile
    )
    return {
        "snapshot_at": _utc(now),
        "checklist": checklist_text,
        "reminders": reminders_text,
    }


def _fallback(day, zone, local):
    return (
        f"Daily plan for {day.isoformat()} in {zone}.\n"
        "Calendar unavailable: I couldn't verify a connected Calendar read. "
        "This is a local-only partial plan, not your availability.\n\n"
        f"Local snapshot: {local['snapshot_at']} UTC.\n{local['checklist']}\n\n{local['reminders']}\n\n"
        "Checklist and reminder entries are saved local records, not verified work completion or notification delivery."
    )


def respond(session, account, text, event_id, current, *, timings=None):
    """One literal reviewed read; no inferred schedule, writes or model calls."""
    if not recognizes(text):
        return None
    began = perf_counter()
    if not _available(session) or not current():
        return (
            "The combined day plan needs a current normal connected Studio session. For local-only planning, ask for your local plan today.",
            None,
        )
    from .studio_local_checklist import _turn_account
    from .studio_tasks_create import _normal_scope
    from .voice_conversation import _propose_review

    owner, store = session.account_id, session.store
    try:
        with store.read_db() as db:
            now = store.clock()
            scope = session.context_generation(db)
            local_account = _turn_account(session, db, scope, session.generation, event_id, text, now)
            if local_account is None or event_serial(db, owner, event_id) != current_serial(db, owner):
                raise ProviderError("day-plan-context-unavailable")
            args, metadata = proof(db, owner, event_id, now)
            day = date.fromisoformat(metadata["day"])
            if not grant_ready(session.pilot, owner):
                local = _local_sections(session, db, scope, now, local_account, day)
                if timings is not None:
                    timings.update(
                        model_ms=0.0,
                        proposal_ms=0.0,
                        tool_ms=(perf_counter() - began) * 1000,
                        local_checklist_status=True,
                        tool_state="local-only-partial-day-plan",
                    )
                if not current():
                    raise ProviderError("voice-turn-interrupted")
                return _fallback(day, metadata["zone"], local), None
    except _ERRORS:
        return (
            "I couldn't resolve the exact day or verify this normal session. Use today, tomorrow, or an exact YYYY-MM-DD date. No work was changed.",
            None,
        )

    def exact_current():
        if not current() or not _available(session) or not grant_ready(session.pilot, owner):
            return False
        with store.read_db() as db:
            return (
                _normal_scope(session, db, scope)
                and event_serial(db, owner, event_id) == current_serial(db, owner)
                and source_current(db, owner, event_id, OPERATION, args, metadata, store.clock())
            )

    action, route = _propose_review(
        session.pilot,
        account,
        event_id,
        OPERATION,
        args,
        current=exact_current,
        local_review=True,
        combined_day_plan=metadata,
    )
    if timings is not None:
        timings.update(
            model_ms=0.0,
            proposal_ms=(perf_counter() - began) * 1000,
            planning_path="exact-owner-combined-day-plan",
            tool_state="not-dispatched",
        )
    if not action or route != "LOCAL":
        return (
            "I couldn't prepare that exact Calendar read. No connected data was verified and no work was changed.",
            None,
        )
    return (
        f"I can check your primary Calendar for {day.isoformat()} in {metadata['zone']} and combine it with your saved checklist and reminders. Review the exact day below. Nothing has been scheduled.",
        action,
    )


def _event_page_valid(data, arguments, owner_zone):
    from .calendar_plan import _instant as wall_instant
    from .receipts import _instant, _event_time

    events = data["events"]
    if len(events) > 50:
        return False
    low, high = _instant(arguments["time_min"]), _instant(arguments["time_max"])
    identities = set()
    for item in events:
        if (
            type(item) is not dict
            or type(item.get("id")) is not str
            or not item["id"]
            or len(item["id"]) > 1024
            or item["id"] in identities
        ):
            return False
        identities.add(item["id"])
        _event_time(item, owner_zone)  # Validate the same exact presentation used by the receipt.
        begin, end = item["start"], item["end"]
        if "dateTime" in begin or "dateTime" in end:
            start, finish = _instant(begin["dateTime"]), _instant(end["dateTime"])
        else:
            calendar_zone = ZoneInfo(data["calendar_timezone"])
            start = wall_instant(date.fromisoformat(begin["date"]), "00:00", calendar_zone, None)
            finish = wall_instant(date.fromisoformat(end["date"]), "00:00", calendar_zone, None)
        if not start < finish or not (start < high and finish > low):
            return False
    return True


def _calendar_view(db, session, task, now):
    """Receipt-scoped events, not free times. Explicit partial/unavailable state."""
    from .receipts import render_receipt
    from .profiles import effective_profile

    unavailable = {
        "state": "unavailable",
        "retrieved_at": None,
        "summary": "Calendar could not be verified. No availability is inferred.",
    }
    try:
        if not grant_ready(session.pilot, session.account_id) or task["state"] != "verified":
            return unavailable
        account = db.execute(
            "SELECT timezone,preferences FROM accounts WHERE id=?", (session.account_id,)
        ).fetchone()
        result = task["result"]
        if (
            type(result) is not dict
            or result.get("provider") != "google"
            or result.get("operation") != OPERATION
            or result.get("verified") is not True
            or result.get("external_id") != "primary"
            or task["error"] is not None
            or type(result.get("data")) is not dict
        ):
            return unavailable
        marker = task["args"].get("local_review")
        if (
            not db.execute(
                "SELECT 1 FROM activity WHERE account_id=? AND task_id=? AND event='local-review-approved' AND detail=?",
                (session.account_id, task["id"], encode({"digest": task["action_digest"], "source": marker})),
            ).fetchone()
            or not db.execute(
                "SELECT 1 FROM activity WHERE account_id=? AND task_id=? AND event='channel-proposal' AND detail=?",
                (
                    session.account_id,
                    task["id"],
                    encode({"source": "local-browser", "event_id": marker["event_id"]}),
                ),
            ).fetchone()
        ):
            return unavailable
        data = result["data"]
        if (
            data.get("coverage") != "selected-owned-calendar-only"
            or data.get("untrusted_content") is not True
            or type(data.get("complete")) is not bool
            or type(data.get("events")) is not list
            or not _event_page_valid(data, task["args"]["arguments"], ZoneInfo(account["timezone"]))
        ):
            return unavailable
        retrieved = datetime.fromisoformat(result["retrieved_at"].replace("Z", "+00:00"))
        if retrieved.tzinfo is None:
            return unavailable
        stamp = retrieved.timestamp()
        audit = db.execute(
            "SELECT created,detail FROM activity WHERE account_id=? AND task_id=? AND event='verified'",
            (session.account_id, task["id"]),
        ).fetchall()
        if (
            len(audit) != 1
            or audit[0]["detail"] != encode({"error": None})
            or not task["created"] <= stamp <= audit[0]["created"] <= now
        ):
            return unavailable
        if now - stamp >= FRESH_SECONDS:
            return {
                "state": "stale",
                "retrieved_at": _utc(stamp),
                "summary": "The saved Calendar read is stale. Check again for current events; no availability is inferred.",
            }
        prior = db.execute(
            "SELECT content FROM messages WHERE account_id=? AND event_id=? AND role='assistant'",
            (session.account_id, task["id"]),
        ).fetchone()
        if prior is None or not any(
            prior["content"]
            == render_receipt(
                OPERATION,
                result,
                task["args"]["arguments"],
                profile=candidate,
                timezone=account["timezone"],
                allow_fallback=False,
            )
            for candidate in ("friend", "robotic", "butler")
        ):
            return unavailable
        profile = effective_profile(json.loads(account["preferences"]), "voice")
        summary = render_receipt(
            OPERATION,
            result,
            task["args"]["arguments"],
            profile=profile,
            timezone=account["timezone"],
            allow_fallback=False,
        )
        if not summary:
            return unavailable
        return {
            "state": "complete" if data["complete"] else "partial",
            "retrieved_at": _utc(stamp),
            "summary": summary,
        }
    except _ERRORS:
        return unavailable


def display_view(session, db, task):
    """Current normal-session ephemeral composite, separate data provenance."""
    from .local_review import _turn_matches
    from .studio_dialogue_erase import _no_concurrent_owner_context
    from .studio_tasks_create import _normal_scope

    if not _available(session):
        return None
    try:
        args, owner, now = task["args"], session.account_id, session.store.clock()
        metadata, marker = args.get("combined_day_plan"), args.get("local_review")
        if type(metadata) is not dict or type(marker) is not dict:
            return None
        scope = session.context_generation(db)
        if (
            not _normal_scope(session, db, scope)
            or not _no_concurrent_owner_context(db, session, now)
            or marker
            != {"session_id": session.id, "event_id": session.event_id, "generation": session.generation}
            or metadata.get("focus") != current_serial(db, owner)
            or task["state"] not in {"verified", "failed", "cancelled", "uncertain"}
            or private_action(db, owner, task["id"])
            or not current_db(db, owner, session.event_id)
            or task["action_digest"] != _action_digest(owner, task["id"], args)
            or not _turn_matches(db, owner, task["id"], marker, now, require_live_turn=False)
            or not source_current(
                db,
                owner,
                session.event_id,
                args.get("name"),
                args.get("arguments"),
                metadata,
                now,
                require_fresh=False,
            )
        ):
            return None
        account = db.execute(
            "SELECT timezone,preferences FROM accounts WHERE id=? AND epoch=?", (owner, session.epoch)
        ).fetchone()
        if account is None:
            return None
        day = date.fromisoformat(metadata["day"])
        return {
            "version": VERSION,
            "action_id": task["id"],
            "action_digest": task["action_digest"],
            "day": metadata["day"],
            "timezone": metadata["zone"],
            "generation": session.generation,
            "scope": scope,
            "calendar": _calendar_view(db, session, task, now),
            "local": _local_sections(session, db, scope, now, account, day),
        }
    except _ERRORS:
        return None
