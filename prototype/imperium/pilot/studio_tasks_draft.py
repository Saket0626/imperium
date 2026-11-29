"""Inert model-authored task wording for current normal owner Studio only."""

import time
from urllib.parse import urlsplit

from .contracts import ProviderError
from . import tasks_draft, studio_tasks_create
from .profiles import effective_profile
from .reasoning import ChatReasoner
from .store import utc

_READY = {
    "butler": "I've prepared an editable draft. Please select the task list and review the wording before I create anything.",
    "robotic": "Task draft ready. Select a list and review the wording. Nothing was created.",
    "friend": "Here's a draft. Pick the list and review it before I create the task.",
}


def _scope(session, scope, generation):
    return (
        session.generation == generation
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
        return utc(row["created"]), scope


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
    # Narrow host selection avoids sending tool intent or prior provider data to
    # the model. Raw owner turn and its intake clock are authoritative.
    preliminary = tasks_draft.select(text, now=utc(store.clock()), timezone=account["timezone"])
    if preliminary is None:
        return None
    if not current():
        raise ProviderError("voice-turn-interrupted")
    source = _source(session, account, text, event_id)
    if source is None:
        return "Google Tasks drafts are only available in your normal connected Studio session.", None
    arrival, scope = source
    generation = session.generation
    intent = tasks_draft.select(text, now=arrival, timezone=account["timezone"])
    if intent is None:
        return None
    grant = studio_tasks_create.grant_current(session.pilot, owner)
    if grant is None:
        return "The separate Google Tasks creation connection is not available. No task was created.", None
    profile = effective_profile(account["preferences"], "voice")
    if intent.date_state == "clarify":
        # A missing or ambiguous date may not be inferred by the model.
        return (
            "Which exact calendar date should I use? Google Tasks stores dates, not a time. You can also set it in New Google task.",
            None,
        )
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
            history=[{"role": "user", "content": text}],
            memories=[],
            capabilities={},
            now=arrival,
            timezone=account["timezone"],
            wording_profile=profile,
            channel="voice",
            cancellation=cancellation,
            conversation_mode="tasks-draft",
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
                planning_path="local-model-task-wording-only",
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
