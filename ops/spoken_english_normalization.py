"""Research-only exact English presentation aliases.

These are text-to-speech guides derived from the original Unicode spans,
not generated answers, changes to displayed text, or numeric interpretation
for tools. No runtime imports this candidate.
"""

from __future__ import annotations

import re
import unicodedata

from imperium.pilot.pronunciation_aliases import Alias, MAX_ALIASES, MAX_EXPANSION


VERSION = "english-spoken-forms-research-v1"
INITIALISMS = frozenset({"CPU", "GPU", "USB", "GPS", "PDF", "SMS", "API", "HTML"})
_DIGITS = ("zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine")
_SMALL = _DIGITS + (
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
_TENS = ("", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety")
_TIME = re.compile(r"(0?[1-9]|1[0-2]):([0-5][0-9]) (AM|PM)")
_ACRONYM = re.compile(r"(?:" + "|".join(sorted(INITIALISMS)) + r")")
_DECIMAL = re.compile(r"\bdecimal(?: value)? (?P<value>(?:0|[1-9][0-9]{0,2})\.[0-9]{1,4})", re.I)
_PROTECTED = re.compile(
    r"https?://|www\.|@|[`\"“”‘’$€£¥₹%]|(?:^|\s)'|'(?:\s|$)|"
    r"\b(?:amount|cost|price|invoice|balance|payment|currency|dollars?|euros?|pounds?|cents?|"
    r"contact|phone|telephone|mobile|address|routing|account|recipient|password|token|key|reference|"
    r"identifier|serial|version|build|release|tracking|order|receipt|booking|reservation|code)\b|"
    r"\b\d{1,4}[-/]\d{1,2}[-/]\d{1,4}\b|\b\d{1,4}\.\d{1,4}\.\d+",
    re.I,
)
_UNIT_SUFFIX = re.compile(
    r"^\s*(?:[%$€£¥₹]|\b(?:meters?|metres?|kilometers?|kilometres?|kilograms?|grams?|miles?|feet|"
    r"inches?|liters?|litres?|seconds?|milliseconds?|minutes?|hours?|volts?|amps?|watts?|"
    r"kg|mg|km|cm|mm|ms|m|s|hz|khz|mhz|ghz|usd|eur|gbp)\b)",
    re.I,
)


def _number(value):
    """Closed small decimal integer component; no general number guessing."""
    if not 0 <= value <= 999:
        raise ValueError("small-number-range")
    if value < 20:
        return _SMALL[value]
    if value < 100:
        return _TENS[value // 10] + ((" " + _DIGITS[value % 10]) if value % 10 else "")
    return _DIGITS[value // 100] + " hundred" + ((" " + _number(value % 100)) if value % 100 else "")


def _word(character):
    category = unicodedata.category(character)
    return category[0] in "LMN" or category == "Pc"


def _whole(text, start, end):
    """No partial identifier, code, address, Unicode word or dotted token."""
    glued = "@+/-_'’‐‑\\:=#"
    if start and (_word(text[start - 1]) or text[start - 1] in glued + "."):
        return False
    if end < len(text) and (_word(text[end]) or text[end] in glued):
        return False
    if end + 1 < len(text) and text[end] == "." and (_word(text[end + 1]) or text[end + 1] in "/\\"):
        return False
    return True


def _time_guide(match):
    hour, minute, meridiem = match.groups()
    hour_words = _number(int(hour))
    value = int(minute)
    minute_words = "" if value == 0 else ("oh " + _DIGITS[value] if value < 10 else _number(value))
    return " ".join(part for part in (hour_words, minute_words, " ".join(meridiem)) if part)


def _decimal_guide(value):
    integer, fraction = value.split(".")
    return _number(int(integer)) + " point " + " ".join(_DIGITS[int(digit)] for digit in fraction)


def automatic_aliases(text):
    """Return only exact closed spans; conservative abstention over guesses."""
    if (
        type(text) is not str
        or not text
        or len(text) > 1400
        or any(ord(char) < 32 for char in text)
        or _PROTECTED.search(text)
    ):
        return ()
    candidates = []
    for match in _TIME.finditer(text):
        if _whole(text, match.start(), match.end()):
            candidates.append(Alias(match.start(), match.end(), _time_guide(match)))
    for match in _ACRONYM.finditer(text):
        if _whole(text, match.start(), match.end()):
            candidates.append(Alias(match.start(), match.end(), " ".join(match.group())))
    for match in _DECIMAL.finditer(text):
        start, end = match.span("value")
        if _whole(text, start, end) and not _UNIT_SUFFIX.match(text[end:]):
            candidates.append(Alias(start, end, _decimal_guide(match.group("value"))))
    return tuple(sorted(candidates, key=lambda value: value.start))


def merge_aliases(text, explicit=()):
    """Valid existing saved guides are authoritative; automated overlap abstains.

    The caller's already-bound explicit tuple is never changed. The merged
    tuple follows the existing original-coordinate count/expansion limits.
    """
    selected = list(explicit)
    remaining = MAX_EXPANSION - sum(
        max(0, len(alias.guide) - (alias.end - alias.start)) for alias in selected
    )
    for candidate in automatic_aliases(text):
        if any(candidate.start < alias.end and candidate.end > alias.start for alias in selected):
            continue
        growth = max(0, len(candidate.guide) - (candidate.end - candidate.start))
        if len(selected) >= MAX_ALIASES or growth > remaining:
            continue
        remaining -= growth
        selected.append(candidate)
    return tuple(sorted(selected, key=lambda alias: alias.start))
