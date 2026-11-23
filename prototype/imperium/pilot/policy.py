"""Owner contact rules and source-grounded briefing formatting.

These functions do not grant permissions or contact providers. Apply rules again
at dispatch, and only apply parsed preference changes from authenticated owner
messages. Urgency evidence must come from an authorized workflow, not source text
or an unchecked model flag.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone as dt_timezone
from decimal import Decimal, InvalidOperation
import math
import re
from typing import Any, cast
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .contracts import Evidence


UTC = dt_timezone.utc
CHANNELS = frozenset({"sms", "voice"})
_CLOCK = re.compile(r"([01][0-9]|2[0-3]):([0-5][0-9])")
_CATEGORY = re.compile(r"[a-z][a-z0-9_-]{0,63}")
_CURRENCY = re.compile(r"[A-Z]{3}")
_SOURCE_ORDER = ("news", "markets", "meetings", "business")
_MAX_AGE = {"news": 4 * 3600, "markets": 30 * 60, "meetings": 12 * 3600, "business": 86400}
_QUOTED_DATA = re.compile(r'"(?:[^"\\]|\\.)*"|`[^`]*`|“[^”]*”|‘[^’]*’|(?<!\w)\'[^\'\n]*\'(?!\w)')
_MAIL_ADDRESS = r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@(?:[a-z0-9-]+\.)+[a-z]{2,63}"
_ADDRESS_IN_TEXT = re.compile(_MAIL_ADDRESS, re.IGNORECASE)
_ADDRESS_ITEM = rf"(?:{_MAIL_ADDRESS})(?![\w@-]|\.[\w-])"
_ADDRESS_LIST_START = re.compile(
    rf"{_ADDRESS_ITEM}(?:(?:,\s*(?:and\s+)?|\s+and\s+){_ADDRESS_ITEM})*", re.IGNORECASE
)
_MAIL_RECIPIENT_CHANGE = re.compile(
    r"^\s*(?:please\s+)?(?:(?:change|switch|set|update)\s+(?:the\s+)?(?:e-?mail\s+)?recipient\s+to|"
    r"(?:send|address)\s+(?:it|(?:the\s+)?(?:e-?mail|message|draft))\s+to|(?:send|e-?mail)\s+to)\s+",
    re.IGNORECASE,
)
_MAIL_RECIPIENT_REMAINDER = re.compile(
    r"(?:\s+instead)?(?:\s*[.!]\s*(?:keep\b.*)?|\s+and\s+keep\b.*)?\s*$", re.IGNORECASE | re.DOTALL
)
_MAIL_RECIPIENT_ONLY_REMAINDER = re.compile(
    r"(?:\s+instead)?(?:(?:[.!]\s*|\s+and\s+)keep\s+(?:the\s+)?"
    r"(?:subject(?: and (?:the )?body)?|body(?: and (?:the )?subject)?|everything else|all other details)"
    r"(?:\s+(?:exactly the same|unchanged|the same))?)?[.!]?\s*$",
    re.IGNORECASE,
)
_OWNER_MAIL_INTRO = r"^\s*(?:(?:please|can you|could you|would you)\s+){0,2}"
_DIRECT_MAIL_PREFIX = (
    _OWNER_MAIL_INTRO
    + r"(?:(?:draft (?:and|then) )?send (?:(?:an?|the) )?(?:e-?mail|message|note) to|e-?mail)\s+"
)
_MAIL_DESTINATION_END = (
    r"(?=[.!]?$|:\s|[ \t]+(?:with[ \t]+(?:subject|body)\b|saying\b|that\b|(?:now|please)[.!]?$))"
)
_DIRECT_MAIL_RECIPIENT = re.compile(
    _DIRECT_MAIL_PREFIX + rf"(?P<address>{_MAIL_ADDRESS})" + _MAIL_DESTINATION_END,
    re.IGNORECASE,
)
MAIL_ALIAS = r"[^\W_]+(?:[ .’'_-][^\W_]+)*"
_DIRECT_MAIL_ALIAS = re.compile(
    _DIRECT_MAIL_PREFIX + rf"(?P<alias>{MAIL_ALIAS}?)" + _MAIL_DESTINATION_END,
    re.IGNORECASE,
)
_MAIL_DRAFT_VERBS = r"draft|compose|prepare|write"
_DRAFT_MAIL_PREFIX = (
    _OWNER_MAIL_INTRO + rf"(?:{_MAIL_DRAFT_VERBS}) (?:(?:an?|the) )?(?:e-?mail|message|note)"
    r"(?: for (?:my )?(?:review|approval))? to\s+"
)
_INDIRECT_MAIL_PREFIX = _OWNER_MAIL_INTRO + rf"(?:send|{_MAIL_DRAFT_VERBS})\s+"
_INDIRECT_MAIL_END = r"\s+(?:an?|the)\s+e-?mail\b"
_INDIRECT_MAIL_NAME = (
    rf"{_INDIRECT_MAIL_PREFIX}(?!(?:and|then)\s+send\b)(?P<before_email>{MAIL_ALIAS}?){_INDIRECT_MAIL_END}"
)
_ADDRESS_AFTER_MAIL = rf"[ \t]+(?:at|to)[ \t]+{_ADDRESS_ITEM}"
_NAMED_MAIL_REQUEST = re.compile(
    rf"(?:{_DIRECT_MAIL_PREFIX}|{_DRAFT_MAIL_PREFIX})(?P<name>{MAIL_ALIAS}?)"
    r"(?=[.!?]?$|:\s|[ \t]+(?:about\b|regarding\b|saying\b|that\b|asking\b|"
    r"to\s+(?:ask|tell|say|request|confirm|invite|check)\b|with\s+(?:exact\s+)?(?:subject|body)\b))"
    rf"|{_INDIRECT_MAIL_NAME}(?!{_ADDRESS_AFTER_MAIL})",
    re.IGNORECASE,
)
_NEW_MAIL_REQUEST = re.compile(
    rf"(?:{_DIRECT_MAIL_PREFIX}|{_DRAFT_MAIL_PREFIX})"
    rf"|{_INDIRECT_MAIL_PREFIX}{_MAIL_ADDRESS}{_INDIRECT_MAIL_END}"
    rf"|{_INDIRECT_MAIL_NAME}{_ADDRESS_AFTER_MAIL}",
    re.IGNORECASE,
)
_MAIL_QUOTED_VALUE = r'"(?:[^"\\]|\\.)*"|“[^”]*”'
_MAIL_LITERAL = re.compile(
    rf"(?:(?:{_DIRECT_MAIL_PREFIX}|{_DRAFT_MAIL_PREFIX})(?:(?P<address>{_MAIL_ADDRESS})|{MAIL_ALIAS})"
    rf"|{_INDIRECT_MAIL_PREFIX}(?:(?P<before_email>{_MAIL_ADDRESS})|{MAIL_ALIAS}){_INDIRECT_MAIL_END})\s+with\s+"
    rf"(?:(?:exact\s+)?subject\s+(?P<subject>{_MAIL_QUOTED_VALUE})"
    rf"(?:\s+and\s+(?:exact\s+)?body\s+(?P<body>{_MAIL_QUOTED_VALUE}))?"
    rf"|(?:exact\s+)?body\s+(?P<body_only>{_MAIL_QUOTED_VALUE}))",
    re.IGNORECASE | re.DOTALL,
)
_MAIL_LITERAL_END = re.compile(
    r"(?:\s+now|[.!]\s+save (?:it|this) for (?:my )?(?:review|approval))?[.!?]?",
    re.IGNORECASE,
)
_REVIEW_HOLD = re.compile(
    r"\b(?:hold off|wait until|wait for my (?:go[- ]ahead|green light|say[- ]so)|"
    r"only (?:after|once|when)|not (?:before|until))\b"
    r"|\b(?:after|once|when|until) i(?:['’]ve| have)?\s+"
    r"(?:say (?:yes|go ahead)|(?:see|seen|review(?:ed)?|check(?:ed)?|approv(?:e|ed)|confirm(?:ed)?)\b|"
    r"look(?:ed)? (?:it |this |that )?over\b)",
    re.IGNORECASE,
)
# A standalone hold can follow an exact draft. A second instruction may change
# the payload, so leave compound requests to model interpretation and review.
_MAIL_REVIEW_HOLD_END = re.compile(
    rf"[\s.,;!?]*(?:but\s+)?(?:{_REVIEW_HOLD.pattern})"
    r'(?:(?!\b(?:and|but|instead)\b)[^.,;!?"“”\n])*[.!?]?',
    re.IGNORECASE,
)


def owner_mail_alias(text):
    """Return a named destination only when no unquoted address competes with it."""
    text = text.strip()
    match = _DIRECT_MAIL_ALIAS.match(text)
    if match is not None and not _ADDRESS_IN_TEXT.search(unquoted_instructions(text[match.end() :])):
        return match["alias"]
    return None


def named_mail_recipient(text):
    """Recognize a name for ambiguity checks without extending standing-send authority."""
    match = _NAMED_MAIL_REQUEST.match(text.strip())
    return (match["name"] or match["before_email"]) if match else None


def new_mail_request(text):
    """A drafting cue for the model's wording guidance, with no policy authority."""
    return bool(_NEW_MAIL_REQUEST.match(text) or _NAMED_MAIL_REQUEST.match(text))


