"""Fixture-only explicit selected personal Calendar event cancellation.

Only an unchanged independently verified VANCE-created event can be selected.
The exact dangerous operation is not published in model/provider capabilities.
"""

from datetime import datetime
import json
import secrets
import time
import re
from zoneinfo import ZoneInfo

from . import studio_calendar_reschedule as calendar
from .calendar_personal_event import _point, digest as event_digest
from .calendar_cancel_provider import (
    OPERATION,
    execute as provider_execute,
    receipt_matches,
    reconcile as provider_reconcile,
    operation_digest,
)
from .contracts import ProviderError
from .google import GoogleConnector, _digest, _reject_json_constant, _unique_json_object
from .presence import private_action
from .privacy import blocked
from .store import encode, _action_digest
from .studio_calendar_offer import _ERRORS, _ID, _DIGEST, _match, _source_row, _hash

VERSION = "studio-calendar-cancel-v1"
PREFIX = "Cancel selected Calendar event from exact form "
CHECK_PREFIX = "Check Calendar cancellation outcome "
_CHECK = re.compile(re.escape(CHECK_PREFIX) + r"([a-f0-9]{32})\Z")
_KEYS = ("source_action_id", "source_digest", "event_id", "event_digest", "confirmed_removal")


class Service:
    """Explicit injected fixture connector; no production config creates this."""

    def __init__(self, owner, tokens, connector_factory):
        if not callable(connector_factory):
            raise ValueError("calendar-cancel-fixture-service-required")
        self.owner, self.tokens, self.factory = owner, tokens, connector_factory

    def connector(self, owner):
        if owner != self.owner:
            raise ProviderError("calendar-cancellation-review-required")
        connector = self.factory(owner)
        if (
            not isinstance(connector, GoogleConnector)
            or connector.account_id != owner
            or connector.tokens is not self.tokens
            or connector._owns_session
        ):
            if isinstance(connector, GoogleConnector):
                connector.close()
            raise ProviderError("calendar-cancellation-fixture-transport-required")
        return connector


def service(pilot, owner):
    value = getattr(pilot, "calendar_cancel_service", None)
    return (
        value
        if type(value) is Service
        and value.owner == owner
        and value.tokens is pilot.local_token_store
        and not pilot.owner_offline
        else None
    )


def grant_ready(pilot, owner):
    svc = service(pilot, owner)
    try:
        return bool(svc and calendar.grant_ready(pilot, owner))
    except _ERRORS:
        return False


def available(session):
    return bool(
        session is not None and calendar.available(session) and grant_ready(session.pilot, session.account_id)
    )


def recognizes(text):
    return type(text) is str and (text == PREFIX.rstrip() or text.startswith(PREFIX))


def command(form):
    if (
        type(form) is not dict
        or set(form) != set(_KEYS)
        or not _match(_ID, form["source_action_id"])
        or not _match(_DIGEST, form["source_digest"])
        or not _match(calendar._EVENT, form["event_id"])
        or not _match(_DIGEST, form["event_digest"])
        or form["confirmed_removal"] is not True
    ):
        raise ProviderError("calendar-cancellation-form-invalid")
    result = PREFIX + json.dumps(
        {k: form[k] for k in _KEYS}, ensure_ascii=False, separators=(",", ":"), allow_nan=False
    )
    if len(result) > 1800:
        raise ProviderError("calendar-cancellation-form-invalid")
    return result


def parse(text):
    if not recognizes(text) or len(text) > 1800:
        raise ProviderError("calendar-cancellation-form-invalid")
    form = json.loads(
        text[len(PREFIX) :], object_pairs_hook=_unique_json_object, parse_constant=_reject_json_constant
    )
    if command(form) != text:
        raise ProviderError("calendar-cancellation-form-invalid")
    return form


