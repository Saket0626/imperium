"""Explicit company recall and bounded, non-personalized owner check-ins.

Settings never grant connector authority. Provider access, contact rules and the
existing spending limits still apply at SMS dispatch. No model is called here.
"""

from contextlib import nullcontext
from datetime import datetime
import json
import re
import secrets
from zoneinfo import ZoneInfo

from .crew_mute import read_request, request_path
from .policy import contact_decision, next_occurrence
from .profiles import effective_profile
from .store import encode, identity


SCHEMA = """
CREATE TABLE IF NOT EXISTS company_controls (
 account_id TEXT NOT NULL REFERENCES accounts(id), context TEXT NOT NULL,
 recall TEXT NOT NULL DEFAULT 'on', cadence TEXT NOT NULL DEFAULT 'off',
 local_time TEXT, timezone TEXT, weekday INTEGER, next_at REAL, anchor TEXT,
 consent_epoch INTEGER, revision INTEGER NOT NULL, source TEXT NOT NULL, updated REAL NOT NULL,
 PRIMARY KEY(account_id,context)
);
CREATE TABLE IF NOT EXISTS company_recall_exclusions (
 account_id TEXT NOT NULL REFERENCES accounts(id), event_id TEXT NOT NULL,
 PRIMARY KEY(account_id,event_id)
);
CREATE TABLE IF NOT EXISTS company_checkin_order (
 account_id TEXT PRIMARY KEY REFERENCES accounts(id), changed_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS crew_priority_signals (
 account_id TEXT PRIMARY KEY REFERENCES accounts(id), generation INTEGER NOT NULL, request_id TEXT
);
"""
MAX_LATE_SECONDS = 300
WEEKDAYS = {
    name: index
    for index, name in enumerate(
        ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
    )
}


def settings_db(db, account_id, context):
    row = db.execute(
        "SELECT * FROM company_controls WHERE account_id=? AND context=?", (account_id, context)
    ).fetchone()
    value = (
        dict(row)
        if row
        else dict(
            account_id=account_id,
            context=context,
            recall="on",
            cadence="off",
            local_time=None,
            timezone=None,
            weekday=None,
            next_at=None,
            anchor=None,
            consent_epoch=None,
            revision=0,
            source="default-off-checkins",
            updated=None,
        )
    )
    account = (
        db.execute("SELECT epoch,enabled FROM accounts WHERE id=?", (account_id,)).fetchone()
        if value["cadence"] != "off"
        else None
    )
    value["authorization_current"] = bool(
        account and account["enabled"] and value["consent_epoch"] == account["epoch"]
    )
    return value


def settings(store, account_id, context):
    with store.db() as db:
        return settings_db(db, account_id, context)


def bind_recall(db, account_id, event_id, context, *, exclude=False):
    """A restricted turn stays outside automatic history if recall is later enabled."""
    if exclude or settings_db(db, account_id, context)["recall"] != "on":
        db.execute("INSERT OR IGNORE INTO company_recall_exclusions VALUES(?,?)", (account_id, event_id))


def _requires_voice_review(state):
    return bool(state and state["enabled"] and state["context"] == "drycrew")


def voice_capture_policy(store, account_id, *, local_crew=False, db=None):
    """Read the browser media policy and capture generation in the same snapshot."""
    with nullcontext(db) if db is not None else store.read_db() as db:
        state = db.execute(
            "SELECT generation,context,enabled,muted FROM company_state WHERE account_id=?", (account_id,)
        ).fetchone()
    return (
        state["generation"] if state else 0,
        bool(state and (local_crew or state["enabled"]) and state["muted"]),
        _requires_voice_review(state),
    )


def _require_local_crew(db, account_id):
    account = db.execute(
        "SELECT 1 FROM accounts WHERE id=? AND enabled=1 AND sms_provider='local'", (account_id,)
    ).fetchone()
    if account is None:
        raise ValueError("crew-profile-required")


def validate_local_crew(store, account_id):
    with store.db() as db:
        _require_local_crew(db, account_id)


def acknowledged_request(db, account_id):
    row = db.execute(
        "SELECT request_id FROM crew_priority_signals WHERE account_id=?", (account_id,)
    ).fetchone()
    return row[0] if row is not None else None


