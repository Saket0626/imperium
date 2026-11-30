"""Explicit same-session verified Calendar list event -> exact personal time-only update."""

from datetime import datetime, timedelta, timezone
import json
import re
import time

from .calendar_personal_event import snapshot as event_snapshot, digest as event_digest
from .contracts import ProviderError
from .google import CALENDAR_EVENTS, _reject_json_constant, _unique_json_object
from .presence import current_db, private_action
from .store import _action_digest, encode
from .studio_calendar_offer import _ERRORS, _ID, _DIGEST, _match, _timestamp, _hash, _source_row
from .studio_calendar_entry import _clock_zone, _instant, MAX_DURATION

VERSION = "studio-calendar-reschedule-v1"
OPERATION = "calendar.update"
PREFIX = "Reschedule selected Calendar event from exact form "
FRESH_SECONDS = 900
_EVENT = re.compile(r"[A-Za-z0-9_-]{1,1024}\Z")
_KEYS = ("source_action_id", "source_digest", "event_id", "event_digest", "start", "end", "timezone")


def recognizes(text):
    return type(text) is str and (text == PREFIX.rstrip() or text.startswith(PREFIX))


def command(form):
    try:
        if type(form) is not dict or set(form) != set(_KEYS):
            raise ValueError()
        if not all(
            (
                _match(_ID, form["source_action_id"]),
                _match(_DIGEST, form["source_digest"]),
                _match(_EVENT, form["event_id"]),
                _match(_DIGEST, form["event_digest"]),
            )
        ):
            raise ValueError()
        zone = _clock_zone(form["timezone"])
        start, end = _instant(form["start"], zone), _instant(form["end"], zone)
        if not timedelta(0) < end - start <= MAX_DURATION:
            raise ValueError()
        value = PREFIX + json.dumps(
            {k: form[k] for k in _KEYS}, ensure_ascii=False, separators=(",", ":"), allow_nan=False
        )
        if len(value) > 1800:
            raise ValueError()
        return value
    except _ERRORS:
        raise ProviderError("invalid-calendar-reschedule-form") from None


def parse(text):
    if not recognizes(text) or len(text) > 1800:
        raise ProviderError("invalid-calendar-reschedule-form")
    form = json.loads(
        text[len(PREFIX) :], object_pairs_hook=_unique_json_object, parse_constant=_reject_json_constant
    )
    if command(form) != text:
        raise ProviderError("invalid-calendar-reschedule-form")
    return form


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
        or task["args"].get("name") != "calendar.list"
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

    from .studio_combined_day_plan import _event_page_valid
    from .receipts import _instant as read_instant
    from zoneinfo import ZoneInfo

    result = task["result"]
    arguments = envelope["arguments"]
    if (
        type(result) is not dict
        or result.get("provider") != "google"
        or result.get("operation") != "calendar.list"
        or result.get("verified") is not True
        or result.get("external_id") != "primary"
        or arguments.get("calendar_id", "primary") != "primary"
        or type(result.get("data")) is not dict
    ):
        return None
    data = result["data"]
    if (
        data.get("coverage") != "selected-owned-calendar-only"
        or data.get("untrusted_content") is not True
        or data.get("complete") is not True
        or type(data.get("events")) is not list
        or not _event_page_valid(data, arguments, ZoneInfo(account["timezone"]))
    ):
        return None
    observed = read_instant(result["retrieved_at"])
    stamp = observed.timestamp()
    if not task["created"] <= stamp <= verified_audit[0]["created"] <= now or (
        require_fresh and now - stamp >= FRESH_SECONDS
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
            result,
            account["timezone"],
        ]
    )
    eligible = []
    for row in data["events"]:
        identity = event_snapshot(row, projected=True)
        if identity is not None:
            eligible.append(identity)
    return {
        "source_action_id": action,
        "source_digest": source_digest,
        "observed_at": observed.isoformat(),
        "expires_at": stamp + FRESH_SECONDS,
        "timezone": account["timezone"],
        "events": eligible[:24],
    }


def _public(source):
    from zoneinfo import ZoneInfo

    zone = ZoneInfo(source["timezone"])
    return {
        "version": VERSION,
        **{
            key: source[key]
            for key in ("source_action_id", "source_digest", "observed_at", "expires_at", "timezone")
        },
        "events": [
            {
                "event_id": v["event_id"],
                "event_digest": event_digest(v),
                "summary": v["summary"],
                "old_start": datetime.fromisoformat(v["start"]["instant"]).astimezone(zone).isoformat(),
                "old_end": datetime.fromisoformat(v["end"]["instant"]).astimezone(zone).isoformat(),
            }
            for v in source["events"]
        ],
    }


