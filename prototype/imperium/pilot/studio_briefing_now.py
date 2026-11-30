"""Exact normal Studio on-demand briefing: existing source policy, no outbox."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import re
import time
from .contracts import ProviderError
from .google import CALENDAR_EVENTS, GMAIL_READ
from .policy import briefing_categories
from .public_briefing import enabled_providers
from .studio_calendar_offer import _ERRORS, _DIGEST, _hash, _match, _source_row
from .studio_mail_drafts import _route
from .store import _action_digest, encode

VERSION = "studio-briefing-now-v1"
OP = "briefing.prepare"
_REQUEST = re.compile(
    r"(?i)(?:(?:please[, ]+)?(?:prepare|make|generate|give me) (?:a |my )?(?:fresh |new )?briefing now|prepare (?:a |my )?fresh briefing)[.!? ]*\Z"
)


def recognizes(text):
    return type(text) is str and _REQUEST.fullmatch(text.strip()) is not None


def _window(at):
    instant = datetime.fromtimestamp(at, timezone.utc)
    return {
        "calendar_id": "primary",
        "time_min": instant.isoformat(),
        "time_max": (instant + timedelta(days=1)).isoformat(),
    }


def _account_policy(db, owner):
    row = db.execute(
        "SELECT id,epoch,timezone,preferences FROM accounts WHERE id=? AND enabled=1 AND provisioned=1 AND sms_provider!='local'",
        (owner,),
    ).fetchone()
    if not row:
        return None
    prefs = json.loads(row["preferences"])
    cats = briefing_categories(prefs.get("briefing_categories"))
    publics = list(enabled_providers(prefs, cats))
    return {"epoch": row["epoch"], "timezone": row["timezone"], "categories": cats, "public_sources": publics}


def _grant(db, owner, query, now):
    row = db.execute(
        "SELECT * FROM grants WHERE account_id=? AND capability='calendar.list' AND expires>?", (owner, now)
    ).fetchone()
    if not row:
        return None
    constraints = json.loads(row["constraints_json"])
    if type(constraints) is not dict:
        return None
    for key, expected in constraints.items():
        actual = query.get(key)
        if isinstance(expected, list):
            if actual not in expected:
                return None
        elif actual != expected:
            return None
    return _hash(dict(row))


def token_binding(pilot, owner):
    try:
        if (
            pilot.owner_offline
            or pilot.connector is None
            or pilot.local_token_store is None
            or pilot.store.google_connection_change(owner) is not None
        ):
            return None, None
        status = pilot.local_token_store.status(owner, timeout=0.05)
        if (
            status.get("connected") is not True
            or type(status.get("revision")) is not int
            or not all(type(status.get(k)) is str and status[k] for k in ("subject", "email"))
            or not isinstance(status.get("scopes"), list)
        ):
            return None, None
        return _hash(
            [status["subject"], status["email"], status["revision"], sorted(status["scopes"])]
        ), status
    except _ERRORS:
        return None, None


def binding_current(pilot, owner, env):
    try:
        meta = env["briefing_now_source"]
        if meta["google_binding"] is None:
            return not meta["calendar_enabled"] and not meta["google_leads"]
        binding, status = token_binding(pilot, owner)
        return (
            binding == meta["google_binding"]
            and meta["google_leads"] == ("business" in meta["categories"] and GMAIL_READ in status["scopes"])
            and (
                not meta["calendar_enabled"]
                or ("calendar.list" in pilot.capabilities and CALENDAR_EVENTS in status["scopes"])
            )
        )
    except _ERRORS:
        return False


def _scope(db, owner):
    row = db.execute(
        "SELECT generation,enabled,muted FROM company_state WHERE account_id=?", (owner,)
    ).fetchone()
    if not row:
        return 0
    return None if row["enabled"] or row["muted"] else row["generation"]


def arguments(meta):
    return {
        "categories": ", ".join(meta["categories"]),
        "timezone": meta["timezone"],
        "window_start": meta["query"]["time_min"],
        "window_end": meta["query"]["time_max"],
        "calendar_source": "Primary Calendar (existing read permission)"
        if meta["calendar_enabled"]
        else (
            "Not requested"
            if "meetings" not in meta["categories"]
            else "Unavailable / no current read permission"
        ),
        "business_source": (
            "Current owner and admitted saved Gmail lead aggregates"
            if meta["google_leads"]
            else "Owner-entered local lead journal only"
        )
        if "business" in meta["categories"]
        else "Not requested",
        "completed_source": "Verified local work journal (no provider query)"
        if "completed" in meta["categories"]
        else "Not requested",
        "public_sources": ", ".join(meta["public_sources"]) or "None enabled",
        "destination": "Local Studio only; no message or schedule",
    }


def build(session, db, event, now):
    owner = session.account_id
    source = _source_row(db, owner, event)
    policy = _account_policy(db, owner)
    scope = _scope(db, owner)
    route = _route(db, owner)
    if (
        not source
        or not policy
        or not route
        or scope is None
        or not recognizes(source["content"])
        or source["session_id"] != session.id
        or source["generation"] != session.generation
        or source["timezone"] != source["intake_timezone"]
        or source["created"] > now
        or now >= source["created"] + 600
    ):
        return None
    query = _window(source["created"])
    binding, status = token_binding(session.pilot, owner)
    grant = _grant(db, owner, query, now) if "meetings" in policy["categories"] else None
    enabled = bool(
        grant
        and binding
        and CALENDAR_EVENTS in status["scopes"]
        and "calendar.list" in session.pilot.capabilities
    )
    meta = {
        "version": VERSION,
        "source_event_id": event,
        "scope": scope,
        "generation": session.generation,
        "epoch": policy["epoch"],
        "timezone": policy["timezone"],
        "categories": policy["categories"],
        "public_sources": policy["public_sources"],
        "query": query,
        "calendar_enabled": enabled,
        "calendar_grant_digest": grant if enabled else None,
        "google_binding": binding,
        "google_leads": bool(
            binding and "business" in policy["categories"] and GMAIL_READ in status["scopes"]
        ),
        "route_digest": route,
        "expires_at": source["created"] + 600,
    }
    return arguments(meta), meta


def source_current(db, owner, event, name, args, meta, now, *, require_fresh=True):
    try:
        if (
            name != OP
            or type(meta) is not dict
            or set(meta)
            != {
                "version",
                "source_event_id",
                "scope",
                "generation",
                "epoch",
                "timezone",
                "categories",
                "public_sources",
                "query",
                "calendar_enabled",
                "calendar_grant_digest",
                "google_binding",
                "google_leads",
                "route_digest",
                "expires_at",
            }
            or meta["version"] != VERSION
            or meta["source_event_id"] != event
        ):
            return False
        source = _source_row(db, owner, event)
        policy = _account_policy(db, owner)
        if (
            not source
            or not policy
            or not recognizes(source["content"])
            or source["generation"] != meta["generation"]
            or source["timezone"] != source["intake_timezone"]
            or source["created"] > now
            or meta["expires_at"] != source["created"] + 600
            or (require_fresh and now >= meta["expires_at"])
        ):
            return False
        if (
            any(meta[k] != policy[k] for k in ("epoch", "timezone", "categories", "public_sources"))
            or _scope(db, owner) != meta["scope"]
            or meta["scope"] is None
            or _route(db, owner) != meta["route_digest"]
            or _window(source["created"]) != meta["query"]
            or arguments(meta) != args
        ):
            return False
        if (
            type(meta["google_leads"]) is not bool
            or (
                meta["google_leads"]
                and ("business" not in meta["categories"] or meta["google_binding"] is None)
            )
            or type(meta["calendar_enabled"]) is not bool
            or not _match(_DIGEST, meta["route_digest"])
            or (meta["google_binding"] is not None and not _match(_DIGEST, meta["google_binding"]))
        ):
            return False
        if meta["calendar_enabled"]:
            return (
                "meetings" in meta["categories"]
                and _match(_DIGEST, meta["google_binding"])
                and _match(_DIGEST, meta["calendar_grant_digest"])
                and _grant(db, owner, meta["query"], now) == meta["calendar_grant_digest"]
            )
        return meta["calendar_grant_digest"] is None
    except _ERRORS:
        return False


def duplicate(db, owner, at):
    return (
        db.execute(
            "SELECT 1 FROM tasks WHERE account_id=? AND kind='action' AND json_extract(args,'$.name')=? AND (state IN ('waiting','running') OR (state='proposed' AND expires>?)) LIMIT 1",
            (owner, OP, at),
        ).fetchone()
        is not None
    )


def respond_exact(session, account, text, event, current, *, timings=None):
    from .voice_conversation import _propose_review
    from .studio_tasks_create import _normal_scope

    owner = session.account_id
    unavailable = (
        "The exact fresh briefing review is unavailable or another is pending. Nothing was fetched or sent.",
        None,
    )
    try:
        if not current():
            return unavailable
        with session.store.read_db() as db:
            scope = _scope(db, owner)
            if (
                scope is None
                or not _normal_scope(session, db, scope)
                or duplicate(db, owner, session.store.clock())
            ):
                return unavailable
            result = build(session, db, event, session.store.clock())
        if not result:
            return unavailable
        args, meta = result

        def fresh():
            if not current() or not binding_current(session.pilot, owner, {"briefing_now_source": meta}):
                return False
            with session.store.read_db() as db:
                return _normal_scope(session, db, scope) and source_current(
                    db, owner, event, OP, args, meta, session.store.clock()
                )

        started = time.monotonic()
        action, route = _propose_review(
            session.pilot,
            account,
            event,
            OP,
            args,
            current=fresh,
            local_review=True,
            briefing_now_source=meta,
        )
        if timings is not None:
            timings.update(
                model_ms=0.0,
                proposal_ms=(time.monotonic() - started) * 1000,
                planning_path="exact-on-demand-briefing",
                tool_state="not-dispatched",
            )
        if not action or route != "LOCAL":
            return unavailable
        return (
            "Review the exact briefing categories and source window. Approve to prepare it only here; nothing will be sent.",
            action,
        )
    except _ERRORS:
        return unavailable


def current_for_task(pilot, task, db=None):
    env = task["args"]
    owner = task["account_id"]
    if not binding_current(pilot, owner, env):
        return False
    if db is None:
        with pilot.store.read_db() as read_db:
            return current_for_task(pilot, task, read_db)
    try:
        meta = env["briefing_now_source"]
        return (
            env["approval_required"] is True
            and type(task.get("approved_until")) in (float, int)
            and task["approved_until"] > pilot.store.clock()
            and source_current(
                db, owner, env["local_review"]["event_id"], OP, env["arguments"], meta, pilot.store.clock()
            )
            and pilot.store.current(task, _db=db)
        )
    except _ERRORS:
        return False


def execute(pilot, task):
    if not current_for_task(pilot, task):
        raise ProviderError("briefing-review-changed")
    # A local snapshot/read is deliberately non-replaying if the foreground
    # worker crashes after it starts. No effect is claimed before readback.
    if not pilot.store.mark_issuing(task):
        raise ProviderError("briefing-review-changed")
    return pilot._briefing(task, on_demand=task["args"]["briefing_now_source"])


def audit_detail(task, result, reply):
    return encode(
        {
            "version": VERSION,
            "action_digest": task["action_digest"],
            "snapshot_digest": _hash(result),
            "reply_digest": _hash(reply),
        }
    )


def historical_current(session, db, task, content, result):
    """Verify exact current local receipt and source; no network."""
    try:
        owner = session.account_id
        env = json.loads(task["args"]) if isinstance(task["args"], str) else task["args"]
        meta = env["briefing_now_source"]
        marker = env["local_review"]
        now = session.store.clock()
        if (
            env["name"] != OP
            or env["approval_required"] is not True
            or type(task["approved_until"]) not in (int, float)
            or task["action_digest"] != _action_digest(owner, task["id"], env)
            or not source_current(
                db, owner, marker["event_id"], OP, env["arguments"], meta, now, require_fresh=False
            )
            or not binding_current(session.pilot, owner, env)
        ):
            return False
        if (
            not isinstance(result, dict)
            or result.get("version") != VERSION
            or result.get("verified") is not True
            or result.get("calendar_query") not in (None, meta["query"])
            or (
                not meta["calendar_enabled"]
                and any(item.get("category") == "meetings" for item in result.get("sources", []))
            )
            or (
                not meta["google_leads"]
                and any(item.get("uses_google") is True for item in result.get("sources", []))
            )
        ):
            return False
        from .store import parse_provider_time

        at = parse_provider_time(result.get("generated_at"))
        if at is None or not task["created"] <= at < task["approved_until"]:
            return False
        for event, expected in (
            ("channel-proposal", encode({"source": "local-browser", "event_id": marker["event_id"]})),
            ("local-review-approved", encode({"digest": task["action_digest"], "source": marker})),
            ("verified", encode({"error": None})),
            ("studio-briefing-now-verified", audit_detail(task, result, content)),
        ):
            rows = db.execute(
                "SELECT detail,created FROM activity WHERE account_id=? AND task_id=? AND event=? LIMIT 2",
                (owner, task["id"], event),
            ).fetchall()
            if (
                len(rows) != 1
                or rows[0]["detail"] != expected
                or rows[0]["created"] < task["created"]
                or rows[0]["created"] > now
            ):
                return False
        return True
    except _ERRORS:
        return False
