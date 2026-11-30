"""Read-only activity detail and journal-only local-review recovery.

Neither endpoint starts provider work. A restart may restore an exact
previously verified encrypted Google receipt; it cannot turn an accepted ID,
expired review or interrupted dispatch into a fresh external operation.
"""

import json
import re
import sqlite3

from .contracts import ProviderError
from .local_review import REVIEW_OPERATIONS, _turn_matches
from .presence import current_db, private_action
from .privacy import blocked
from .profiles import effective_profile
from .provider_time import parse_provider_time
from .receipts import render_receipt
from .read_providers import read_target
from .revisions import receipt_matches
from .store import Store, _action_digest, encode, utc
from .studio_state import _context_generation

_ID = re.compile(r"[a-f0-9]{32}\Z")
_DETAIL_LIMIT = 48_000


def _local_task(db, account_id, task, now):
    """Validate the original, current-context review rather than a model-supplied ID."""
    try:
        task = dict(task)
        args = task["args"] = json.loads(task["args"])
        marker = args.get("local_review")
        if (
            args["name"] not in REVIEW_OPERATIONS
            or not isinstance(args["arguments"], dict)
            or args.get("approval_required") is not True
            or task["action_digest"] != _action_digest(account_id, task["id"], args)
            or not Store.canvas_action_current(db, account_id, args)
            or not _turn_matches(db, account_id, task["id"], marker, now, require_live_turn=False)
            or blocked(db, account_id, task["id"])
            or private_action(db, account_id, task["id"])
            or not current_db(db, account_id, marker["event_id"])
        ):
            return None
        task["result"] = json.loads(task["result"]) if task["result"] else None
        return task
    except (AttributeError, TypeError, ValueError, KeyError):
        return None


def _approved(db, task):
    """Past authorization proof, not permission to execute anything anew."""
    return (
        db.execute(
            "SELECT 1 FROM activity WHERE account_id=? AND task_id=? AND event='local-review-approved' AND detail=?",
            (
                task["account_id"],
                task["id"],
                encode({"digest": task["action_digest"], "source": task["args"]["local_review"]}),
            ),
        ).fetchone()
        is not None
    )


def _record(db, task, event, now, *, reason):
    db.execute(
        "INSERT INTO activity(account_id,task_id,event,detail,created) VALUES(?,?,?,?,?)",
        (
            task["account_id"],
            task["id"],
            event,
            encode({"source": "local-review-recovery", "reason": reason}),
            now,
        ),
    )


