"""Exact, on-device owner reviews, separate from carrier delivery.

These functions are a server-side interface for the authenticated owner browser.
Neither model-generated text nor a voice transcript is a review confirmation.
A saved review carries the original session, generation, event, and immutable
action digest. The worker receives only the explicitly approved action ID, never
claims the carrier outbox, and reuses the normal durable executor.
"""

import json
import secrets

from .google import CAPABILITIES
from .read_providers import READ_OPERATIONS, read_target
from .presence import current_db, private_action
from .privacy import blocked
from .store import Store, _action_digest, encode


REVIEW_OPERATIONS = (
    frozenset(CAPABILITIES)
    | READ_OPERATIONS
    | {"reminder.create", "tasks.task.create", "microsoft.todo.task.create", "calendar.cancel", "briefing.prepare"}
)


def _read_binding_current(session, args):
    if args.get("name")=="calendar.cancel" or "calendar_cancel_source" in args:
        from .studio_calendar_cancel import available, binding_current

        return available(session) and binding_current(session.pilot,session.account_id,args)
    if "briefing_now_source" in args or args.get("name")=="briefing.prepare":
        from .studio_briefing_now import binding_current
        return not session.owner_offline and binding_current(session.pilot,session.account_id,args)
    if "lead_send_source" in args:
        from .studio_lead_send import binding_current
        return not session.owner_offline and binding_current(session.pilot,session.account_id,args)
    if "draft_send_source" in args:
        from .studio_mail_drafts import grant_ready
        return not session.owner_offline and grant_ready(session.pilot,session.account_id)
    if "reminder_replace_source" in args:
        from .studio_reminder_replace import available
        return available(session)
    if "task_reminder_source" in args:
        from .studio_task_reminder import available,binding_current
        return available(session) and binding_current(session.pilot,session.account_id,args)
    if "task_calendar_source" in args:
        from .studio_task_calendar import available,binding_current
        return available(session) and binding_current(session.pilot,session.account_id,args)
    if "gmail_calendar_source" in args:
        from .gmail_calendar_event import available

        return available(session)
    if "gmail_reminder_source" in args:
        from .gmail_followup_reminder import available

        return available(session)
    if "calendar_reminder_source" in args:
        from .studio_calendar_reminder import available

        return available(session)
    if "calendar_reschedule_source" in args:
        from .studio_calendar_reschedule import available

        return available(session)
    if "gmail_reply_source" in args:
        from .studio_gmail_reply import available

        return available(session)
    if "calendar_offer" in args:
        from .studio_calendar_offer import available

        return available(session)
    if "calendar_entry" in args:
        from .studio_calendar_entry import available

        return available(session)
    if args.get("name") == "microsoft.todo.task.create":
        from .studio_todo_create import binding_current

        return not getattr(session, "owner_offline", False) and binding_current(
            session.pilot, session.account_id, args
        )
    if "calendar_task_source" in args:
        from .studio_calendar_task import available
        from .studio_tasks_create import binding_current
        return available(session) and binding_current(session.pilot,session.account_id,args)
    if args.get("name") == "tasks.task.create":
        from .studio_tasks_create import binding_current

        return not getattr(session, "owner_offline", False) and binding_current(
            session.pilot, session.account_id, args
        )
    if read_target(args.get("name")) is None:
        return True
    binding = Store.external_read_binding(args)
    return binding is not None and session.pilot.external_binding_current(
        session.account_id, args["name"], binding[1]
    )


def _marker(row):
    return {
        "session_id": row["session_id"],
        "generation": row["generation"],
        "event_id": row["event_id"],
    }


