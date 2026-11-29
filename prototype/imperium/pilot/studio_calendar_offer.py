"""Exact owner-selected offer of openings from one saved Calendar receipt.

This contract only reads local verified evidence and constructs a literal mail
proposal. No provider request, automatic refresh, model, or sending authority.
The existing local-review worker owns the independent approval and dispatch.
"""

from datetime import datetime, timezone
from hashlib import sha256
import json
import math
import re
import sqlite3
import time
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .calendar_open_times import open_intervals
from .calendar_plan import digest
from .contracts import ProviderError
from .google import (
    CALENDAR_FREEBUSY,
    GMAIL_READ,
    GMAIL_SEND,
    _reject_json_constant,
    _unique_json_object,
    validate_mail_destination,
)
from .presence import current_db, private_action
from .store import _action_digest, encode

VERSION = "studio-calendar-offer-v1"
OPERATION = "gmail.send"
PREFIX = "Offer saved Calendar times by email from exact form "
FRESH_SECONDS = 900
MAX_WINDOWS = 3
MAX_COMMAND = 1800
_ID = re.compile(r"[a-f0-9]{32}\Z")
_DIGEST = re.compile(r"[a-f0-9]{64}\Z")
_ZONE = re.compile(r"[A-Za-z0-9_+/-]{1,80}\Z")
_INSTANT = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{6})?[+-][0-9]{2}:[0-9]{2}\Z"
)
_KEYS = {"source_action_id", "source_digest", "to", "timezone", "windows"}
_ERRORS = (
    ProviderError,
    ValueError,
    TypeError,
    KeyError,
    AttributeError,
    UnicodeError,
    OverflowError,
    ZoneInfoNotFoundError,
    OSError,
    RecursionError,
    sqlite3.Error,
)


def _match(pattern, value):
    return type(value) is str and pattern.fullmatch(value) is not None


def _timestamp(value):
    return type(value) in (int, float) and math.isfinite(value) and 0 <= value < 253402300799


def _hash(value):
    return sha256(encode(value).encode("utf-8")).hexdigest()


def _zone(name):
    if not _match(_ZONE, name):
        raise ValueError()
    return ZoneInfo(name)


def _local_string(value, zone):
    value = value.astimezone(zone).isoformat()
    if not _match(_INSTANT, value):
        raise ValueError()
    return value


def _local_instant(value, zone):
    if not _match(_INSTANT, value):
        raise ValueError()
    utc = datetime.fromisoformat(value).astimezone(timezone.utc)
    if _local_string(utc, zone) != value:
        # A round-trip rejects nonexistent wall time, an offset from the wrong
        # zone, or a noncanonical alternate encoding of the same instant.
        raise ValueError()
    return utc


def _form(raw):
    if (
        type(raw) is not dict
        or set(raw) != _KEYS
        or not _match(_ID, raw["source_action_id"])
        or not _match(_DIGEST, raw["source_digest"])
        or type(raw["windows"]) is not list
        or not 1 <= len(raw["windows"]) <= MAX_WINDOWS
    ):
        raise ValueError()
    validate_mail_destination(OPERATION, {"to": raw["to"]})
    zone = _zone(raw["timezone"])
    windows, previous = [], None
    for window in raw["windows"]:
        if type(window) is not dict or set(window) != {"start", "end"}:
            raise ValueError()
        low, high = (_local_instant(window[key], zone) for key in ("start", "end"))
        if low >= high or (previous is not None and low < previous):
            raise ValueError()
        previous = high
        windows.append({key: window[key] for key in ("start", "end")})
    return {
        "source_action_id": raw["source_action_id"],
        "source_digest": raw["source_digest"],
        "to": raw["to"],
        "windows": windows,
        "timezone": raw["timezone"],
    }


def recognizes(text):
    return type(text) is str and (text == PREFIX.rstrip() or text.startswith(PREFIX))


