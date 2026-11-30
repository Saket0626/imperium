"""Atomic replacement of an exact future owner-authored local one-shot reminder."""

from datetime import datetime
import json
import time
from zoneinfo import ZoneInfo

from . import studio_reminders as reminders, studio_reminder_entry as entry
from .studio_calendar_offer import _ERRORS, _ID, _DIGEST, _match, _source_row
from .google import _unique_json_object, _reject_json_constant
from .contracts import ProviderError
from .store import utc

PREFIX = "Replace scheduled local reminder from exact form "
VERSION = "studio-reminder-replace-v1"
_KEYS = ("source_action_id", "source_digest", "at", "timezone", "text")


def recognizes(text):
    return type(text) is str and (text == PREFIX.rstrip() or text.startswith(PREFIX))


def command(form):
    try:
        if (
            type(form) is not dict
            or set(form) != set(_KEYS)
            or not _match(_ID, form["source_action_id"])
            or not _match(_DIGEST, form["source_digest"])
            or type(form["at"]) is not str
            or type(form["timezone"]) is not str
            or type(form["text"]) is not str
        ):
            raise ValueError()
        reminders._arguments({"at": form["at"], "text": form["text"]})
        result = PREFIX + json.dumps(
            {k: form[k] for k in _KEYS}, ensure_ascii=False, separators=(",", ":"), allow_nan=False
        )
        if len(result) > 1800:
            raise ValueError()
        return result
    except _ERRORS:
        raise ProviderError("reminder-replacement-form-invalid") from None


def parse(text):
    if not recognizes(text) or len(text) > 1800:
        raise ProviderError("reminder-replacement-form-invalid")
    try:
        f = json.loads(
            text[len(PREFIX) :], object_pairs_hook=_unique_json_object, parse_constant=_reject_json_constant
        )
        if command(f) != text:
            raise ValueError()
        return f
    except _ERRORS:
        raise ProviderError("reminder-replacement-form-invalid") from None


def _eligible(db, row, text, now):
    if (
        row["state"] != "scheduled"
        or row["due_recorded_at"] is not None
        or row["settled_at"] is not None
        or row["due_at"] <= now
        or not isinstance(text, str)
        or len(text) > 1200
    ):
        return False
    # A connected-source reminder may contain copied provider data. Do not
    # convert it into a provider-independent durable record via replacement.
    source = db.execute(
        "SELECT args FROM tasks WHERE id=? AND account_id=? AND state='verified'",
        (row["action_id"], row["account_id"]),
    ).fetchone()
    if not source:
        return False
    args = json.loads(source[0])
    return not {"gmail_reminder_source", "calendar_reminder_source"}.intersection(args)


def offer(db, row, text, now, zone):
    try:
        if not _eligible(db, row, text, now):
            return None
        due = datetime.fromtimestamp(row["due_at"], ZoneInfo(zone))
        if due.second or due.microsecond:
            return None
        return {
            "action_id": row["action_id"],
            "digest": row["action_digest"],
            "due_at": row["due_at"],
            "timezone": zone,
            "date": due.date().isoformat(),
            "clock": due.strftime("%H:%M"),
            "text": text,
        }
    except _ERRORS:
        return None


def replaced_by(db, row):
    """Public provenance for an actually committed retired original schedule."""
    if row["state"] != "cancelled":
        return None
    try:
        audits = db.execute(
            "SELECT detail FROM activity WHERE account_id=? AND task_id=? AND event='studio-reminder-replaced'",
            (row["account_id"], row["action_id"]),
        ).fetchall()
        if len(audits) != 1:
            return None
        detail = json.loads(audits[0]["detail"])
        if set(detail) != {"replacement_id", "replacement_digest", "old_due_at"} or detail[
            "old_due_at"
        ] != utc(row["due_at"]):
            return None
        child = db.execute(
            "SELECT t.args,r.* FROM studio_reminders r JOIN tasks t ON t.id=r.action_id AND t.account_id=r.account_id WHERE r.action_id=? AND r.account_id=? AND r.epoch=? AND r.action_digest=? AND t.state='verified'",
            (detail["replacement_id"], row["account_id"], row["epoch"], detail["replacement_digest"]),
        ).fetchone()
        if not child or reminders._payload(db, child) is None:
            return None
        meta = json.loads(child["args"])["reminder_replace_source"]
        if (
            meta["source_action_id"] != row["action_id"]
            or meta["source_digest"] != row["action_digest"]
            or meta["source_due_at"] != row["due_at"]
        ):
            return None
        return child["action_id"]
    except _ERRORS:
        return None


def available(session):
    return bool(
        session
        and session.local_review_enabled
        and session.local_reminders_enabled
        and not session.owner_offline
        and not session.crew_profile
        and session._carrier_live is None
        and getattr(session.pilot, "local_reminders_enabled", False)
    )