def bind_proposal(db, account_id, event_id, name, now):
    """Called only by the opt-in browser proposal path inside its transaction."""
    if name not in REVIEW_OPERATIONS or not current_db(db, account_id, event_id):
        return None
    row = db.execute(
        "SELECT t.* FROM local_voice_turns t JOIN local_voice_sessions s ON s.id=t.session_id "
        "AND s.account_id=t.account_id JOIN accounts a ON a.id=t.account_id "
        "WHERE t.account_id=? AND t.event_id=? AND t.state='generating' "
        "AND a.enabled=1 AND a.provisioned=1 AND a.sms_provider!='local' "
        "AND a.epoch=s.epoch AND s.expires>? AND NOT EXISTS(SELECT 1 FROM company_turns c "
        "WHERE c.account_id=t.account_id AND c.event_id=t.event_id)",
        (account_id, event_id, now),
    ).fetchone()
    return _marker(row) if row else None


def _turn_matches(db, account_id, task_id, marker, now, *, require_live_turn):
    if (
        type(marker) is not dict
        or set(marker) != {"session_id", "generation", "event_id"}
        or type(marker["session_id"]) is not str
        or type(marker["generation"]) is not int
        or type(marker["event_id"]) is not str
        or not current_db(db, account_id, marker["event_id"])
        or blocked(db, account_id, task_id)
        or private_action(db, account_id, task_id)
    ):
        return False
    row = db.execute(
        "SELECT t.state,s.expires FROM local_voice_turns t JOIN local_voice_sessions s ON s.id=t.session_id "
        "AND s.account_id=t.account_id JOIN accounts a ON a.id=t.account_id "
        "WHERE t.account_id=? AND t.event_id=? AND t.session_id=? AND t.generation=? AND t.action_id=? "
        "AND a.enabled=1 AND a.provisioned=1 AND a.sms_provider!='local' AND a.epoch=s.epoch",
        (account_id, marker["event_id"], marker["session_id"], marker["generation"], task_id),
    ).fetchone()
    return row is not None and (
        not require_live_turn or (row["state"] in {"ready", "played"} and row["expires"] > now)
    )


def approval_source_matches(db, account_id, task_id, arguments, digest, source, now):
    marker = arguments.get("local_review")
    return (
        arguments.get("approval_required") is True
        and arguments.get("name") in REVIEW_OPERATIONS
        and "messages_binding" not in arguments
        and type(source) is dict
        and source == {"marker": marker, "digest": digest}
        and _turn_matches(db, account_id, task_id, marker, now, require_live_turn=True)
    )


def calendar_review_valid(db, account_id, action_id, name, args, task_args, saved_digest):
    from .calendar_plan import digest

    marker = task_args.get("local_review")
    plan = task_args.get("calendar_plan")
    return (
        type(marker) is dict
        and type(plan) is dict
        and task_args.get("name") == name
        and task_args.get("arguments") == args
        and plan.get("payload_digest") == digest(name, args)
        and saved_digest == _action_digest(account_id, action_id, task_args)
        and _turn_matches(db, account_id, action_id, marker, 0, require_live_turn=False)
        and db.execute(
            "SELECT 1 FROM activity WHERE account_id=? AND task_id=? AND event='channel-proposal' "
            "AND detail=?",
            (account_id, action_id, encode({"source": "local-browser", "event_id": marker["event_id"]})),
        ).fetchone()
        is not None
    )


def dispatch_approved(db, task, now):
    """Recheck durable local review evidence inside the executor/reservation boundary."""
    args, account_id, task_id = task["args"], task["account_id"], task["id"]
    marker = args.get("local_review")
    digest = task.get("action_digest")
    return (
        args.get("approval_required") is True
        and args.get("name") in REVIEW_OPERATIONS
        and task.get("approval_binding") is None
        and "messages_binding" not in args
        and task.get("approved_until") is not None
        and task["approved_until"] > now
        and digest == _action_digest(account_id, task_id, args)
        and _turn_matches(db, account_id, task_id, marker, now, require_live_turn=False)
        and db.execute(
            "SELECT 1 FROM activity WHERE account_id=? AND task_id=? AND event='local-review-approved' "
            "AND detail=?",
            (account_id, task_id, encode({"digest": digest, "source": marker})),
        ).fetchone()
        is not None
    )


