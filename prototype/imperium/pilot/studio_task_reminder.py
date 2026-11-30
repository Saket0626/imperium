"""Exact current Google Tasks open root item -> separately reviewed local reminder."""

from datetime import datetime
import json
import time
from . import studio_task_calendar as selected, google_tasks_provider as tasks
from .studio_calendar_offer import _ERRORS, _ID, _DIGEST, _match, _source_row, _hash
from .studio_reminder_entry import arguments as reminder_arguments, PREFIX as REMINDER_PREFIX, SEPARATOR
from .studio_reminders import KIND
from .contracts import ProviderError
from .google import _reject_json_constant, _unique_json_object
from .store import encode

PREFIX = "Create local reminder for selected Google task from exact form "
VERSION = "studio-task-reminder-v1"
_KEYS = ("source_action_id", "source_digest", "task_id", "task_digest", "timezone", "at", "text")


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
            or not all(type(form[k]) is str for k in ("timezone", "at", "text"))
        ):
            raise ValueError()
        tasks.tasklist_id(form["task_id"])
        text = PREFIX + json.dumps(
            {k: form[k] for k in _KEYS}, ensure_ascii=False, separators=(",", ":"), allow_nan=False
        )
        if len(text) > 1800:
            raise ValueError()
        return text
    except _ERRORS:
        raise ProviderError("task-reminder-form-invalid") from None


def parse(text):
    if not recognizes(text) or len(text) > 1800:
        raise ProviderError("task-reminder-form-invalid")
    try:
        f = json.loads(
            text[len(PREFIX) :], object_pairs_hook=_unique_json_object, parse_constant=_reject_json_constant
        )
        if command(f) != text:
            raise ValueError()
        return f
    except _ERRORS:
        raise ProviderError("task-reminder-form-invalid") from None