def retarget_named_mail(text, address):
    text = text.strip()
    match = _NAMED_MAIL_REQUEST.match(text)
    if not match:
        return None
    begin, end = match.span("name" if match["name"] else "before_email")
    return text[:begin] + address + text[end:]


def unquoted_instructions(text: str) -> str:
    return _QUOTED_DATA.sub(" ", text)


def mentioned_addresses(instructions: str) -> list[str]:
    return _ADDRESS_IN_TEXT.findall(instructions)


def leading_mail_addresses(text: str) -> tuple[list[str], str]:
    match = _ADDRESS_LIST_START.match(text)
    return (mentioned_addresses(match[0]), text[match.end() :]) if match else ([], text)


def mail_recipient_change(instructions: str, *, recipient_only: bool = False) -> tuple[bool, str | None]:
    """Recognize a direct recipient edit. An incomplete edit still needs clarification."""
    request = _MAIL_RECIPIENT_CHANGE.match(instructions)
    if request is None:
        return False, None
    recipient = _ADDRESS_IN_TEXT.match(instructions, request.end())
    remainder = _MAIL_RECIPIENT_ONLY_REMAINDER if recipient_only else _MAIL_RECIPIENT_REMAINDER
    if (
        recipient is None
        or remainder.fullmatch(instructions[recipient.end() :]) is None
        or any(address != recipient[0] for address in mentioned_addresses(instructions))
    ):
        return True, None
    return True, recipient[0]


