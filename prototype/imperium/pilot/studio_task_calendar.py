"""Exact current verified personal Google task -> independent Calendar event review."""

from datetime import datetime
import json
import time

from . import studio_calendar_entry as calendar, google_tasks_provider as tasks
from .studio_calendar_offer import _ERRORS, _ID, _DIGEST, _match, _timestamp, _source_row, _hash
from .google import _unique_json_object, _reject_json_constant
from .contracts import ProviderError
from .store import Store, _action_digest, encode
from .presence import current_db, private_action

PREFIX = "Create Calendar event for selected Google task from exact form "
VERSION = "studio-task-calendar-v1"
FRESH_SECONDS = 900
_KEYS = ("source_action_id", "source_digest", "task_id", "task_digest", "event")


def recognizes(text):
    return type(text) is str and (text == PREFIX.rstrip() or text.startswith(PREFIX))


def command(form):
    try:
        if (
            type(form) is not dict
            or set(form) != set(_KEYS)
            or not _match(_ID, form["source_action_id"])
            or not _match(_DIGEST, form["source_digest"])
            or not _match(_DIGEST, form["task_digest"])
        ):
            raise ValueError()
        tasks.tasklist_id(form["task_id"])
        args = calendar.arguments(calendar.command(form["event"]))
        event = {k: args[k] for k in ("summary", "start", "end", "timezone")}
        text = PREFIX + json.dumps(
            {k: form[k] if k != "event" else event for k in _KEYS},
            ensure_ascii=False,
            separators=(",", ":"),
            allow_nan=False,
        )
        if len(text) > 1800:
            raise ValueError()
        return text
    except _ERRORS:
        raise ProviderError("task-calendar-form-invalid") from None


def parse(text):
    if not recognizes(text) or len(text) > 1800:
        raise ProviderError("task-calendar-form-invalid")
    try:
        f = json.loads(
            text[len(PREFIX) :], object_pairs_hook=_unique_json_object, parse_constant=_reject_json_constant
        )
        if command(f) != text:
            raise ValueError()
        return f
    except _ERRORS:
        raise ProviderError("task-calendar-form-invalid") from None


def grant_ready(pilot, owner):
    try:
        if (
            not calendar.grant_ready(pilot, owner)
            or tasks.TASKS_LIST not in pilot.capabilities
            or pilot.google_tasks_manager is None
        ):
            return False
        grant = pilot.google_tasks_manager.load(owner)
        return bool(
            grant
            and grant.expires_at > pilot.store.clock()
            and pilot.external_binding_current(owner, tasks.TASKS_LIST, grant.revision)
        )
    except _ERRORS:
        return False


def available(session):
    return bool(calendar.available(session) and grant_ready(session.pilot, session.account_id))


def binding_current(pilot, owner, envelope):
    try:
        if not grant_ready(pilot, owner):
            return False
        m = envelope["task_calendar_source"]
        grant = pilot.google_tasks_manager.load(owner)
        return (
            grant.revision == m["read_revision"]
            and grant.account_epoch == m["read_admission_epoch"]
            and _hash(grant.subject) == m["subject_digest"]
            and any(_hash(x) == m["list_digest"] for x in grant.tasklist_ids)
        )
    except _ERRORS:
        return False