def local_crew_mute_pending(store, db, account_id):
    request = read_request(request_path(store.path))
    return request is not None and request != acknowledged_request(db, account_id)


def settle_local_crew_mute(store, account_id, *, timeout=None):
    """Journal the latest published request once, under the existing write lock."""
    with store.db(timeout=timeout) as db:
        db.execute("BEGIN IMMEDIATE")
        _require_local_crew(db, account_id)
        request_id = read_request(request_path(store.path))
        if request_id is None:
            raise ValueError("crew-mute-signal-missing")
        state = db.execute(
            "SELECT generation,muted FROM company_state WHERE account_id=?", (account_id,)
        ).fetchone()
        generation = state["generation"] if state else 0
        muted = bool(state and state["muted"])
        if request_id == acknowledged_request(db, account_id):
            return request_id, {"muted": muted, "scope": generation}
        if not muted:
            generation += 1
            db.execute(
                "INSERT INTO company_state(account_id,context,enabled,generation,muted,updated) "
                "VALUES(?,'personal',0,?,1,?) ON CONFLICT(account_id) DO UPDATE SET "
                "generation=excluded.generation,muted=1,updated=excluded.updated",
                (account_id, generation, store.clock()),
            )
        db.execute(
            "INSERT INTO crew_priority_signals(account_id,generation,request_id) VALUES(?,?,?) "
            "ON CONFLICT(account_id) DO UPDATE SET generation=excluded.generation,request_id=excluded.request_id",
            (account_id, generation, request_id),
        )
    return request_id, {"muted": True, "scope": generation}


def view(store, account_id):
    """Owner-bound presentation metadata; no retained conversation/facts."""
    with store.db() as db:
        state = db.execute(
            "SELECT context,enabled,muted,generation FROM company_state WHERE account_id=?", (account_id,)
        ).fetchone()
        if not state or not state["enabled"]:
            inactive = {
                "active": False,
                "context": None,
                "recall": None,
                "checkins": "off",
                "scope": state["generation"] if state else 0,
            }
            if (
                state
                and state["muted"]
                and db.execute(
                    "SELECT 1 FROM accounts WHERE id=? AND sms_provider='local'", (account_id,)
                ).fetchone()
            ):
                inactive["muted"] = True
            return inactive
        value = settings_db(db, account_id, state["context"])
        return {
            "active": True,
            "muted": bool(state["muted"]),
            "voice_review_required": _requires_voice_review(state),
            "context": state["context"],
            "scope": state["generation"],
            "recall": value["recall"],
            "checkins": value["cadence"]
            if value["cadence"] == "off" or value["authorization_current"]
            else "needs fresh opt-in",
        }


def configure(store, account_id, context, text):
    """Trusted local owner control; saves settings without starting a worker."""
    if not isinstance(context, str) or not re.fullmatch(r"[a-z0-9_-]{1,32}", context):
        raise ValueError("invalid-company-context")
    account = store.account(account_id)
    change = parse(text, account["timezone"])
    if not change or change["kind"] in {"invalid", "preview"}:
        raise ValueError("invalid-company-control")
    with store.db() as db:
        db.execute("BEGIN IMMEDIATE")
        value = configure_db(
            store, db, account_id, context, change, source="local-owner:" + secrets.token_hex(16)
        )
        db.execute(
            "UPDATE company_state SET generation=generation+1 WHERE account_id=? AND context=?",
            (account_id, context),
        )
    return value


def next_slot(local_time, zone, after, weekday=None):
    for _ in range(8):
        instant = next_occurrence(local_time, zone, after)
        if weekday is None or datetime.fromtimestamp(instant, ZoneInfo(zone)).weekday() == weekday:
            return instant
        after = instant
    raise ValueError("checkin-weekday-unresolved")