def owner_names_mail_destination(text, recipient):
    """Recognize an address in the recipient position of a direct owner send."""
    if type(text) is not str:
        return False
    text = text.strip()
    match = _DIRECT_MAIL_RECIPIENT.match(text)
    if match is None or match["address"] != recipient:
        return False
    suffix = unquoted_instructions(text[match.end() :])
    return all(other[0] == recipient for other in _ADDRESS_IN_TEXT.finditer(suffix))


def owner_mail_literals(text: str) -> dict[str, str]:
    """Preserve a literal address and quoted payload in a bounded owner mail request."""
    text = text.strip()
    match = _MAIL_LITERAL.match(text)
    if not match:
        return {}
    remainder = text[match.end() :]
    if not _MAIL_LITERAL_END.fullmatch(remainder) and not _MAIL_REVIEW_HOLD_END.fullmatch(remainder):
        return {}
    address = match["address"] or match["before_email"]
    fields = {"to": address} if address is not None else {}
    for name, quoted in (("subject", match["subject"]), ("body", match["body"] or match["body_only"])):
        if quoted is not None:
            value = quoted[1:-1]
            fields[name] = re.sub(r'\\(["\\])', r"\1", value) if quoted[0] == '"' else value
    return fields


def explicit_review_only(text):
    """Restrict clear English owner draft/review requests; never grant permission.

    Literal quoted payload is data. This is not a general language/intent parser;
    unfamiliar requests still need the ordinary model and exact review policy.
    """
    if type(text) is not str:
        return True
    instructions = unquoted_instructions(text).casefold()
    if _REVIEW_HOLD.search(instructions) or re.search(
        r"\b(?:do not|don't|don’t|never)\s+send\b|\b(?:for|pending|awaiting)\s+(?:(?:my|your|owner|explicit)\s+)?(?:review|approval|confirmation)\b|\blet me (?:review|approve)\b|\bshow me (?:before|first)\b",
        instructions,
    ):
        return True
    intro = r"^\s*(?:(?:please|just|can you|could you|would you|i want you to|i need you to|i(?:'d|’d| would) like you to|help me)\s+)*"
    if re.match(intro + r"(?:draft|compose|prepare)\s+(?:and|then)\s+send\b", instructions):
        return False  # Still requires a separate valid standing grant.
    return bool(
        re.match(
            intro
            + r"(?:draft|compose)\b|"
            + intro
            + r"prepare\s+(?:(?:an?|the|this)\s+)?(?:email|message|reply|invitation|event)\b|"
            + intro
            + rf"write\s+(?:(?:(?:an?|the|this)\s+)?(?:e-?mail|message|note|reply)\b|"
            rf"(?:{_MAIL_ADDRESS}|{MAIL_ALIAS}){_INDIRECT_MAIL_END})",
            instructions,
        )
    )


def _epoch(value: Any) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError("invalid time")
    datetime.fromtimestamp(value, UTC)
    return float(value)


def _zone(value: Any) -> ZoneInfo:
    if not isinstance(value, str) or not value or len(value) > 128:
        raise ValueError("explicit timezone required")
    try:
        return ZoneInfo(value)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise ValueError("invalid timezone") from exc


