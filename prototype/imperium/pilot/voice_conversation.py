"""Shared voice presentation and durable intake; never dispatches external writes."""

import re
import time

from .contracts import ProviderError
from .google import InvalidMailDestination
from .engine import validate_arguments
from .policy import owner_mail_literals, parse_contact_request
from .profiles import (
    MODEL_FAILURE_EVENTS,
    effective_profile,
    is_ending,
    parse_preference_command,
    render_event,
)
from .store import (
    VOICE_HANDOFF_DELIVERED_WITHOUT_ROUTE,
    VOICE_HANDOFF_STALE_QUESTION_REPLIES,
    encode,
    utc,
)
from . import contacts, revisions


def control_reply(text, account, clock, *, local_memory=False):
    local_profile = account.get("sms_provider") == "local"
    if re.fullmatch(r"(?is)remember\s+([^:]{1,80}):\s*(.{1,2000})", text) or text.lower().startswith(
        "forget "
    ):
        if local_profile:
            return "Use Company on habitat first to manage this profile's local recall."
        if local_memory:
            return (
                "In Studio, open Company & memory, then Inspect saved facts to Add, Edit, or Forget a memory."
            )
        return "To change saved memory, send Remember name: fact or Forget name in your text thread."
    if text.upper() in {"STOP", "START", "HELP", "STATUS"} or re.fullmatch(
        r"(?i)(approve|cancel|status)\s+[a-f0-9]{32}", text
    ):
        if local_profile:
            return "This profile uses local controls. Company status shows what's available here."
        return "Send that command in your text thread. Voice requests for actions need approval of the exact review."
    if parse_contact_request(text, clock(), account["timezone"]) is not None:
        if local_profile:
            return "This profile stays on the device. Use Priority mute to pause for human communication."
        return "To change contact preferences, send this request by text or use your local account controls."
    return None


def revision_reply(preferences, transport, revision):
    if transport == "LOCAL":
        return render_event(
            "proposed",
            "The corrected action needs a new exact review in this window. The old approval does not apply. It has not run.",
            preferences,
            "voice",
        )
    if revision["state"] == "effect-verified" and revision["original"]["args"]["name"] in {
        "calendar.create",
        "calendar.update",
    }:
        return render_event(
            "calendar_correction_review",
            f"Approve the exact update in your {transport} thread before I apply it.",
            preferences,
            "voice",
        )
    return render_event(
        "proposed",
        f"The corrected payload needs a new exact {transport} review. The old approval doesn't apply. It has not run.",
        preferences,
        "voice",
    )


def _propose_review(
    pilot,
    account,
    event_id,
    name,
    arguments,
    current,
    *,
    question_binding=None,
    local_review=False,
    **details,
):
    # Browser-only review never queues an outbound message. Explicit opt-in is
    # supplied by the authenticated browser session, not a model/transcript.
    route = ("LOCAL", None) if local_review else pilot.voice_text_route(account)
    if route is None:
        return None, None
    transport, binding = route
    account_id = account["id"]

    def authorized():
        return (
            current()
            and pilot.messages_binding_current(account_id, binding)
            and pilot.messages_binding_current(account_id, question_binding)
        )

    action = pilot.store.propose_from_channel(
        account_id,
        event_id,
        name,
        arguments,
        current=authorized,
        source="voice",
        messages_binding=binding,
        local_review=local_review,
        **details,
    )
    if action is None and (
        (local_review and current()) or not pilot.messages_binding_current(account_id, binding)
    ):
        return None, None
    return action, transport


def _answer_pending_clock(pilot, account, event_id, text):
    from zoneinfo import ZoneInfo
    from .calendar_plan import compile_plan, is_clock_confirmation, pending_clock_context
    from .receipts import _range

    if not is_clock_confirmation(text):
        return None
    owner, zone = account["id"], account["timezone"]
    with pilot.store.read_db() as db:
        saved = pending_clock_context(pilot.store, db, owner, account["epoch"], zone, event_id)
    if saved is None:
        return None
    source, plan, anchor = saved
    try:
        action, metadata = compile_plan(
            plan,
            anchor=anchor,
            owner_timezone=zone,
            event_id=source,
            capabilities=pilot.model_capabilities(owner),
        )
    except ProviderError:
        return None
    arguments = action["arguments"]
    if action["name"] == "calendar.create":
        subject, start, end = f"You asked for {arguments['summary']} on", arguments["start"], arguments["end"]
    else:
        subject, start, end = (
            "You asked me to check your Calendar on",
            arguments["time_min"],
            arguments["time_max"],
        )
    window = _range(start, end, ZoneInfo(metadata["zone"]), spoken=True)
    return f"{subject} {window}."


