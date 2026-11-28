"""Explicit procedural Company capability disclosure, not conversation routing.

The active private context cannot perform ordinary connected work. The caller
must establish and recheck that scope before returning the host answer.
"""

from __future__ import annotations

from dataclasses import dataclass
import re

from . import capability_truth
from .profiles import effective_profile
from .reply_guard import home_write_request

VERSION = "company-direct-work-boundary-v1"
_HOME_WRITE = re.compile(
    r"^(?:send|email|resend|retry|submit|approve|cancel|delete) "
    r"(?:(?:the|my|that|this|our) )?(?:saved )?home draft"
    r"(?: [a-f0-9]{32})?(?: for me)?[.!? ]*$"
)
# The type or exact identity of the recipient is intentionally irrelevant.
# Only a complete explicit external send request, not an idiom, quote,
# creative/draft task or unspecified local reply, enters this extra lane.
_AMBIGUOUS_SEND = re.compile(
    r"^send something to (?P<target>[a-z][a-z'-]{0,39}(?: [a-z][a-z'-]{0,39}){0,3}?)(?: for me)?[.!? ]*$"
)
_NOT_EXTERNAL = {
    "me",
    "myself",
    "yourself",
    "you",
    "us",
    "ourselves",
    "here",
    "this chat",
    "this conversation",
    "the chat",
    "our chat",
    "this thread",
    "the thread",
    "sleep",
    "rest",
    "hell",
    "heaven",
    "the moon",
    "the floor",
    "the ground",
    "the background",
}
_MIXED_TARGET = re.compile(
    r"\b(?:and|or|then|in|on|by|for|to|chat|thread|conversation|draft|example|story)\b"
)


@dataclass(frozen=True)
class Boundary:
    kind: str
    text: str


_LEADS = {
    capability_truth.MAIL_READ: {
        "friend": "I can't check your inbox in Company.",
        "butler": "I cannot access your inbox in Company.",
        "robotic": "Inbox access is unavailable in Company.",
    },
    capability_truth.MAIL_SEND: {
        "friend": "I can't send a new email directly in Company.",
        "butler": "I cannot send a new email directly in Company.",
        "robotic": "Direct email sending is unavailable in Company.",
    },
    capability_truth.MESSAGE_SEND: {
        "friend": "I can't send a new message directly in Company.",
        "butler": "I cannot send a new message directly in Company.",
        "robotic": "Direct message sending is unavailable in Company.",
    },
    capability_truth.CALENDAR_READ: {
        "friend": "I can't check your calendar in Company.",
        "butler": "I cannot access your calendar in Company.",
        "robotic": "Calendar access is unavailable in Company.",
    },
    capability_truth.CALENDAR_CHANGE: {
        "friend": "I can't change your calendar in Company.",
        "butler": "I cannot make calendar changes in Company.",
        "robotic": "Calendar changes are unavailable in Company.",
    },
    capability_truth.APP_READ: {
        "friend": "I can't read connected apps in Company.",
        "butler": "I cannot access connected apps in Company.",
        "robotic": "Connected app access is unavailable in Company.",
    },
}


def home_guidance(write, *, local_profile=False, offline=False):
    """Same existing reviewed Home procedure; no authority or recipient choice."""
    if offline:
        return "Home drafts and connected delivery aren't available in this offline owner session."
    if local_profile:
        return "This profile keeps home drafts on this device."
    if write in {"send", "email", "submit"}:
        return "To send a saved home draft, use HOME REVIEW with its ID, then approve the exact message."
    return "Check the saved action in activity before changing or retrying it."


def boundary(text, preferences, *, channel, local_profile=False, offline=False):
    value = capability_truth._normalize(text)
    if value is None:
        return None
    write = home_write_request(text)
    if write and _HOME_WRITE.fullmatch(value):
        return Boundary(
            "home-reviewed-write", home_guidance(write, local_profile=local_profile, offline=offline)
        )
    intent = capability_truth.classify_direct(text)
    if intent is None:
        match = _AMBIGUOUS_SEND.fullmatch(value)
        if match is None or match["target"] in _NOT_EXTERNAL or _MIXED_TARGET.search(match["target"]):
            return None
        kind = capability_truth.MESSAGE_SEND
    else:
        kind = intent.kind
    profile = effective_profile(preferences, channel)
    # Keep the distinction between a private-context boundary and a
    # disconnected runtime. Leaving Company never grants permission or
    # fabricates readiness, and offline/crew mode stays local.
    lead = _LEADS.get(kind, {}).get(profile)
    if not lead:
        return None
    if offline:
        suffix = "Company off returns to normal offline chat, not connected work."
    elif local_profile:
        suffix = (
            "Company off returns to normal local chat. Connected work remains unavailable in this profile."
        )
    else:
        suffix = "Company off returns to your normal assistant context for available work under its existing review policy."
    return Boundary(kind, lead + " " + suffix)


def record_timing(timings, value):
    if timings is not None:
        timings.update(
            planning_path="company-direct-work-boundary",
            company_work_boundary={"version": VERSION, "kind": value.kind},
        )
        if value.kind == "home-reviewed-write":
            timings["home_status_guard"] = "write-request"
