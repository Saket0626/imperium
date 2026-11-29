"""Inert model-authored task wording for current normal owner Studio only."""

import time
from urllib.parse import urlsplit

from .contracts import ProviderError
from . import tasks_draft, tasks_draft_followup, studio_tasks_create
from .profiles import effective_profile
from .reasoning import ChatReasoner
from .store import utc

DATE_QUESTION = "Which exact calendar date should I use? Google Tasks stores dates, not a time. You can also set it in New Google task."
STALE_DATE_QUESTION = "That task date clarification is no longer current. No task was created."
_READY = {
    "butler": "I've prepared an editable draft. Please select the task list and review the wording before I create anything.",
    "robotic": "Task draft ready. Select a list and review the wording. Nothing was created.",
    "friend": "Here's a draft. Pick the list and review it before I create the task.",
}


def _scope(session, scope, generation):
    return (
        session.generation == generation
        and getattr(session, "_tasks_draft_retired_generation", None) != generation
        and not getattr(session, "owner_offline", False)
        and session.local_review_enabled is True
        and session._carrier_live is None
        and not session.crew_profile
    )


def _source(session, account, text, event_id):
    with session.store.read_db() as db:
        row = db.execute(
            "SELECT content,created,intake_timezone FROM messages WHERE account_id=? AND event_id=? AND role='user'",
            (session.account_id, event_id),
        ).fetchone()
        scope = session.context_generation(db)
        if (
            not studio_tasks_create._normal_scope(session, db, scope)
            or row is None
            or row["content"] != text
            or row["intake_timezone"] != account["timezone"]
        ):
            return None
        return utc(row["created"]), scope, row["created"]


def _current_date_focus(db, owner, source):
    # The local intake transaction has not yet bound the current normal turn
    # when this narrowly scoped draft lane is selected. Its prior question
    # must nevertheless have exact positive provenance in the active focus.
    from .studio_conversation_focus import current_serial, event_serial

    serial = current_serial(db, owner)
    return serial == 0 or event_serial(db, owner, source) == serial


def resolve_at_intake(session, db, pending, previous_event, previous_request, request_id, text, scope):
    """Exact prior presented question and current owner answer, no network."""
    from .presence import current_db
    from .privacy import blocked

    if (
        not isinstance(pending, tasks_draft_followup.Pending)
        or not _scope(session, scope, session.generation)
        or not studio_tasks_create._normal_scope(session, db, scope)
    ):
        return None
    owner = session.account_id
    before = db.execute(
        "SELECT content,intake_timezone FROM messages WHERE account_id=? AND event_id=? AND role='user'",
        (owner, pending.event_id),
    ).fetchone()
    spoken = db.execute(
        "SELECT content FROM messages WHERE account_id=? AND event_id=? AND role='assistant'",
        (owner, pending.event_id),
    ).fetchone()
    after = db.execute(
        "SELECT content,created,intake_timezone FROM messages WHERE account_id=? AND event_id=? AND role='user'",
        (owner, session.event_id),
    ).fetchone()
    account = db.execute(
        "SELECT timezone FROM accounts WHERE id=? AND epoch=?", (owner, session.epoch)
    ).fetchone()
    if (
        before is None
        or spoken is None
        or after is None
        or account is None
        or after["content"] != text
        or before["intake_timezone"] != account[0]
        or after["intake_timezone"] != account[0]
        or blocked(db, owner, pending.event_id)
        or not current_db(db, owner, pending.event_id)
        or not _current_date_focus(db, owner, pending.event_id)
    ):
        return None
    grant = studio_tasks_create.grant_current(session.pilot, owner)
    if grant is None:
        return None
    intent = tasks_draft_followup.resolve(
        pending,
        text,
        account_id=owner,
        session_id=session.id,
        account_epoch=session.epoch,
        scope=scope,
        generation=session.generation,
        previous_event_id=previous_event,
        previous_request_id=previous_request,
        event_id=session.event_id,
        request_id=request_id,
        original_text=before["content"],
        timezone=account[0],
        grant_revision=grant.revision,
        admission_epoch=grant.account_epoch,
        answer_created_at=after["created"],
        now=session.store.clock(),
        question_presented=spoken[0] == DATE_QUESTION,
    )
    return (intent, before["content"], utc(after["created"]), grant) if intent is not None else None


