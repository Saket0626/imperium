"""Closed session-only local Studio reply presentation commands.

This is a presentation contract, not the handset "text me instead"
handoff, a persistent preference, action authority, or a microphone command.
Only the authenticated local Studio host may admit it before revision intake.
"""

from __future__ import annotations

import re


PROTOCOL = "vance-studio-presentation-v1"
MODES = frozenset({"text", "speech"})
_REQUEST = re.compile(
    r"(?:(?:please )|(?:(?:could|can|would) you(?: please)? ))?"
    r"(?P<command>(?:reply|respond) in text here|(?:speak|reply) aloud again)"
    r"(?:,? please)?"
)


def parse(text):
    """Interpret only an explicit, whole local-presentation request.

    The same short "actually" / "correction:" and nasal acknowledgment
    grammar as existing voice corrections is admitted. Material replacement
    verbs (e.g. "change that to") are not presentation requests.
    """
    if type(text) is not str or not 1 <= len(text) <= 160 or any(char in text for char in "\r\n\t\x00"):
        return None
    from . import revisions

    wording = revisions._VOICE_ACKNOWLEDGMENT.sub("", text.strip(), count=1)
    repair = revisions.REPAIR.fullmatch(wording)
    if repair:
        separator = revisions._REPAIR_SEPARATOR
        prefix = wording[: repair.start(1)]
        if not re.fullmatch(
            r"(?i)(?:(?:wait|hold on)" + separator + r")?(?:actually" + separator + r"|correction:\s*)",
            prefix,
        ):
            return None
        wording = repair[1].strip()
    phrase = wording.casefold().rstrip(".!?。！？ ")
    match = _REQUEST.fullmatch(phrase)
    if not match:
        return None
    return "text" if match["command"].endswith("in text here") else "speech"


def admit(
    text,
    *,
    studio,
    crew,
    carrier,
    company_active,
    muted,
    priority_pending,
    listening_only,
):
    """The caller supplies verified session facts, not inferred text claims.

    Fail closed on missing/unknown state. The prompt cannot grant itself
    Studio scope or override Company, crew, priority mute, or listen-only.
    """
    if studio is not True or any(
        flag is not False for flag in (crew, carrier, company_active, muted, priority_pending, listening_only)
    ):
        return None
    return parse(text)


def acknowledgment(mode):
    if mode == "text":
        return "I'll reply in text here. Pending work hasn't been cancelled."
    if mode == "speech":
        return "I'll speak replies again here when local audio is available."
    raise ValueError("invalid-studio-presentation-mode")


def presentation_frame(mode, scope):
    """Closed metadata for the already-authorized current reply frame.

    The containing host reply must still match the current generation,
    request and authenticated context. No caller-controlled wording or
    outbound route is present in this frame.
    """
    if type(mode) is not str or mode not in MODES or type(scope) is not int or scope < 0:
        raise ValueError("invalid-studio-presentation-frame")
    return {"protocol": PROTOCOL, "mode": mode, "scope": scope}