def grant_ready(pilot, owner):
    try:
        if (
            not getattr(pilot, "local_reminders_enabled", False)
            or pilot.owner_offline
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
    return bool(
        session is not None
        and session.local_review_enabled is True
        and session.local_reminders_enabled is True
        and not session.owner_offline
        and not session.crew_profile
        and session._carrier_live is None
        and getattr(session, "external_reviews_enabled", True)
        and grant_ready(session.pilot, session.account_id)
    )


def binding_current(pilot, owner, envelope):
    try:
        if not grant_ready(pilot, owner):
            return False
        m = envelope["task_reminder_source"]
        grant = pilot.google_tasks_manager.load(owner)
        return (
            grant.revision == m["read_revision"]
            and grant.account_epoch == m["read_admission_epoch"]
            and _hash(grant.subject) == m["subject_digest"]
            and any(_hash(x) == m["list_digest"] for x in grant.tasklist_ids)
        )
    except _ERRORS:
        return False


def conflict(db, owner, source):
    """Reject obsolete list reads and unresolved later known writes.

    Central Tasks completion/date-correction intentionally does not retain
    the provider item ID; unresolved write lineage in the same saved list
    conservatively requires a new read rather than guessing which item.
    """
    try:
        action = source["source_action_id"]
        row = db.execute(
            "SELECT t.epoch,json_extract(t.args,'$.arguments.tasklist_id') AS list_id,a.id AS audit_id FROM tasks t JOIN activity a ON a.account_id=t.account_id AND a.task_id=t.id AND a.event='verified' WHERE t.id=? AND t.account_id=?",
            (action, owner),
        ).fetchall()
        if (
            len(row) != 1
            or type(row[0]["list_id"]) is not str
            or _hash(row[0]["list_id"]) != source["list_digest"]
        ):
            return True
        source_row = row[0]
        if db.execute(
            "SELECT 1 FROM tasks t JOIN activity a ON a.account_id=t.account_id AND a.task_id=t.id AND a.event='verified' "
            "WHERE t.account_id=? AND t.epoch=? AND t.kind='action' AND t.state='verified' AND json_extract(t.args,'$.name')=? "
            "AND json_extract(t.args,'$.arguments.tasklist_id')=? AND a.id>? LIMIT 1",
            (owner, source_row["epoch"], tasks.TASKS_LIST, source_row["list_id"], source_row["audit_id"]),
        ).fetchone():
            return True
        # The protected mutation journal holds item identity separately. At
        # the local SQLite transaction boundary, block a possibly overlapping
        # unresolved write or newer verified write in the same selected list.
        return bool(
            db.execute(
                "SELECT 1 FROM tasks t LEFT JOIN tasks origin ON origin.id=json_extract(t.args,'$.arguments.source_operation_id') AND origin.account_id=t.account_id AND origin.kind='action' "
                "WHERE t.account_id=? AND t.epoch=? AND t.kind='action' AND json_extract(t.args,'$.name') IN ('tasks.task.complete','tasks.task.reschedule') "
                "AND (origin.id IS NULL OR json_extract(origin.args,'$.arguments.tasklist_id') IS NULL OR json_extract(origin.args,'$.arguments.tasklist_id')=?) "
                "AND (t.state IN ('proposed','waiting','running','uncertain') OR (t.state='verified' AND (NOT EXISTS(SELECT 1 FROM activity a WHERE a.account_id=t.account_id AND a.task_id=t.id AND a.event='verified') OR EXISTS(SELECT 1 FROM activity a WHERE a.account_id=t.account_id AND a.task_id=t.id AND a.event='verified' AND a.id>?)))) LIMIT 1",
                (owner, source_row["epoch"], source_row["list_id"], source_row["audit_id"]),
            ).fetchone()
        )
    except _ERRORS:
        return True


def _source(db, owner, action, session_id, now):
    result = selected._source(db, owner, action, session_id, now)
    if not result or conflict(db, owner, result):
        return None
    return result | {"version": VERSION}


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
                source = _source(db, session.account_id, action, session.id, session.store.clock())
            if (
                not source
                or not source["tasks"]
                or not binding_current(session.pilot, session.account_id, {"task_reminder_source": source})
            ):
                return None
            return {
                k: source[k]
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
            or source["timezone"] != form["timezone"]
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
        if not picked:
            raise ValueError()
        literal = (
            REMINDER_PREFIX
            + form["at"]
            + " in "
            + form["timezone"]
            + SEPARATOR
            + json.dumps(form["text"], ensure_ascii=False, separators=(",", ":"))
        )
        args = reminder_arguments(literal, form["timezone"], arrival=row["created"], now=now)
        due = datetime.fromisoformat(args["at"]).timestamp()
        if len(KIND + encode(args)) > 1000 or due <= now:
            raise ValueError()
        metadata = {
            k: source[k]
            for k in (
                "version",
                "source_action_id",
                "source_digest",
                "read_revision",
                "read_admission_epoch",
                "subject_digest",
                "list_digest",
                "observed_at",
            )
        }
        return args, metadata | {
            "expires_at": min(source["expires_at"], due),
            "source_identity_digest": _hash(
                [source["subject_digest"], source["list_digest"], picked["task_id"]]
            ),
            "source_task_digest": picked["task_digest"],
            "source_event_id": event_id,
        }
    except _ERRORS:
        raise ProviderError("task-reminder-source-invalid") from None


def source_current(db, owner, event_id, name, args, metadata, now):
    try:
        return name == KIND and type(metadata) is dict and proof(db, owner, event_id, now) == (args, metadata)
    except _ERRORS:
        return False


def duplicate(db, owner, args, metadata, now, *, exclude=None):
    return bool(
        db.execute(
            "SELECT 1 FROM tasks WHERE account_id=? AND kind='action' AND json_extract(args,'$.name')=? "
            "AND json_extract(args,'$.task_reminder_source.source_identity_digest')=? AND julianday(json_extract(args,'$.arguments.at'))=julianday(?) "
            "AND (? IS NULL OR id!=?) AND (state IN ('waiting','running','uncertain','verified') OR (state='proposed' AND expires>?)) LIMIT 1",
            (owner, KIND, metadata["source_identity_digest"], args["at"], exclude, exclude, now),
        ).fetchone()
    )


def respond_exact(session, account, text, event_id, current, *, timings=None):
    if not recognizes(text):
        return None
    unavailable = (
        "Choose the exact current Google task in normal connected Studio. Nothing was scheduled.",
        None,
    )
    if not available(session) or not current():
        return unavailable
    from .studio_tasks_create import _normal_scope
    from .voice_conversation import _propose_review

    store, owner = session.store, session.account_id
    try:
        with store.read_db() as db:
            scope = session.context_generation(db)
            row = _source_row(db, owner, event_id)
            if not _normal_scope(session, db, scope) or not row or row["content"] != text:
                raise ValueError()
            args, metadata = proof(db, owner, event_id, store.clock())
            if duplicate(db, owner, args, metadata, store.clock()):
                return (
                    "That exact task and reminder time already have a review or saved outcome. Check Activity; no reminder was duplicated.",
                    None,
                )
        if not binding_current(session.pilot, owner, {"task_reminder_source": metadata}):
            raise ValueError()
    except _ERRORS:
        return (
            "The selected task or reminder time is no longer current. Read Google Tasks again and choose the exact future time. Nothing was scheduled.",
            None,
        )

    def exact_current():
        if (
            not current()
            or not available(session)
            or not binding_current(session.pilot, owner, {"task_reminder_source": metadata})
        ):
            return False
        with store.read_db() as db:
            return _normal_scope(session, db, scope) and source_current(
                db, owner, event_id, KIND, args, metadata, store.clock()
            )

    started = time.monotonic()
    action, route = _propose_review(
        session.pilot,
        account,
        event_id,
        KIND,
        args,
        current=exact_current,
        local_review=True,
        task_reminder_source=metadata,
    )
    if timings is not None:
        timings.update(
            model_ms=0.0,
            proposal_ms=(time.monotonic() - started) * 1000,
            planning_path="exact-selected-task-reminder",
            tool_state="not-dispatched",
        )
    if not action or route != "LOCAL":
        return unavailable
    return (
        "Review the exact local reminder below. Your Google task is unchanged; nothing has been scheduled yet.",
        action,
    )