def _clock(value: Any) -> time:
    if not isinstance(value, str) or not _CLOCK.fullmatch(value):
        raise ValueError("clock must be HH:MM")
    return time(int(value[:2]), int(value[3:]))


def _wall_instants(day: date, clock: time, zone: ZoneInfo) -> list[float]:
    """Return valid folds; a nonexistent time moves to the first valid minute."""
    wall = datetime.combine(day, clock)
    # Includes skipped civil dates such as Pacific/Apia's 2011 transition.
    for _ in range(26 * 60 + 1):
        candidates = []
        for fold in (0, 1):
            instant = wall.replace(tzinfo=zone, fold=fold).timestamp()
            returned = datetime.fromtimestamp(instant, zone)
            if returned.replace(tzinfo=None) == wall and returned.fold == fold:
                candidates.append(instant)
        if candidates:
            return sorted(set(candidates))
        wall += timedelta(minutes=1)
    raise ValueError("unresolvable local time")


def next_occurrence(local_time: str, timezone: str, after: float) -> float:
    """Next daily local occurrence strictly after ``after``.

    Only the first fold is scheduled on a repeated-clock day. A spring gap moves
    forward to its first valid minute. Durable deduplication still belongs to the
    scheduler; this helper does not create or run a task.
    """
    zone, clock, instant = _zone(timezone), _clock(local_time), _epoch(after)
    day = datetime.fromtimestamp(instant, zone).date()
    for offset in range(4):
        candidate = _wall_instants(day + timedelta(days=offset), clock, zone)[0]
        if candidate > instant:
            return candidate
    raise ValueError("no next occurrence")


def schedule_status(kind: str, enabled: bool, next_at: float, now: float, timezone: str) -> str:
    if not enabled:
        return "That reminder is no longer scheduled." if kind == "reminder" else "The daily briefing is off."
    label = "Your reminder" if kind == "reminder" else "Your next daily briefing"
    if next_at <= now:
        return f"{label} is due."
    local = datetime.fromtimestamp(next_at, _zone(timezone))
    clock = local.strftime("%I:%M %p %Z").lstrip("0")
    return f"{label} is scheduled for {local:%B} {local.day} at {clock}."


def _categories(value: Any) -> set[str]:
    if not isinstance(value, list) or len(value) > 50:
        raise ValueError("invalid urgent categories")
    if any(not isinstance(item, str) or not _CATEGORY.fullmatch(item) for item in value):
        raise ValueError("invalid urgent category")
    return set(value)


def _channels(value: Any) -> set[str]:
    if not isinstance(value, list) or not value or any(item not in CHANNELS for item in value):
        raise ValueError("invalid channels")
    return set(value)


def _money(value: Any, *, signed: bool = False) -> Decimal:
    if not isinstance(value, (str, int, float, Decimal)) or isinstance(value, bool):
        raise ValueError("invalid amount")
    if len(str(value)) > 40:
        raise ValueError("invalid amount")
    try:
        amount = Decimal(str(value))
    except InvalidOperation as exc:
        raise ValueError("invalid amount") from exc
    if not amount.is_finite() or (amount < 0 and not signed):
        raise ValueError("invalid amount")
    return amount


def _urgent(preferences: dict[str, Any], urgency: str, category: Any) -> bool:
    categories = _categories(preferences.get("urgent_categories", []))
    thresholds = preferences.get("urgent_value_thresholds", {})
    if not isinstance(thresholds, dict) or len(thresholds) > 50:
        raise ValueError("invalid urgency thresholds")
    checked = {}
    for name, rule in thresholds.items():
        if not isinstance(name, str) or not _CATEGORY.fullmatch(name) or not isinstance(rule, dict):
            raise ValueError("invalid urgency threshold")
        currency = rule.get("currency")
        if not isinstance(currency, str) or not _CURRENCY.fullmatch(currency):
            raise ValueError("invalid currency")
        checked[name] = (_money(rule.get("minimum")), currency)
    if urgency not in {"routine", "urgent"}:
        raise ValueError("invalid urgency")
    if urgency != "urgent":
        return False
    name = category.get("name") if isinstance(category, dict) else category
    if not isinstance(name, str) or not _CATEGORY.fullmatch(name):
        return False
    if name in categories:
        return True
    if name not in checked or not isinstance(category, dict):
        return False
    minimum, currency = checked[name]
    try:
        value = _money(category.get("value"))
    except ValueError:
        return False
    return category.get("currency") == currency and value >= minimum


