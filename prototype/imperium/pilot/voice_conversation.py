"""Shared voice presentation and proposal path; never dispatches external work."""

import re
import time

from .contracts import ProviderError
from .engine import validate_arguments
from .policy import parse_contact_request
from .profiles import effective_profile, parse_preference_command
from .store import encode, utc


def control_reply(text, account, clock):
    if re.fullmatch(r"(?is)remember\s+([^:]{1,80}):\s*(.{1,2000})", text) or text.lower().startswith(
        "forget "
    ):
        return "To change saved memory, send Remember name: fact or Forget name by SMS. I use that same memory here."
    if text.upper() in {"STOP", "START", "HELP", "STATUS"} or re.fullmatch(
        r"(?i)(approve|cancel|status)\s+[a-f0-9]{32}", text
    ):
        return "Send that control command by SMS. Voice requests for actions need the exact SMS approval before they run."
    if parse_contact_request(text, clock(), account["timezone"]) is not None:
        return "To change contact preferences, send this request by SMS or use your local account controls."
    return None


def respond(
    pilot, account_id, text, event_id, account, current, *, cancellation=None, fast=False, timings=None
):
    """Return verified presentation or an exact saved proposal, not model claims.

    The caller persists the user turn and decides which *heard* reply prefix enters
    shared history. ``account`` is a current database row, not transcript data.
    """
    if not current():
        raise ProviderError("voice-turn-interrupted")
    preferences = account["preferences"]
    if timings is not None:
        timings.update(model_ms=0.0, proposal_ms=0.0, tool_ms=None, tool_state="not-dispatched")
    presentation = parse_preference_command(text, preferences, channel="voice")
    normalized = text.lower().rstrip(".! ")
    if presentation is not None:
        if presentation["kind"] == "update":
            pilot.store.set_preferences(
                account_id,
                {"communication": presentation["preferences"]["communication"]},
                source=event_id,
                expected_epoch=account["epoch"],
            )
        return presentation["reply"], None
    if normalized == "wait":
        return "I'll pause here. Pending work hasn't been cancelled. What would you like changed?", None
    if normalized in {"give me a second", "just listen"}:
        return "I'll wait.", None
    if normalized in {"let's drop it", "lets drop it", "goodbye", "bye", "that's all", "that is all"}:
        return "I'll leave it there. Pending work hasn't been cancelled.", None
    if normalized == "text me instead":
        return "You can continue by text. I haven't sent a new message or cancelled pending work.", None
    reply = control_reply(text, account, pilot.store.clock)
    if reply is not None:
        return reply, None
    if fast and normalized in {"hello", "hi", "hey", "thank you", "thanks"}:
        profile = effective_profile(preferences, "voice")
        if normalized in {"thank you", "thanks"}:
            return {"butler": "You're welcome.", "robotic": "You're welcome.", "friend": "Anytime."}[
                profile
            ], None
        return {
            "butler": "Good day. How may I help?",
            "robotic": "Hello. How can I help?",
            "friend": "Hi. What's on your mind?",
        }[profile], None
    if not pilot.store.reserve_reasoning(account_id, event_id, pilot.daily_model_calls):
        raise ProviderError("reasoning-usage-limit")
    if not current():
        raise ProviderError("voice-turn-interrupted")
    started = time.monotonic()
    context = dict(
        history=pilot.store.history(account_id, event_id=event_id),
        memories=pilot.store.memories(account_id),
        capabilities=pilot.capabilities,
        now=utc(pilot.store.clock()),
        timezone=account["timezone"],
        wording_profile=effective_profile(preferences, "voice"),
        channel="voice",
    )
    if cancellation is not None:
        context["cancellation"] = cancellation
    plan, usage = pilot.reasoner.respond(**context)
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
    if not current():
        raise ProviderError("voice-turn-interrupted")
    action = plan.get("action")
    if action is None:
        reply = plan["reply"]
        if type(reply) is not str or not reply.strip() or len(reply) > 3000 or "\x00" in reply:
            raise ProviderError("voice-invalid-reply")
        return reply, None
    name, args = action["name"], action["arguments"]
    if name not in pilot.capabilities:
        raise ProviderError("unknown-capability")
    validate_arguments(pilot.capabilities[name]["parameters"], args)
    if len(name + encode(args)) > 1000:
        return "That action is too long for the exact SMS review. Please shorten the request.", None
    proposal_started = time.monotonic()
    action_id = pilot.store.propose_from_channel(
        account_id,
        event_id,
        name,
        args,
        current=current,
        source="voice",
    )
    if action_id is None:
        raise ProviderError("voice-turn-interrupted")
    if timings is not None:
        timings["proposal_ms"] = (time.monotonic() - proposal_started) * 1000
    return (
        "I've saved a proposal for SMS review. It has not run. "
        "Approve the exact action by SMS; the review follows your contact preferences.",
        action_id,
    )