def _source(db, owner, action, session_id, now):
    from .local_review import _turn_matches
    from .revisions import latest_target
    from .work_status import _visible_task
    from .google_tasks_provider import _receipt_counts, render_tasks_receipt

    if not _match(_ID, action) or not _match(_ID, session_id) or not _timestamp(now):
        return None
    row = db.execute(
        "SELECT a.id,a.epoch,a.timezone FROM accounts a JOIN local_voice_sessions s ON s.account_id=a.id AND s.epoch=a.epoch JOIN studio_session_origins o ON o.session_id=s.id WHERE a.id=? AND s.id=? AND a.enabled=1 AND a.provisioned=1 AND a.sms_provider!='local' AND o.mode='normal' AND NOT EXISTS(SELECT 1 FROM company_state c WHERE c.account_id=a.id AND (c.enabled OR c.muted)) AND NOT EXISTS(SELECT 1 FROM google_connection_changes g WHERE g.account_id=a.id)",
        (owner, session_id),
    ).fetchone()
    if not row:
        return None
    task = _visible_task(db, dict(row), action)
    if (
        not task
        or task["state"] != "verified"
        or task["stage"] == "erased"
        or task["error"] is not None
        or task["approval_binding"] is not None
        or task["held_for_revision"]
        or task["cancellation_requested"]
        or latest_target(db, owner, action) != action
        or private_action(db, owner, action)
    ):
        return None
    env = task["args"]
    marker = env.get("local_review")
    binding = Store.external_read_binding(env)
    if (
        env.get("name") != tasks.TASKS_LIST
        or env.get("approval_required") is not True
        or "messages_binding" in env
        or not binding
        or binding[0] != tasks.NAMESPACE
        or not Store.canvas_action_current(db, owner, env)
        or type(marker) is not dict
        or marker.get("session_id") != session_id
        or task["action_digest"] != _action_digest(owner, action, env)
        or not _turn_matches(db, owner, action, marker, now, require_live_turn=False)
    ):
        return None
    links = db.execute(
        "SELECT l.event_id,m.content,n.event_id AS normal_event FROM owner_action_links l LEFT JOIN messages m ON m.account_id=l.account_id AND m.event_id=l.event_id AND m.role='user' LEFT JOIN normal_turns n ON n.account_id=m.account_id AND n.event_id=m.event_id WHERE l.account_id=? AND l.action_id=?",
        (owner, action),
    ).fetchall()
    verifies = db.execute(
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
        or len(verifies) != 1
        or verifies[0]["detail"] != encode({"error": None})
        or not _timestamp(verifies[0]["created"])
    ):
        return None
    result = task["result"]
    args = env["arguments"]
    data = result["data"]
    if (
        not render_tasks_receipt(tasks.TASKS_LIST, args, result)
        or data.get("account_id") != owner
        or data.get("connection_revision") != binding[1]
        or data.get("admission_epoch") != env["read_admission_epoch"]
        or data.get("task_epoch") != task["epoch"]
        or data.get("complete") is not True
    ):
        return None
    _receipt_counts(tasks.TASKS_LIST, args, data)
    observed = datetime.fromisoformat(result["retrieved_at"])
    stamp = observed.timestamp()
    if not task["created"] <= stamp <= verifies[0]["created"] <= now or now - stamp >= FRESH_SECONDS:
        return None
    eligible = []
    for item in data["tasks"]:
        title = item["title"]
        if (
            item["status"] == "needsAction"
            and item["parent_task_id"] is None
            and item["completed_at"] is None
            and not title["truncated"]
        ):
            try:
                name = tasks._literal(title["text"], calendar.MAX_SUMMARY)
            except _ERRORS:
                continue
            eligible.append(
                {
                    "task_id": item["task_id"],
                    "task_digest": _hash(item),
                    "title": name,
                    "due_date": item["due_date"],
                }
            )
    return {
        "version": VERSION,
        "source_action_id": action,
        "source_digest": _hash(
            [
                VERSION,
                owner,
                row["epoch"],
                action,
                session_id,
                task["action_digest"],
                verifies[0]["created"],
                links[0]["content"],
                result,
                row["timezone"],
            ]
        ),
        "observed_at": stamp,
        "expires_at": stamp + FRESH_SECONDS,
        "timezone": row["timezone"],
        "read_revision": binding[1],
        "read_admission_epoch": env["read_admission_epoch"],
        "subject_digest": _hash(data["google_subject"]),
        "list_digest": _hash(data["tasklist_id"]),
        "tasks": eligible,
    }


def preview(session, scope, generation, action):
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
                src = _source(db, session.account_id, action, session.id, session.store.clock())
            if (
                not src
                or not src["tasks"]
                or not binding_current(session.pilot, session.account_id, {"task_calendar_source": src})
            ):
                return None
            return {
                k: src[k]
                for k in ("version", "source_action_id", "source_digest", "expires_at", "timezone", "tasks")
            }
    except _ERRORS:
        return None