def _temporary_rules(value: Any) -> dict[str, dict[str, Any]]:
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise ValueError("invalid temporary restriction")
    if "by_channel" in value:
        rules = value["by_channel"]
        if set(value) != {"by_channel"} or not isinstance(rules, dict) or set(rules) - CHANNELS:
            raise ValueError("invalid temporary restriction channels")
    else:
        rules = {channel: value for channel in _channels(value.get("channels", ["sms", "voice"]))}
    result = {}
    for channel, rule in rules.items():
        if not isinstance(rule, dict) or type(rule.get("allow_urgent", False)) is not bool:
            raise ValueError("invalid temporary restriction")
        result[channel] = {
            "until": _epoch(rule.get("until")),
            "allow_urgent": rule.get("allow_urgent", False),
            "urgent_categories": sorted(_categories(rule.get("urgent_categories", []))),
        }
    return result


def merge_contact_update(preferences: dict[str, Any], update: dict[str, Any], now: float) -> dict[str, Any]:
    """Apply a parsed temporary edit only to the owner's selected channels."""
    temporary = update.get("temporary_restriction")
    if temporary is None:
        return update
    active = _temporary_rules(preferences.get("temporary_restriction"))
    for channel, rule in _temporary_rules(temporary).items():
        if rule["until"] > now:
            active[channel] = rule
    active = {channel: rule for channel, rule in active.items() if rule["until"] > now}
    return update | {"temporary_restriction": {"by_channel": active} if active else None}


def tightens_temporary_pause(preferences: dict[str, Any], update: dict[str, Any], now: float) -> bool:
    """Resolve tied send times only in favor of keeping or tightening a pause."""
    proposed = _temporary_rules(update["temporary_restriction"])
    if not proposed:
        return False
    current = _temporary_rules(preferences.get("temporary_restriction"))
    for channel, rule in proposed.items():
        saved = current.get(channel)
        if saved is None or saved["until"] <= now:
            continue
        if rule["until"] < saved["until"]:
            return False
        if rule["allow_urgent"] and (
            not saved["allow_urgent"] or set(rule["urgent_categories"]) - set(saved["urgent_categories"])
        ):
            return False
    return True


def contact_decision(
    preferences: dict[str, Any],
    now: float,
    *,
    channel: str = "sms",
    urgency: str = "routine",
    category: Any = None,
) -> dict[str, Any]:
    """Evaluate current rules. An invalid policy refuses dispatch.

    ``next_at`` is the next possible re-evaluation, not a grant or a promise to
    send. A preferred-channel exclusion is never bypassed by urgency. Temporary
    restrictions permit an urgent exception only when ``allow_urgent`` is true.
    Quiet hours permit a configured urgent exception. Equal quiet endpoints mean
    all-day quiet, not silently disabled quiet hours.
    """
    refused = dict(allowed=False, reason="invalid-policy", next_at=None)
    try:
        if not isinstance(preferences, dict) or channel not in CHANNELS:
            return refused
        instant = _epoch(now)
        zone = _zone(preferences.get("timezone"))
        preferred = _channels(preferences.get("preferred_channels", ["sms", "voice"]))
        urgent = _urgent(preferences, urgency, category)
        quiet_start, quiet_end = preferences.get("quiet_start"), preferences.get("quiet_end")
        if (quiet_start is None) != (quiet_end is None):
            return refused
        start = end = None
        if quiet_start is not None:
            start, end = _clock(quiet_start), _clock(quiet_end)
        temporary = _temporary_rules(preferences.get("temporary_restriction")).get(channel)
        if channel not in preferred:
            return dict(allowed=False, reason="channel-not-preferred", next_at=None)
        temporary_exception = False
        if temporary and instant < temporary["until"]:
            name = category.get("name") if isinstance(category, dict) else category
            temporary_exception = temporary["allow_urgent"] and (
                urgent
                or (urgency == "urgent" and isinstance(name, str) and name in temporary["urgent_categories"])
            )
            if not temporary_exception:
                return dict(allowed=False, reason="temporary-restriction", next_at=temporary["until"])
        if start is not None and end is not None and not urgent:
            local = datetime.fromtimestamp(instant, zone)
            clock = local.time()
            quiet = start == end or (start <= clock < end if start < end else clock >= start or clock < end)
            if quiet:
                if start == end:
                    return dict(allowed=False, reason="quiet-hours", next_at=None)
                end_day = local.date()
                if start > end and clock >= start:
                    end_day += timedelta(days=1)
                candidates = _wall_instants(end_day, end, zone)
                future = [value for value in candidates if value > instant]
                resume = future[0] if future else _wall_instants(end_day + timedelta(days=1), end, zone)[0]
                return dict(allowed=False, reason="quiet-hours", next_at=resume)
        return dict(
            allowed=True,
            reason="urgent-exception" if urgent or temporary_exception else "allowed",
            next_at=None,
        )
    except (ValueError, TypeError, OverflowError, OSError):
        return refused


