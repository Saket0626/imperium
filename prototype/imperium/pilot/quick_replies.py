"""Small exact local answers with no tools or execution authority.

Only whole utterances match. Mixed work, ambiguous math and other timezones fall
through to the shared reasoning/approval path. No source content is interpreted.
"""

from dataclasses import dataclass
from datetime import datetime, timezone
from fractions import Fraction
import math
import re
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .profiles import effective_profile, timezone_label


VERSION = "vance-quick-replies-v2"
CLOCK_VERSION = "vance-host-clock-v3"
TIP_VERSION = "vance-host-tip-v2"
_UNSIGNED_NUMBER = r"(?:0|[1-9][0-9]{0,11})(?:\.[0-9]{1,6})?"
_NUMBER = rf"-?{_UNSIGNED_NUMBER}"
# A quoted bill and tip rate are arithmetic, not a payment authorization.
# Accept only a standalone tip calculation with an exact nonnegative rate
# and at most two decimal places in the bill. No implicit currency conversion.
_TIP_RATE = r"(?P<rate>(?:0|[1-9][0-9]{0,2})(?:\.[0-9]{1,2})?)\s*(?:%|percent)"
_TIP_BILL = r"(?P<currency>\$)?(?P<bill>(?:0|[1-9][0-9]{0,8})(?:\.[0-9]{1,2})?)"
_DINERS = r"(?P<diners>[2-9]|[1-9][0-9])"
_TIP = re.compile(
    r"(?:(?:what is|what's|whats|calculate|how much is) (?:a )?)?"
    rf"{_TIP_RATE} tip (?:on|for) {_TIP_BILL}"
    rf"(?:,? (?:and (?:the )?total|total too|including total|split {_DINERS} ways))?"
)
_SPLIT_TIP = re.compile(
    rf"split {_TIP_BILL} with (?:an? )?{_TIP_RATE} tip (?:between|among) {_DINERS} people"
)
_MATH = re.compile(
    rf"(?:(?:what is|what's|calculate)\s+)?({_NUMBER})\s*"
    rf"(\+|-|\*|/|×|÷|plus|minus|times|multiplied by|divided by)\s*({_NUMBER})",
    re.IGNORECASE,
)