def recover(pilot, account_id, *, action_id=None):
    """Settle abandoned exact local reviews, never claim or submit work.

    The caller owns the local Studio runtime. Running leases not yet expired
    remain untouched. A definitive saved provider receipt can restore only the
    original effect, at its original observation time. An issuing task without
    proof stays uncertain and a ready abandoned task requires a new review.
    """
    store = pilot.store
    counts = {"retired": 0, "uncertain": 0, "restored": 0}
    if getattr(pilot, "owner_offline", False):
        return counts
    tokens = pilot.local_token_store
    if (
        tokens is None
        and not getattr(pilot, "has_external_read_service", False)
        and not getattr(pilot, "local_reminders_enabled", False)
    ) or (action_id is not None and (type(action_id) is not str or not _ID.fullmatch(action_id))):
        return counts
    with store.db() as db:
        db.execute("BEGIN IMMEDIATE")
        now = store.clock()
        account = db.execute(
            "SELECT epoch FROM accounts WHERE id=? AND enabled=1 AND provisioned=1 AND sms_provider!='local'",
            (account_id,),
        ).fetchone()
        if account is None or not pilot.google_reply_current(account_id, db):
            return counts
        records = db.execute(
            "SELECT t.* FROM tasks t WHERE t.account_id=? AND t.epoch=? AND t.kind='action' "
            "AND json_type(t.args,'$.local_review')='object' AND (? IS NULL OR t.id=?) AND ("
            "(t.state='running' AND t.lease_until<=?) OR (t.state='uncertain' AND t.stage='issuing' "
            "AND t.error='worker-interrupted') OR (t.state IN ('proposed','waiting') AND "
            "(t.expires<=? OR t.approved_until<=? OR NOT EXISTS(SELECT 1 FROM local_voice_sessions s "
            "WHERE s.id=json_extract(t.args,'$.local_review.session_id') AND s.expires>?)))) "
            "ORDER BY t.created LIMIT 100",
            (account_id, account["epoch"], action_id, action_id, now, now, now, now),
        ).fetchall()
        for record in records:
            task = _local_task(db, account_id, record, now)
            if task is None:
                # No proof of authority or current context. Do not restore any
                # provider evidence, and never authorize any work here.
                continue
            if task["stage"] == "issuing" and task["state"] in {"running", "uncertain"}:
                if task["state"] == "running":
                    db.execute(
                        "UPDATE tasks SET state='uncertain',error='worker-interrupted',lease=NULL "
                        "WHERE id=? AND account_id=? AND state='running' AND lease_until<=?",
                        (task["id"], account_id, now),
                    )
                    _record(db, task, "uncertain", now, reason="expired-issuing-lease")
                    counts["uncertain"] += 1
                args = task["args"]
                if (
                    tokens is None
                    or read_target(args["name"]) is not None
                    or not _approved(db, task)
                    or store.google_connection_change(account_id, _db=db)
                ):
                    continue
                receipt = tokens.read_verified_write(account_id, task["id"], args["name"], args["arguments"])
                observed = parse_provider_time(receipt.get("retrieved_at")) if receipt else None
                if (
                    receipt is None
                    or not receipt_matches(task, receipt)
                    or observed is None
                    or not task["created"] <= observed <= now + 1
                    or not pilot.google_reply_current(account_id, db)
                ):
                    continue
                changed = db.execute(
                    "UPDATE tasks SET state='verified',result=?,error=NULL,lease=NULL WHERE id=? AND account_id=? "
                    "AND state='uncertain' AND stage='issuing' AND error='worker-interrupted'",
                    (encode(receipt), task["id"], account_id),
                ).rowcount
                if changed:
                    _record(db, task, "verified", now, reason="exact-saved-provider-receipt")
                    counts["restored"] += 1
            elif task["stage"] == "ready":
                state = "cancelled" if task["state"] == "proposed" else "failed"
                changed = db.execute(
                    "UPDATE tasks SET state=?,error='local-review-ended-before-dispatch',approved_until=NULL,lease=NULL "
                    "WHERE id=? AND account_id=? AND stage='ready' AND state=?",
                    (state, task["id"], account_id, task["state"]),
                ).rowcount
                if changed:
                    _record(db, task, state, now, reason="fresh-review-required")
                    counts["retired"] += 1
    return counts