def _creation(db, owner, event, now):
    """Historical exact central owner-created receipt, unchanged at selected version."""
    from .local_review import _turn_matches
    from .revisions import receipt_matches
    from .work_status import _visible_task

    account = db.execute(
        "SELECT id,epoch,timezone FROM accounts WHERE id=? AND enabled=1 AND provisioned=1 AND sms_provider!='local'",
        (owner,),
    ).fetchone()
    if not account:
        return None
    rows = db.execute(
        "SELECT id FROM tasks WHERE account_id=? AND kind='action' AND state='verified' AND json_extract(args,'$.name')='calendar.create' AND json_extract(result,'$.data.event_id')=? LIMIT 2",
        (owner, event["event_id"]),
    ).fetchall()
    if len(rows) != 1:
        return None
    action = rows[0][0]
    task = _visible_task(db, dict(account), action)
    if (
        not task
        or task["state"] != "verified"
        or task["stage"] != "issuing"
        or task["error"] is not None
        or task["approval_binding"] is not None
        or task["held_for_revision"]
        or task["cancellation_requested"]
        or blocked(db, owner, action)
        or private_action(db, owner, action)
        or event["event_id"] != _digest([owner, action])
    ):
        return None
    envelope = task["args"]
    args = envelope.get("arguments")
    marker = envelope.get("local_review")
    if (
        type(args) is not dict
        or envelope.get("approval_required") is not True
        or envelope.get("name") != "calendar.create"
        or "messages_binding" in envelope
        or args.get("calendar_id", "primary") != "primary"
        or args.get("attendees", []) != []
        or args.get("send_updates", "none") != "none"
        or type(marker) is not dict
        or task["action_digest"] != _action_digest(owner, action, envelope)
        or not _turn_matches(db, owner, action, marker, now, require_live_turn=False)
        or not db.execute(
            "SELECT 1 FROM studio_session_origins WHERE session_id=? AND mode='normal'",
            (marker["session_id"],),
        ).fetchone()
    ):
        return None
    approvals = db.execute(
        "SELECT 1 FROM activity WHERE account_id=? AND task_id=? AND event='local-review-approved' AND detail=? LIMIT 2",
        (owner, action, encode({"digest": task["action_digest"], "source": marker})),
    ).fetchall()
    verified = db.execute(
        "SELECT created FROM activity WHERE account_id=? AND task_id=? AND event='verified' AND detail=? LIMIT 2",
        (owner, action, encode({"error": None})),
    ).fetchall()
    if len(approvals) != 1 or len(verified) != 1 or not receipt_matches(task, task["result"]):
        return None
    data = task["result"]["data"]
    if (
        data.get("calendar_id") != "primary"
        or data.get("event_id") != event["event_id"]
        or data.get("etag") != event["etag"]
        or data.get("summary") != event["summary"]
        or data.get("attendees") != []
        or _point(data["start"]) != event["start"]
        or _point(data["end"]) != event["end"]
    ):
        return None
    return task


def _protected_creation(pilot, owner, creation_id, receipt_digest):
    svc = service(pilot, owner)
    if not svc or not grant_ready(pilot, owner):
        return None
    try:
        task = pilot.store.task(creation_id)
        if (
            not task
            or task["account_id"] != owner
            or task["state"] != "verified"
            or task["args"].get("name") != "calendar.create"
            or _hash(task["result"]) != receipt_digest
        ):
            return None
        result = svc.tokens.read_verified_write(
            owner, creation_id, "calendar.create", task["args"]["arguments"]
        )
        if result != task["result"]:
            return None
        return task
    except _ERRORS:
        return None


def conflict(db, owner, args, metadata, *, exclude=None):
    if calendar.conflict(db, owner, args, {"observed_at": metadata["observed_at"]}, exclude=exclude):
        return True
    return bool(
        db.execute(
            "SELECT 1 FROM tasks WHERE account_id=? AND kind='action' AND json_extract(args,'$.name')=? "
            "AND json_extract(args,'$.arguments.calendar_id')='primary' AND json_extract(args,'$.arguments.event_id')=? "
            "AND (? IS NULL OR id!=?) AND (state IN ('proposed','waiting','running','uncertain','verified') OR stage='issuing' AND state!='failed') LIMIT 1",
            (owner, OPERATION, args["event_id"], exclude, exclude),
        ).fetchone()
    )


def _eligible(db, owner, source, now, *, require_fresh=True):
    for event in source["events"]:
        creation = _creation(db, owner, event, now)
        if creation is None:
            continue
        meta = {
            "creation_action_id": creation["id"],
            "creation_receipt_digest": _hash(creation["result"]),
            "observed_at": datetime.fromisoformat(source["observed_at"]).timestamp(),
        }
        if require_fresh and (
            datetime.fromisoformat(event["start"]["instant"]).timestamp() <= now
            or conflict(db, owner, {"event_id": event["event_id"], "etag": event["etag"]}, meta)
        ):
            continue
        yield event, meta


