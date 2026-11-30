"""Normal owner Studio form and durable broker for one exact Google task.

No model capability, carrier authority, offline session or general worker
connector. Provider acceptance and exact read-back are handled by the
separate encrypted operation journal before a minimal central receipt.
"""

import json
import time
from .contracts import ProviderError
from .google import _unique_json_object, _reject_json_constant
from .google_tasks_create_provider import (
    CREATE,
    PROVIDER,
    GoogleTasksCreateGrant,
    GoogleTasksCreateConnector,
    approve,
    canonical_arguments,
    render_tasks_create_receipt,
)
from .google_tasks_provider import _timestamp
from . import tasks_create_admission

PREFIX = "Create Google task from exact form "


def arguments(text):
    from .studio_calendar_task import recognizes, parse
    if recognizes(text):
        return parse(text)["task"]
    try:
        if type(text) is not str or not text.startswith(PREFIX) or len(text) > 1800:
            raise ValueError()
        return canonical_arguments(
            CREATE,
            json.loads(
                text[len(PREFIX) :],
                object_pairs_hook=_unique_json_object,
                parse_constant=_reject_json_constant,
            ),
        )
    except (ValueError, TypeError, UnicodeError, RecursionError, ProviderError):
        raise ProviderError("invalid-tasks-create-form") from None


def grant_current(pilot, account_id):
    if (
        getattr(pilot, "owner_offline", False)
        or getattr(pilot, "tasks_create_owner", None) != account_id
        or getattr(pilot, "tasks_create_manager", None) is None
        or getattr(pilot, "tasks_create_journal", None) is None
    ):
        return None
    try:
        grant = pilot.tasks_create_manager.load(account_id)
        if type(grant) is not GoogleTasksCreateGrant or grant.account_id != account_id:
            return None
        binding = {"revision": grant.revision, "admission_epoch": grant.account_epoch}
        with pilot.store.read_db() as db:
            if not tasks_create_admission.current(db, account_id, binding):
                return None
        return grant
    except (ValueError, OSError, ProviderError):
        return None


def binding_current(pilot, account_id, envelope):
    grant = grant_current(pilot, account_id)
    if grant is None:
        return False
    try:
        args = canonical_arguments(CREATE, envelope["arguments"])
        return (
            envelope.get("name") == CREATE
            and envelope.get("tasks_create_binding")
            == {"revision": grant.revision, "admission_epoch": grant.account_epoch}
            and args["tasklist_id"] in grant.tasklist_ids
            and grant.expires_at > pilot.store.clock()
        )
    except (ProviderError, TypeError, KeyError):
        return False


def _normal_scope(session, db, scope):
    if (
        session is None
        or type(scope) is not int
        or scope < 0
        or session.local_review_enabled is not True
        or session.crew_profile
        or getattr(session, "owner_offline", False)
        or getattr(session, "_carrier_live", None) is not None
        or session._active_session(db) is None
    ):
        return False
    row = db.execute(
        "SELECT generation,enabled,muted FROM company_state WHERE account_id=?", (session.account_id,)
    ).fetchone()
    return scope == (row["generation"] if row else 0) and (
        row is None or not row["enabled"] and not row["muted"]
    )


def lists(session, scope, generation):
    """Read protected admitted IDs only. No provider request or proposal."""
    with session.lock:
        if (
            type(generation) is not int
            or session.generation != generation
            or session.busy
            or session.listening_context is not None
        ):
            return None
        with session.store.read_db() as db:
            if not _normal_scope(session, db, scope):
                return None
        grant = grant_current(session.pilot, session.account_id)
        if grant is None or grant.expires_at <= session.store.clock():
            return None
        with session.store.read_db() as db:
            if not _normal_scope(session, db, scope) or not tasks_create_admission.current(
                db, session.account_id, {"revision": grant.revision, "admission_epoch": grant.account_epoch}
            ):
                return None
        return {"list_ids": list(grant.tasklist_ids)}