def proof(db, owner, event_id, now):
    try:
        row = _source_row(db, owner, event_id)
        if (
            not row
            or row["created"] > now
            or not db.execute(
                "SELECT 1 FROM local_voice_sessions WHERE id=? AND account_id=? AND expires>?",
                (row["session_id"], owner, now),
            ).fetchone()
        ):
            raise ValueError()
        form = parse(row["content"])
        source = _source(db, owner, form["source_action_id"], row["session_id"], now)
        if (
            not source
            or source["source_digest"] != form["source_digest"]
            or source["timezone"] != row["timezone"]
            or source["timezone"] != row["intake_timezone"]
            or not source["observed_at"] <= row["created"] < source["expires_at"]
        ):
            raise ValueError()
        picked = next(
            (
                x
                for x in source["tasks"]
                if x["task_id"] == form["task_id"] and x["task_digest"] == form["task_digest"]
            ),
            None,
        )
        args = calendar.arguments(calendar.command(form["event"]))
        if (
            not picked
            or args["timezone"] != source["timezone"]
            or datetime.fromisoformat(args["start"]).timestamp() <= now
        ):
            raise ValueError()
        meta = {
            k: source[k]
            for k in (
                "version",
                "source_action_id",
                "source_digest",
                "read_revision",
                "read_admission_epoch",
                "subject_digest",
                "list_digest",
                "expires_at",
            )
        }
        return args, meta | {
            "source_identity_digest": _hash(
                [source["subject_digest"], source["list_digest"], picked["task_id"]]
            ),
            "source_task_digest": picked["task_digest"],
            "source_event_id": event_id,
        }
    except _ERRORS:
        raise ProviderError("task-calendar-source-invalid") from None


def source_current(db, owner, event_id, name, args, metadata, now):
    try:
        return (
            name == calendar.CREATE
            and type(metadata) is dict
            and proof(db, owner, event_id, now) == (args, metadata)
        )
    except _ERRORS:
        return False


def duplicate(db, owner, args, metadata, *, exclude=None):
    return bool(
        db.execute(
            "SELECT 1 FROM tasks WHERE account_id=? AND kind='action' AND json_extract(args,'$.name')=? AND json_extract(args,'$.task_calendar_source.source_identity_digest')=? AND json_extract(args,'$.arguments.summary')=? AND julianday(json_extract(args,'$.arguments.start'))=julianday(?) AND julianday(json_extract(args,'$.arguments.end'))=julianday(?) AND (? IS NULL OR id!=?) AND state IN ('proposed','waiting','running','uncertain','verified') LIMIT 1",
            (
                owner,
                calendar.CREATE,
                metadata["source_identity_digest"],
                args["summary"],
                args["start"],
                args["end"],
                exclude,
                exclude,
            ),
        ).fetchone()
    )


def respond_exact(session, account, text, event_id, current, *, timings=None):
    if not recognizes(text):
        return None
    if not available(session) or not current():
        return "Choose the exact current Google task in connected Studio. No event was created.", None
    from .studio_tasks_create import _normal_scope
    from .voice_conversation import _propose_review

    store, owner = session.store, session.account_id
    try:
        with store.read_db() as db:
            scope = session.context_generation(db)
            row = _source_row(db, owner, event_id)
            if not _normal_scope(session, db, scope) or not row or row["content"] != text:
                raise ValueError()
            args, meta = proof(db, owner, event_id, store.clock())
            if duplicate(db, owner, args, meta) or calendar.unresolved_same(db, owner, args):
                return (
                    "That exact event already has a review or saved outcome. Check Activity; nothing was duplicated.",
                    None,
                )
        if not binding_current(session.pilot, owner, {"task_calendar_source": meta}):
            raise ValueError()
    except _ERRORS:
        return "The current task or exact Calendar details could not be verified. Nothing was created.", None

    def exact_current():
        if (
            not current()
            or not available(session)
            or not binding_current(session.pilot, owner, {"task_calendar_source": meta})
        ):
            return False
        with store.read_db() as db:
            return _normal_scope(session, db, scope) and source_current(
                db, owner, event_id, calendar.CREATE, args, meta, store.clock()
            )

    started = time.monotonic()
    action, route = _propose_review(
        session.pilot,
        account,
        event_id,
        calendar.CREATE,
        args,
        current=exact_current,
        local_review=True,
        task_calendar_source=meta,
    )
    if timings is not None:
        timings.update(
            model_ms=0.0,
            proposal_ms=(time.monotonic() - started) * 1000,
            planning_path="selected-task-calendar",
            tool_state="not-dispatched",
        )
    if not action or route != "LOCAL":
        return "The exact event review is no longer available. Nothing was created.", None
    return "Review the exact personal Calendar event. No event was created and the task is unchanged.", action