def _browser_current(session):
    return (
        getattr(session, "local_review_enabled", False) is True
        and session._carrier_live is None
        and not session.crew_profile
        and session.current(session.generation)
    )


def _row(session, db, action_id, *, require_turn):
    if not _browser_current(session) or type(action_id) is not str:
        return None
    row = db.execute(
        "SELECT t.* FROM tasks t JOIN accounts a ON a.id=t.account_id "
        "WHERE t.id=? AND t.account_id=? AND t.epoch=a.epoch AND a.epoch=? "
        "AND t.kind='action' AND a.enabled=1 AND a.provisioned=1 AND a.sms_provider!='local'",
        (action_id, session.account_id, session.epoch),
    ).fetchone()
    if row is None:
        return None
    task = dict(row)
    try:
        args = task["args"] = json.loads(task["args"])
        if getattr(session, "owner_offline", False):
            from .offline_owner import review_task_current

            if not review_task_current(session.pilot, db, task):
                return None
        marker = args.get("local_review")
        if "combined_day_plan" in args and (require_turn or task["state"] == "verified"):
            from .studio_combined_day_plan import grant_ready

            if not grant_ready(session.pilot, session.account_id):
                return None
        if (
            type(marker) is not dict
            or marker.get("session_id") != session.id
            or (
                require_turn
                and (
                    marker.get("generation") != session.generation
                    or marker.get("event_id") != session.event_id
                )
            )
            or task["action_digest"] != _action_digest(session.account_id, action_id, args)
            or not session.store.canvas_action_current(db, session.account_id, args)
            or not session.store.calendar_entry_current(db, session.account_id, action_id, args)
            or not session.store.combined_day_plan_current(
                db, session.account_id, action_id, args, require_fresh=require_turn
            )
            or (task["state"] != "verified" and not session.store.calendar_reminder_source_current(db, session.account_id, action_id, args))
            or not session.store.briefing_now_source_current(db,session.account_id,action_id,args,require_fresh=task["state"]!="verified")
            or (task["state"] != "verified" and not session.store.lead_send_source_current(db,session.account_id,action_id,args))
            or (task["state"] != "verified" and not session.store.draft_send_source_current(db,session.account_id,action_id,args))
            or (task["state"] != "verified" and not session.store.reminder_replace_source_current(db,session.account_id,action_id,args))
            or (task["state"] != "verified" and not session.store.task_reminder_source_current(db,session.account_id,action_id,args))
            or (task["state"] != "verified" and not session.store.task_calendar_source_current(db,session.account_id,action_id,args))
            or (task["state"] != "verified" and not session.store.calendar_task_source_current(db,session.account_id,action_id,args))
            or (task["state"] != "verified" and not session.store.gmail_calendar_source_current(db, session.account_id, action_id, args))
            or (task["state"] != "verified" and not session.store.gmail_reminder_source_current(db, session.account_id, action_id, args))
            or not session.store.calendar_cancel_source_current(db,session.account_id,action_id,args,require_fresh=require_turn)
            or not session.store.calendar_reschedule_source_current(
                db, session.account_id, action_id, args, require_fresh=require_turn
            )
            or not session.store.gmail_reply_source_current(
                db, session.account_id, action_id, args, require_fresh=require_turn
            )
            or not session.store.calendar_offer_current(
                db, session.account_id, action_id, args, require_fresh=require_turn
            )
            or not _turn_matches(
                db,
                session.account_id,
                action_id,
                marker,
                session.store.clock(),
                require_live_turn=require_turn,
            )
            or (not (task["state"] == "verified" and ({"calendar_reminder_source","gmail_reminder_source","task_reminder_source"} & args.keys())) and not _read_binding_current(session, args))
            or (
                args.get("name") == "reminder.create"
                and not getattr(session.pilot, "local_reminders_enabled", False)
            )
        ):
            return None
        task["result"] = json.loads(task["result"]) if task["result"] else None
    except (TypeError, ValueError, AttributeError):
        return None
    return task