def unresolved_same(db, account_id, args):
    """Never turn a repeated literal into a new POST while its prior effect is unresolved."""
    return (
        db.execute(
            "SELECT 1 FROM tasks WHERE account_id=? AND kind='action' "
            "AND json_extract(args,'$.name')=? AND (state='uncertain' OR (state='running' AND stage='issuing') "
            "OR (state IN ('waiting','running') AND epoch=(SELECT epoch FROM accounts WHERE id=tasks.account_id))) "
            "AND json_extract(args,'$.arguments.tasklist_id')=? "
            "AND json_extract(args,'$.arguments.title')=? "
            "AND json_extract(args,'$.arguments.due_date') IS ? LIMIT 1",
            (account_id, CREATE, args["tasklist_id"], args["title"], args.get("due_date")),
        ).fetchone()
        is not None
    )


def respond_exact(session, account, text, event_id, current, *, timings=None):
    if type(text) is not str or not text.startswith(PREFIX):
        return None
    if session is None or not current():
        return "This exact task form is only available in your normal local Studio session.", None
    store, owner = session.store, session.account_id
    with store.read_db() as db:
        scope = session.context_generation(db)
        normal = _normal_scope(session, db, scope)
        source = db.execute(
            "SELECT content FROM messages WHERE account_id=? AND event_id=? AND role='user'",
            (owner, event_id),
        ).fetchone()
    if not normal or source is None or source[0] != text or account.get("id") != owner:
        return "This exact task form is only available in your normal local Studio session.", None
    if timings is not None:
        timings.update(
            model_ms=0.0,
            proposal_ms=0.0,
            planning_path="exact-owner-google-task-form",
            tool_state="not-dispatched",
        )
    try:
        args = arguments(text)
    except ProviderError:
        return "That exact task title, list or date is not valid. Reopen New Google task.", None
    with store.read_db() as db:
        if unresolved_same(db, owner, args):
            return (
                "That exact task still has unresolved work. I won't submit it again; check its status in Activity.",
                None,
            )
    grant = grant_current(session.pilot, owner)
    if grant is None or grant.expires_at <= store.clock() or args["tasklist_id"] not in grant.tasklist_ids:
        return "The selected Google Tasks write connection is no longer available. Nothing was created.", None
    binding = {"revision": grant.revision, "admission_epoch": grant.account_epoch}
    envelope = {"name": CREATE, "arguments": args, "tasks_create_binding": binding}

    def exact_current():
        if not current() or not binding_current(session.pilot, owner, envelope):
            return False
        with store.read_db() as db:
            return _normal_scope(session, db, scope)

    from .voice_conversation import _propose_review

    start = time.monotonic()
    action, route = _propose_review(
        session.pilot,
        account,
        event_id,
        CREATE,
        args,
        current=exact_current,
        local_review=True,
        tasks_create_binding=binding,
    )
    if timings is not None:
        timings["proposal_ms"] = (time.monotonic() - start) * 1000
    if not action or route != "LOCAL":
        return "The exact task review is no longer available. No new task was submitted.", None
    return "Review the exact Google task here before I create it. No task has been created yet.", action


def _calendar_task_grant(pilot, owner):
    from .studio_calendar_task import grant_ready
    return grant_ready(pilot, owner)


def dispatch_current(pilot, task):
    args = task["args"]
    return (
        task.get("kind") == "action"
        and args.get("name") == CREATE
        and type(args.get("local_review")) is dict
        and args.get("approval_required") is True
        and task.get("approval_binding") is None
        and "messages_binding" not in args
        and not getattr(pilot, "owner_offline", False)
        and ("calendar_task_source" not in args or _calendar_task_grant(pilot, task["account_id"]))
        and binding_current(pilot, task["account_id"], args)
        and pilot.store.current(task)
    )