def date_answer_lane(session, db, pending, text):
    """Prevent date answers from becoming corrections of older unrelated work.

    Durable history may only *deny* that fallback, never resurrect a draft.
    A current RAM pending is still required to resolve and compose a title.
    """
    from .presence import current_db
    from .privacy import blocked

    if not tasks_draft_followup.matches_answer(text):
        return False
    if pending is not None:
        return isinstance(pending, tasks_draft_followup.Pending) and _current_date_focus(
            db, session.account_id, pending.event_id
        )
    before = db.execute(
        "SELECT prior.event_id,source.content,source.created,source.intake_timezone "
        "FROM messages answer JOIN messages prior ON prior.account_id=answer.account_id "
        "AND prior.id=answer.prior_message_id JOIN local_voice_turns turn "
        "ON turn.event_id=prior.event_id AND turn.account_id=prior.account_id "
        "JOIN messages source ON source.account_id=prior.account_id "
        "AND source.event_id=prior.event_id AND source.role='user' "
        "WHERE answer.account_id=? AND answer.event_id=? AND answer.role='user' "
        "AND turn.session_id=?",
        (session.account_id, session.event_id, session.id),
    ).fetchone()
    if (
        before is None
        or blocked(db, session.account_id, before["event_id"])
        or not current_db(db, session.account_id, before["event_id"])
    ):
        return False
    if not _current_date_focus(db, session.account_id, before["event_id"]):
        return False
    return tasks_draft.select(
        before["content"], now=utc(before["created"]), timezone=before["intake_timezone"]
    ) == tasks_draft.Intent("clarify", None)


def preview_current(session, event_id, generation, preview):
    try:
        source, frame, grant, zone = preview
        if (
            source != event_id
            or frame["generation"] != generation
            or not _scope(session, frame["scope"], generation)
        ):
            return None
        with session.store.read_db() as db:
            row = db.execute(
                "SELECT timezone FROM accounts WHERE id=? AND epoch=?", (session.account_id, session.epoch)
            ).fetchone()
            if (
                not studio_tasks_create._normal_scope(session, db, frame["scope"])
                or row is None
                or row[0] != zone
            ):
                return None
        if studio_tasks_create.grant_current(session.pilot, session.account_id) != grant:
            return None
        return frame.copy()
    except (ProviderError, ValueError, TypeError, KeyError, AttributeError):
        return None


