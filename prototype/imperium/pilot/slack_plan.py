"""Owner-literal proof for exact narrow Slack public channel reads."""

import re

from .contracts import ProviderError
from .slack_provider import (
    CHANNEL_GET,
    MESSAGES_RECENT,
    DEFAULT_RESULTS,
    MAX_RESULTS,
    channel_id,
    _limit,
)

# Only explicit standalone channel IDs. C-prefixed IDs are not proof of
# public visibility: the provider adapter validates full type flags.
_CHANNEL = re.compile(
    r"(?<![A-Za-z0-9_./:@#-])([CDG][A-Z0-9]{5,31})(?![A-Za-z0-9_/:@#-]|\.[A-Za-z0-9_.])",
    re.ASCII,
)
_REFERENCE = re.compile(r"\bchannel\s+(?:id\b\s*[:=]?\s*)?[\x22'\x60]?$", re.IGNORECASE | re.ASCII)
_WORDS = {
    word: number
    for number, word in enumerate(
        (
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
            "twenty",
        )
    )
}
_COUNT = r"(?:[+-]?[0-9][A-Za-z0-9]*(?:[.,][0-9A-Za-z]+)?|" + "|".join(_WORDS) + r")"
_LIMITS = (
    re.compile(
        rf"\b(?:last|latest|recent|max(?:imum)?(?:\s+of)?|limit(?:\s+to)?|up\s+to|at\s+most)\s+({_COUNT})(?![A-Za-z0-9])",
        re.IGNORECASE | re.ASCII,
    ),
    re.compile(
        rf"(?<![A-Za-z0-9_.,+-])({_COUNT})\s+(?:(?:recent|latest|last)\s+)?(?:slack\s+)?messages?\b",
        re.IGNORECASE | re.ASCII,
    ),
)
_ANOTHER = re.compile(
    r"\s*(?:,|/|-|\band\b|\bor\b)\s*(?:[+-]?[0-9]|" + "|".join(_WORDS) + r")", re.IGNORECASE
)
_UNSUPPORTED_QUANTITY = re.compile(
    r"\b(?:hundreds?|thousands?|millions?|billions?|dozens?|scores?|couple|few|several|"
    r"twent(?:y|ies)|thirt(?:y|ies)|fort(?:y|ies)|fift(?:y|ies)|sixt(?:y|ies)|sevent(?:y|ies)|eight(?:y|ies)|ninet(?:y|ies))\b",
    re.IGNORECASE | re.ASCII,
)
_URL = re.compile(r"\bhttps?://", re.IGNORECASE | re.ASCII)
_ALTERNATIVE = re.compile(r"\bor\b|#[A-Za-z0-9_-]+", re.IGNORECASE | re.ASCII)
_UNSUPPORTED = re.compile(
    r"\b(?:all|entire|full|complete)\s+(?:the\s+)?(?:slack\s+)?(?:channel\s+)?(?:messages?|history)\b"
    r"|\b(?:since|before|after|between)\s+(?:yesterday|today|last\s+week|[0-9])"
    r"|\b(?:today|yesterday|(?:last|past)\s+(?:week|month|year|day)s?)\b"
    r"|\b(?:first|oldest|earliest)\s+(?:[0-9]+\s+)?(?:slack\s+)?(?:messages?|history)\b"
    r"|\b(?:threads?|attachments?|files?|reactions?|search|pagination|paginate|cursor|download)\b",
    re.IGNORECASE,
)


def channel_literals(text):
    if type(text) is not str or len(text) > 16000:
        return ()
    values, referenced = [], False
    for match in _CHANNEL.finditer(text):
        try:
            values.append(channel_id(match[1], argument=True))
        except ProviderError:
            return ()
        referenced |= bool(_REFERENCE.search(text[: match.start()]))
    return tuple(dict.fromkeys(values)) if referenced else ()


def mask_literals(text):
    if type(text) is not str:
        return ""
    return _CHANNEL.sub(" ", text)


def result_limit(text):
    masked = mask_literals(text)
    if _UNSUPPORTED_QUANTITY.search(masked):
        return None
    results = []
    for pattern in _LIMITS:
        for match in pattern.finditer(masked):
            raw = match[1].casefold()
            if _ANOTHER.match(masked[match.end() :]):
                return None
            if raw in _WORDS:
                value = _WORDS[raw]
            elif len(raw) <= 2 and raw.isascii() and raw.isdigit() and not raw.startswith("0"):
                value = int(raw)
            else:
                return None
            if not 1 <= value <= MAX_RESULTS:
                return None
            results.append(value)
    unique = set(results)
    return DEFAULT_RESULTS if not unique else next(iter(unique)) if len(unique) == 1 else None


def exact_arguments(text, operation):
    ids = channel_literals(text)
    if len(ids) != 1 or _URL.search(text) or _ALTERNATIVE.search(text):
        return None
    args = {"channel_id": ids[0]}
    if operation == CHANNEL_GET:
        return args
    if operation != MESSAGES_RECENT or _UNSUPPORTED.search(text):
        return None
    limit = result_limit(text)
    return None if limit is None else args | {"max_results": limit}


def canonical_arguments(operation, args):
    if operation not in (CHANNEL_GET, MESSAGES_RECENT):
        raise ProviderError("unsupported-capability")
    canonical = {"channel_id": channel_id(args["channel_id"], argument=True)}
    if operation == MESSAGES_RECENT:
        return canonical | {"max_results": _limit(args.get("max_results", DEFAULT_RESULTS))}
    return canonical


def matches_admitted(grant, args):
    return grant is not None and args["channel_id"] in getattr(grant, "channel_ids", ())


def receipt_matches(grant, args, data):
    return (
        matches_admitted(grant, args)
        and data.get("channel_id") == args["channel_id"]
        and data.get("team_id") == grant.team_id
        and data.get("bot_id") == grant.bot_id
        and data.get("slack_subject") == grant.subject
    )


def details_reply(operation):
    if operation == MESSAGES_RECENT:
        return "Please confirm one exact Slack public channel ID and a recent message limit of 1 to 15. I can only read one page."
    return "Please confirm one exact Slack public channel ID, not its name or a link."


CLARIFY = "Should I check one exact Slack channel's metadata or read one bounded recent message page?"
NOT_ADMITTED = "That exact channel isn't available under your saved Slack read authorization."