def _natural_clock(value: str) -> str:
    match = re.fullmatch(r"([0-9]{1,2})(?::([0-9]{2}))?\s*(am|pm)?", value.strip())
    if not match:
        raise ValueError("invalid clock")
    hour, minute, period = int(match[1]), int(match[2] or "0"), match[3]
    if minute > 59:
        raise ValueError("invalid clock")
    if period:
        if not 1 <= hour <= 12:
            raise ValueError("invalid clock")
        hour = hour % 12 + (12 if period == "pm" else 0)
    elif hour > 23:
        raise ValueError("invalid clock")
    return f"{hour:02}:{minute:02}"


def parse_contact_request(text: str, now: float, timezone: str) -> dict[str, Any] | None:
    """Parse a small, explicit owner-language grammar into a preference patch.

    Unknown or ambiguous language returns None. The caller merges the patch into
    that owner's preferences and acknowledges the exact interpreted settings.
    This is not an unrestricted natural-language policy interpreter.
    """
    if not isinstance(text, str) or len(text) > 1600:
        return None
    try:
        zone, instant = _zone(timezone), _epoch(now)
        normalized = " ".join(text.casefold().replace("’", "'").split()).strip(" .!")
        if normalized in {
            "resume texts and calls",
            "resume texting and calls",
            "resume contact",
            "you can text and call me again",
            "resume notifications",
        }:
            return {"temporary_restriction": None}
        if normalized in {"disable quiet hours", "turn off quiet hours", "remove quiet hours"}:
            return {"quiet_start": None, "quiet_end": None}
        if normalized in {"only text me", "prefer texts", "use sms only"}:
            return {"preferred_channels": ["sms"]}
        if normalized in {"only call me", "prefer calls", "use calls only"}:
            return {"preferred_channels": ["voice"]}
        if normalized in {"text or call me", "allow texts and calls"}:
            return {"preferred_channels": ["sms", "voice"]}
        temporary = re.fullmatch(
            r"(?:please )?(?:don't|do not) (text(?: or call)?|call(?: or text)?|contact)"
            r"(?: me)? today(?: unless (?:something important happens|it'?s important|it is urgent))?",
            normalized,
        )
        if temporary:
            today = datetime.fromtimestamp(instant, zone).date()
            until = _wall_instants(today + timedelta(days=1), time(0), zone)[0]
            scope = temporary[1]
            channels = ["sms"] if scope == "text" else ["voice"] if scope == "call" else ["sms", "voice"]
            allow_urgent = " unless " in normalized
            return {
                "temporary_restriction": {
                    "until": until,
                    "channels": channels,
                    "allow_urgent": allow_urgent,
                    "urgent_categories": ["important"] if allow_urgent else [],
                }
            }
        quiet = re.fullmatch(r"(?:set )?quiet hours (?:from )?(.+?) (?:to|until) (.+)", normalized)
        if quiet:
            return {"quiet_start": _natural_clock(quiet[1]), "quiet_end": _natural_clock(quiet[2])}
        category = re.fullmatch(r"(?:treat|mark) ([a-z][a-z0-9_-]{0,63}) (?:as )?urgent", normalized)
        if category:
            return {"urgent_categories": [category[1]]}
        threshold = re.fullmatch(
            r"(?:treat|mark) leads? worth at least ([0-9]+(?:\.[0-9]{1,2})?) ([a-z]{3}) (?:as )?urgent",
            normalized,
        )
        if threshold:
            amount = _money(threshold[1])
            return {
                "urgent_value_thresholds": {
                    "lead": {"minimum": str(amount), "currency": threshold[2].upper()}
                }
            }
    except (ValueError, TypeError, OverflowError, OSError):
        return None
    return None


def temporary_contact_confirmation(update: dict[str, Any], timezone: str) -> str:
    restriction = update["temporary_restriction"]
    if restriction is None:
        return "I cleared temporary contact pauses. Your usual contact settings still apply."
    channels = {("sms",): "texts", ("voice",): "calls", ("sms", "voice"): "texts and calls"}
    paused = channels[tuple(sorted(restriction["channels"]))]
    until = datetime.fromtimestamp(restriction["until"], _zone(timezone))
    local_time = until.strftime("%I:%M %p %Z").lstrip("0")
    reply = f"I saved a pause on {paused} until {local_time} on {until:%B} {until.day}."
    if restriction["allow_urgent"]:
        reply += " Qualifying urgent updates can still get through. Quiet hours still apply."
    return reply


def _timestamp(value: Any) -> float:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return _epoch(value)
    if not isinstance(value, str) or len(value) > 64:
        raise ValueError("missing retrieval timestamp")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError("invalid retrieval timestamp") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("retrieval timestamp needs timezone")
    return _epoch(parsed.timestamp())