def preview(session, scope, generation, action):
    from .studio_tasks_create import _normal_scope

    try:
        with session.lock:
            if (
                not available(session)
                or generation != session.generation
                or session.busy
                or session.listening_context is not None
            ):
                return None
            with session.store.read_db() as db:
                if not _normal_scope(session, db, scope):
                    return None
                now = session.store.clock()
                source = calendar._source(db, session.account_id, action, session.id, now)
                if not source:
                    return None
                eligible = list(_eligible(db, session.account_id, source, now))
            source["events"] = [
                event
                for event, meta in eligible
                if _protected_creation(
                    session.pilot,
                    session.account_id,
                    meta["creation_action_id"],
                    meta["creation_receipt_digest"],
                )
            ]
            return calendar._public(source) if source["events"] else None
    except _ERRORS:
        return None


def proof(db, owner, event_id, now, *, require_fresh=True, exclude=None):
    """Recompute exact source and historical create proof from the owner form."""
    try:
        row = _source_row(db, owner, event_id)
        if row is None or row["created"] > now:
            raise ValueError()
        if (
            require_fresh
            and not db.execute(
                "SELECT 1 FROM local_voice_sessions WHERE id=? AND account_id=? AND expires>?",
                (row["session_id"], owner, now),
            ).fetchone()
        ):
            raise ValueError()
        form = parse(row["content"])
        source = calendar._source(
            db, owner, form["source_action_id"], row["session_id"], now, require_fresh=require_fresh
        )
        if (
            not source
            or source["source_digest"] != form["source_digest"]
            or source["timezone"] != row["timezone"]
            or source["timezone"] != row["intake_timezone"]
        ):
            raise ValueError()
        event = next(
            (
                item
                for item in source["events"]
                if item["event_id"] == form["event_id"] and event_digest(item) == form["event_digest"]
            ),
            None,
        )
        if not event:
            raise ValueError()
        creation = _creation(db, owner, event, now)
        if not creation:
            raise ValueError()
        observed = datetime.fromisoformat(source["observed_at"]).timestamp()
        if not observed <= row["created"] < source["expires_at"]:
            raise ValueError()
        zone = ZoneInfo(source["timezone"])
        args = {
            "calendar_id": "primary",
            "event_id": event["event_id"],
            "etag": event["etag"],
            "summary": event["summary"],
            "start": datetime.fromisoformat(event["start"]["instant"]).astimezone(zone).isoformat(),
            "end": datetime.fromisoformat(event["end"]["instant"]).astimezone(zone).isoformat(),
            "timezone": source["timezone"],
            "send_updates": "none",
        }
        meta = {
            "version": VERSION,
            "source_action_id": source["source_action_id"],
            "source_digest": source["source_digest"],
            "source_identity_digest": event_digest(event),
            "source_event_id": event_id,
            "creation_action_id": creation["id"],
            "creation_receipt_digest": _hash(creation["result"]),
            "observed_at": observed,
            "expires_at": source["expires_at"],
        }
        if (
            len(OPERATION + encode(args)) > 1000
            or require_fresh
            and (
                datetime.fromisoformat(event["start"]["instant"]).timestamp() <= now
                or conflict(db, owner, args, meta, exclude=exclude)
            )
        ):
            raise ValueError()
        return args, meta
    except _ERRORS:
        raise ProviderError("calendar-cancellation-source-invalid") from None


def source_current(db, owner, event_id, name, args, metadata, now, *, require_fresh=True, exclude=None):
    try:
        return (
            name == OPERATION
            and type(metadata) is dict
            and proof(db, owner, event_id, now, require_fresh=require_fresh, exclude=exclude)
            == (args, metadata)
        )
    except _ERRORS:
        return False


def binding_current(pilot, owner, envelope):
    meta = envelope.get("calendar_cancel_source")
    return bool(
        type(meta) is dict
        and envelope.get("name") == OPERATION
        and _protected_creation(
            pilot, owner, meta.get("creation_action_id"), meta.get("creation_receipt_digest")
        )
    )