def _approval(pilot, task, grant):
    from .local_review import dispatch_approved
    from .store import encode

    store, args = pilot.store, task["args"]
    with store.read_db() as db:
        if not dispatch_approved(db, task, store.clock()):
            raise ProviderError("tasks-create-exact-approval-required")
        row = db.execute(
            "SELECT created FROM activity WHERE account_id=? AND task_id=? AND event='local-review-approved' AND detail=?",
            (
                task["account_id"],
                task["id"],
                encode({"digest": task["action_digest"], "source": args["local_review"]}),
            ),
        ).fetchall()
    if len(row) != 1:
        raise ProviderError("tasks-create-exact-approval-required")
    approved_at = row[0][0]
    if not approved_at <= store.clock() < min(approved_at + 120, task["approved_until"], grant.expires_at):
        raise ProviderError("tasks-create-approval-expired")
    return approve(
        grant,
        task["id"],
        args["arguments"],
        task_epoch=task["epoch"],
        session_id=args["local_review"]["session_id"],
        review_id=task["action_digest"][:32],
        owner_confirmed=True,
        now=approved_at,
    )


def central_receipt_matches(result):
    try:
        return (
            type(result) is dict
            and set(result)
            == {
                "provider",
                "operation",
                "verified",
                "retrieved_at",
                "provider_accepted",
                "externally_verified",
            }
            and result["provider"] == PROVIDER
            and result["operation"] == CREATE
            and result["verified"] is True
            and result["provider_accepted"] is True
            and result["externally_verified"] is True
            and bool(_timestamp(result["retrieved_at"]))
        )
    except (ProviderError, TypeError, KeyError):
        return False


def execute(pilot, task):
    """Durably reserve both journals before POST; no retry or generic fallback."""
    store, owner = pilot.store, task["account_id"]
    if not dispatch_current(pilot, task):
        raise ProviderError("tasks-create-permission-revoked")
    grant = grant_current(pilot, owner)
    if grant is None:
        raise ProviderError("tasks-create-grant-unavailable")
    approval = _approval(pilot, task, grant)
    journal = pilot.tasks_create_journal
    connector = GoogleTasksCreateConnector(
        owner,
        grant.subject,
        grant.revision,
        grant.account_epoch,
        lambda account: grant_current(pilot, account),
        journal,
        clock=store.clock,
    )
    started = time.monotonic()
    try:
        evidence = connector.execute(
            CREATE,
            approval.args,
            task["id"],
            lambda: dispatch_current(pilot, task),
            approval=approval,
            before_insert=lambda: store.mark_issuing(task),
        )
    finally:
        connector.close()
    from .profiles import effective_profile

    reply = render_tasks_create_receipt(
        grant,
        approval,
        evidence,
        journal,
        now=store.clock(),
        profile=effective_profile(store.account(owner)["preferences"], "voice"),
    )
    if not reply or not dispatch_current(pilot, task):
        raise ProviderError("tasks-create-accepted-unverified", uncertain=True)
    result = {
        "provider": PROVIDER,
        "operation": CREATE,
        "verified": True,
        "retrieved_at": evidence.retrieved_at,
        "provider_accepted": True,
        "externally_verified": True,
    }
    store.record_usage(
        task, PROVIDER, units=1, latency_ms=(time.monotonic() - started) * 1000, outcome="verified"
    )
    if not store.finish(task, "verified", result=result, reply=reply):
        raise ProviderError("tasks-create-accepted-unverified", uncertain=True)


def verified_reference(pilot, task):
    """Exact ID only from current protected verified journal, not from central text."""
    try:
        if task.get("state") != "verified" or not central_receipt_matches(task.get("result")):
            return None
        args, owner = task["args"], task["account_id"]
        if not binding_current(pilot, owner, args):
            return None
        journal = pilot.tasks_create_journal
        record = journal.recover(owner, task["id"])
        if (
            record is None
            or record.args != args["arguments"]
            or record.task_epoch != task["epoch"]
            or record.review_id != task["action_digest"][:32]
            or record.session_id != args["local_review"]["session_id"]
            or record.revision != args["tasks_create_binding"]["revision"]
            or record.admission_epoch != args["tasks_create_binding"]["admission_epoch"]
        ):
            return None
        state = journal.status(record)
        if (
            state
            and state["state"] == "verified"
            and state["last_verified_at"] == task["result"]["retrieved_at"]
        ):
            from .google_tasks_provider import tasklist_id

            return tasklist_id(state["task_id"])
    except (ProviderError, ValueError, TypeError, KeyError, AttributeError):
        pass
    return None