_SMALL_NUMBERS = (
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen "
    "fifteen sixteen seventeen eighteen nineteen"
).split()
_TENS = "twenty thirty forty fifty sixty seventy eighty ninety".split()
_WORD_VALUES = {word: value for value, word in enumerate(_SMALL_NUMBERS)} | dict(
    zip(_TENS, range(20, 100, 10))
)
_SINGLE_DIGIT = "|".join(_SMALL_NUMBERS[1:10])
_WORD_NUMBER = rf"(?:{'|'.join(_SMALL_NUMBERS)}|(?:{'|'.join(_TENS)})(?:[- ](?:{_SINGLE_DIGIT}))?)"
_SPOKEN_SPLIT_TIP = re.compile(
    rf"split (?P<bill>{_WORD_NUMBER}|(?:0|[1-9][0-9]{{0,8}})(?:\.[0-9]{{1,2}})?) (?P<currency>dollars?) "
    rf"with (?:an? )?(?P<rate>{_WORD_NUMBER}|0|[1-9][0-9]{{0,2}}) percent tip "
    rf"(?:between|among) (?P<diners>{_WORD_NUMBER}|[1-9][0-9]?) people"
)
_SPOKEN_OPERAND = rf"(?:{_NUMBER}|(?:negative |minus )?{_WORD_NUMBER})"
_A5 = r"(?:a[- ]?5|a five)"
_A5_SPEEDS = re.compile(
    rf"(?:(?:calculate|show me|what are) (?:the )?)?{_A5} gear speeds at "
    rf"(?P<rpm>{_SPOKEN_OPERAND}) (?:sun rpm|rpm (?:at|on) the sun(?: gear)?)"
)
_A5_CARRIER = re.compile(
    rf"how fast (?:does|will) the {_A5} carrier (?:turn|spin) (?:if|when) the sun(?: gear)? "
    rf"(?:turns|spins) at (?P<rpm>{_SPOKEN_OPERAND}) (?:rpm|r p m|revolutions per minute)"
)
_SPOKEN_MATH = re.compile(
    rf"(?:(?:what is|what's|calculate)\s+)?({_SPOKEN_OPERAND})\s+"
    rf"(plus|minus|times|multiplied by|divided by)\s+({_SPOKEN_OPERAND})"
)
_COUNT = rf"(?:{_UNSIGNED_NUMBER}|an?|{'|'.join(_SMALL_NUMBERS)}|(?:{'|'.join(_TENS)})(?:[- ](?:{_SINGLE_DIGIT}))?)"
_FRACTIONS = {"half": Fraction(1, 2), "a quarter": Fraction(1, 4), "three quarters": Fraction(3, 4)}
_QUANTITY = rf"(?:{_COUNT}(?: and a half)?|(?:{'|'.join(_FRACTIONS)})(?: of)?(?: an?)?)"
_UNIT_NAMES = {
    "hour": "hour",
    "hr": "hour",
    "minute": "minute",
    "min": "minute",
    "second": "second",
    "sec": "second",
}
_UNIT = rf"(?:{'|'.join(alias + 's?' for alias in _UNIT_NAMES)})\b"
_SECONDS = {"hour": 3600, "minute": 60, "second": 1}
_TERM = re.compile(rf"({_QUANTITY}) ({_UNIT})( and a half)?")
_DURATION_PART = rf"{_QUANTITY} {_UNIT}(?: and a half)?"
_DURATION = rf"{_DURATION_PART}(?:(?: and)? {_DURATION_PART}){{0,2}}"
_DURATION_EQUALITY = re.compile(
    rf"(?:is ({_DURATION}) (?:equal to|the same as) ({_DURATION})|"
    rf"is ({_DURATION_PART}) ({_DURATION_PART})|"
    rf"does ({_DURATION}) equal ({_DURATION})|"
    rf"({_DURATION})(?: (?:is|are|equals?) | ?= ?)({_DURATION})(?:,? right)?)"
)
_DURATION_CONVERSION = re.compile(
    rf"(?:(?:convert |what(?: is|'s) )({_DURATION}) (?:to|in) ({_UNIT})|"
    rf"how many ({_UNIT}) (?:are in|in|is) ({_DURATION}))"
)
_DURATION_EXPLANATION = re.compile(r"\? (?:explain|tell me why) in (?:one|a) (?:short )?sentence$")
_CLOCK_PREFIX = r"(?:(?:please )|(?:(?:can|could|would) you(?: please)? ))?"
_CLOCK_SUFFIX = r"(?:,? please)?"
_CLOCK_TIME = re.compile(
    _CLOCK_PREFIX
    + r"(?:what time is it|what(?:'s| is) the time|tell me (?:the (?:current )?time|what time it is))"
    + r"(?: (?:now|right now|here|locally)| in (?P<zone>utc|[a-z][a-z0-9_+/-]{0,96}(?: [a-z][a-z0-9_-]*){0,2}?)(?: (?:right now|now))?)?"
    + _CLOCK_SUFFIX
)
_CLOCK_DATE = re.compile(
    _CLOCK_PREFIX
    + r"(?:what day is it(?: today)?|what date is it(?: today)?|what(?:'s| is) today(?:'s)? date|"
    r"what(?:'s| is) the date today|tell me today(?:'s)? date)"
    + r"(?: in (?P<zone>utc|[a-z][a-z0-9_+/-]{0,96}(?: [a-z][a-z0-9_-]*){0,2}))?"
    + _CLOCK_SUFFIX
)
# Only exact, unambiguous supported location labels independent of spelling
# inference: UTC, the saved IANA name, or its own last component. Other
# named places retain the ordinary interpret/clarify lane.
_CLOCK_SAVED_ZONE = re.compile(r"[A-Za-z][A-Za-z0-9_+/-]{0,127}\Z", re.ASCII)


@dataclass(frozen=True)
class QuickReply:
    text: str
    route: str
    sources: tuple[dict, ...] = ()
    # An exact arithmetic result can be reused by an acknowledged Studio
    # follow-up. It is internal and never added to the user's stored profile.
    value: Fraction | None = None