def proof(db, owner, event_id, now, *, require_fresh=True):
    try:
        row = _source_row(db, owner, event_id)
        if row is None or not _timestamp(now) or not _timestamp(row["created"]) or row["created"] > now:
            raise ValueError()
        form = parse(row["content"])
        source = _source(
            db, owner, form["source_action_id"], row["session_id"], now, require_fresh=require_fresh
        )
        if (
            source is None
            or source["source_digest"] != form["source_digest"]
            or form["timezone"] != source["timezone"]
            or form["timezone"] != row["intake_timezone"]
        ):
            raise ValueError()
        event = next(
            (
                v
                for v in source["events"]
                if v["event_id"] == form["event_id"] and event_digest(v) == form["event_digest"]
            ),
            None,
        )
        if event is None:
            raise ValueError()
        observed = datetime.fromisoformat(source["observed_at"]).timestamp()
        if not observed <= row["created"] < source["expires_at"]:
            raise ValueError()
        if all(
            datetime.fromisoformat(form[k]).astimezone(timezone.utc)
            == datetime.fromisoformat(event[k]["instant"])
            for k in ("start", "end")
        ):
            raise ValueError()
        args = {
            "event_id": event["event_id"],
            "etag": event["etag"],
            "calendar_id": "primary",
            "summary": event["summary"],
            "start": form["start"],
            "end": form["end"],
            "timezone": form["timezone"],
            "attendees": [],
            "send_updates": "none",
        }
        if len(OPERATION + encode(args)) > 1000:
            raise ValueError()
        metadata = {
            "version": VERSION,
            "account_id": owner,
            "source_event_id": event_id,
            "source_action_id": source["source_action_id"],
            "source_digest": source["source_digest"],
            "source_identity_digest": event_digest(event),
            "observed_at": observed,
            "expires_at": source["expires_at"],
        }
        return args, metadata
    except _ERRORS:
        raise ProviderError("calendar-reschedule-source-invalid") from None


def source_current(db, owner, event_id, name, args, metadata, now, *, require_fresh=True):
    try:
        return (
            name == OPERATION
            and type(metadata) is dict
            and proof(db, owner, event_id, now, require_fresh=require_fresh) == (args, metadata)
        )
    except _ERRORS:
        return False


def conflict(db, owner, args, metadata, *, exclude=None):
    if db.execute("SELECT 1 FROM tasks WHERE account_id=? AND kind='action' AND json_extract(args,'$.name')='calendar.cancel' AND json_extract(args,'$.arguments.event_id')=? AND (? IS NULL OR id!=?) AND state IN ('proposed','waiting','running','uncertain','verified') LIMIT 1",(owner,args["event_id"],exclude,exclude)).fetchone():
        return True
    # Do not supersede another approved or uncertain operation. A newer verified
    # event update makes this historical selection stale; read again.
    return (
        db.execute(
            "SELECT 1 FROM tasks WHERE account_id=? AND kind='action' AND json_extract(args,'$.name')='calendar.update' "
            "AND COALESCE(json_extract(args,'$.arguments.calendar_id'),'primary')='primary' AND json_extract(args,'$.arguments.event_id')=? "
            "AND (? IS NULL OR id!=?) AND (state IN ('proposed','waiting','running','uncertain') OR stage='issuing' "
            "OR (state='verified' AND EXISTS(SELECT 1 FROM activity WHERE activity.account_id=tasks.account_id AND activity.task_id=tasks.id AND event='verified' AND activity.created>=?) AND json_extract(result,'$.data.etag') IS NOT ?)) LIMIT 1",
            (owner, args["event_id"], exclude, exclude, metadata["observed_at"], args["etag"]),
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
            or "calendar.list" not in pilot.capabilities
            or pilot.store.google_connection_change(owner) is not None
        ):
            return False
        status = pilot.local_token_store.status(owner, timeout=0.05)
        return status.get("connected") is True and CALENDAR_EVENTS in status.get("scopes", [])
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


def preview(session, scope, generation, source_action_id):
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
                source = _source(db, session.account_id, source_action_id, session.id, session.store.clock())
                if source is None:
                    return None
                view = _public(source)
                view["events"] = [
                    event
                    for event in view["events"]
                    if not conflict(
                        db,
                        session.account_id,
                        {
                            "event_id": event["event_id"],
                            "etag": next(
                                x["etag"] for x in source["events"] if x["event_id"] == event["event_id"]
                            ),
                        },
                        {"observed_at": datetime.fromisoformat(source["observed_at"]).timestamp()},
                    )
                ]
                return view if view["events"] else None
    except _ERRORS:
        return None


def respond_exact(session, account, text, event_id, current, *, timings=None):
    if not recognizes(text):
        return None
    if not available(session) or not current():
        return (
            "Rescheduling a selected event needs your current connected normal Studio session. Nothing was changed.",
            None,
        )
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
            if conflict(db, owner, args, metadata):
                return (
                    "That event already has pending or newer work. Check Activity and read the Calendar again before preparing another update. Nothing was changed.",
                    None,
                )
    except _ERRORS:
        return (
            "The selected event or exact new times are no longer eligible. Read the Calendar again and choose a different exact time. Nothing was changed.",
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
        calendar_reschedule_source=metadata,
    )
    if timings is not None:
        timings.update(
            model_ms=0.0,
            proposal_ms=(time.monotonic() - started) * 1000,
            planning_path="exact-selected-calendar-reschedule",
            tool_state="not-dispatched",
        )
    if not action or route != "LOCAL":
        return "That exact update review is no longer available. Nothing was changed.", None
    return (
        "Review the exact existing event and new times below before I update it. Nothing has been changed yet.",
        action,
    )