def respond_exact(session, account, text, event_id, current, *, timings=None):
    if not recognizes(text):
        return None
    if not available(session) or not current():
        return (
            "This selected event cancellation is unavailable in your current Studio session. Nothing was removed.",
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
        if not binding_current(session.pilot, owner, {"name": OPERATION, "calendar_cancel_source": metadata}):
            raise ValueError()
    except _ERRORS:
        return (
            "That exact personal event or creation receipt is no longer eligible. Read Calendar again. Nothing was removed.",
            None,
        )

    def exact_current():
        if (
            not current()
            or not available(session)
            or not binding_current(
                session.pilot, owner, {"name": OPERATION, "calendar_cancel_source": metadata}
            )
        ):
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
        calendar_cancel_source=metadata,
    )
    if timings is not None:
        timings.update(
            model_ms=0.0,
            proposal_ms=(time.monotonic() - started) * 1000,
            planning_path="exact-selected-calendar-cancellation",
            tool_state="not-dispatched",
        )
    if not action or route != "LOCAL":
        return "That exact cancellation review is no longer available. Nothing was removed.", None
    return (
        "Review the exact event before authorizing its removal from Calendar. Nothing has been removed yet.",
        action,
    )


def execute(pilot, task):
    owner = task["account_id"]
    envelope = task["args"]
    args, meta = envelope["arguments"], envelope["calendar_cancel_source"]
    svc = service(pilot, owner)
    creation = _protected_creation(pilot, owner, meta["creation_action_id"], meta["creation_receipt_digest"])
    if not svc or not creation or not binding_current(pilot, owner, envelope):
        raise ProviderError("calendar-cancellation-review-required")
    connector = svc.connector(owner)
    try:

        def current():
            return bool(binding_current(pilot, owner, envelope) and pilot._action_authorized(task))

        def before_write():
            if not pilot.store.mark_issuing(task):
                raise ProviderError("permission-expired")

        evidence = provider_execute(
            connector,
            args,
            meta,
            creation["args"]["arguments"],
            task["id"],
            current,
            before_write=before_write,
            before_submit=lambda: pilot.store.require_action_deadline(task, after_reservation=True),
        )
        if not receipt_matches(evidence, args, meta):
            raise ProviderError("calendar-cancellation-outcome-unconfirmed", uncertain=True)
        subject = connector.tokens.load(owner)["subject"]
        saved = connector.tokens.operation(owner, task["id"], operation_digest(owner, args, subject))
        if not saved or saved["state"] != "verified" or saved["payload"] != evidence.as_dict():
            raise ProviderError("calendar-cancellation-outcome-unconfirmed", uncertain=True)
    finally:
        connector.close()
    text = (
        "I cancelled the selected Calendar event and independently verified its cancelled state."
        if evidence.data["provider_accepted"]
        else "The selected Calendar event is cancelled. I couldn't verify whether our cancellation request caused it."
    )
    if not pilot.store.finish(task, "verified", result=evidence.as_dict(), reply=text):
        raise ProviderError("calendar-cancellation-outcome-unconfirmed", uncertain=True)


def recheck_id(text):
    match = _CHECK.fullmatch(text) if type(text) is str else None
    return match[1] if match else None


def recognizes_recheck(text):
    return type(text) is str and (text == CHECK_PREFIX.rstrip() or text.startswith(CHECK_PREFIX))


def _recovery_task(pilot, db, owner, action, *, lease=None):
    from .studio_activity import _local_task, _approved

    if not grant_ready(pilot, owner):
        return None
    row = db.execute(
        "SELECT * FROM tasks WHERE account_id=? AND id=? AND kind='action'", (owner, action)
    ).fetchone()
    task = _local_task(db, owner, row, pilot.store.clock()) if row else None
    if (
        not task
        or task["args"].get("name") != OPERATION
        or task["stage"] != "issuing"
        or task["state"] != ("running" if lease else "uncertain")
        or (lease is not None and (task["lease"] != lease or task["lease_until"] <= pilot.store.clock()))
        or (lease is None and task["lease"] is not None)
        or not _approved(db, task)
        or not binding_current(pilot, owner, task["args"])
        or not source_current(
            db,
            owner,
            task["args"]["local_review"]["event_id"],
            OPERATION,
            task["args"]["arguments"],
            task["args"]["calendar_cancel_source"],
            pilot.store.clock(),
            require_fresh=False,
        )
    ):
        return None
    svc = service(pilot, owner)
    status = svc.tokens.status(owner, timeout=0.05)
    digest = operation_digest(owner, task["args"]["arguments"], status["subject"])
    saved = svc.tokens.operation(owner, action, digest)
    return task if saved and saved["state"] in {"reserved", "uncertain", "accepted", "verified"} else None


def recovery_available(pilot, db, owner, action, digest):
    try:
        task = _recovery_task(pilot, db, owner, action)
        return bool(task and task["action_digest"] == digest)
    except _ERRORS:
        return False


