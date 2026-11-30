"""Selected verified Calendar event -> independent Google Tasks create review."""

from datetime import datetime
import json
import time

from . import studio_calendar_reschedule as calendar, studio_tasks_create as task
from .studio_calendar_reminder import _eligible
from .studio_calendar_offer import _ERRORS, _ID, _DIGEST, _match, _source_row, _hash
from .google import _reject_json_constant, _unique_json_object
from .google_tasks_create_provider import canonical_arguments, CREATE
from .contracts import ProviderError

PREFIX = "Create Google task for selected Calendar event from exact form "
VERSION = "studio-calendar-task-v1"
_KEYS = ("source_action_id", "source_digest", "event_id", "event_digest", "task")


def recognizes(text):
    return type(text) is str and (text == PREFIX.rstrip() or text.startswith(PREFIX))


def command(form):
    try:
        if (
            type(form) is not dict
            or set(form) != set(_KEYS)
            or not _match(_ID, form["source_action_id"])
            or not _match(_DIGEST, form["source_digest"])
            or not _match(calendar._EVENT, form["event_id"])
            or not _match(_DIGEST, form["event_digest"])
        ):
            raise ValueError()
        args = canonical_arguments(CREATE, form["task"])
        text = PREFIX + json.dumps(
            {k: form[k] if k != "task" else args for k in _KEYS},
            ensure_ascii=False,
            separators=(",", ":"),
            allow_nan=False,
        )
        if len(text) > 1800:
            raise ValueError()
        return text
    except _ERRORS:
        raise ProviderError("calendar-task-form-invalid") from None


def parse(text):
    if not recognizes(text) or len(text) > 1800:
        raise ProviderError("calendar-task-form-invalid")
    try:
        form = json.loads(
            text[len(PREFIX) :], object_pairs_hook=_unique_json_object, parse_constant=_reject_json_constant
        )
        if command(form) != text:
            raise ValueError()
        return form
    except _ERRORS:
        raise ProviderError("calendar-task-form-invalid") from None


def grant_ready(pilot, owner):
    from .studio_combined_day_plan import grant_ready as calendar_ready

    try:
        grant = task.grant_current(pilot, owner)
        return bool(calendar_ready(pilot, owner) and grant and grant.expires_at > pilot.store.clock())
    except _ERRORS:
        return False


def available(session):
    return bool(
        session
        and session.local_review_enabled
        and not session.owner_offline
        and not session.crew_profile
        and session._carrier_live is None
        and getattr(session, "external_reviews_enabled", True)
        and grant_ready(session.pilot, session.account_id)
    )


def preview(session, scope, generation, action):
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
                if not task._normal_scope(session, db, scope):
                    return None
                now = session.store.clock()
                source = calendar._source(db, session.account_id, action, session.id, now)
                if not source:
                    return None
                source["events"] = _eligible(db, session.account_id, source, now)
                return calendar._public(source) if source["events"] else None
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
        source = calendar._source(db, owner, form["source_action_id"], row["session_id"], now)
        if (
            not source
            or source["source_digest"] != form["source_digest"]
            or source["timezone"] != row["timezone"]
            or source["timezone"] != row["intake_timezone"]
        ):
            raise ValueError()
        event = next(
            (
                e
                for e in _eligible(db, owner, source, now)
                if e["event_id"] == form["event_id"] and calendar.event_digest(e) == form["event_digest"]
            ),
            None,
        )
        observed = datetime.fromisoformat(source["observed_at"]).timestamp()
        if not event or not observed <= row["created"] < source["expires_at"]:
            raise ValueError()
        args = canonical_arguments(CREATE, form["task"])
        return args, {
            "version": VERSION,
            "source_action_id": form["source_action_id"],
            "source_digest": source["source_digest"],
            "source_identity_digest": _hash(["primary", event["event_id"]]),
            "source_event_digest": form["event_digest"],
            "source_event_id": event_id,
            "observed_at": observed,
            "expires_at": source["expires_at"],
        }
    except _ERRORS:
        raise ProviderError("calendar-task-source-invalid") from None


def source_current(db, owner, event_id, name, args, metadata, now):
    try:
        return (
            name == CREATE and type(metadata) is dict and proof(db, owner, event_id, now) == (args, metadata)
        )
    except _ERRORS:
        return False


def duplicate(db, owner, args, metadata, *, exclude=None):
    return bool(
        db.execute(
            "SELECT 1 FROM tasks WHERE account_id=? AND kind='action' AND json_extract(args,'$.name')=? "
            "AND json_extract(args,'$.calendar_task_source.source_identity_digest')=? AND json_extract(args,'$.arguments.tasklist_id')=? "
            "AND json_extract(args,'$.arguments.title')=? AND json_extract(args,'$.arguments.due_date') IS ? "
            "AND (? IS NULL OR id!=?) AND state IN ('proposed','waiting','running','uncertain','verified') LIMIT 1",
            (
                owner,
                CREATE,
                metadata["source_identity_digest"],
                args["tasklist_id"],
                args["title"],
                args.get("due_date"),
                exclude,
                exclude,
            ),
        ).fetchone()
    )


def respond_exact(session, account, text, event_id, current, *, timings=None):
    if not recognizes(text):
        return None
    if not available(session) or not current():
        return (
            "Choose the exact verified Calendar event and admitted Google Tasks list in connected Studio. Nothing was created.",
            None,
        )
    from .voice_conversation import _propose_review

    owner, store = session.account_id, session.store
    try:
        grant = task.grant_current(session.pilot, owner)
        with store.read_db() as db:
            scope = session.context_generation(db)
            row = _source_row(db, owner, event_id)
            if not task._normal_scope(session, db, scope) or not row or row["content"] != text:
                raise ValueError()
            args, meta = proof(db, owner, event_id, store.clock())
            if (
                not grant
                or args["tasklist_id"] not in grant.tasklist_ids
                or grant.expires_at <= store.clock()
            ):
                raise ValueError()
            if duplicate(db, owner, args, meta) or task.unresolved_same(db, owner, args):
                return (
                    "That exact task already has a review or saved outcome. Check Activity; nothing was duplicated.",
                    None,
                )
        binding = {"revision": grant.revision, "admission_epoch": grant.account_epoch}
        envelope = {"name": CREATE, "arguments": args, "tasks_create_binding": binding}
    except _ERRORS:
        return "That exact event, title, date or list is no longer available. Nothing was created.", None

    def exact_current():
        if (
            not current()
            or not available(session)
            or not task.binding_current(session.pilot, owner, envelope)
        ):
            return False
        with store.read_db() as db:
            return task._normal_scope(session, db, scope) and source_current(
                db, owner, event_id, CREATE, args, meta, store.clock()
            )

    began = time.monotonic()
    action, route = _propose_review(
        session.pilot,
        account,
        event_id,
        CREATE,
        args,
        current=exact_current,
        local_review=True,
        tasks_create_binding=binding,
        calendar_task_source=meta,
    )
    if timings is not None:
        timings.update(
            model_ms=0.0,
            proposal_ms=(time.monotonic() - began) * 1000,
            planning_path="selected-calendar-task",
            tool_state="not-dispatched",
        )
    if not action or route != "LOCAL":
        return "The exact task review is unavailable. Nothing was created.", None
    return (
        "Review the exact task title, list and optional date. No task was created and the Calendar event is unchanged.",
        action,
    )