def proof(db, owner, event_id, now):
    try:
        turn = _source_row(db, owner, event_id)
        if (
            not turn
            or not turn["created"] <= now
            or not db.execute(
                "SELECT 1 FROM local_voice_sessions s JOIN studio_session_origins o ON o.session_id=s.id WHERE s.id=? AND s.account_id=? AND s.expires>? AND o.mode='normal'",
                (turn["session_id"], owner, now),
            ).fetchone()
        ):
            raise ValueError()
        form = parse(turn["content"])
        account = db.execute(
            "SELECT id,epoch,timezone FROM accounts WHERE id=? AND enabled=1 AND provisioned=1 AND sms_provider!='local'",
            (owner,),
        ).fetchone()
        if (
            not account
            or form["timezone"] != account["timezone"]
            or form["timezone"] != turn["intake_timezone"]
        ):
            raise ValueError()
        row = db.execute(
            "SELECT * FROM studio_reminders WHERE action_id=? AND account_id=? AND epoch=? AND action_digest=?",
            (form["source_action_id"], owner, account["epoch"], form["source_digest"]),
        ).fetchone()
        if not row:
            raise ValueError()
        old = reminders._payload(db, row)
        if offer(db, row, old, now, account["timezone"]) is None:
            raise ValueError()
        new = entry.arguments(
            entry.PREFIX
            + form["at"]
            + " in "
            + form["timezone"]
            + entry.SEPARATOR
            + json.dumps(form["text"], ensure_ascii=False, separators=(",", ":")),
            form["timezone"],
            arrival=turn["created"],
            now=now,
        )
        due, _ = reminders._arguments(new)
        if due == row["due_at"] and new["text"] == old:
            raise ValueError()
        metadata = {
            "version": VERSION,
            "source_action_id": row["action_id"],
            "source_digest": row["action_digest"],
            "source_due_at": row["due_at"],
            "source_event_id": event_id,
            "expires_at": min(row["due_at"], turn["created"] + 900),
        }
        if now >= metadata["expires_at"]:
            raise ValueError()
        return new, metadata
    except _ERRORS:
        raise ProviderError("reminder-replacement-source-invalid") from None


def source_current(db, owner, event_id, name, args, metadata, now):
    try:
        return (
            name == reminders.KIND
            and type(metadata) is dict
            and proof(db, owner, event_id, now) == (args, metadata)
        )
    except _ERRORS:
        return False


def duplicate(db, owner, meta, *, exclude=None):
    return bool(
        db.execute(
            "SELECT 1 FROM tasks WHERE account_id=? AND kind='action' AND json_extract(args,'$.name')=? AND json_extract(args,'$.reminder_replace_source.source_action_id')=? AND (? IS NULL OR id!=?) AND state IN ('proposed','waiting','running','uncertain','verified') LIMIT 1",
            (owner, reminders.KIND, meta["source_action_id"], exclude, exclude),
        ).fetchone()
    )


def review_projection(db, task):
    """Represent the exact original for the separate replacement approval."""
    try:
        m = task["args"]["reminder_replace_source"]
        old = db.execute(
            "SELECT * FROM studio_reminders WHERE account_id=? AND epoch=? AND action_id=? AND action_digest=? AND due_at=?",
            (
                task["account_id"],
                task["epoch"],
                m["source_action_id"],
                m["source_digest"],
                m["source_due_at"],
            ),
        ).fetchone()
        if not old:
            return None
        text = reminders._payload(db, old)
        if text is None:
            return None
        return {
            "version": VERSION,
            "original_action_id": old["action_id"],
            "original_digest": old["action_digest"],
            "original_due_at": old["due_at"],
            "original_text": text,
        }
    except _ERRORS:
        return None


def retire_original(db, task, now):
    """In caller's same serialized commit as replacement insert and receipt."""
    owner = task["account_id"]
    env = task["args"]
    meta = env["reminder_replace_source"]
    action = task["id"]
    if not source_current(
        db, owner, meta["source_event_id"], env["name"], env["arguments"], meta, now
    ) or duplicate(db, owner, meta, exclude=action):
        raise ProviderError("reminder-replacement-source-changed")
    old = db.execute(
        "SELECT * FROM studio_reminders WHERE account_id=? AND epoch=? AND action_id=? AND action_digest=? AND state='scheduled' AND due_at=? AND due_at>? AND due_recorded_at IS NULL AND settled_at IS NULL",
        (owner, task["epoch"], meta["source_action_id"], meta["source_digest"], meta["source_due_at"], now),
    ).fetchone()
    if not old or not reminders._transition(db, old, "cancelled", now):
        raise ProviderError("reminder-replacement-source-changed")
    reminders._record(
        db,
        owner,
        old["action_id"],
        "replaced",
        now,
        {
            "replacement_id": action,
            "replacement_digest": task["action_digest"],
            "old_due_at": utc(old["due_at"]),
        },
    )
    reminders._record(
        db,
        owner,
        action,
        "replacement-created",
        now,
        {
            "original_id": old["action_id"],
            "original_digest": old["action_digest"],
            "original_due_at": utc(old["due_at"]),
        },
    )


def respond_exact(session, account, text, event_id, current, *, timings=None):
    if not recognizes(text):
        return None
    if not available(session) or not current():
        return "Choose the current scheduled local reminder in normal Studio. Nothing was replaced.", None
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
            if duplicate(db, owner, meta):
                return (
                    "That reminder already has a pending replacement. Check Activity; nothing was changed.",
                    None,
                )
    except _ERRORS:
        return "That scheduled reminder or new exact time is no longer valid. Nothing was replaced.", None

    def exact_current():
        if not current() or not available(session):
            return False
        with store.read_db() as db:
            return _normal_scope(session, db, scope) and source_current(
                db, owner, event_id, reminders.KIND, args, meta, store.clock()
            )

    began = time.monotonic()
    action, route = _propose_review(
        session.pilot,
        account,
        event_id,
        reminders.KIND,
        args,
        current=exact_current,
        local_review=True,
        reminder_replace_source=meta,
    )
    if timings is not None:
        timings.update(
            model_ms=0.0,
            proposal_ms=(time.monotonic() - began) * 1000,
            planning_path="exact-scheduled-reminder-replacement",
            tool_state="not-dispatched",
        )
    if not action or route != "LOCAL":
        return "That exact reminder review is no longer available. Nothing was replaced.", None
    return (
        "Review the replacement reminder. The original stays scheduled until the replacement is approved and saved together.",
        action,
    )