def respond(session, account, text, event_id, current, *, cancellation=None, timings=None):
    """One local model call for title suggestion, never a proposal or action."""
    if session is None:
        return None
    store, owner = session.store, session.account_id
    generation = session.generation
    with session.lock:
        answered, session._tasks_draft_answer = session._tasks_draft_answer, None
        date_lane = session._tasks_draft_lane_generation == generation
    if date_lane and answered is None:
        return STALE_DATE_QUESTION, None
    if answered is not None:
        pending, request_id = answered
        with store.read_db() as db:
            scope = session.context_generation(db)
            exact = (
                resolve_at_intake(
                    session, db, pending, pending.event_id, pending.request_id, request_id, text, scope
                )
                if request_id == session.request_id
                else None
            )
        if exact is None or not current():
            return STALE_DATE_QUESTION, None
        intent, original, arrival, grant = exact
        history = [{"role": "user", "content": original}, {"role": "user", "content": text}]
        mode = "tasks-draft-followup"
    else:
        # Narrow host selection avoids sending unrelated/provider data to the
        # model. Raw owner turn and its exact intake clock are authoritative.
        if tasks_draft.select(text, now=utc(store.clock()), timezone=account["timezone"]) is None:
            return None
        if not current():
            raise ProviderError("voice-turn-interrupted")
        source = _source(session, account, text, event_id)
        if source is None:
            return "Google Tasks drafts are only available in your normal connected Studio session.", None
        arrival, scope, original_created_at = source
        intent = tasks_draft.select(text, now=arrival, timezone=account["timezone"])
        if intent is None:
            return None
        grant = studio_tasks_create.grant_current(session.pilot, owner)
        if grant is None:
            return (
                "The separate Google Tasks creation connection is not available. No task was created.",
                None,
            )
        history = [{"role": "user", "content": text}]
        mode = "tasks-draft"
        if intent.date_state == "clarify":
            with session.lock:
                if current() and _scope(session, scope, generation):
                    pending = tasks_draft_followup.capture(
                        account_id=owner,
                        session_id=session.id,
                        account_epoch=session.epoch,
                        scope=scope,
                        generation=generation,
                        event_id=event_id,
                        request_id=session.request_id,
                        original_text=text,
                        original_created_at=original_created_at,
                        timezone=account["timezone"],
                        grant_revision=grant.revision,
                        admission_epoch=grant.account_epoch,
                        now=store.clock(),
                    )
                    session._tasks_draft_question = pending
            return DATE_QUESTION, None
    profile = effective_profile(account["preferences"], "voice")
    model = session.pilot.reasoner
    if not isinstance(model, ChatReasoner) or urlsplit(model.endpoint).scheme != "http" or not model.ready():
        return (
            "The local wording model is unavailable. You can still enter the exact task in New Google task.",
            None,
        )
    if not store.reserve_reasoning(owner, event_id, session.pilot.daily_model_calls):
        return (
            "The local model is unavailable for another draft right now. You can still use New Google task.",
            None,
        )
    if not current():
        raise ProviderError("voice-turn-interrupted")
    started = time.monotonic()
    try:
        plan, usage = model.respond(
            history=history,
            memories=[],
            capabilities={},
            now=arrival,
            timezone=account["timezone"],
            wording_profile=profile,
            channel="voice",
            cancellation=cancellation,
            conversation_mode=mode,
        )
        if (
            type(plan) is not dict
            or set(plan) != {"reply", "action", "tasks_draft"}
            or plan["action"] is not None
        ):
            raise ProviderError("tasks-draft-invalid")
        result = tasks_draft.validate_draft(intent, plan["tasks_draft"])
    except ProviderError:
        if not current():
            raise ProviderError("voice-turn-interrupted") from None
        return (
            "I couldn't prepare a reliable draft. You can still use New Google task; nothing was created.",
            None,
        )
    finally:
        if timings is not None:
            timings.update(
                model_ms=(time.monotonic() - started) * 1000,
                planning_path="local-model-task-date-followup"
                if mode == "tasks-draft-followup"
                else "local-model-task-wording-only",
                tool_state="not-dispatched",
            )
    store.record_usage(
        {"account_id": owner, "id": event_id},
        "reasoning-tokens",
        units=usage.get("total_tokens"),
        unit="token",
        outcome="completed",
        latency_ms=(time.monotonic() - started) * 1000,
    )
    if not current() or studio_tasks_create.grant_current(session.pilot, owner) != grant:
        raise ProviderError("voice-turn-interrupted")
    if result is None:
        # Even a question can embed a fabricated completion or invented list.
        # This data-only lane does not publish arbitrary model prose; it uses
        # the suggested title on success and one focused clarification here.
        return "What exact task wording would you like me to draft?", None
    frame = result | {"scope": scope, "generation": generation}
    with session.lock:
        if (
            not current()
            or preview_current(session, event_id, generation, (event_id, frame, grant, account["timezone"]))
            is None
        ):
            raise ProviderError("voice-turn-interrupted")
        session._tasks_draft_preview = (event_id, frame, grant, account["timezone"])
    return _READY[profile], None