def _review_json(task):
    return {
        "action_id": task["id"],
        "digest": task["action_digest"],
        "operation": task["args"]["name"],
        "arguments": task["args"]["arguments"],
        "state": task["state"],
        "expires_at": task["expires"],
    }


def prepare(session, action_id):
    """Expose a frozen exact proposal, only in its current authenticated turn."""
    with session.lock, session.store.read_db() as db:
        task = _row(session, db, action_id, require_turn=True)
        if task is None or task["state"] != "proposed" or task["expires"] <= session.store.clock():
            return None
        view = _review_json(task)
        if "reminder_replace_source" in task["args"]:
            from .studio_reminder_replace import review_projection
            original = review_projection(db, task)
            if original is None:
                return None
            view["replacement"] = original
        from .studio_mail_drafts import save_offer
        if save_offer(session,db,task):
            view["save_draft_available"]=True
        session._local_review_offer = (action_id, task["action_digest"])
        return view


def approve(session, action_id, digest):
    """Explicit button confirmation of a previously displayed digest (not free text)."""
    if type(digest) is not str:
        return "unavailable"
    with session.lock:
        if getattr(session, "_local_review_offer", None) != (action_id, digest):
            return "unavailable"
        with session.store.read_db() as db:
            task = _row(session, db, action_id, require_turn=True)
        if task is None or task["action_digest"] != digest or task["state"] != "proposed":
            return "unavailable"
        marker = task["args"]["local_review"]
        session._local_review_offer = None
        return session.store.approve_with_result(
            session.account_id,
            action_id,
            source_current=lambda: (
                _browser_current(session)
                and session.generation == marker["generation"]
                and session.event_id == marker["event_id"]
                and (not ({"lead_send_source","briefing_now_source","task_reminder_source"} & task["args"].keys()) or _read_binding_current(session,task["args"]))
            ),
            source_local={"marker": marker, "digest": digest},
        )


def cancel(session, action_id, digest):
    """Fence exact approved or unapproved work without promising external undo."""
    with session.lock, session.store.db() as db:
        db.execute("BEGIN IMMEDIATE")
        task = _row(session, db, action_id, require_turn=False)
        if task is None or type(digest) is not str or task["action_digest"] != digest:
            return False
        return session.store._cancel(db, session.account_id, action_id)


def status(session, action_id):
    """Scoped work receipt; a proposal/accepted/uncertain effect is never verified."""
    with session.lock, session.store.read_db() as db:
        task = _row(session, db, action_id, require_turn=False)
        if task is None:
            return None
        row = db.execute(
            "SELECT content FROM messages WHERE account_id=? AND event_id=? AND role='assistant'",
            (session.account_id, action_id),
        ).fetchone()
        if task["args"].get("name")=="briefing.prepare" and task["state"]=="verified":
            from .studio_briefing_now import historical_current
            result=task["result"]
            reply=row[0] if row else None
            prefs=json.loads(db.execute("SELECT preferences FROM accounts WHERE id=?",(session.account_id,)).fetchone()[0])
            if not reply or not historical_current(session,db,task,reply,result) or not session.store.briefing_snapshot_current(db,session.account_id,result,prefs,session.store.clock(),reply=reply):
                return _review_json(task)|{"stage":task["stage"],"error":None,"result":None,"verified":False,"receipt":None}
            return _review_json(task)|{"stage":task["stage"],"error":None,"result":{"verified":True,"generated_at":result["generated_at"]},"verified":True,"receipt":reply}
        result = task["result"]
        verified = task["state"] == "verified" and type(result) is dict and result.get("verified") is True
        from .gmail_reply_conversation import display_offer
        from .studio_combined_day_plan import display_view

        followup = display_offer(session, db, task) if task["args"].get("name") == "gmail.read" else None
        from .studio_gmail_inbox import search_choices

        inbox_choices = search_choices(session, db, task) if task["args"].get("name") == "gmail.search" else None
        day_view = display_view(session, db, task) if "combined_day_plan" in task["args"] else None
        return _review_json(task) | {
            **({"gmail_reply_followup": followup} if followup is not None else {}),
            **({"gmail_inbox_choices": inbox_choices} if inbox_choices is not None else {}),
            **({"combined_day_plan_view": day_view} if day_view is not None else {}),
            "stage": task["stage"],
            "error": task["error"],
            "result": result,
            "verified": verified,
            "receipt": row[0] if row else None,
        }