def parse(text, account_zone):
    normalized = text.strip().rstrip(".! ")
    recall = re.fullmatch(r"(?i)company recall (on|facts|off)", normalized)
    if recall:
        return {"kind": "recall", "recall": recall[1].lower()}
    if normalized.lower() == "company check-ins off":
        return {"kind": "off"}
    if normalized.lower() == "company check-ins preview":
        return {"kind": "preview"}
    daily = re.fullmatch(
        r"(?i)company check-ins daily at ([0-9]{2}:[0-9]{2})(?: ([A-Za-z0-9_+/-]+))?", normalized
    )
    weekly = re.fullmatch(
        r"(?i)company check-ins weekly on ([a-z]+) at ([0-9]{2}:[0-9]{2})(?: ([A-Za-z0-9_+/-]+))?", normalized
    )
    if daily or weekly:
        if daily:
            clock, zone, weekday = daily[1], daily[2] or account_zone, None
        else:
            assert weekly is not None
            clock, zone, weekday = weekly[2], weekly[3] or account_zone, WEEKDAYS.get(weekly[1].lower())
        try:
            if weekly and weekday is None:
                raise ValueError()
            # Validation through the same local-clock implementation as dispatch scheduling.
            next_slot(clock, zone, 1_700_000_000, weekday)
        except (ValueError, KeyError):
            return {"kind": "invalid"}
        return {
            "kind": "schedule",
            "cadence": "daily" if daily else "weekly",
            "local_time": clock,
            "timezone": zone,
            "weekday": weekday,
        }
    if re.match(r"(?i)^company (recall|check-ins)\b", normalized):
        return {"kind": "invalid"}
    return None


def is_stop_text(text):
    return text.strip().lower().rstrip(".! ") in {"company off", "company check-ins off"}


def preview(preferences):
    return {
        "butler": "If you'd care for a conversation, I'm available. No reply is needed.",
        "robotic": "Vance check-in. Conversation is available; replying is optional.",
        "friend": "I'm here if you'd like a chat. No need to reply.",
    }[effective_profile(preferences, "sms")]


def cancel_queued(db, account_id, context=None):
    for row in db.execute(
        "SELECT id,args FROM tasks WHERE account_id=? AND kind='sms' "
        "AND state IN ('waiting','running') AND stage!='issuing'",
        (account_id,),
    ).fetchall():
        checkin = json.loads(row["args"]).get("company_checkin")
        if checkin and (context is None or checkin["context"] == context):
            db.execute(
                "UPDATE tasks SET state='cancelled',lease=NULL,error='checkin-preference-changed' WHERE id=?",
                (row["id"],),
            )


def _record_checkin_edit(db, account_id, changed_at):
    db.execute(
        "INSERT INTO company_checkin_order(account_id,changed_at) VALUES(?,?) "
        "ON CONFLICT(account_id) DO UPDATE SET changed_at=MAX(changed_at,excluded.changed_at)",
        (account_id, changed_at),
    )


def _prior_checkin_edit(db, account_id):
    saved = db.execute(
        "SELECT changed_at FROM company_checkin_order WHERE account_id=?", (account_id,)
    ).fetchone()
    if saved is not None:
        return saved[0]
    # The old journal could record a stop even before a schedule row existed.
    return db.execute(
        "SELECT MAX(at) FROM (SELECT MAX(updated) AS at FROM company_controls WHERE account_id=? "
        "UNION ALL SELECT MAX(m.created) FROM company_turns c JOIN messages m "
        "ON m.account_id=c.account_id AND m.event_id=c.event_id AND m.role='user' "
        "WHERE c.account_id=? AND c.command IN ('off','settings-off'))",
        (account_id, account_id),
    ).fetchone()[0]


def signed_text_time(db, account_id, event_id):
    row = db.execute(
        "SELECT MIN(created,COALESCE(bandwidth_created_at,rcs_sent_at,imessage_sent_at)) FROM receipts "
        "WHERE account_id=? AND event_id=?",
        (account_id, event_id),
    ).fetchone()
    return row[0] if row is not None else None


def context_selected_at(db, state):
    """Read the last Company selection, including journals written before this column."""
    if state is None:
        return None
    if state["selected_at"] is not None:
        return state["selected_at"]
    return journal_selection_time(db, state["account_id"])


def journal_selection_time(db, account_id, *, before_message_id=None):
    """Find the last applied Company selection at the specified intake boundary."""
    row = db.execute(
        "SELECT CASE WHEN c.command='on' THEN MIN(m.created,COALESCE(r.bandwidth_created_at,r.rcs_sent_at,r.imessage_sent_at,m.created)) "
        "ELSE m.created END FROM company_turns c JOIN messages m ON m.account_id=c.account_id "
        "AND m.event_id=c.event_id AND m.role='user' LEFT JOIN receipts r "
        "ON r.account_id=c.account_id AND r.event_id=c.event_id WHERE c.account_id=? "
        "AND c.command IN ('on','off','erase') AND (? IS NULL OR m.id<?) ORDER BY m.id DESC LIMIT 1",
        (account_id, before_message_id, before_message_id),
    ).fetchone()
    return row[0] if row is not None else None