def _external_voice_review(
    pilot, account, text, event_id, selection, current, *, cancellation, timings, local_review
):
    """Apply the same bounded provider catalog to an authenticated voice/Studio turn."""
    from .model_readiness import available, WAIT_REPLY

    host_started = time.perf_counter()
    preferences = account["preferences"]
    account_id = account["id"]
    if selection.status != "selected":
        return pilot.external_selection_reply(selection), None
    if question := pilot.external_input_question(selection, text):
        return question, None
    operation = selection.operation.name
    from .read_providers import BY_PROVIDER

    spec = BY_PROVIDER[selection.operation.provider]
    if spec.metadata_retention == "transient-only" and not local_review:
        return (
            f"Open your normal local VANCE Studio to review this {spec.label} read. Its result isn't saved or sent by text.",
            None,
        )
    provider = "Canvas" if spec.provider == "canvas" else dict(spec.apps).get(selection.app_id, spec.label)
    exact = pilot.exact_owner_read_action(selection, account_id, text)
    if spec.metadata_retention == "transient-only" and exact is None:
        return pilot.external_details_reply(selection), None

    def bound():
        if exact is not None and cancellation is not None:
            cancellation.check()
        return current() and (
            pilot.exact_owner_read_source_current(account_id, event_id, text)
            and pilot.exact_owner_read_binding_current(selection, account_id)
            if exact is not None
            else pilot.external_binding_current(account_id, operation, selection.connection_revision)
        )

    if exact is not None:
        if not bound():
            raise ProviderError("voice-turn-interrupted")
        plan = {"action": exact}
    else:
        if pilot.reasoner is None or not available(pilot.reasoner):
            return WAIT_REPLY, None
        if not pilot.store.reserve_reasoning(account_id, event_id, pilot.daily_model_calls):
            raise ProviderError("reasoning-usage-limit")
        if not bound():
            raise ProviderError("voice-turn-interrupted")
        started = time.monotonic()
        try:
            plan, usage = pilot.reasoner.respond(
                history=[{"role": "user", "content": text, "created": pilot.store.clock()}],
                memories=[],
                **selection.model_context(),
                now=utc(pilot.store.clock()),
                timezone=account["timezone"],
                wording_profile=effective_profile(preferences, "voice"),
                channel="voice",
                **({"cancellation": cancellation} if cancellation is not None else {}),
            )
        except ProviderError as error:
            if error.code not in MODEL_FAILURE_EVENTS or error.uncertain:
                raise
            if not current():
                raise ProviderError("voice-turn-interrupted") from None
            if timings is not None:
                timings["model_error"] = error.code
            return render_event(
                MODEL_FAILURE_EVENTS[error.code], preferences=preferences, channel="voice"
            ), None
        finally:
            if timings is not None:
                timings["model_ms"] = (time.monotonic() - started) * 1000
        pilot.store.record_usage(
            {"account_id": account_id, "id": event_id},
            "reasoning-tokens",
            units=usage.get("total_tokens"),
            unit="token",
            latency_ms=(time.monotonic() - started) * 1000,
            outcome="completed",
        )
    if not bound():
        raise ProviderError("voice-turn-interrupted")
    action = plan.get("action")
    if action is None:
        return (
            f"I couldn't prepare the exact {provider} read. Please confirm what you want me to read.",
            None,
        )
    try:
        name, args = pilot.check_external_action(selection, account_id, text, action)
    except ProviderError as error:
        if error.code == "canvas-course-id-unconfirmed":
            return "Please confirm the exact Canvas course ID before I check assignments.", None
        if error.code == "workspace-owner-details-unconfirmed":
            return "Please confirm the exact file name prefix or document ID before I check it.", None
        if spec.plan_module and error.code == spec.error_prefix + "-owner-details-unconfirmed":
            if exact is not None and not bound():
                raise ProviderError("voice-turn-interrupted") from None
            return pilot.external_details_reply(selection), None
        raise
    if exact is not None:
        if not bound():
            raise ProviderError("voice-turn-interrupted")
        if timings is not None:
            timings.update(
                model_ms=0.0,
                host_planning_ms=(time.perf_counter() - host_started) * 1000,
                planning_path=spec.error_prefix + "-exact-owner-read-review",
            )
    began = time.monotonic()
    action_id, transport = _propose_review(
        pilot,
        account,
        event_id,
        name,
        args,
        current=bound,
        local_review=local_review,
        **pilot.external_proposal_kwargs(selection),
    )
    if timings is not None:
        timings["proposal_ms"] = (time.monotonic() - began) * 1000
        if exact is None:
            timings["planning_path"] = spec.error_prefix + "-scoped-review"
    if not action_id or transport is None:
        return f"That {provider} review is no longer available.", None
    route = "in this window" if transport == "LOCAL" else f"in your {transport} thread"
    return render_event(
        "proposed", f"Review the exact {provider} request {route}. It has not run.", preferences, "voice"
    ), action_id


_REVIEW_ROUTE_UNAVAILABLE = "I couldn't queue a review on your text thread."
_QUIET_CONTROLS = (revisions.CONTROLS - {"talk slower", "talk faster", "normal speaking speed"}) | {
    "priority mute",
    "human channel",
}


