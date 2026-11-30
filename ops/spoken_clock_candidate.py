"""Conservative English readback of explicit 12-hour clock literals.

This module is a presentation transform only. It never interprets an ambiguous
time, resolves a timezone, changes a saved string, or creates an action. Trial
callers compare the candidate against actual local voices before admission.
"""

import re
import unicodedata

from imperium.pilot.pronunciation_aliases import Alias, MAX_ALIASES, MAX_EXPANSION


VERSION = "english-clock-readback-v1"
_CLOCK = re.compile(
    r"(?<![\w@./:+\-\\])(?P<h>0?[1-9]|1[0-2])(?::(?P<m>[0-5][0-9]))? +(?P<period>AM|PM)"
    r"(?![\w@/+:\-\\]|\.[\w/\\])",
    re.ASCII,
)
_ONES = (
    "zero",
    "one",
    "two",
    "three",
    "four",
    "five",
    "six",
    "seven",
    "eight",
    "nine",
    "ten",
    "eleven",
    "twelve",
    "thirteen",
    "fourteen",
    "fifteen",
    "sixteen",
    "seventeen",
    "eighteen",
    "nineteen",
)
_TENS = ("", "", "twenty", "thirty", "forty", "fifty")


def minute_words(value):
    if not 0 <= value <= 59:
        raise ValueError("invalid-clock-minute")
    if value == 0:
        return ""
    if value < 10:
        return "oh " + _ONES[value]
    if value < 20:
        return _ONES[value]
    tens, ones = divmod(value, 10)
    return _TENS[tens] + (" " + _ONES[ones] if ones else "")


def clock_aliases(text, existing=()):
    """Add whole explicit clock spans after higher-priority owner guides."""
    if type(text) is not str:
        raise ValueError("invalid-clock-readback")
    output = list(existing)
    expansion = sum(max(0, len(a.guide) - (a.end - a.start)) for a in output)
    for match in _CLOCK.finditer(text):
        start, end = match.span()
        # ASCII pattern syntax is deliberate, but don't start/end within a
        # non-ASCII word or combining sequence.
        if start and (unicodedata.category(text[start - 1])[0] in "LMN" or text[start - 1] == "_"):
            continue
        if end < len(text) and (unicodedata.category(text[end])[0] in "LMN" or text[end] == "_"):
            continue
        if any(a.start < end and a.end > start for a in output):
            continue
        minute = minute_words(int(match["m"] or 0))
        guide = " ".join(part for part in (_ONES[int(match["h"])], minute, " ".join(match["period"])) if part)
        growth = max(0, len(guide) - (end - start))
        if len(output) >= MAX_ALIASES or expansion + growth > MAX_EXPANSION:
            break
        output.append(Alias(start, end, guide))
        expansion += growth
    return tuple(sorted(output, key=lambda a: a.start))