def _claim(pilot, account_id, action_id):
    store, now = pilot.store, pilot.store.clock()
    with store.db() as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute(
            "SELECT * FROM tasks WHERE account_id=? AND id=? AND kind='action' "
            "AND json_type(args,'$.local_review')='object'",
            (account_id, action_id),
        ).fetchone()
        if row is None:
            return None
        task = dict(row)
        task["args"] = json.loads(task["args"])
        if getattr(pilot, "owner_offline", False):
            from .offline_owner import review_task_current

            if not review_task_current(pilot, db, task):
                return None
        if task["state"] == "running" and task["lease_until"] <= now:
            state = (
                "uncertain"
                if task["stage"] == "issuing"
                else "failed"
                if task["attempts"] >= 3
                else "waiting"
            )
            db.execute(
                "UPDATE tasks SET state=?,error='worker-interrupted',lease=NULL WHERE id=?",
                (state, action_id),
            )
            task["state"] = state
        if task["state"] != "waiting":
            return None
        if task["expires"] <= now or not dispatch_approved(db, task, now):
            db.execute(
                "UPDATE tasks SET state='failed',error='local-review-expired-or-revoked' WHERE id=?",
                (action_id,),
            )
            return None
        if (
            task["due"] > now
            or task["attempts"] >= 3
            or db.execute(
                "SELECT 1 FROM tasks WHERE account_id=? AND state='running' AND id!=?",
                (account_id, action_id),
            ).fetchone()
        ):
            return None
        db.execute(
            "UPDATE tasks SET state='running',attempts=attempts+1,lease=?,lease_until=? "
            "WHERE id=? AND state='waiting'",
            (secrets.token_hex(16), now + 120, action_id),
        )
    return store.task(action_id)


def run_approved(pilot, account_id, action_id, *, transient=None):
    """Execute exactly one approved local review using the existing durable worker.

    No global run_once, carrier queue, other action, or connector fallback.
    A ready retry stays waiting for an explicit scoped worker pass; an issuing
    interruption stays uncertain and is never automatically reissued.
    """
    if (
        pilot.connector is None
        and not getattr(pilot, "has_external_read_service", False)
        and not getattr(pilot, "local_reminders_enabled", False)
        and getattr(pilot, "todo_create_manager", None) is None
    ):
        return False
    from .read_providers import BY_OPERATION
    from .transient_read import TransientReadSlot

    selected = pilot.store.task(action_id)
    spec = (
        BY_OPERATION.get(selected["args"].get("name"))
        if selected and selected["account_id"] == account_id
        else None
    )
    if spec is not None and spec.metadata_retention == "transient-only":
        if (
            type(transient) is not TransientReadSlot
            or transient.binding.action_id != action_id
            or transient.binding.account != account_id
        ):
            return False
    elif transient is not None:
        return False
    pilot.sync_google_disconnect(account_id)
    pilot.sync_canvas_connection(account_id)
    task = _claim(pilot, account_id, action_id)
    if task is None:
        return False
    if transient is None:
        pilot._run_task(task)
    else:
        pilot._run_task(task, transient=transient)
    return True