def stop(db, account_id, context=None, *, source=None, now):
    _record_checkin_edit(db, account_id, now)
    query = "UPDATE company_controls SET cadence='off',next_at=NULL,revision=revision+1,source=COALESCE(?,source),updated=COALESCE(?,updated) WHERE account_id=?"
    args = (source, now, account_id, context) if context else (source, now, account_id)
    db.execute(query + (" AND context=?" if context else ""), args)
    cancel_queued(db, account_id, context)


def configure_db(store, db, account_id, context, change, *, source, messages_binding=None, signed_at=None):
    """Called only by authenticated intake or trusted local owner management."""
    value = settings_db(db, account_id, context)
    account = db.execute(
        "SELECT enabled,provisioned,epoch FROM accounts WHERE id=?", (account_id,)
    ).fetchone()
    if not account:
        raise ValueError("unknown-account")
    if db.execute(
        "SELECT 1 FROM privacy_jobs WHERE id=? AND state!='complete'",
        (identity(account_id, "company-content-erasure", context),),
    ).fetchone():
        raise ValueError("company-erasure-pending")
    if change["kind"] == "schedule":
        if not account["enabled"] or not account["provisioned"]:
            raise ValueError("checkin-owner-route-not-verified")
        value.update({key: change[key] for key in ("cadence", "local_time", "timezone", "weekday")})
        value["next_at"] = next_slot(value["local_time"], value["timezone"], store.clock(), value["weekday"])
        value["consent_epoch"] = account["epoch"]
    elif change["kind"] == "recall":
        if change["recall"] not in {"on", "facts", "off"}:
            raise ValueError("invalid-company-recall")
        value["recall"] = change["recall"]
    elif change["kind"] == "off":
        value.update(cadence="off", next_at=None)
    else:
        raise ValueError("invalid-company-control")
    now = store.clock()
    if change["kind"] in {"schedule", "off"}:
        _record_checkin_edit(db, account_id, now if signed_at is None else signed_at)
    value.update(revision=value["revision"] + 1, source=source, updated=now)
    cancel_queued(db, account_id, context)
    if change["kind"] == "schedule":
        arguments = {"context": context, "checkin_route_saved": True}
        if messages_binding is not None:
            arguments["messages_binding"] = messages_binding
        anchor = store._enqueue(
            db,
            account_id,
            "company_checkin_schedule",
            arguments,
            identity("company-checkins", context, value["revision"], source, secrets.token_hex(16)),
            state="verified",
        )
        value["anchor"] = anchor
        # Metadata binding lets scoped erasure include schedule/outbox descendants.
        state = db.execute(
            "SELECT generation FROM company_state WHERE account_id=?", (account_id,)
        ).fetchone()
        db.execute(
            "INSERT OR IGNORE INTO company_turns VALUES(?,?,?,?,?)",
            (account_id, anchor, context, state[0] if state else 0, "checkin-schedule"),
        )
    db.execute(
        "INSERT OR REPLACE INTO company_controls VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
        tuple(
            value[key]
            for key in (
                "account_id",
                "context",
                "recall",
                "cadence",
                "local_time",
                "timezone",
                "weekday",
                "next_at",
                "anchor",
                "consent_epoch",
                "revision",
                "source",
                "updated",
            )
        ),
    )
    return settings_db(db, account_id, context)