def _stamp(value: float) -> str:
    return datetime.fromtimestamp(value, UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def briefing_time_current(value, now):
    try:
        return -60 <= now - _timestamp(value) <= _MAX_AGE["meetings"]
    except (ValueError, OverflowError, OSError):
        return False


def calendar_briefing_source(evidence, calendar_id, now):
    """Project only current Calendar receipt data used by the briefing."""
    if (
        not isinstance(evidence, Evidence)
        or evidence.verified is not True
        or evidence.provider != "google"
        or evidence.operation != "calendar.list"
        or evidence.external_id != calendar_id
        or not briefing_time_current(evidence.retrieved_at, now)
        or not isinstance(evidence.data, dict)
    ):
        return None
    data = evidence.data
    events = data.get("events")
    if (
        not isinstance(events, list)
        or len(events) > 50
        or any(not isinstance(event, dict) for event in events)
    ):
        return None
    records = []
    for event in events:
        record = {key: event[key] for key in ("id", "summary") if isinstance(event.get(key), str)}
        start = event.get("start")
        if isinstance(start, dict):
            when = start.get("dateTime") or start.get("date")
            if isinstance(when, str):
                record["start"] = when
        records.append(record)
    coverage = _text(data.get("coverage"), 60) or "selected calendar"
    return {
        "category": "meetings",
        "provider": "google",
        "calendar_id": calendar_id,
        "status": "ok",
        "retrieved_at": evidence.retrieved_at,
        "records": records,
        "coverage": coverage if data.get("complete") is True else coverage + "; incomplete page",
    }


def _text(value: Any, maximum: int = 120) -> str:
    if not isinstance(value, str):
        return ""
    clean = " ".join("".join(char for char in value if char.isprintable() or char.isspace()).split())
    return clean if len(clean) <= maximum else clean[: maximum - 1] + "…"


def _record_text(category: str, record: Any, source: dict[str, Any]) -> str:
    if not isinstance(record, dict):
        return ""
    title = _text(record.get("title") or record.get("summary") or record.get("headline"))
    if category == "business":
        kind = record.get("kind")
        if kind is not None and not isinstance(kind, str):
            return ""
        if kind == "lead_intake_counts" and source.get("provider") == "lead-journal":
            counts = [record.get(key) for key in ("total", "qualified", "needs_information", "disqualified")]
            if any(type(value) is not int or not 0 <= value <= 100 for value in counts):
                return ""
            total, qualified, needs_information, disqualified = cast(list[int], counts)
            if total != qualified + needs_information + disqualified:
                return ""
            label = "record" if total == 1 else "records"
            return (
                f"{total} new lead {label} in the last 24 hours "
                f"({qualified} qualified, {needs_information} needing details, {disqualified} disqualified)"
            )
        if kind == "lead":
            result = "Lead: " + (title or "intake recorded")
            if "value" in record and source.get("authorized") is True and source.get("verified") is True:
                try:
                    value, currency = _money(record["value"]), record.get("currency")
                    if isinstance(currency, str) and _CURRENCY.fullmatch(currency):
                        result += f"; estimated opportunity {currency} {value} (not revenue)"
                except ValueError:
                    pass
            return result
        if kind in {"realized_revenue", "realized_profit"}:
            if (
                source.get("authorized") is not True
                or source.get("verified") is not True
                or not record.get("record_id")
            ):
                return "Financial record unavailable: authorization or verification missing"
            try:
                amount, currency = _money(record.get("amount"), signed=True), record.get("currency")
                if not isinstance(currency, str) or not _CURRENCY.fullmatch(currency):
                    return "Financial record unavailable: amount or currency invalid"
            except ValueError:
                return "Financial record unavailable: amount or currency invalid"
            label = "Recorded revenue" if kind == "realized_revenue" else "Recorded profit"
            return f"{label}: {currency} {amount}" + (f" ({title})" if title else "")
        # A pipeline/estimate number is never promoted to earned revenue/profit.
        return "Activity: " + title if title else ""
    if category == "markets" and "value" in record:
        try:
            value, currency = _money(record["value"], signed=True), record.get("currency")
            if not isinstance(currency, str) or not _CURRENCY.fullmatch(currency):
                return ""
            symbol = _text(record.get("symbol"), 20)
            return f"{symbol or title or 'Quoted value'}: {currency} {value}"
        except ValueError:
            return ""
    if category == "markets" and source.get("provider") == "treasury_yields" and title:
        return f"{title} {_text(record.get('percent'), 12)}% on {_text(record.get('observed_on'), 10)}"
    if category == "news" and source.get("provider") == "fed_releases" and title:
        try:
            published = _stamp(_timestamp(record.get("published_at")))[:10]
        except (ValueError, OverflowError, OSError):
            return ""
        return f"{title} ({published})"
    if category == "meetings" and title:
        start = _text(record.get("start"), 45)
        return title + (f" at {start}" if start else " (time unavailable)")
    return title


def briefing_categories(categories: Any) -> list[str]:
    if categories is None:
        return [*_SOURCE_ORDER, "completed"]
    if (
        not isinstance(categories, list)
        or not categories
        or any(category not in (*_SOURCE_ORDER, "completed") for category in categories)
    ):
        raise ValueError("invalid briefing categories")
    return list(dict.fromkeys(categories))


def render_briefing(
    sources: list[dict[str, Any]],
    activity: list[dict[str, Any]],
    now: float,
    *,
    categories: list[str] | None = None,
) -> str:
    """Format actual retrieved records, disclose gaps, and separate task states.

    Sources are already authorized by the connector boundary. Every usable source
    needs status='ok', a timezone-aware retrieved_at, and a list of records. This
    function never fetches data or infers business financials from leads. It does
    not describe a configured wake-up schedule as a phone alarm integration.
    """
    instant = _epoch(now)
    if not isinstance(sources, list) or not isinstance(activity, list):
        raise ValueError("invalid briefing input")
    chosen = briefing_categories(categories)
    lines = [f"VANCE briefing — {_stamp(instant)}"]
    for category in chosen:
        if category == "completed":
            continue
        candidates = []
        diagnostic = "unavailable; no source retrieved"
        for source in sources[:100]:
            if not isinstance(source, dict) or source.get("category") != category:
                continue
            try:
                retrieved = _timestamp(source.get("retrieved_at"))
            except (ValueError, OverflowError, OSError):
                diagnostic = "unavailable; retrieval time missing or invalid"
                continue
            if source.get("status") != "ok":
                diagnostic = f"unavailable; last attempt {_stamp(retrieved)}"
                continue
            if retrieved > instant + 60:
                diagnostic = "unavailable; source timestamp is in the future"
                continue
            max_age = source.get("max_age_seconds", _MAX_AGE[category])
            if (
                isinstance(max_age, bool)
                or not isinstance(max_age, (int, float))
                or not 0 < max_age <= 604800
            ):
                diagnostic = "unavailable; invalid freshness rule"
                continue
            if instant - retrieved > max_age:
                diagnostic = f"stale (retrieved {_stamp(retrieved)}); refresh needed"
                continue
            if not isinstance(source.get("records"), list):
                diagnostic = f"unavailable; invalid records from {_stamp(retrieved)}"
                continue
            candidates.append((retrieved, source))
        if not candidates:
            lines.append(f"{category.capitalize()}: {diagnostic}.")
            continue
        retrieved, source = max(candidates, key=lambda item: item[0])
        records = [_record_text(category, item, source) for item in source["records"][:20]]
        usable = [item for item in records if item]
        detail = "; ".join(usable[:3]) if usable else "No matching usable records in this source's scope"
        if len(source["records"]) > 3:
            detail += "; additional records omitted"
        coverage = _text(source.get("coverage"), 80)
        if coverage:
            detail += f". Coverage: {coverage}"
        lines.append(f"{category.capitalize()} (retrieved {_stamp(retrieved)}): {detail}.")
    completions, pending, failed = [], 0, 0
    for item in activity[:100]:
        if not isinstance(item, dict):
            continue
        status = item.get("status")
        if not isinstance(status, str):
            continue
        if status in {"verified-complete", "verified_complete"}:
            label = _text(item.get("summary") or item.get("operation") or item.get("kind"), 90)
            try:
                completed = _timestamp(item.get("completed_at") or item.get("updated_at"))
            except (ValueError, OverflowError, OSError):
                continue
            if label and instant - 86400 <= completed <= instant + 60:
                completions.append(f"{label} ({_stamp(completed)})")
        elif status in {"proposed", "waiting", "pending", "running", "uncertain"}:
            pending += 1
        elif status in {"failed", "cancelled"}:
            failed += 1
    if "completed" in chosen:
        lines.append(
            "Completed work in the last day: "
            + ("; ".join(completions[:3]) or "no verified completions recorded")
            + "."
        )
        if len(completions) > 3:
            lines.append("Additional verified completions omitted from this briefing.")
        if pending or failed:
            lines.append(
                f"Activity still open: {pending}; failed or cancelled: {failed}. These are not completed work."
            )
    if len(activity) > 100 or len(sources) > 100:
        lines.append("Coverage limited to the first 100 supplied records per input.")
    return "\n".join(lines)