def detail(session, action_id, scope):
    """Show one saved review from the current authenticated context, including after rejoin.

    The response is deliberately read-only; it contains no offer or approval
    authority. Oversized structured data is withheld, never silently truncated.
    """
    if (
        not getattr(session, "local_review_enabled", False)
        or getattr(session, "owner_offline", False)
        or session.crew_profile
        or (
            session.pilot.local_token_store is None
            and not getattr(session.pilot, "has_external_read_service", False)
            and getattr(session.pilot, "tasks_create_manager", None) is None
            and getattr(session.pilot, "todo_create_manager", None) is None
        )
        or type(action_id) is not str
        or not _ID.fullmatch(action_id)
        or type(scope) is not int
        or scope < 0
    ):
        return None
    try:
        with session.lock, session.store.read_db(timeout=0.1) as db:
            if session._active_session(db) is None or scope != _context_generation(db, session.account_id):
                return None
            row = db.execute(
                "SELECT t.* FROM tasks t WHERE t.id=? AND t.account_id=? AND t.epoch=? AND t.kind='action' "
                "AND json_type(t.args,'$.local_review')='object'",
                (action_id, session.account_id, session.epoch),
            ).fetchone()
            if row is None:
                return None
            task = _local_task(db, session.account_id, row, session.store.clock())
            if task is None:
                return None
            args = task["args"]

            def connection_current():
                if args["name"]=="calendar.cancel":
                    from .studio_calendar_cancel import binding_current

                    return binding_current(session.pilot,session.account_id,args)
                if args["name"] == "microsoft.todo.task.create":
                    from .studio_todo_create import binding_current

                    return binding_current(session.pilot, session.account_id, args)
                if args["name"] == "tasks.task.create":
                    from .studio_tasks_create import binding_current

                    return binding_current(session.pilot, session.account_id, args)
                if read_target(args["name"]) is not None:
                    binding = Store.external_read_binding(args)
                    return binding is not None and session.pilot.external_binding_current(
                        session.account_id, args["name"], binding[1]
                    )
                tokens = session.pilot.local_token_store
                return tokens is not None and tokens.status(session.account_id, timeout=0.05).get("connected")

            if not connection_current():
                return None
            result = task["result"]
            verified = task["state"] == "verified" and type(result) is dict and result.get("verified") is True
            if (
                verified
                and args["name"] != "tasks.task.create"
                and read_target(args["name"]) is not None
                and not Store.external_read_receipt_current(
                    db, session.account_id, task["epoch"], args, result
                )
            ):
                return None
            if args["name"] == "microsoft.todo.task.create" and verified:
                from .studio_todo_create import central_receipt_matches

                if not central_receipt_matches(result):
                    return None
            provider_reference = None
            receipt_content_erased = False
            if args["name"] == "tasks.task.create":
                from .studio_tasks_create import verified_reference, central_receipt_matches
                from .tasks_create_receipt_erase import receipt_erased

                receipt_content_erased = receipt_erased(
                    db, session.pilot.tasks_create_journal, session.account_id, action_id
                )
                if verified:
                    if receipt_content_erased:
                        if not central_receipt_matches(result):
                            return None
                    else:
                        provider_reference = verified_reference(session.pilot, task)
                        if provider_reference is None:
                            return None
            message = None
            if verified:
                record = db.execute(
                    "SELECT content FROM messages WHERE account_id=? AND event_id=? AND role='assistant' AND journal_reply=1",
                    (session.account_id, action_id),
                ).fetchone()
                if record:
                    message = record[0]
                else:
                    account = db.execute(
                        "SELECT preferences,timezone FROM accounts WHERE id=?", (session.account_id,)
                    ).fetchone()
                    message = render_receipt(
                        args["name"],
                        result,
                        args["arguments"],
                        profile=effective_profile(json.loads(account["preferences"]), "voice"),
                        timezone=account["timezone"],
                        allow_fallback=False,
                    )
            value = {
                "action_id": action_id,
                "digest": task["action_digest"],
                "scope": scope,
                "operation": args["name"],
                "arguments": args["arguments"],
                "state": task["state"],
                "stage": task["stage"],
                "created_at": utc(task["created"]),
                "error": task["error"],
                "verified": verified,
                "receipt": message,
                "result": result,
                "read_only": True,
                **({"provider_reference": provider_reference} if provider_reference is not None else {}),
                **({"receipt_content_erased": True} if receipt_content_erased else {}),
            }
            if args["name"]=="calendar.cancel" and task["state"]=="uncertain":
                from .studio_calendar_cancel import recovery_available

                if recovery_available(session.pilot,db,session.account_id,action_id,task["action_digest"]):
                    value["calendar_cancel_recheck_available"]=True
            if args["name"] == "calendar.create" and task["state"] == "uncertain":
                from .studio_calendar_recheck import eligible

                if eligible(
                    session.pilot,
                    db,
                    {"id": session.account_id, "epoch": session.epoch},
                    action_id,
                    digest=task["action_digest"],
                ):
                    value["calendar_recheck_available"] = True
            if len(encode(value).encode("utf-8")) > _DETAIL_LIMIT:
                value.update(result=None, structured_result_withheld=True)
            if len(encode(value).encode("utf-8")) > _DETAIL_LIMIT:
                return None
        with session.store.read_db(timeout=0.1) as db:
            if (
                session._active_session(db) is None
                or scope != _context_generation(db, session.account_id)
                or not connection_current()
            ):
                return None
            if args["name"] == "tasks.task.create":
                if (
                    receipt_erased(db, session.pilot.tasks_create_journal, session.account_id, action_id)
                    != receipt_content_erased
                ):
                    return None
                if (
                    provider_reference is not None
                    and verified_reference(session.pilot, task) != provider_reference
                ):
                    return None
        return value
    except (ProviderError, sqlite3.Error, ValueError, TypeError, KeyError, OSError):
        return None