def bind(store, db, account_id, event_id, text, state, *, channel, messages_binding=None):
    if not text.strip().lower().startswith(("company recall", "company check-ins")):
        return None
    account = db.execute("SELECT timezone FROM accounts WHERE id=?", (account_id,)).fetchone()
    command = parse(text, account[0])
    if command is None:
        return None
    if not state:
        db.execute(
            "INSERT INTO company_state(account_id,context,enabled,generation,updated) VALUES(?,'personal',0,1,?)",
            (account_id, store.clock()),
        )
        state = db.execute("SELECT * FROM company_state WHERE account_id=?", (account_id,)).fetchone()
    context, generation = state["context"], state["generation"]
    kind = command["kind"]
    signed_at = (
        signed_text_time(db, account_id, event_id) if kind == "schedule" and channel == "sms" else None
    )
    marker = "settings"
    if kind == "schedule" and channel == "voice":
        marker = "settings-text-required"
    elif kind in {"invalid", "preview"}:
        marker = "settings-" + kind
    elif kind == "off":
        stop(db, account_id, source=event_id, now=store.clock())
        marker = "settings-off"
    elif not state["enabled"]:
        marker = "settings-inactive"
    else:
        prior = _prior_checkin_edit(db, account_id) if signed_at is not None else None
        selected_at = context_selected_at(db, state) if signed_at is not None else None
        if selected_at is not None and signed_at < selected_at:
            marker = "settings-context-changed"
        elif prior is not None and signed_at <= prior:
            marker = "settings-superseded"
        else:
            configure_db(
                store,
                db,
                account_id,
                context,
                command,
                source=event_id,
                messages_binding=messages_binding,
                signed_at=signed_at,
            )
    if marker in {"settings", "settings-off"}:
        generation += 1
        db.execute("UPDATE company_state SET generation=? WHERE account_id=?", (generation, account_id))
    db.execute(
        "INSERT INTO company_turns VALUES(?,?,?,?,?)", (account_id, event_id, context, generation, marker)
    )
    return dict(
        account_id=account_id, event_id=event_id, context=context, generation=generation, command=marker
    )


def control_reply(binding, preferences, value):
    marker = binding["command"]
    if marker == "settings-text-required":
        return "To enable or change check-ins, send the exact schedule by authenticated text or use local account controls. No schedule was changed by voice."
    if marker == "settings-invalid":
        return (
            "Use Company recall on, facts, or off. For check-ins, use Company check-ins daily at 18:00 "
            "America/Chicago, or weekly on Tuesday at 18:00 America/Chicago. Use a 24-hour time and your timezone. Company check-ins off stops them."
        )
    if marker == "settings-inactive":
        return "Choose Company on <name> first, then set that context's recall or check-ins. Nothing was enabled."
    if marker == "settings-superseded":
        return "I kept your newer check-in settings."
    if marker == "settings-context-changed":
        return "The Company context changed before that check-in request arrived. Send the schedule again in the context you want."
    if marker == "context-selection-superseded":
        return "I kept your newer Company selection."
    if marker == "settings-preview":
        return "Preview only: " + preview(preferences)
    if marker == "settings-off":
        return "Company check-ins are off for all your contexts. Undispatched check-ins stopped; anything already with the provider may still arrive."
    if marker != "settings":
        return None
    # The persisted source turn, not model text, is the setting's provenance.
    return status_text(value)


def status_text(value):
    recall = {
        "on": "this context's thread and explicit saved facts",
        "facts": "explicit saved facts only",
        "off": "only the current message",
    }[value["recall"]]
    schedule = "Check-ins are off."
    if value["cadence"] != "off":
        day = "" if value["weekday"] is None else " on " + list(WEEKDAYS)[value["weekday"]].title()
        schedule = f"Saved {value['cadence']} check-ins{day} at {value['local_time']} {value['timezone']}. Delivery follows your contact rules, provider access and budget."
        if not value["authorization_current"]:
            schedule += " Check-ins are suspended. Set the schedule again in your preferred text thread or in local account controls."
    return f"Recall uses {recall}. Saved copies remain until removed separately. " + schedule


def _checkin_route(db, account_id, anchor):
    return db.execute(
        "SELECT json_extract(args,'$.messages_binding') AS binding FROM tasks "
        "WHERE account_id=? AND id=? AND kind='company_checkin_schedule' "
        "AND json_type(args,'$.checkin_route_saved')='true'",
        (account_id, anchor),
    ).fetchone()