def respond(
    pilot,
    account_id,
    text,
    event_id,
    account,
    current,
    *,
    cancellation=None,
    fast=False,
    timings=None,
    pronunciation_playback=False,
    carrier_provider=None,
    status_intake=None,
    background_recheck=False,
    local_review=False,
    local_session=None,
):
    """Return verified presentation or an exact saved proposal, not model claims.

    The caller persists the user turn and decides which *heard* reply prefix enters
    shared history. ``account`` is a current database row, not transcript data.
    """
    if not current():
        raise ProviderError("voice-turn-interrupted")
    from .studio_gmail_inbox import (
        recognizes as inbox_review_request,
        natural_request as natural_inbox_request,
        respond as respond_inbox_review,
        selected_request as inbox_selected_request, respond_selected as respond_inbox_selected,
    )

    if inbox_selected_request(text):
        return respond_inbox_selected(
            local_session if local_review and not carrier_provider else None,
            account, text, event_id, current, timings=timings,
        )
    if inbox_review_request(text) and (
        not natural_inbox_request(text) or (local_review and not carrier_provider and local_session is not None)
    ):
        return respond_inbox_review(
            local_session if local_review and not carrier_provider else None,
            account, text, event_id, current, timings=timings,
        )
    from .studio_combined_day_plan import recognizes as day_plan_request, respond as respond_day_plan

    if day_plan_request(text):
        pilot.sync_google_disconnect(account_id)
        return respond_day_plan(
            local_session if not carrier_provider else None, account, text, event_id, current, timings=timings
        )
    from .studio_local_checklist import status_request as checklist_request, status_reply as checklist_reply

    if checklist_request(text) is not None:
        began = time.perf_counter()
        session = local_session if not carrier_provider else None
        reply = checklist_reply(
            session,
            session.context_generation() if session is not None else None,
            session.generation if session is not None else None,
            event_id,
            text,
        )
        if not current():
            raise ProviderError("voice-turn-interrupted")
        if timings is not None:
            timings.update(
                model_ms=0.0,
                proposal_ms=0.0,
                local_checklist_status=True,
                tool_state="saved-local-checklist-status",
                tool_ms=(time.perf_counter() - began) * 1000,
            )
        return reply, None
    pilot.sync_google_disconnect(account_id)
    if not current():
        raise ProviderError("voice-turn-interrupted")
    text = revisions.control_text(text, channel="voice")
    preferences = account["preferences"]
    local_profile = account.get("sms_provider") == "local"
    local_review = local_review is True and not carrier_provider and not local_profile
    normalized = revisions.control_name(text)
    closing = is_ending(text) or normalized in {"thanks", "thank you"}
    if timings is not None:
        timings.update(model_ms=0.0, proposal_ms=0.0, tool_ms=None, tool_state="not-dispatched")
        if normalized in _QUIET_CONTROLS or closing:
            timings["suppress_work_progress"] = True
    from .studio_calendar_cancel import recognizes as selected_cancel, respond_exact as respond_cancel, recognizes_recheck as cancel_check, respond_recheck as respond_cancel_check

    if selected_cancel(text) or cancel_check(text):
        if not local_review or local_session is None:
            return "Use the exact selected event in normal connected Studio. Nothing was removed or retried.",None
        if cancel_check(text):
            return respond_cancel_check(local_session,text,current,timings=timings)
        return respond_cancel(local_session,account,text,event_id,current,timings=timings)
    from .studio_lead_send import recognizes as lead_send_request,respond_exact as respond_lead_send
    if lead_send_request(text):
        if not local_review or local_session is None:
            return "Open the exact lead in normal Studio. Nothing was sent.",None
        return respond_lead_send(local_session,account,text,event_id,current,timings=timings)
    from .studio_briefing_now import recognizes as briefing_now_request,respond_exact as respond_briefing_now
    if briefing_now_request(text):
        if not local_review or local_session is None:
            return "Open normal Studio to review a fresh local briefing. Nothing was fetched or sent.",None
        return respond_briefing_now(local_session,account,text,event_id,current,timings=timings)
    from .studio_mail_drafts import recognizes as draft_review_request,respond_exact as respond_draft_review
    if draft_review_request(text):
        if not local_review or local_session is None:
            return "Open the exact saved local draft in normal Studio. Nothing was sent.",None
        return respond_draft_review(local_session,account,text,event_id,current,timings=timings)
    from .studio_reminder_replace import recognizes as replacement_request, respond_exact as respond_replacement
    if replacement_request(text):
        if not local_review or local_session is None:
            return "Choose the exact current scheduled reminder in normal Studio. Nothing was replaced.",None
        return respond_replacement(local_session,account,text,event_id,current,timings=timings)
    from .studio_task_reminder import recognizes as task_reminder_request,respond_exact as respond_task_reminder
    if task_reminder_request(text):
        if not local_review or local_session is None:
            return "Choose the current exact Google task in normal connected Studio. No reminder was scheduled.",None
        return respond_task_reminder(local_session,account,text,event_id,current,timings=timings)
    from .studio_task_calendar import recognizes as task_calendar_request,respond_exact as respond_task_calendar
    if task_calendar_request(text):
        if not local_review or local_session is None:
            return "Choose the current exact Google task in connected Studio. No event was created.",None
        return respond_task_calendar(local_session,account,text,event_id,current,timings=timings)
    from .studio_calendar_task import recognizes as calendar_task_request, respond_exact as respond_calendar_task
    if calendar_task_request(text):
        if not local_review or local_session is None:
            return "Choose the current exact Calendar event and admitted Google Tasks list in connected Studio. No task was created.", None
        return respond_calendar_task(local_session,account,text,event_id,current,timings=timings)
    from .gmail_calendar_event import recognizes as gmail_calendar_request, respond as respond_gmail_calendar, answer_candidate as gmail_calendar_details

    if gmail_calendar_request(text) or (local_review and local_session is not None and gmail_calendar_details(text)):
        if not local_review or local_session is None:
            return "Use the current displayed Gmail message in normal connected Studio. No event was created.", None
        gmail_calendar = respond_gmail_calendar(local_session, account, text, event_id, current, timings=timings)
        if gmail_calendar is not None:
            return gmail_calendar
    from .gmail_followup_reminder import recognizes as gmail_reminder_request, respond as respond_gmail_reminder, answer_candidate as gmail_reminder_time

    if gmail_reminder_request(text) or (local_review and local_session is not None and gmail_reminder_time(text)):
        if not local_review or local_session is None:
            return "Open the exact verified Gmail message in normal connected Studio. No reminder was scheduled.", None
        gmail_reminder = respond_gmail_reminder(local_session, account, text, event_id, current, timings=timings)
        if gmail_reminder is not None:
            return gmail_reminder
    from .studio_calendar_reminder import recognizes as selected_reminder, respond_exact as respond_selected_reminder

    if selected_reminder(text):
        if not local_review or local_session is None:
            return "Open the current verified event in normal connected Studio. Nothing was scheduled.", None
        return respond_selected_reminder(local_session, account, text, event_id, current, timings=timings)
    from .studio_calendar_reschedule import (
        recognizes as selected_reschedule,
        respond_exact as respond_reschedule,
    )

    if selected_reschedule(text):
        if not local_review or local_session is None:
            return (
                "Open the verified event in normal connected Studio for exact reschedule review. Nothing was changed.",
                None,
            )
        return respond_reschedule(local_session, account, text, event_id, current, timings=timings)
    from .studio_calendar_entry import recognizes as calendar_form, respond_exact as respond_calendar_form

    if calendar_form(text):
        if not local_review:
            return (
                "New Calendar event requires your normal connected Studio session. No event was created.",
                None,
            )
        return respond_calendar_form(local_session, account, text, event_id, current, timings=timings)
    from .studio_gmail_reply import recognizes as reply_form, respond_exact as respond_reply_form

    if reply_form(text):
        if not local_review or local_session is None:
            return (
                "Open the verified Gmail message in connected Studio to review a reply. Nothing was sent.",
                None,
            )
        return respond_reply_form(local_session, account, text, event_id, current, timings=timings)
    from .studio_calendar_offer import recognizes as offer_form, respond_exact as respond_offer_form

    if offer_form(text):
        if not local_review or local_session is None:
            return (
                "Open the verified Calendar check in connected Studio to review an availability email. Nothing was sent.",
                None,
            )
        return respond_offer_form(local_session, account, text, event_id, current, timings=timings)
    from . import calendar_offer_conversation as natural_calendar_offer

    if (
        local_review
        and local_session is not None
        and (
            natural_calendar_offer.recognizes(text)
            or natural_calendar_offer.requires_clarification(text)
            or natural_calendar_offer.answer_recognizes(text)
        )
    ):
        natural = natural_calendar_offer.respond_exact(
            local_session, account, text, event_id, current, timings=timings
        )
        if natural is not None:
            return natural
    elif natural_calendar_offer.recognizes(text) or natural_calendar_offer.requires_clarification(text):
        return (
            "For a saved Calendar offer, open your verified availability in connected Studio. No email was sent.",
            None,
        )
    from .microsoft_todo_create_plan import PREFIX as todo_create_prefix

    if text.startswith(todo_create_prefix):
        if not local_review or getattr(pilot, "owner_offline", False):
            return (
                "Creating a Microsoft To Do task requires your normal connected Studio review. Nothing was created.",
                None,
            )
        from .studio_todo_create import respond_exact as respond_todo_create

        return respond_todo_create(local_session, account, text, event_id, current, timings=timings)
    from .draft_time_revision import respond as draft_time_revision

    if local_review and local_session is not None:
        edited = draft_time_revision(local_session, account, text, event_id, current, timings=timings)
        if edited is not None:
            return edited
    if getattr(pilot, "owner_offline", False):
        from .offline_owner import respond as offline_respond

        if local_session is None or not getattr(local_session, "owner_offline", False) or carrier_provider:
            raise ProviderError("offline-owner-session-required")
        return offline_respond(
            local_session, account, text, event_id, current, cancellation=cancellation, timings=timings
        )
    if local_review:
        from .studio_tasks_create import respond_exact as respond_tasks_create

        task_request = respond_tasks_create(local_session, account, text, event_id, current, timings=timings)
        if task_request is not None:
            return task_request
        if (
            local_session is not None
            and getattr(local_session, "_tasks_draft_lane_generation", None) == local_session.generation
        ):
            from .studio_tasks_draft import respond as respond_task_draft

            # The exact next owner date answer was authenticated and pinned
            # at intake before unrelated work/correction routing.
            followup = respond_task_draft(
                local_session, account, text, event_id, current, cancellation=cancellation, timings=timings
            )
            if followup is not None:
                return followup
        from .studio_reminder_entry import respond_exact

        # Closed form-language request checks the exact normal Company/session
        # boundary itself before ordinary work/model interpretation. Literal
        # reminder contents cannot become another command.
        exact_reminder = respond_exact(local_session, account, text, event_id, current, timings=timings)
        if exact_reminder is not None:
            return exact_reminder
    if (
        local_review
        and local_session is not None
        and getattr(local_session, "local_reminders_enabled", False)
    ):
        from .studio_reminders import status_reply

        began = time.perf_counter()
        reply = status_reply(local_session, local_session.context_generation(), text, timings=timings)
        if reply is not None:
            if not current():
                raise ProviderError("voice-turn-interrupted")
            if timings is not None:
                timings.update(
                    local_reminder_status=True,
                    tool_state="saved-local-reminder-status",
                    tool_ms=(time.perf_counter() - began) * 1000,
                )
            return reply, None
    from .work_status import (
        home_recheck_id,
        is_recheck_followup,
        queue_spoken_recheck,
        recheck_spoken,
        recheck_task_id,
    )

    explicit_studio = recheck_task_id(text) if local_review and local_session is not None else None
    if (
        explicit_studio is not None
        and (status_intake or {}).get("studio_calendar_recheck") != explicit_studio
    ):
        return (
            "The original Calendar outcome check is only available in a current normal connected Studio turn.",
            None,
        )
    if is_recheck_followup(text) or home_recheck_id(text) is not None or explicit_studio is not None:
        began = time.perf_counter()
        if background_recheck:
            reply, evidence, work = queue_spoken_recheck(
                pilot, account, event_id, status_intake or {}, current
            )
        else:
            reply, evidence = recheck_spoken(pilot, account, event_id, status_intake or {}, current)
            work = None
        if timings is not None:
            if work is not None:
                timings.update(work_recheck=work, tool_state="google-outcome-queued")
            else:
                timings.update(
                    work_status=evidence,
                    tool_ms=None if background_recheck else (time.perf_counter() - began) * 1000,
                    tool_state="saved-status-read" if background_recheck else "google-outcome-recheck",
                )
        return reply, None
    from .presence import respond as company_respond

    company = company_respond(
        pilot, account, text, event_id, current, channel="voice", cancellation=cancellation, timings=timings
    )
    if company is not None:
        return company

    if normalized == "text me instead":
        if local_profile:
            return "This crew profile is available here on the device.", None
        state = pilot.queue_voice_handoff(account, event_id, current)
        if timings is not None and state in {"waiting", "running", "submitted", "delivered"}:
            timings["text_handoff"] = True
        if state in {"waiting", "running"}:
            return render_event("text_handoff_queued", preferences=preferences, channel="voice"), None
        if state == "submitted":
            return "The text is awaiting delivery.", None
        if state == "delivered":
            return "The text was delivered. We can continue there.", None
        if state == "uncertain":
            return render_event("text_handoff_uncertain", preferences=preferences, channel="voice"), None
        if state in VOICE_HANDOFF_STALE_QUESTION_REPLIES:
            return render_event(
                VOICE_HANDOFF_STALE_QUESTION_REPLIES[state], preferences=preferences, channel="voice"
            ), None
        if state == VOICE_HANDOFF_DELIVERED_WITHOUT_ROUTE:
            return render_event(
                "text_handoff_route_unavailable", preferences=preferences, channel="voice"
            ), None
        if state == "unavailable":
            return render_event("text_handoff_unavailable", preferences=preferences, channel="voice"), None
        return (
            "I couldn't start the handoff. If you already have a text thread with me, we can continue there.",
            None,
        )

    from .work_status import respond as work_status

    status_started = time.perf_counter()
    intake = status_intake or {}
    status = work_status(
        pilot.store,
        account,
        text,
        event_id,
        channel="voice",
        followup=intake.get("status_followup"),
        bound_target=intake.get("status_target"),
    )
    if status is not None:
        reply, evidence = status
        if timings is not None:
            timings.update(
                work_status=evidence,
                tool_ms=(time.perf_counter() - status_started) * 1000,
                tool_state="saved-status-read",
            )
        return reply, None
    presentation = parse_preference_command(text, preferences, channel="voice")
    if normalized in {"priority mute", "human channel"}:
        return "I'll pause for human communication. Pending external work hasn't been cancelled.", None
    if presentation is not None:
        if presentation["kind"] == "update":
            presentation = pilot.store.set_preferences(
                account_id,
                command=text,
                channel="voice",
                source=event_id,
                expected_epoch=account["epoch"],
            )
        if timings is not None and presentation.get("style_preview"):
            timings["style_preview"] = presentation["style_preview"]
        if presentation.get("pronunciation_preview"):
            if not pronunciation_playback:
                return "Open the local voice lab to hear your saved pronunciation.", None
            if timings is not None:
                timings["apply_pronunciations"] = True
        return presentation["reply"], None
    if normalized == "wait":
        return render_event("wait_for_change", preferences=preferences, channel="voice"), None
    if normalized in {"hold on", "give me a second", "just listen"}:
        return "I'll wait.", None
    if closing:
        return render_event("ending", preferences=preferences, channel="voice"), None
    if normalized in revisions.DROP_CONTROLS:
        return "I'll leave it there. Pending work hasn't been cancelled.", None
    reply = control_reply(text, account, pilot.store.clock, local_memory=local_review)
    if reply is not None:
        return reply, None
    if not local_profile and (reply := _answer_pending_clock(pilot, account, event_id, text)) is not None:
        if not current():
            raise ProviderError("voice-turn-interrupted")
        if timings is not None:
            timings["planning_path"] = "pending-calendar-clock-question"
        return reply, None
    revision = revisions.for_turn(pilot.store, account_id, event_id)
    if revision is None and local_review and local_session is not None:
        from .studio_tasks_draft import respond as respond_task_draft

        draft = respond_task_draft(
            local_session, account, text, event_id, current, cancellation=cancellation, timings=timings
        )
        if draft is not None:
            return draft
    if (
        revision is None
        and not local_profile
        and (external := pilot.external_selection(account, text)) is not None
    ):
        return _external_voice_review(
            pilot,
            account,
            text,
            event_id,
            external,
            current,
            cancellation=cancellation,
            timings=timings,
            local_review=local_review,
        )
    mail_repair = revisions.preproposal_mail_action(pilot, account_id, event_id, revision, text)
    date_repair = None
    if mail_repair is None and revision and revision["state"] == "before-proposal":
        from .calendar_plan import clarification, preproposal_date_for_turn

        try:
            date_repair = preproposal_date_for_turn(pilot, account, event_id, revision)
        except ProviderError as error:
            if not current():
                raise ProviderError("voice-turn-interrupted") from None
            return clarification(error), None
    if mail_repair is not None or date_repair is not None:
        if mail_repair is not None:
            name, arguments = "gmail.send", mail_repair
            details = {"mail_repair": True}
            path, subject = "literal-mail-correction", "draft"
        else:
            assert date_repair is not None
            action, metadata = date_repair
            name, arguments = action["name"], action["arguments"]
            details = {"calendar_plan": metadata}
            path, subject = "calendar-date-correction", "Calendar request"
        began = time.monotonic()
        action_id, transport = _propose_review(
            pilot, account, event_id, name, arguments, current=current, local_review=local_review, **details
        )
        if transport is None:
            return (
                "The action is not available for local review." if local_review else _REVIEW_ROUTE_UNAVAILABLE
            ), None
        if not action_id:
            raise ProviderError("voice-turn-interrupted")
        if timings is not None:
            timings["proposal_ms"] = (time.monotonic() - began) * 1000
            timings["planning_path"] = path
        review_route = (
            "in this window"
            if transport == "LOCAL"
            else "by SMS"
            if transport == "SMS"
            else f"in your {transport} thread"
        )
        return render_event(
            "proposed", f"The corrected {subject} is ready for review {review_route}.", preferences, "voice"
        ), action_id
    preflight = revisions.reply_before_model(revision, preferences=preferences, channel="voice")
    if preflight is not None:
        return preflight, None
    clarify = revisions.clarification_before_model(revision, text)
    if clarify:
        revisions.awaiting_details(pilot.store, revision)
        return revisions.clarification_reply(revision, clarify, trusted=True), None
    if revision is None:
        from .capability_truth import proven_local_only, record_timing, unavailable_reply

        limitation = unavailable_reply(
            text, preferences, local_only=proven_local_only(pilot, account, carrier_provider=carrier_provider)
        )
        if limitation is not None:
            if not current():
                raise ProviderError("voice-turn-interrupted")
            record_timing(timings, text)
            return limitation, None
        from .calendar_plan import arrival_date_question

        if question := arrival_date_question(pilot, account, event_id, text):
            return question, None
    # A correction's saved action state takes precedence over a local answer.
    if fast and revision is None:
        from .quick_replies import answer, record_timing

        quick = answer(
            text, preferences, channel="voice", now=pilot.store.clock(), timezone_name=account["timezone"]
        )
        if quick is None and carrier_provider is None:
            from .calculation_followup import local_answer

            quick = local_answer(pilot.store, account, event_id, text)
        if quick is not None:
            record_timing(timings, quick)
            return quick.text, None
    recipient_plan = revisions.exact_mail_replacement_plan(revision, text) or revisions.recipient_only_plan(
        revision, text
    )
    try:
        fast_plan = recipient_plan or revisions.date_only_plan(revision, text)
    except ProviderError as error:
        revisions.awaiting_details(pilot.store, revision)
        return revisions.clarification_reply(
            revision, revisions.date_clarification(error), trusted=True
        ), None
    if fast_plan:
        action = fast_plan["action"]
        if len(action["name"] + encode(action["arguments"])) > 1000:
            revisions.awaiting_details(pilot.store, revision)
            return revisions.clarification_reply(
                revision,
                "Please shorten the corrected draft so it fits an exact text review."
                if recipient_plan
                else "Please shorten the title or description so the corrected payload fits an exact text review.",
                trusted=True,
            ), None
        validate_arguments(pilot.capabilities[action["name"]]["parameters"], action["arguments"])
        began = time.monotonic()
        action_id, transport = _propose_review(
            pilot,
            account,
            event_id,
            action["name"],
            action["arguments"],
            current=current,
            revision_id=revision["id"],
            local_review=local_review,
        )
        if transport is None:
            return (
                "The action is not available for local review." if local_review else _REVIEW_ROUTE_UNAVAILABLE
            ), None
        if not action_id:
            raise ProviderError("voice-turn-interrupted")
        if timings is not None:
            timings["proposal_ms"] = (time.monotonic() - began) * 1000
            if recipient_plan:
                timings["planning_path"] = "mail-recipient-correction"
        return revision_reply(preferences, transport, revision), action_id
    from .calendar_plan import (
        CARRIER_TIME_QUESTIONS,
        GUEST_HANDOFF_VOICE,
        GuestListQuestion,
        acknowledge_unlinked_create,
        clarification,
        digest,
        direct_availability_action,
        for_turn,
        is_date_answer,
        is_guest_answer,
        open_clock_question,
        question_answer_action,
        record_calendar_question,
    )

    if not revision and (question := open_clock_question(pilot, account, event_id, text)):
        if not current():
            raise ProviderError("voice-turn-interrupted")
        if timings is not None:
            timings["planning_path"] = "calendar-clock-question"
        if carrier_provider == "bandwidth":
            question = CARRIER_TIME_QUESTIONS.get(question, question)
        return question, None

    try:
        action = question_answer_action(pilot, account, event_id, text) if not revision else None
        bound_question_answer = action is not None
        if action is None and not revision and not local_profile:
            action = direct_availability_action(pilot, account, event_id, text)
    except ProviderError as error:
        return clarification(error), None
    mail_contact = None
    recipient = None
    recipient_handoff = bool(carrier_provider) and (
        account["sms_provider"] == "bandwidth" or account_id in pilot.messages
    )
    captured_answer = intake.get("mail_recipient_answer")
    context_reduced = False
    if captured_answer is not None:
        if "gmail.send" not in pilot.model_capabilities(account_id):
            return contacts.ANSWER_REPLY, None
        try:
            with pilot.store.db() as db:
                recipient = contacts.read_answer(
                    db,
                    account,
                    {"event_id": event_id, "text": text, "mail_recipient_answer": captured_answer},
                    pilot.store.clock(),
                    spoken=True,
                )
        except ProviderError:
            return contacts.ANSWER_REPLY, None
        if not pilot.messages_binding_current(account_id, recipient.question_binding):
            return contacts.ANSWER_REPLY, None
        if isinstance(recipient, contacts.RecipientReadback):
            if not current():
                raise ProviderError("voice-turn-interrupted")
            if timings is not None:
                timings.update(recipient.presentation())
            return recipient.question(preferences, channel="voice", handoff=recipient_handoff), None
        action = recipient.exact_action()
    if action is None and not local_profile:
        try:
            mail_contact = contacts.for_turn(
                pilot.store,
                account_id,
                text,
                allow_short=revision is None and "gmail.send" in pilot.model_capabilities(account_id),
            )
        except contacts.RecipientAmbiguity as ambiguity:
            if not current():
                raise ProviderError("voice-turn-interrupted") from None
            if timings is not None:
                timings.update(ambiguity.presentation())
            return ambiguity.question(preferences, channel="voice", handoff=recipient_handoff), None
        action = contacts.exact_short_draft(mail_contact, text)
    if action is None:
        from .model_readiness import available, WAIT_REPLY

        if pilot.reasoner is None:
            return (
                "Open conversation needs the local model. Company on habitat offers local routines and drafts.",
                None,
            )
        if not available(pilot.reasoner):
            return WAIT_REPLY, None
        if not pilot.store.reserve_reasoning(account_id, event_id, pilot.daily_model_calls):
            raise ProviderError("reasoning-usage-limit")
        if not current():
            raise ProviderError("voice-turn-interrupted")
        started = time.monotonic()
        reasoning_context = (
            {"capabilities": {}}
            if local_profile
            else pilot.reasoning_context(
                account_id, revision, event_id=event_id, text=text, timezone=account["timezone"]
            )
        )
        lane_scope = {}
        context = dict(
            history=pilot.store.history(
                account_id,
                event_id=event_id,
                for_reasoning=True,
                lane_scope=lane_scope,
                allow_lane_recall=revision is None and recipient is None and mail_contact is None,
            ),
            memories=pilot.store.memories(account_id),
            **reasoning_context,
            now=utc(pilot.store.clock()),
            timezone=account["timezone"],
            wording_profile=effective_profile(preferences, "voice"),
            channel="voice",
        )
        if mail_contact is not None:
            context["memories"].append(contacts.context(mail_contact))
        if revision:
            context["memories"].append(revisions.context_memory(revision))
        if recipient is not None:
            try:
                recipient.scope_reasoning(context["history"], context)
            except ProviderError:
                return contacts.ANSWER_REPLY, None
        if cancellation is not None:
            context["cancellation"] = cancellation
        try:
            plan, usage = pilot.reasoner.respond(**context)
        except ProviderError as error:
            if error.code not in MODEL_FAILURE_EVENTS or error.uncertain:
                raise
            if not current():
                raise ProviderError("voice-turn-interrupted") from None
            if timings is not None:
                timings["model_error"] = error.code
            return render_event(
                MODEL_FAILURE_EVENTS[error.code], preferences=preferences, channel="voice"
            ), None
        finally:
            if timings is not None:
                timings["model_ms"] = (time.monotonic() - started) * 1000
        pilot.store.record_usage(
            {"account_id": account_id, "id": event_id},
            "reasoning-tokens",
            units=usage.get("total_tokens"),
            unit="token",
            outcome="completed",
            latency_ms=(time.monotonic() - started) * 1000,
        )
        action = plan.get("action")
        context_reduced = plan.get("host_context_reduced") is True
        if action is not None and lane_scope.get("cross_focus"):
            if not current():
                raise ProviderError("voice-turn-interrupted")
            if timings is not None:
                timings["planning_path"] = "lane-work-details-required"
            return render_event("lane_work_details", preferences=preferences, channel="voice"), None
    elif timings is not None:
        if recipient is not None:
            timings["planning_path"] = "mail-recipient-answer"
        elif contacts.short_contact(mail_contact):
            timings["planning_path"] = "exact-mail-draft"
        elif bound_question_answer:
            timings["planning_path"] = (
                "calendar-date-answer"
                if is_date_answer(text)
                else ("calendar-guest-answer" if is_guest_answer(text) else "calendar-clock-answer")
            )
        else:
            date_kind = action["arguments"]["day"]["kind"]
            timings["planning_path"] = (
                "calendar-absolute-availability" if date_kind == "date" else "calendar-relative-availability"
            )
    if not current():
        raise ProviderError("voice-turn-interrupted")
    if recipient is not None and action is not None:
        try:
            action = recipient.check_action(action)
        except ProviderError:
            return contacts.ANSWER_REPLY, None
    try:
        action = contacts.bind_short_draft(mail_contact, action)
    except ProviderError:
        return contacts.CONFIRMATION_REPLY, None
    if action is None:
        from .reply_guard import _is_work_request, _normalized_text, present

        guarded = present(plan["reply"], preferences, channel="voice", user_text=text)
        reply = guarded.text
        if timings is not None:
            timings["model_guard"] = guarded.evidence
            if guarded.reason is None and revision is None and not _is_work_request(_normalized_text(text)):
                timings["apply_pronunciations"] = True
                if (
                    mail_contact is None
                    and recipient is None
                    and not bound_question_answer
                    and not context_reduced
                ):
                    from .voice_repeat import ordinary_dialogue

                    if ordinary_dialogue(text, reply, guarded.reason):
                        timings["_repeat_eligible"] = True
        if revision:
            revisions.awaiting_details(pilot.store, revision)
            reply = revisions.clarification_reply(revision, reply)
        return reply, None
    if local_profile:
        return "This crew profile stays on the device. Company can save a local draft if you'd like.", None
    try:
        action, calendar_context = for_turn(
            pilot.store,
            account,
            event_id,
            action,
            revisions.model_capabilities(revision, pilot.model_capabilities(account_id)),
            revision=bool(revision),
            bound_question_answer=bound_question_answer,
        )
    except ProviderError as error:
        if revision:
            revisions.awaiting_details(pilot.store, revision)
            return revisions.clarification_reply(revision, clarification(error), trusted=True), None
        if error.code == "calendar-create-request-unverified":
            acknowledgment_started = time.monotonic()
            response = acknowledge_unlinked_create(
                pilot,
                account,
                {"account_id": account_id, "id": event_id},
                text,
                channel="voice",
                current=current,
                cancellation=cancellation,
            )
            if timings is not None:
                timings["calendar_acknowledgment_ms"] = (time.monotonic() - acknowledgment_started) * 1000
            if not current():
                raise ProviderError("voice-turn-interrupted") from None
            if response is not None:
                if timings is not None:
                    timings["model_guard"] = response.evidence
                    timings["apply_pronunciations"] = True
                return response.text, None
        question = record_calendar_question(pilot.store, account, event_id, action, error, channel="voice")
        if question and carrier_provider:
            if isinstance(error, GuestListQuestion):
                question = GUEST_HANDOFF_VOICE
            elif carrier_provider == "bandwidth":
                question = CARRIER_TIME_QUESTIONS.get(question, question)
        return question or clarification(error, preferences=preferences, channel="voice"), None
    name, args = action["name"], action["arguments"]
    from .read_providers import read_target

    if read_target(name) is not None:
        raise ProviderError("external-read-scope-not-selected")
    if name not in pilot.capabilities:
        raise ProviderError("unknown-capability")
    if local_review and name == "reminder.create":
        if not getattr(pilot, "local_reminders_enabled", False):
            return "Local reminders aren't enabled in this session.", None
        from .studio_reminder_plan import bind, question as reminder_question

        with pilot.store.read_db() as db:
            source = db.execute(
                "SELECT created FROM messages WHERE account_id=? AND event_id=? AND role='user'",
                (account_id, event_id),
            ).fetchone()
        if source is None or not current():
            raise ProviderError("voice-turn-interrupted")
        try:
            args = bind(text, args, arrival=source["created"], timezone_name=account["timezone"])
        except ProviderError as error:
            return reminder_question(error), None
        if timings is not None:
            timings["planning_path"] = "exact-local-reminder-time"
    from .work_status import LATEST_BRIEFING_TOOL, resolve, resolve_briefing

    if name in {"task.status", LATEST_BRIEFING_TOOL}:
        status_started = time.perf_counter()
        if name == LATEST_BRIEFING_TOOL:
            reply, evidence = resolve_briefing(pilot.store, account, args, event_id)
        else:
            reply, evidence = resolve(
                pilot.store, account, args, event_id, channel="voice", context_reduced=context_reduced
            )
        status_ms = (time.perf_counter() - status_started) * 1000
        if not current():
            raise ProviderError("voice-turn-interrupted")
        if timings is not None:
            timings.update(
                work_status=evidence,
                tool_ms=status_ms,
                tool_state="saved-status-read",
            )
        return reply, None
    if not revision:
        if name == "gmail.send":
            args = {**args, **owner_mail_literals(text)}
        validate_arguments(pilot.capabilities[name]["parameters"], args)
    if revision:
        try:
            args = revisions.canonical_replacement(revision, name, args, text)
            validate_arguments(pilot.capabilities[name]["parameters"], args)
        except ProviderError as error:
            revisions.awaiting_details(pilot.store, revision)
            return revisions.replacement_clarification(revision, error), None
    if len(name + encode(args)) > 1000:
        return "That action is too long for the exact text review. Please shorten the request.", None
    proposal_started = time.monotonic()
    if calendar_context is not None:
        calendar_context["payload_digest"] = digest(name, args)
    try:
        action_id, transport = _propose_review(
            pilot,
            account,
            event_id,
            name,
            args,
            current=current,
            revision_id=revision["id"] if revision else None,
            calendar_plan=calendar_context,
            mail_contact=mail_contact,
            mail_recipient_answer=captured_answer,
            question_binding=recipient.question_binding if recipient else None,
            local_review=local_review,
        )
    except contacts.RecipientAmbiguity as question:
        if not current():
            raise ProviderError("voice-turn-interrupted") from None
        if timings is not None:
            timings.update(question.presentation())
        return question.question(preferences, channel="voice", handoff=recipient_handoff), None
    except InvalidMailDestination as error:
        if not current():
            raise ProviderError("voice-turn-interrupted") from None
        if revision:
            revisions.awaiting_details(pilot.store, revision)
            return revisions.replacement_clarification(revision, error), None
        reply, presentation = contacts.destination_clarification(
            name, text, preferences, channel="voice", handoff=recipient_handoff
        )
        if timings is not None:
            timings.update(presentation)
        return reply, None
    except ProviderError as error:
        if error.code == contacts.ANSWER_UNAVAILABLE:
            return contacts.ANSWER_REPLY, None
        if error.code != contacts.CONFIRMATION_NEEDED:
            raise
        return contacts.CONFIRMATION_REPLY, None
    if transport is None:
        return (
            "The action is not available for local review." if local_review else _REVIEW_ROUTE_UNAVAILABLE
        ), None
    if action_id is None:
        raise ProviderError("voice-turn-interrupted")
    if timings is not None:
        timings["proposal_ms"] = (time.monotonic() - proposal_started) * 1000
    if revision:
        return revision_reply(preferences, transport, revision), action_id
    review_route = (
        "in this window"
        if transport == "LOCAL"
        else "by SMS"
        if transport == "SMS"
        else f"in your {transport} thread"
    )
    return (
        render_event(
            "review_ready" if transport == "SMS" else "review_ready_native",
            (
                "It has not run. Approve the exact action in this window."
                if transport == "LOCAL"
                else f"It has not run. Approve the exact action {review_route}. The review follows your contact preferences."
            ),
            preferences,
            "voice",
        ),
        action_id,
    )