def respond_recheck(session, text, current, *, timings=None):
    if not recognizes_recheck(text):
        return None
    action = recheck_id(text)
    if not action or not available(session) or not current():
        return (
            "Open the exact uncertain event cancellation in normal connected Studio. Nothing was retried.",
            None,
        )
    from .studio_tasks_create import _normal_scope
    from .studio_activity import recover

    s = session
    owner = s.account_id
    store = s.store
    recover(s.pilot, owner, action_id=action)
    lease = secrets.token_hex(16)
    try:
        with store.db() as db:
            db.execute("BEGIN IMMEDIATE")
            scope = s.context_generation(db)
            if not current() or not _normal_scope(s, db, scope):
                raise ValueError()
            task = _recovery_task(s.pilot, db, owner, action)
            if not task:
                raise ValueError()
            if (
                db.execute(
                    "UPDATE tasks SET state='running',lease=?,lease_until=? WHERE id=? AND account_id=? AND state='uncertain' AND lease IS NULL",
                    (lease, store.clock() + 90, action, owner),
                ).rowcount
                != 1
            ):
                raise ValueError()
            db.execute(
                "INSERT INTO activity(account_id,task_id,event,detail,created) VALUES(?,?,?,?,?)",
                (
                    owner,
                    action,
                    "calendar-cancel-reconcile-reviewed",
                    encode({"digest": task["action_digest"]}),
                    store.clock(),
                ),
            )
    except _ERRORS:
        return "That exact cancellation outcome cannot be checked in this context. Nothing was retried.", None
    evidence = None
    try:
        svc = service(s.pilot, owner)
        connector = svc.connector(owner)
        try:

            def eligible():
                if not current() or not available(s):
                    return False
                with store.read_db() as db:
                    return bool(
                        _normal_scope(s, db, scope)
                        and _recovery_task(s.pilot, db, owner, action, lease=lease)
                    )

            args, meta = task["args"]["arguments"], task["args"]["calendar_cancel_source"]
            value = provider_reconcile(connector, args, meta, action, eligible)
            if receipt_matches(value, args, meta) and eligible():
                saved = connector.tokens.operation(
                    owner, action, operation_digest(owner, args, connector.tokens.load(owner)["subject"])
                )
                if saved and saved["state"] == "verified" and saved["payload"] == value.as_dict():
                    evidence = value
        finally:
            connector.close()
    except _ERRORS:
        pass
    settled = False
    text = "I couldn't verify the cancellation. No deletion was retried."
    try:
        with store.db() as db:
            db.execute("BEGIN IMMEDIATE")
            if (
                evidence
                and current()
                and _normal_scope(s, db, scope)
                and _recovery_task(s.pilot, db, owner, action, lease=lease)
            ):
                text = (
                    "The selected Calendar event's cancellation is verified."
                    if evidence.data["provider_accepted"]
                    else "The selected Calendar event is cancelled; I couldn't verify whether our earlier request caused it."
                )
                changed = db.execute(
                    "UPDATE tasks SET state='verified',result=?,error=NULL,lease=NULL,lease_until=NULL WHERE account_id=? AND id=? AND state='running' AND lease=?",
                    (encode(evidence.as_dict()), owner, action, lease),
                ).rowcount
                if changed:
                    settled = True
                    db.execute(
                        "INSERT INTO activity(account_id,task_id,event,detail,created) VALUES(?,?,'verified',?,?)",
                        (owner, action, encode({"error": None}), store.clock()),
                    )
                    db.execute(
                        "INSERT INTO messages(account_id,event_id,role,content,created,journal_reply) VALUES(?,?,'assistant',?,?,1) ON CONFLICT(account_id,event_id,role) DO UPDATE SET content=excluded.content,created=excluded.created,journal_reply=1",
                        (owner, action, text, store.clock()),
                    )
                else:
                    text = "The cancellation outcome could not be recorded. No deletion was retried."
            else:
                db.execute(
                    "UPDATE tasks SET state='uncertain',lease=NULL,lease_until=NULL WHERE account_id=? AND id=? AND state='running' AND lease=?",
                    (owner, action, lease),
                )
    except _ERRORS:
        text = "The cancellation outcome could not be recorded. No deletion was retried."
    if timings is not None:
        timings.update(
            model_ms=0.0,
            proposal_ms=0.0,
            planning_path="exact-calendar-cancellation-recheck",
            tool_state="verified" if settled else "uncertain",
        )
    return text, None