def repair_checkin_routes(db):
    """Migrate legacy consent only when its original authenticated text proves the route."""
    rows = db.execute(
        "SELECT c.*,a.args AS anchor_args FROM company_controls c LEFT JOIN tasks a "
        "ON a.account_id=c.account_id AND a.id=c.anchor AND a.kind='company_checkin_schedule' "
        "WHERE c.cadence!='off' AND c.consent_epoch IS NOT NULL "
        "AND COALESCE(json_type(a.args,'$.checkin_route_saved'),'')!='true'"
    ).fetchall()
    for value in rows:
        account_id, context, event = value["account_id"], value["context"], value["source"]
        source = db.execute(
            "SELECT t.args FROM tasks t JOIN company_turns c ON c.account_id=t.account_id "
            "AND c.event_id=? AND c.context=? AND c.command='settings' "
            "WHERE t.id=? AND t.account_id=? AND t.kind='conversation' AND t.epoch=? "
            "AND json_extract(t.args,'$.event_id')=c.event_id",
            (event, context, identity(account_id, "conversation", event), account_id, value["consent_epoch"]),
        ).fetchone()
        args = json.loads(source[0]) if source else {}
        legacy_anchor = json.loads(value["anchor_args"]) if value["anchor_args"] else {}
        text = args.get("text")
        change = parse(text, value["timezone"]) if isinstance(text, str) else None
        binding = args.get("messages_binding")
        if (
            legacy_anchor.get("context") != context
            or not change
            or change["kind"] != "schedule"
            or any(change[key] != value[key] for key in ("cadence", "local_time", "timezone", "weekday"))
            or ("messages_binding" in args and not isinstance(binding, str))
        ):
            db.execute(
                "UPDATE company_controls SET consent_epoch=NULL WHERE account_id=? AND context=?",
                (account_id, context),
            )
            cancel_queued(db, account_id, context)
            continue
        anchor = {"context": context, "checkin_route_saved": True}
        if binding is not None:
            anchor["messages_binding"] = binding
        db.execute("UPDATE tasks SET args=? WHERE id=?", (encode(anchor), value["anchor"]))


def dispatch_allowed(db, account_id, payload, now, preferences, *, messages_binding=None):
    value = settings_db(db, account_id, payload.get("context"))
    account = db.execute(
        "SELECT enabled,provisioned,epoch FROM accounts WHERE id=?", (account_id,)
    ).fetchone()
    state = db.execute("SELECT * FROM company_state WHERE account_id=?", (account_id,)).fetchone()
    route = _checkin_route(db, account_id, value["anchor"])
    return bool(
        account
        and state
        and account["enabled"]
        and account["provisioned"]
        and route is not None
        and route["binding"] == messages_binding
        and value["cadence"] != "off"
        and value["consent_epoch"] == account["epoch"]
        and payload.get("revision") == value["revision"]
        and state["enabled"]
        and not state["muted"]
        and state["context"] == value["context"]
        and state["link"] != "offline"
        and payload.get("slot", float("inf")) <= now < payload.get("expires_at", 0)
        and contact_decision(preferences, now, channel="sms")["allowed"]
    )


def tick(store, db, now):
    rows = db.execute("SELECT * FROM company_controls WHERE cadence!='off' AND next_at<=?", (now,)).fetchall()
    for raw in rows:
        value = dict(raw)
        payload = {
            "context": value["context"],
            "revision": value["revision"],
            "slot": value["next_at"],
            "expires_at": value["next_at"] + MAX_LATE_SECONDS,
        }
        account = db.execute("SELECT preferences FROM accounts WHERE id=?", (value["account_id"],)).fetchone()
        preferences = json.loads(account[0])
        # At most one occurrence; outages/quiet hours are skipped, never accumulated.
        route = _checkin_route(db, value["account_id"], value["anchor"])
        if route is not None and dispatch_allowed(
            db, value["account_id"], payload, now, preferences, messages_binding=route["binding"]
        ):
            task = store._enqueue(
                db,
                value["account_id"],
                "sms",
                {"body": preview(preferences), "company_checkin": payload},
                identity("company-checkin-slot", value["anchor"], value["next_at"]),
                parent=value["anchor"],
            )
            state = db.execute(
                "SELECT generation FROM company_state WHERE account_id=?", (value["account_id"],)
            ).fetchone()
            db.execute(
                "UPDATE company_turns SET generation=?,command='checkin' WHERE account_id=? AND event_id=?",
                (state[0], value["account_id"], task),
            )
            db.execute("UPDATE tasks SET expires=? WHERE id=?", (payload["expires_at"], task))
        next_at = next_slot(value["local_time"], value["timezone"], now, value["weekday"])
        db.execute(
            "UPDATE company_controls SET next_at=? WHERE account_id=? AND context=?",
            (next_at, value["account_id"], value["context"]),
        )
