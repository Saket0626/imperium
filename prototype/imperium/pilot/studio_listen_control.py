"""Closed whole-turn listen-only controls for the local Studio host.

This parser supplies a canonical command, not authorization. Only the
existing authenticated Studio session may use it to enter or leave its
scoped listening-only state. No SMS/carrier, model, action or work route.
"""

from __future__ import annotations

import re


_POLITE = r"(?:(?:please )|(?:(?:could|can|would) you(?: please)? ))?"
_SUFFIX = r"(?:,? please)?"
_START = re.compile(_POLITE + r"just listen(?: for now)?" + _SUFFIX)
_RESUME = re.compile(
    r"(?:(?:please )?you can (?:answer|speak|respond) now|"
    + _POLITE
    + r"resume conversation|(?:(?:please )|(?:(?:could|can|would) you(?: please)? ))(?:answer|speak) now)"
    + _SUFFIX
)


def parse(text):
    """Recognize only an exact explicit request; preserve mixed requests.

    Existing narrow spoken acknowledgment and actual-correction wrappers
    are allowed. Material replacement verbs, quotes, embedded action text,
    a proposed new subject, and unrelated forms cannot set this state.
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
    if _START.fullmatch(phrase):
        return "just listen"
    if _RESUME.fullmatch(phrase):
        return "you can answer now"
    return None