def _number(value: Fraction) -> str:
    if value.denominator == 1:
        return str(value.numerator)
    # Terminating decimals are exact; repeating decimals stay exact fractions.
    rest, twos, fives = value.denominator, 0, 0
    while rest % 2 == 0:
        rest //= 2
        twos += 1
    while rest % 5 == 0:
        rest //= 5
        fives += 1
    if rest != 1:
        return f"{value.numerator}/{value.denominator}"
    places = max(twos, fives)
    scaled = abs(value.numerator) * (10**places // value.denominator)
    digits = str(scaled).zfill(places + 1)
    return ("-" if value < 0 else "") + digits[:-places] + "." + digits[-places:]


def _cardinal(value):
    if value < 20:
        return _SMALL_NUMBERS[value]
    for scale, word in ((10**9, "billion"), (10**6, "million"), (1000, "thousand"), (100, "hundred")):
        if value >= scale:
            whole, rest = divmod(value, scale)
            prefix = f"{_cardinal(whole)} {word}"
            return prefix + (" " + _cardinal(rest) if rest else "")
    tens, ones = divmod(value, 10)
    return _TENS[tens - 2] + (" " + _SMALL_NUMBERS[ones] if ones else "")


def tip_speech_aliases(reply):
    """Literal dollar amounts in a host-calculated English reply, in original offsets."""
    from .pronunciation_aliases import Alias

    aliases = []
    for match in re.finditer(r"\$(\d{1,10})\.(\d{2})(?!\d)", reply):
        dollars, cents = map(int, match.groups())
        parts = []
        if dollars or not cents:
            parts.append(_cardinal(dollars) + (" dollar" if dollars == 1 else " dollars"))
        if cents:
            parts.append(_cardinal(cents) + (" cent" if cents == 1 else " cents"))
        aliases.append(Alias(match.start(), match.end(), " and ".join(parts)))
    return tuple(aliases)


def _spoken_operand(text):
    if re.fullmatch(_NUMBER, text):
        return Fraction(text)
    negative = text.startswith(("negative ", "minus "))
    value = text.removeprefix("negative ").removeprefix("minus ")
    exact = sum(_WORD_VALUES[word] for word in value.replace("-", " ").split())
    return Fraction(-exact if negative else exact)


def _parse_duration(text: str) -> list[tuple[Fraction, str]] | None:
    terms = []
    end = 0
    for part in _TERM.finditer(text):
        if text[end : part.start()] not in {"", " ", " and "}:
            return None
        end = part.end()
        quantity, spelling, trailing_half = part.groups()
        base = quantity.removesuffix(" and a half")
        fraction = _FRACTIONS.get(re.sub(r"(?: of)? an?$| of$", "", base))
        if trailing_half and (base != quantity or fraction is not None):
            return None
        if fraction is not None:
            value = fraction
        elif base in {"a", "an"}:
            value = Fraction(1)
        elif base[0].isdigit():
            value = Fraction(base)
        else:
            value = Fraction(sum(_WORD_VALUES[word] for word in base.replace("-", " ").split()))
        if trailing_half or base != quantity:
            value += Fraction(1, 2)
        terms.append((value, _UNIT_NAMES[spelling.rstrip("s")]))
    return terms if end == len(text) and len(terms) == len({unit for _, unit in terms}) else None


def _duration_label(value: Fraction, unit: str) -> str:
    return f"{_number(value)} {unit}{'' if value == 1 else 's'}"


def _converted_duration(terms: list[tuple[Fraction, str]], unit: str) -> list[Fraction]:
    return [value * _SECONDS[source] / _SECONDS[unit] for value, source in terms]


def _explain_duration(terms: list[tuple[Fraction, str]], unit: str) -> str:
    parts = _converted_duration(terms, unit)
    total = _duration_label(sum(parts, Fraction()), unit)
    if len(terms) == 1:
        return f"{_duration_label(*terms[0])} equals {total}"
    text = " and ".join(_duration_label(value, source) for value, source in terms)
    arithmetic = " plus ".join(_number(value) for value in parts)
    return f"{text} add up to {total} ({arithmetic})"


def _duration_answer(text: str) -> QuickReply | None:
    text = _DURATION_EXPLANATION.sub("", " ".join(text.replace("’", "'").split()))
    if match := _DURATION_CONVERSION.fullmatch(text):
        duration, target, alternate_target, alternate_duration = match.groups()
        terms = _parse_duration(duration or alternate_duration)
        if not terms:
            return None
        unit = _UNIT_NAMES[(target or alternate_target).rstrip("s")]
        return QuickReply(_explain_duration(terms, unit) + ".", "duration")
    match = _DURATION_EQUALITY.fullmatch(text)
    if match is None:
        return None
    lhs, rhs = (part for part in match.groups() if part is not None)
    left, right = _parse_duration(lhs), _parse_duration(rhs)
    if not left or not right:
        return None
    unit = min((source for _, source in right), key=_SECONDS.__getitem__)
    left_total = sum(_converted_duration(left, unit), Fraction())
    right_total = sum(_converted_duration(right, unit), Fraction())
    if len(right) > 1:
        first, second = _duration_label(left_total, unit), _duration_label(right_total, unit)
        text = (
            f"Yes, both durations equal {first}."
            if left_total == right_total
            else (f"No, the first duration equals {first} and the second equals {second}.")
        )
    else:
        prefix = "Yes" if left_total == right_total else "No"
        text = f"{prefix}, {_explain_duration(left, unit)}."
    return QuickReply(text, "duration")


def _clock_answer(normalized, profile, now, timezone_name):
    date_match = _CLOCK_DATE.fullmatch(normalized)
    match = date_match or _CLOCK_TIME.fullmatch(normalized)
    if match is None:
        return None
    destination = match["zone"]
    target = timezone_name
    if destination == "utc":
        target = "UTC"
    elif destination is not None:
        # Never pick a timezone using a free-text city guess. Local aliases
        # come only from the account's already saved exact timezone name.
        if type(timezone_name) is not str or not _CLOCK_SAVED_ZONE.fullmatch(timezone_name):
            return None
        exact_name = timezone_name.casefold()
        local_alias = timezone_name.rsplit("/", 1)[-1].replace("_", " ").casefold()
        if destination not in {exact_name, local_alias}:
            return None
    try:
        if (
            type(now) not in (int, float)
            or not math.isfinite(now)
            or type(target) is not str
            or not _CLOCK_SAVED_ZONE.fullmatch(target)
        ):
            raise ValueError("unavailable-clock")
        current = datetime.fromtimestamp(now, timezone.utc)
        local = current.astimezone(ZoneInfo(target))
        zone = timezone_label(local, target)
    except (ValueError, OverflowError, OSError, ZoneInfoNotFoundError):
        return QuickReply(
            "I couldn't verify the current date and time from the local clock.", "local-clock-unavailable"
        )
    source = {
        "kind": "host-clock",
        "timezone": target,
        "captured_at": current.isoformat(),
        "local_at": local.isoformat(),
    }
    if date_match:
        date_value = f"{local.strftime('%A, %B')} {local.day}, {local.year}"
        reply = {
            "butler": f"The date is {date_value}, in {zone}.",
            "robotic": f"{date_value}, {zone}.",
            "friend": f"Today is {date_value} in {zone}.",
        }[profile]
        return QuickReply(reply, "local-date", (source,))
    stamp = f"{local.hour % 12 or 12}:{local.minute:02d} {'AM' if local.hour < 12 else 'PM'}"
    reply = {
        "butler": f"The time is {stamp} {zone}.",
        "robotic": f"It's {stamp} {zone}.",
        "friend": f"It's {stamp} {zone}.",
    }[profile]
    return QuickReply(reply, "local-time", (source,))


def tip_inputs(normalized):
    return _TIP.fullmatch(normalized) or _SPLIT_TIP.fullmatch(normalized) or _SPOKEN_SPLIT_TIP.fullmatch(normalized)


def gear_inputs(normalized):
    return _A5_SPEEDS.fullmatch(normalized) or _A5_CARRIER.fullmatch(normalized)


def _tip_answer(normalized, profile):
    match = tip_inputs(normalized)
    if match is None:
        return None
    rate = _spoken_operand(match["rate"])
    if rate > 100:
        # Could be intentional but requires clarification rather than a guess.
        return None
    diners = int(_spoken_operand(match["diners"])) if match["diners"] else None
    if diners is not None and not 2 <= diners <= 99:
        return None
    bill = _spoken_operand(match["bill"])
    # Round the actual tip to cents half-up, then add it to the exact bill.
    # Fraction avoids binary-float rounding at e.g. 10% of 12.35.
    raw_cents = bill * rate
    tip_cents = (raw_cents + Fraction(1, 2)) // 1
    total_cents = bill * 100 + tip_cents
    currency = "$" if match["currency"] else ""
    def amount(cents):
        units, remainder = divmod(int(cents), 100)
        return f"{currency}{units}.{remainder:02d}"
    tip, total = amount(tip_cents), amount(total_cents)
    if profile == "butler":
        text = f"The tip is {tip}, bringing the total to {total}."
    elif profile == "robotic":
        text = f"Tip: {tip}. Total: {total}."
    else:
        text = f"{tip} tip, so {total} total."
    if diners is not None:
        share, extra = divmod(int(total_cents), diners)
        if extra:
            # Assign whole cents so the shares always add up to the quoted total.
            text += f" {extra} at {amount(share + 1)} and {diners - extra} at {amount(share)}."
        else:
            text += f" {amount(share)} per person."
    return QuickReply(text, "tip")


def answer(text, preferences, *, channel, now, timezone_name):
    if type(text) is not str or not 1 <= len(text) <= 160:
        return None
    if any(ord(char) < 32 or ord(char) == 127 for char in text):
        return None
    normalized = text.strip().lower().rstrip(".!?").strip()
    profile = effective_profile(preferences, channel)
    clock = _clock_answer(normalized.replace("’", "'"), profile, now, timezone_name)
    if clock is not None:
        return clock
    tip = _tip_answer(normalized.replace("’", "'"), profile)
    if tip is not None:
        return tip
    if gear := gear_inputs(normalized):
        from ..planetary import A5_TEETH, planetary_rates

        sun = _spoken_operand(gear["rpm"])
        if abs(sun) > 600:
            return QuickReply("The A5 reference accepts sun speeds from -600 to 600 rpm.", "a5-range")
        carrier, planet, _, _ = planetary_rates(*A5_TEETH, sun, 0)
        return QuickReply(
            f"In the ideal A5 model with the ring fixed and the sun at {_number(sun)} rpm, "
            f"the carrier turns at {_number(carrier)} rpm and the planet spins at {_number(planet)} rpm.",
            "a5-gear-speeds",
            ({"kind": "analytical-reference", "version": "a5-fixed-ring-v1", "sun_rpm": str(sun)},),
        )
    from .informal_language import VERSION as informal_version, definition

    if (sense := definition(normalized)) is not None:
        term, meaning = sense
        prefix = "In informal usage" if profile == "butler" else "In slang"
        return QuickReply(
            f'{prefix}, “{term}” {meaning}.',
            "informal-reference",
            ({"kind": "local-lexicon", "version": informal_version, "term": term},),
        )
    match = _MATH.fullmatch(normalized)
    spoken_match = _SPOKEN_MATH.fullmatch(normalized) if match is None else None
    match = match or spoken_match
    if match is None:
        return _duration_answer(normalized)
    left, operation, right = match.groups()
    # Bare dates/ranges such as 1/2 or 11-17 need interpretation in context.
    explicit = normalized.startswith(("what is ", "what's ", "calculate "))
    if operation in {"/", "-"} and not explicit and f" {operation} " not in normalized:
        return None
    a, b = (
        (_spoken_operand(left), _spoken_operand(right)) if spoken_match else (Fraction(left), Fraction(right))
    )
    if operation in {"+", "plus"}:
        result, symbol = a + b, "+"
    elif operation in {"-", "minus"}:
        result, symbol = a - b, "−"
    elif operation in {"*", "×", "times", "multiplied by"}:
        result, symbol = a * b, "×"
    elif b == 0:
        return QuickReply("Division by zero is undefined.", "arithmetic")
    else:
        result, symbol = a / b, "÷"
    expression = (
        f"{_number(a)} {operation} {_number(b)} is {_number(result)}."
        if spoken_match
        else f"{_number(a)} {symbol} {_number(b)} = {_number(result)}."
    )
    return QuickReply(expression, "arithmetic", value=result)


def record_timing(timings, reply):
    if timings is not None:
        version = (
            CLOCK_VERSION
            if reply.route in {"local-time", "local-date", "local-clock-unavailable"}
            else TIP_VERSION if reply.route == "tip" else (
                reply.sources[0]["version"] if reply.route == "informal-reference" else VERSION
            )
        )
        timings.update(reply_route=f"{version}:{reply.route}", fact_sources=list(reply.sources))