def command(form):
    try:
        return PREFIX + json.dumps(_form(form), ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    except _ERRORS:
        raise ProviderError("invalid-calendar-offer-form") from None


def parse(text):
    try:
        if not recognizes(text) or len(text) > MAX_COMMAND:
            raise ValueError()
        form = _form(
            json.loads(
                text[len(PREFIX) :],
                object_pairs_hook=_unique_json_object,
                parse_constant=_reject_json_constant,
            )
        )
        if text != command(form):
            raise ValueError()
        return form
    except _ERRORS:
        raise ProviderError("invalid-calendar-offer-form") from None


def _source(db, owner, action, session_id, now, *, require_fresh=True):
    """Only the exact previously reviewed, current, same normal Studio session."""
    from .local_review import _turn_matches
    from .revisions import latest_target
    from .work_status import _visible_task

    if not _match(_ID, action) or not _match(_ID, session_id) or not _timestamp(now):
        return None
    row = db.execute(
        "SELECT a.id,a.epoch,a.timezone FROM accounts a JOIN local_voice_sessions s "
        "ON s.account_id=a.id AND s.epoch=a.epoch JOIN studio_session_origins o ON o.session_id=s.id "
        "WHERE a.id=? AND s.id=? AND a.enabled=1 AND a.provisioned=1 AND a.sms_provider!='local' "
        "AND o.mode='normal' "
        "AND NOT EXISTS(SELECT 1 FROM google_connection_changes g WHERE g.account_id=a.id) "
        "AND NOT EXISTS(SELECT 1 FROM company_state c WHERE c.account_id=a.id AND (c.enabled OR c.muted))",
        (owner, session_id),
    ).fetchone()
    if row is None:
        return None
    account = dict(row)
    task = _visible_task(db, account, action)
    if (
        task is None
        or task["state"] != "verified"
        or task["stage"] == "erased"
        or task["error"] is not None
        or task["approval_binding"] is not None
        or task["held_for_revision"]
        or task["cancellation_requested"]
        or latest_target(db, owner, action) != action
        or type(task["args"]) is not dict
        or task["args"].get("name") != "calendar.availability"
        or task["args"].get("approval_required") is not True
        or "messages_binding" in task["args"]
        or private_action(db, owner, action)
    ):
        return None
    envelope = task["args"]
    marker = envelope.get("local_review")
    if (
        type(marker) is not dict
        or marker.get("session_id") != session_id
        or task["action_digest"] != _action_digest(owner, action, envelope)
        or not _turn_matches(db, owner, action, marker, now, require_live_turn=False)
    ):
        return None
    # The current action must have one positive original owner source and an
    # exact local approval. A matching digest on an unlinked row is insufficient.
    links = db.execute(
        "SELECT l.event_id,m.content,n.event_id AS normal_event FROM owner_action_links l LEFT JOIN messages m "
        "ON m.account_id=l.account_id AND m.event_id=l.event_id AND m.role='user' "
        "LEFT JOIN normal_turns n ON n.account_id=m.account_id AND n.event_id=m.event_id "
        "WHERE l.account_id=? AND l.action_id=?",
        (owner, action),
    ).fetchall()
    verified_audit = db.execute(
        "SELECT created,detail FROM activity WHERE account_id=? AND task_id=? AND event='verified'",
        (owner, action),
    ).fetchall()
    if (
        len(links) != 1
        or links[0]["event_id"] != marker["event_id"]
        or links[0]["normal_event"] != marker["event_id"]
        or type(links[0]["content"]) is not str
        or not current_db(db, owner, marker["event_id"])
        or not db.execute(
            "SELECT 1 FROM activity WHERE account_id=? AND task_id=? AND event='channel-proposal' AND detail=?",
            (owner, action, encode({"source": "local-browser", "event_id": marker["event_id"]})),
        ).fetchone()
        or not db.execute(
            "SELECT 1 FROM activity WHERE account_id=? AND task_id=? AND event='local-review-approved' AND detail=?",
            (owner, action, encode({"digest": task["action_digest"], "source": marker})),
        ).fetchone()
        or len(verified_audit) != 1
        or verified_audit[0]["detail"] != encode({"error": None})
        or not _timestamp(verified_audit[0]["created"])
    ):
        return None
    _, _, observed, openings = open_intervals(
        task["result"], envelope["arguments"], created=task["created"], now=now
    )
    if (
        not observed.timestamp() <= verified_audit[0]["created"] <= now
        or (require_fresh and not 0 <= now - observed.timestamp() < FRESH_SECONDS)
    ):
        return None
    source_digest = _hash(
        [
            VERSION,
            owner,
            account["epoch"],
            action,
            session_id,
            task["created"],
            task["action_digest"],
            verified_audit[0]["created"],
            links[0]["content"],
            task["result"],
            account["timezone"],
        ]
    )
    return {
        "source_action_id": action,
        "source_digest": source_digest,
        "timezone": account["timezone"],
        "observed": observed,
        "expires_at": observed.timestamp() + FRESH_SECONDS,
        "openings": openings,
    }


def _public(source, now):
    zone = _zone(source["timezone"])
    # Keep the exact verified interval endpoints; partly elapsed openings are
    # omitted rather than rounded or labeled wholly available to offer.
    windows = [
        {"start": _local_string(low, zone), "end": _local_string(high, zone)}
        for low, high in source["openings"]
        if low.timestamp() > now
    ]
    # Present only a bounded, explicit set of windows. No hidden busy rows or
    # raw calendar identifiers; a user can run another narrower check.
    return {
        "version": VERSION,
        "source_action_id": source["source_action_id"],
        "source_digest": source["source_digest"],
        "timezone": source["timezone"],
        "observed_at": _local_string(source["observed"], zone),
        "expires_at": source["expires_at"],
        "windows": windows[:24],
        "more_windows": len(windows) > 24,
    }


def _label(value, zone):
    local = value.astimezone(zone)
    date = local.strftime("%Y-%m-%d")
    clock = f"{local.hour % 12 or 12}:{local.minute:02d}"
    if local.second or local.microsecond:
        clock += f":{local.second:02d}"
    if local.microsecond:
        clock += f".{local.microsecond:06d}"
    clock += " AM" if local.hour < 12 else " PM"
    return f"{date} {clock} (UTC{_local_string(local, zone)[-6:]})"


def _payload(source, form, now):
    if (
        form["source_action_id"] != source["source_action_id"]
        or form["source_digest"] != source["source_digest"]
        or form["timezone"] != source["timezone"]
    ):
        raise ValueError()
    zone = _zone(form["timezone"])
    lines = []
    # Every selected instant must be strictly in the future, and the complete
    # requested half-open interval must lie in one of the displayed openings.
    shown = [opening for opening in source["openings"] if opening[0].timestamp() > now][:24]
    for window in form["windows"]:
        low, high = (_local_instant(window[key], zone) for key in ("start", "end"))
        if low.timestamp() <= now or not any(a <= low < high <= b for a, b in shown):
            raise ValueError()
        lines.append(f"- {_label(low, zone)} to {_label(high, zone)}")
    body = (
        "Hi,\n\nWould any of these meeting windows work for you?\n\n"
        + "\n".join(lines)
        + f"\n\nTime zone: {form['timezone']}. These were open on my selected calendars when I checked "
        + f"at about {_label(source['observed'].replace(second=0, microsecond=0), zone)}. Availability may have changed since that check.\n\n"
        + "Please let me know which time would work."
    )
    args = {"to": form["to"], "subject": "Meeting time options", "body": body}
    # Reuse the shared local-review proposal bound; no need to relax it.
    if len(OPERATION + encode(args)) > 1000:
        raise ValueError()
    return args


def _source_row(db, owner, event_id):
    from .studio_calendar_entry import source_row

    row = source_row(db, owner, event_id)
    if (
        row is None
        or not db.execute(
            "SELECT 1 FROM studio_session_origins WHERE session_id=? AND mode='normal'", (row["session_id"],)
        ).fetchone()
    ):
        return None
    return row


def proof(db, owner, event_id, now, *, require_fresh=True):
    """Recompute literal args and metadata from the exact journaled form."""
    try:
        row = _source_row(db, owner, event_id)
        if (
            row is None
            or not _timestamp(now)
            or not _timestamp(row["created"])
            or now < row["created"]
            or (require_fresh and now - row["created"] >= FRESH_SECONDS)
        ):
            raise ValueError()
        form = parse(row["content"])
        if form["timezone"] != row["intake_timezone"] or form["timezone"] != row["timezone"]:
            raise ValueError()
        source = _source(
            db, owner, form["source_action_id"], row["session_id"], now, require_fresh=require_fresh
        )
        if source is None or not 0 <= row["created"] - source["observed"].timestamp() < FRESH_SECONDS:
            raise ValueError()
        args = _payload(source, form, row["created"])
        expiry = min(
            source["expires_at"],
            min(
                _local_instant(window["start"], _zone(form["timezone"])).timestamp()
                for window in form["windows"]
            ),
        )
        if require_fresh and now >= expiry:
            raise ValueError()
        metadata = {
            "version": VERSION,
            "account_id": owner,
            "source_event_id": event_id,
            "source_created": row["created"],
            "source_timezone": form["timezone"],
            "source_digest": sha256(row["content"].encode("utf-8")).hexdigest(),
            "availability_action_id": form["source_action_id"],
            "availability_digest": form["source_digest"],
            "payload_digest": digest(OPERATION, args),
            "expires_at": expiry,
        }
        return args, metadata
    except _ERRORS:
        raise ProviderError("calendar-offer-proof-invalid") from None


def source_current(db, owner, event_id, name, args, metadata, now, *, require_fresh=True):
    try:
        return (
            name == OPERATION
            and type(metadata) is dict
            and proof(db, owner, event_id, now, require_fresh=require_fresh) == (args, metadata)
        )
    except _ERRORS:
        return False


def unresolved_same(db, owner, args, source_action_id=None, *, exclude=None):
    """Do not create another identical offer while an effect exists or is unknown."""
    return (
        db.execute(
            "SELECT 1 FROM tasks WHERE account_id=? AND kind='action' "
            "AND json_extract(args,'$.name')=? AND json_type(args,'$.calendar_offer')='object' "
            "AND (? IS NULL OR json_extract(args,'$.calendar_offer.availability_action_id')=?) "
            "AND json_extract(args,'$.arguments.to')=? AND json_extract(args,'$.arguments.subject')=? "
            "AND json_extract(args,'$.arguments.body')=? AND (state IN ('proposed','waiting','running','uncertain','verified') "
            "OR stage='issuing') AND (? IS NULL OR id!=?) LIMIT 1",
            (
                owner,
                OPERATION,
                source_action_id,
                source_action_id,
                args["to"],
                args["subject"],
                args["body"],
                exclude,
                exclude,
            ),
        ).fetchone()
        is not None
    )


def grant_ready(pilot, owner):
    try:
        if (
            pilot.connector is None
            or pilot.local_token_store is None
            or pilot.owner_offline
            or OPERATION not in pilot.capabilities
            or "calendar.availability" not in pilot.capabilities
            or pilot.store.google_connection_change(owner) is not None
        ):
            return False
        status = pilot.local_token_store.status(owner, timeout=0.05)
        return status.get("connected") is True and {CALENDAR_FREEBUSY, GMAIL_READ, GMAIL_SEND} <= set(
            status.get("scopes", [])
        )
    except _ERRORS:
        return False


def available(session):
    return (
        session is not None
        and session.local_review_enabled is True
        and not session.owner_offline
        and session._carrier_live is None
        and not session.crew_profile
        and getattr(session, "external_reviews_enabled", True)
        and grant_ready(session.pilot, session.account_id)
    )


def offer_preview(session, scope, generation, source_action_id):
    from .studio_tasks_create import _normal_scope

    try:
        with session.lock:
            if (
                not available(session)
                or type(generation) is not int
                or generation != session.generation
                or session.busy
                or session.listening_context is not None
            ):
                return None
            with session.store.read_db() as db:
                if not _normal_scope(session, db, scope):
                    return None
                now = session.store.clock()
                source = _source(db, session.account_id, source_action_id, session.id, now)
                return _public(source, now) if source else None
    except _ERRORS:
        return None


def respond_exact(session, account, text, event_id, current, *, timings=None):
    if not recognizes(text):
        return None
    if not available(session) or not current():
        return "A saved Calendar offer needs your normal connected Studio session. No email was sent.", None
    from .studio_tasks_create import _normal_scope
    from .voice_conversation import _propose_review

    store, owner = session.store, session.account_id
    try:
        with store.read_db() as db:
            scope = session.context_generation(db)
            row = _source_row(db, owner, event_id)
            if not _normal_scope(session, db, scope) or row is None or row["content"] != text:
                raise ValueError()
            args, metadata = proof(db, owner, event_id, store.clock())
            if unresolved_same(db, owner, args, metadata["availability_action_id"]):
                return (
                    "That exact Calendar offer already has a review or recorded outcome. Check Activity before trying again.",
                    None,
                )
    except _ERRORS:
        return (
            "Those Calendar times or the saved availability check are no longer current. Please check again. No email was sent.",
            None,
        )

    def exact_current():
        if not current() or not available(session):
            return False
        with store.read_db() as db:
            return _normal_scope(session, db, scope) and source_current(
                db, owner, event_id, OPERATION, args, metadata, store.clock()
            )

    started = time.monotonic()
    action, route = _propose_review(
        session.pilot,
        account,
        event_id,
        OPERATION,
        args,
        current=exact_current,
        local_review=True,
        calendar_offer=metadata,
    )
    if timings is not None:
        timings.update(
            model_ms=0.0,
            proposal_ms=(time.monotonic() - started) * 1000,
            planning_path="exact-owner-calendar-offer-form",
            tool_state="not-dispatched",
        )
    if not action or route != "LOCAL":
        return "The exact Calendar offer review is no longer available. No email was sent.", None
    return (
        "Review the exact destination and meeting times below before I send the email. Nothing has been sent yet.",
        action,
    )
